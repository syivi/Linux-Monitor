#!/usr/bin/env bash
# Run only on a disposable hosted runner, never against an existing installation.
set -euo pipefail
[[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted ]]
image=${1:?image required}
arch=${2:?architecture required}
name="monitor-ci-${GITHUB_RUN_ID}-$arch"
volume="$name-data"
sampler=""
work=$(mktemp -d)
stop_sampler() {
  if [[ -n "$sampler" ]]; then
    kill "$sampler" 2>/dev/null || true
    wait "$sampler" 2>/dev/null || true
    sampler=""
  fi
}
cleanup() {
  if (( $? != 0 )); then docker logs "$name" || true; fi
  docker rm -f "$name" >/dev/null 2>&1 || true
  docker volume rm "$volume" >/dev/null 2>&1 || true
  stop_sampler
  rm -f "$work/run/storage.sock"
  rmdir "$work/run" "$work" 2>/dev/null || true
}
trap cleanup EXIT
flags=(--name "$name" --platform "linux/$arch" --restart unless-stopped --network host
       --read-only --cap-drop ALL --cap-add NET_RAW --security-opt no-new-privileges
       -v /proc:/host/proc:ro -v /sys:/host/sys:ro -v "$volume:/data")
ready() {
  for _ in {1..45}; do
    if [[ "$(docker inspect -f '{{.State.Health.Status}}' "$name")" == healthy ]]; then
      curl -fsS "http://127.0.0.1:$1/health" | grep -qx ok
      return
    fi
    sleep 2
  done
  docker inspect -f '{{json .State.Health}}' "$name"
  return 1
}
docker run -d "${flags[@]}" "$image"
ready 8091
curl -fsS http://127.0.0.1:8091/ | grep -q 'Linux Monitor'
curl -fsS http://127.0.0.1:8091/api/metrics | jq -e '
  .memory.total > 0 and .disk.total > 0 and .activity.processes > 0
  and .disk.scope == "system_only" and (.disk | has("volumes") | not)
  and .disk.usable == (.disk.used + .disk.available) and .disk.reserved >= 0
  and .cpu != null and .network.rx_total != null and (.recent|length) >= 2'
for path in /.env /app.py /data/ping.sqlite3 /api/nodes /api/clients /api/rpc2; do
  [[ "$(curl -sS -o /dev/null -w '%{http_code}' "http://127.0.0.1:8091$path")" == 404 ]]
done
for _ in {1..20}; do
  if curl -fsS http://127.0.0.1:8091/api/ping | jq -e '.enabled and (.series | length == 4 and all(.[]; length > 0))'; then
    break
  fi
  sleep 1
done
curl -fsS http://127.0.0.1:8091/api/ping | jq -e '.series | length == 4 and all(.[]; length > 0)'
docker exec "$name" python -c "from pathlib import Path; assert Path('/data/ping.sqlite3').stat().st_size > 0"
docker rm -f "$name" >/dev/null
# Activate the real sampler in the isolated runner. Only its socket directory
# enters the container. The public API must omit host paths in either mode.
mkdir -m 0711 "$work/run"
sock="$work/run/storage.sock"
systemd-socket-activate -l "$sock" /usr/bin/python3 -I -B monitor_api/storage.py &
sampler=$!
for _ in {1..50}; do
  if [[ -S "$sock" ]]; then break; fi
  sleep 0.1
done
chmod 0622 "$sock"
flags+=(-v "$work/run:/run/linux-monitor:ro")
docker run -d "${flags[@]}" -e PING_ENABLED=false -e PORT=18091 "$image"
ready 18091
curl -fsS http://127.0.0.1:18091/api/metrics | jq -e '
  .disk.scope == "host" and .disk.total > 0 and (.disk | has("volumes") | not)'
curl -fsS http://127.0.0.1:18091/api/ping | jq -e '.enabled == false and .series == {}'
docker exec "$name" python -c "import sqlite3; assert sqlite3.connect('file:/data/ping.sqlite3?mode=ro',uri=True).execute('SELECT COUNT(*) FROM ping').fetchone()[0] >= 4"
# Reuse the test volume in Lite mode. Use a throwaway key on this runner only.
docker rm -f "$name" >/dev/null
key=$(openssl rand -hex 32)
digest=$(printf '%s' "$key" | sha256sum | cut -d' ' -f1)
base=http://127.0.0.1:19091
auth="Authorization: Bearer $key"
start_lite() {
  docker run -d "${flags[@]}" -e PORT=19091 -e PING_ENABLED=false \
    -e MONITOR_NODE_NAME=ci-node -e MONITOR_READ_API_KEY_SHA256="$digest" "$image"
  for _ in {1..45}; do
    if curl -fs "$base/health" >/dev/null; then return; fi
    sleep 1
  done
  return 1
}
start_lite
html=$(curl -fsS --compressed "$base/")
[[ "$html" == *'data-rendered'* && "$html" == *'id="quality" hidden'* ]]
[[ "$html" != *"$key"* && "$html" != *"$digest"* ]]
for path in /api/metrics /api/ping /api/clients /api/rpc2; do
  [[ "$(curl -sS -o /dev/null -w '%{http_code}' "$base$path")" == 401 ]]
done
curl -fsS -H "$auth" "$base/api/ping" | jq -e '.enabled == false and .series == {}'
curl -fsS -H "X-API-Key: $key" "$base/api/metrics" | jq -e '
  .memory.total > 0 and .disk.scope == "host" and .disk.volumes[0].mountpoint == "/"
  and .disk.total == ([.disk.volumes[].total] | add)'
node=$(curl -fsS -H "$auth" "$base/api/nodes" | jq -er '.data[0] | select(.name == "ci-node") | .uuid')
curl -fsS -H "$auth" -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","method":"common:getNodesLatestStatus","id":1}' \
  "$base/api/rpc2" | jq -e --arg id "$node" '.result[$id].online == true and .result[$id].disk_scope == "host"'
docker rm -f "$name" >/dev/null
start_lite
curl -fsS -H "$auth" "$base/api/nodes" | jq -e --arg id "$node" '.data[0].uuid == $id'
stop_sampler
for _ in {1..16}; do
  if curl -fsS -H "$auth" "$base/api/metrics" | jq -e '.disk.scope == "system_only"' >/dev/null; then break; fi
  sleep 1
done
curl -fsS -H "$auth" "$base/api/metrics" | jq -e '.disk.scope == "system_only" and .disk.total > 0'
echo "Verified $arch dashboard, ping switch, persistent data, authenticated Lite API, node ID, host storage and fallback."
