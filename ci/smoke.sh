#!/usr/bin/env bash
# Run only on a disposable hosted runner, never against an existing installation.
set -euo pipefail
[[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted ]]
image=${1:?image required}
arch=${2:?architecture required}
name="monitor-ci-${GITHUB_RUN_ID}-$arch"
volume="$name-data"
cleanup() {
  if (( $? != 0 )); then docker logs "$name" || true; fi
  docker rm -f "$name" >/dev/null 2>&1 || true
  docker volume rm "$volume" >/dev/null 2>&1 || true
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
curl -fsS http://127.0.0.1:8091/ | grep -q 'Ubuntu Monitor'
curl -fsS http://127.0.0.1:8091/api/metrics | jq -e '
  .memory.total > 0 and .disk.total > 0 and .activity.processes > 0
  and .cpu != null and .network.rx_total != null and (.recent|length) >= 2'
for path in /.env /app.py /data/ping.sqlite3; do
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
docker run -d "${flags[@]}" -e PING_ENABLED=false -e PORT=18091 "$image"
ready 18091
curl -fsS http://127.0.0.1:18091/api/ping | jq -e '.enabled == false and .series == {}'
docker exec "$name" python -c "import sqlite3; assert sqlite3.connect('file:/data/ping.sqlite3?mode=ro',uri=True).execute('SELECT COUNT(*) FROM ping').fetchone()[0] >= 4"
echo "Verified $arch health, metrics, HTTP routes, port override, ping switch and persistent data."
