# 接入 Lite 面板

[English](lite.md) · [Linux Monitor 中文说明](../README.zh-CN.md)

每个 Linux Monitor 实例对应一个只读节点。Lite 可以查看系统状态、网络速率、累计流量、Swap、TCP 和 UDP 连接数以及 Ping 历史。接口不接受探针上报、远程命令或管理操作。

| 密钥摘要设置 | 网页面板和健康检查 | JSON 接口 |
| --- | --- | --- |
| 未设置或留空 | 无需密钥 | 只开放原有的 `/api/metrics` 和 `/api/ping`，无需认证 |
| 摘要有效 | 无需密钥 | 所有 `/api/` 路径均需密钥，包括原有两个接口 |
| 非空但格式错误 | 停止启动 | 不会回退到免认证模式 |

**API 密钥只保护接口。** 能访问网页的人仍能看到面板数值、图表和自定义壁纸。建议保留默认本机监听。远程接入时使用 SSH 隧道，或仅向受信任的客户端提供 HTTPS 反向代理，并转发认证头和 WebSocket 升级请求。

## 开启 Lite

1. 用密码管理器生成并保存一个随机密钥，例如 64 个随机十六进制字符。Lite 客户端填写**原始密钥**。在 Linux 主机的 Bash 中执行下列命令，按提示粘贴同一个密钥。计算摘要时不包含换行符。

```bash
read -r -s -p 'Lite API key: ' LITE_KEY
printf '\n'
DIGEST=$(printf '%s' "${LITE_KEY:?empty key}" | sha256sum | cut -d' ' -f1)
```

2. **全新安装**时，在同一个终端执行下面的一行命令。容器只会收到摘要。

```bash
docker run -d --pull=always --name linux-monitor -e MONITOR_READ_API_KEY_SHA256="${DIGEST:?missing digest}" --restart unless-stopped --network host --read-only --cap-drop ALL --cap-add NET_RAW --security-opt no-new-privileges -v /proc:/host/proc:ro -v /sys:/host/sys:ro -v linux-monitor-data:/data ghcr.io/syivi/linux-monitor:latest
```

已有 Docker 安装请先备份，再保留原数据卷和配置，重建容器时在镜像名前加上 `-e MONITOR_READ_API_KEY_SHA256="${DIGEST:?missing digest}"`。使用 Compose 时，执行 `printf '%s\n' "$DIGEST"`，将输出填入私有 `.env` 的 `MONITOR_READ_API_KEY_SHA256`，再执行 `docker compose up -d --build`。请勿提交密钥、摘要或私有配置。

3. 在 Lite 里填写该客户端能访问的服务根地址。同一主机可用 `http://127.0.0.1:8091`。每次请求只用一个认证头，选择 `Authorization: Bearer <原始密钥>` 或 `X-API-Key: <原始密钥>`。密钥限 1 到 256 个无空白的 ASCII 字符。不能通过网址参数传入密钥。WebSocket 客户端需要支持在握手时发送认证头。

```bash
BASE=http://127.0.0.1:8091
curl -fsS -H "Authorization: Bearer $LITE_KEY" "$BASE/api/nodes"

curl -fsS -H "X-API-Key: $LITE_KEY" -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"public:queryMetrics","params":{"metric_keys":["cpu.usage","net.in.rate","ping.loss"],"max_points":60}}' \
  "$BASE/api/rpc2"
unset LITE_KEY DIGEST
```

开启后，不带密钥请求 `/api/nodes` 应返回 **401**。带正确密钥时，响应中的 `data[0].uuid` 即节点 ID。若返回 **404**，请检查镜像版本和摘要设置。启动后还没收到首个采样时可能短暂返回 **503**。

## 只读接口

| 请求方式 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/api/nodes`、`/api/clients` | 节点信息和最新实时状态 |
| GET | `/api/me`、`/api/public`、`/api/version` | 虚拟只读用户、设置和 Lite 协议兼容版本 |
| GET | `/api/recent/<uuid>`、`/api/records/load` | 最近一分钟的报告和最多五分钟的系统历史 |
| GET | `/api/task/ping`、`/api/records/ping?hours=24` | ICMP 任务和最多 24 小时的采样 |
| GET | `/api/metrics`、`/api/ping` | 原有的系统指标和 Ping 历史 |
| POST 或 WebSocket | `/api/rpc2` | JSON-RPC 2.0，使用具名参数 |
| WebSocket | `/api/clients` | 发送 `get` 或 `get <uuid>`，每次返回一份最新报告 |

常用方法有 `common:getNodes`、`common:getNodesLatestStatus`、`common:getRecords`、`public:listMetricDefinitions`、`public:queryMetrics` 和 `public:getPingMetricStats`。最后一个方法可查询丢包率，有有效采样时还提供 P50 和 P99。查询范围默认四小时，最长 24 小时。网络速率单位为字节每秒，累计流量单位为字节。设置 `PING_ENABLED=false` 会停用探测、隐藏图表并返回空的 Ping 结果。

所有客户端共享每分钟 60 次通过认证的 HTTP 请求额度，包含 WebSocket 握手。最多同时建立 8 个 WebSocket 连接，每个连接每秒最多 20 帧。请求消息最大 32 KiB，每批最多 16 个 RPC 调用。触发限制时可能返回 **429**。

## 磁盘容量

[整机采集器](storage.zh-CN.md)可以按需启用。`/api/metrics` 中的 `disk.scope` 为 `host`（整机）或 `system_only`（单卷）。开启整机统计后，只有经过认证的这个接口会在 `disk.volumes` 中返回各卷的挂载路径。实时报告和历史记录只保存汇总值。节点与扁平状态字段包括 `disk_total`、`disk_used`、`disk_available`、`disk_reserved`、`disk_usable`、`disk_percent` 和 `disk_scope`。原有的扁平字段 `disk` 仍表示已用字节数。

使用 `public:queryMetrics` 可查询 `disk.total`、`disk.used`、`disk.available`、`disk.reserved`、`disk.usable`、`disk.percent`。容量单位为字节，使用率为已用空间占「已用加可用」的百分比。

## 升级和更换密钥

保留 `/data/lite-node-id` 即可在升级后沿用原节点 ID。不同主机请使用独立数据卷。通过 `MONITOR_NODE_NAME` 设置节点显示名称。更换密钥时，更新摘要并挂载原卷重建容器，再更新客户端密钥。清空摘要会关闭 Lite，**原有两个 JSON 接口也会恢复免认证访问**。
