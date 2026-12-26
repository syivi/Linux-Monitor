# Connect a Lite dashboard

[简体中文](lite.zh-CN.md) · [Linux Monitor](../README.md)

One Linux Monitor instance represents one read-only node. The optional adapter exposes node status, traffic, swap, TCP/UDP counts and ICMP history. It does not accept agent reports, shell commands or administrative changes.

| Configuration | Dashboard and health check | JSON routes |
| --- | --- | --- |
| Digest unset or empty | Available without a key | Only the original `/api/metrics` and `/api/ping`, without authentication |
| Valid digest | Available without a key | All `/api/` requests require a key, including the two original routes |
| Invalid nonempty digest | Startup stops | No fallback to open access |

**The API key does not make the website private.** The HTML, charts and optional wallpaper are still visible. Keep the default loopback listener. For a remote client, use an SSH tunnel or restrict an HTTPS reverse proxy to trusted clients. Forward the authentication header and WebSocket upgrades.

## Enable Lite

1. Generate and save a random key in a password manager, for example 64 random hexadecimal characters. Configure the **original key** in the Lite client. On the Linux host paste that same key into this Bash prompt. The command hashes it without a trailing newline.

```bash
read -r -s -p 'Lite API key: ' LITE_KEY
printf '\n'
DIGEST=$(printf '%s' "${LITE_KEY:?empty key}" | sha256sum | cut -d' ' -f1)
```

2. For a **new installation**, run this command in the same shell. The container receives only the digest.

```bash
docker run -d --pull=always --name linux-monitor -e MONITOR_READ_API_KEY_SHA256="${DIGEST:?missing digest}" --restart unless-stopped --network host --read-only --cap-drop ALL --cap-add NET_RAW --security-opt no-new-privileges -v /proc:/host/proc:ro -v /sys:/host/sys:ro -v linux-monitor-data:/data ghcr.io/syivi/linux-monitor:latest
```

For an existing Docker installation, back up the data, preserve the same volume and settings, and add `-e MONITOR_READ_API_KEY_SHA256="${DIGEST:?missing digest}"` before the image name when recreating the container. For Compose, use `printf '%s\n' "$DIGEST"`, copy the result to `MONITOR_READ_API_KEY_SHA256` in your private `.env`, then run `docker compose up -d --build`. Never commit keys, digests or private configuration.

3. Enter the base URL reachable from Lite, such as `http://127.0.0.1:8091` for a client on the same host. Send exactly one header, either `Authorization: Bearer <key>` or `X-API-Key: <key>`. Keys must be nonempty ASCII with no whitespace, at most 256 characters. Query-string credentials are not accepted. Use a client that supports headers on the WebSocket handshake.

```bash
BASE=http://127.0.0.1:8091
curl -fsS -H "Authorization: Bearer $LITE_KEY" "$BASE/api/nodes"

curl -fsS -H "X-API-Key: $LITE_KEY" -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"public:queryMetrics","params":{"metric_keys":["cpu.usage","net.in.rate","ping.loss"],"max_points":60}}' \
  "$BASE/api/rpc2"
unset LITE_KEY DIGEST
```

A request to `/api/nodes` without a key should now return **401**. With the correct key, use `data[0].uuid` as the node ID. If the route returns **404**, check the image version and digest setting. The first sample may briefly return **503**.

## Read-only routes

| Method | Path | Response or request |
| --- | --- | --- |
| GET | `/api/nodes`, `/api/clients` | One node and the latest live report |
| GET | `/api/me`, `/api/public`, `/api/version` | Synthetic reader, settings and Lite protocol compatibility version |
| GET | `/api/recent/<uuid>`, `/api/records/load` | Recent reports for one minute and system history for up to five minutes |
| GET | `/api/task/ping`, `/api/records/ping?hours=24` | ICMP tasks and up to 24 hours of samples |
| GET | `/api/metrics`, `/api/ping` | Original system metrics and ping history |
| POST or WebSocket | `/api/rpc2` | JSON-RPC 2.0 with named parameters |
| WebSocket | `/api/clients` | Send `get` or `get <uuid>` to receive one live report |

Useful RPC methods include `common:getNodes`, `common:getNodesLatestStatus`, `common:getRecords`, `public:listMetricDefinitions`, `public:queryMetrics` and `public:getPingMetricStats`. The last returns loss, P50 and P99 when valid samples exist. Windows default to four hours and are capped at 24 hours. Network rates use bytes per second. Cumulative counters use bytes. Setting `PING_ENABLED=false` disables probes, hides the panel and returns empty ping results.

The server allows 60 authenticated HTTP requests per minute across clients, including WebSocket handshakes. It accepts up to eight sockets, 20 frames per second per socket, 32 KiB per message and 16 calls per RPC batch. A **429** response signals a limit. Never put a key in a URL.

## Storage

The [storage sampler](storage.md) is optional. In `/api/metrics`, check `disk.scope` for `host` or `system_only`. In host mode this authenticated endpoint includes `disk.volumes` with mount paths. Live reports and history carry only the summary. Node and flat status fields use `disk_total`, `disk_used`, `disk_available`, `disk_reserved`, `disk_usable`, `disk_percent` and `disk_scope`. The legacy flat `disk` value still means used bytes.

Request `disk.total`, `disk.used`, `disk.available`, `disk.reserved`, `disk.usable`, `disk.percent` with `public:queryMetrics`. All sizes are bytes. The percentage uses space available to ordinary users as the denominator (used plus available).

## Restart or rotate a key

Keep `/data/lite-node-id` to retain the UUID on upgrade. Give independent hosts separate volumes. Set `MONITOR_NODE_NAME` to change the label. To rotate a key, replace its digest, recreate the container with the same volume, and update the client. Clearing the digest disables Lite and **reopens the original two JSON routes**.
