![Linux Monitor — Self-hosted monitoring in one Docker command](docs/images/cover.jpg)

**简体中文** · [English](README.md) · [手机界面](docs/images/mobile-zh.png) · [配置](#配置) · [排查问题](#排查问题)

[![Latest release](https://img.shields.io/github/v/release/syivi/linux-monitor?style=for-the-badge&color=167d70)](https://github.com/syivi/linux-monitor/releases/latest)
[![GHCR downloads](https://ghcr-badge.elias.eu.org/shield/syivi/linux-monitor)](https://github.com/users/syivi/packages/container/package/linux-monitor)
[![Linux amd64 and arm64](https://img.shields.io/badge/Linux-amd64%20%7C%20arm64-4667a4?style=for-the-badge)](https://github.com/users/syivi/packages/container/package/linux-monitor)
[![MIT license](https://img.shields.io/badge/license-MIT-7350a2?style=for-the-badge)](LICENSE)

**Linux Monitor** 在同一个页面显示 Linux 主机的 CPU、内存、磁盘读写、网络流量和最近 24 小时的 Ping 延迟。一个 Docker 容器即可运行，历史数据保存在本地 SQLite 数据库中。

## 一条命令安装

在要监控的 Linux 主机上使用 Docker Engine（amd64 或 arm64）。全新安装无需登录或下载源码。已有安装请先阅读[升级说明](#数据备份与升级)。

```bash
docker run -d --pull=always --name linux-monitor --restart unless-stopped --network host --read-only --cap-drop ALL --cap-add NET_RAW --security-opt no-new-privileges -v /proc:/host/proc:ro -v /sys:/host/sys:ro -v linux-monitor-data:/data ghcr.io/syivi/linux-monitor:latest
```

打开 [http://127.0.0.1:8091](http://127.0.0.1:8091/)。面板没有登录验证，默认只允许本机访问。在其他电脑上查看请用 [SSH 隧道](#从其他电脑查看)。要换端口，在镜像名前加入 `-e PORT=18091`。

容器共享主机网络，只读挂载 `/proc` 和 `/sys`，使用 `NET_RAW` 每 30 秒向 `1.1.1.1`、`8.8.8.8`、`google.com` 和 `bilibili.com` 发送 Ping。要关闭外部探测，在镜像名前加入 `-e PING_ENABLED=false`。

**需要接入 Lite 面板？** 同一个镜像支持[开启只读 API](docs/lite.zh-CN.md)。设置密钥摘要后生效。上面的普通安装命令无需密钥。

**有多块硬盘？** 磁盘卡片分别显示总容量、已用、可用和系统预留。一行安装默认统计单卷。[开启整机统计](docs/storage.zh-CN.md)后，可合并计算符合条件的内置盘和已挂载的 USB 硬盘。

## 界面预览

![Linux Monitor 中文界面，显示系统概览、网络与磁盘趋势和延迟曲线](docs/images/dashboard-zh.png)

截图使用示例数据。右上角可切换中英文，浏览器会记住语言选择。图表时间按浏览器所在时区显示。

## 面板能看到什么

| 区域 | 显示内容 | 如何读数 |
| --- | --- | --- |
| 系统概览 | CPU、内存、磁盘使用率、进程数和平均负载 | 每 2 秒采集一次。负载依次为最近 1、5、15 分钟的平均值 |
| 硬件 | CPU 温度和封装功率 | 取决于内核传感器和读取权限。无法读取时显示 `—` |
| 网络 | 当前上下行速率、开机以来的累计流量 | 监控一张网卡。最近 5 分钟的曲线按 20 秒取平均 |
| 磁盘 I/O | 读写速率和累计读写量 | 汇总所选设备，显示最近 5 分钟的变化 |
| 网络质量 | 四个目标的延迟、24 小时均值和无响应率 | 每 30 秒采样。点目标卡片可隐藏曲线，点 1H、6H、24H 可调整时间范围 |

## 兼容性

面向安装了 Docker Engine 的 64 位 Linux 主机。自动化测试在 GitHub 托管的 Ubuntu 环境验证 amd64 和通过 QEMU 模拟的 arm64。Debian、Fedora、RHEL 等使用相同 Linux 接口的系统也可以尝试，但没有逐一实机验证。仅支持 32 位 ARM 的设备不适用。

容器需要宿主机网络、可读的 `/proc` 和 `/sys` 以及可写数据卷。受限 NAS、容器内嵌套 Docker 或只提供虚拟机的环境可能看不到物理主机。温度、功率取决于传感器驱动和权限。部分网络不允许 ICMP，可关闭 Ping。

### 镜像版本

- `latest` 跟随稳定版。指定版本可用 `ghcr.io/syivi/linux-monitor:v1.3.2`。
- `dev` 跟随主分支上通过测试的构建。镜像内容公开，提交前不要在程序或静态资源中写入隐私信息。
- GitHub Actions 在托管环境中运行单元测试、两种架构的容器验证和镜像发布。推送 `v主版本.次版本.修订号` 标签时同步更新版本标签与 `latest`。手动运行工作流只检查公开镜像能否匿名拉取并启动。

## 从源码使用 Compose 部署

在**要监控的 Linux 主机**上操作。需要 Linux 版 Docker Engine、Docker Compose 插件和可用的 `docker compose` 命令。应用使用宿主机网络，并只读挂载 Linux 的 `/proc` 和 `/sys`。Mac 可用于浏览面板，无需在 Mac 上安装或运行采集器。

> 默认监听 `127.0.0.1:8091`。能连接此端口的人都能查看页面和壁纸。未开启 Lite 时，原有两个 JSON 接口也无需密钥。建议保留本机监听，通过 SSH 隧道访问。请勿直接将端口开放到公网。

1. 将仓库克隆或解压到一个**新的目录**，进入包含 `compose.yaml` 的项目根目录。已有安装请看下方的升级说明。
2. 将 [配置模板](.env.example) 复制为 `.env`，按需编辑。默认会向 `1.1.1.1`、`8.8.8.8`、`google.com` 和 `bilibili.com` 发起 IPv4 Ping。要禁止这些外部探测，在首次启动前设置 `PING_ENABLED=false`。

   ```bash
   cp -n .env.example .env
   ```

3. 让 Docker 自动创建 `data/` 和 `disk-probe/`。用普通账户提前创建只允许目录所有者写入的 `data/`，可能导致 SQLite 无法建库。

   ```bash
   docker compose config -q
   docker compose up -d --build --wait
   docker compose ps
   curl -fsS http://127.0.0.1:8091/health
   ```

当健康检查返回 `ok` 后，在主机浏览器打开 [本机面板](http://127.0.0.1:8091/)。CPU 使用率和速率需要两次采样，第一次打开时等待数秒即可。更改了监听地址或端口时，记得同步调整访问地址。

### 从其他电脑查看

在查看端把 `user@server` 换成自己的 SSH 用户和主机，建立隧道后保持终端开启。

```bash
ssh -N -L 127.0.0.1:18091:127.0.0.1:8091 user@server
```

打开 [http://127.0.0.1:18091/](http://127.0.0.1:18091/)。关闭隧道只会结束这条访问连接，主机仍继续采集。

## 配置

修改 `.env` 后执行 `docker compose up -d` 让容器应用新配置。单独执行 `restart` 不会重新载入环境变量。

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `BIND_IP` | `127.0.0.1` | 监听的本机 IPv4 地址。改成内网地址后，能连到该端口的设备都可查看面板 |
| `PORT` | `8091` | 主机上的空闲 TCP 端口 |
| `NET_INTERFACE` | 留空 | 启动时选择路由度量值最低的有效 IPv4 默认路由网卡。可填 `enp3s0` 等具体名称 |
| `DOWNLOAD_MBPS` | `0` | 下行带宽，单位 Mbps。大于零时 API 返回下载利用率 |
| `UPLOAD_MBPS` | `0` | 上行带宽，单位 Mbps。大于零时 API 返回上传利用率 |
| `DISK_DEVICES` | 留空 | 自动识别常见整盘设备。可填 `nvme0n1,sda`，不带 `/dev/`，避免同时统计整盘和它的分区 |
| `MONITOR_READ_API_KEY_SHA256` | 空 | 配置 64 位小写十六进制 SHA-256 摘要后，启用 Lite 并保护所有 `/api/` 路径。[配置说明](docs/lite.zh-CN.md) |
| `MONITOR_NODE_NAME` | `Linux Monitor` | Lite 中显示的节点名称 |
| `PING_ENABLED` | `true` | 设为 `false` 会停止外部 Ping、隐藏网络质量区，并保留已有数据库 |

用 `ip -br link` 和 `ip -4 route show default` 核对网卡，用 `lsblk -o NAME,TYPE,SIZE,MOUNTPOINTS` 核对磁盘。没有 IPv4 默认路由或使用多网卡、VPN 时，建议手动指定网卡。

**磁盘容量和读写量是独立的。** 容量卡片默认显示 `disk-probe/` 所在文件系统。要监控其他挂载点的容量，可将 Compose 中 `./disk-probe:/host/disk:ro` 的左侧改为目标文件系统中的专用空目录。`DISK_DEVICES` 只影响 I/O 统计。

## 数据、备份与升级

一行版使用 Docker 命名卷 `linux-monitor-data` 保存数据，磁盘容量默认显示该卷所在的文件系统。升级时先备份数据并拉取目标版本，再停止和移除旧容器，用原命名卷和相同参数重新创建。旧版 Compose 的 `./data` 不会自动迁入命名卷。要保留旧数据，可将命令中的 `linux-monitor-data:/data` 改成原数据目录的绝对路径加 `:/data`，并确保旧实例已停止。

从旧版 `ubuntu-monitor` 改名升级时，请继续使用原来的数据目录或原命名卷 `ubuntu-monitor-data`，并在使用同一端口或数据卷前先停止旧实例。旧镜像位于 `ghcr.io/syivi/ubuntu-monitor`，后续更新发布到 `ghcr.io/syivi/linux-monitor`。

| 路径 | 内容 |
| --- | --- |
| `.env` | 这台主机的配置 |
| `data/ping.sqlite3` | 最近 24 小时的 Ping 记录。启用探测时清理过期数据 |
| `data/boot-traffic.sqlite3` | 当前开机周期和所选网卡的流量计数。主机重启或更换网卡后重新计算 |
| `data/lite-node-id` | 首次启用 Lite 时生成的节点 UUID。恢复同一节点时请保留 |
| `data/background.jpg` | 可选的自定义 JPEG 壁纸。默认使用本地渐变背景 |

上述文件已从 Git 和 Docker 构建上下文中排除。实时曲线保存在内存中，容器重启后会重新积累。壁纸可在首次部署后放入 `data/`，确保容器可读，换图后可强制刷新浏览器缓存。任何能访问面板的人也能访问壁纸。

升级前先停止采集，将 `.env` 和整个 `data/` 复制到仓库以外的私有备份位置，包括 SQLite 的辅助文件。替换源码时保留原配置和数据，随后再次运行 `docker compose up -d --build --wait`，并核对健康状态及历史曲线。

**从旧版迁移**时，先确认原有的监听地址和网卡设置。旧版 `.env` 中的显式值会覆盖新默认值。新版由 Compose 自动命名容器。先确认旧实例已停止并释放端口，避免两个实例同时写入同一数据目录。

## 排查问题

| 现象 | 优先检查 |
| --- | --- |
| 容器启动失败 | 查看 `docker compose logs --tail=60 monitor`。确认端口空闲、监听地址属于本机 |
| SQLite 无法打开 | 检查 `data/` 及数据库的所有者和写权限。全新安装时可移走预建的空目录，让 Docker 创建。已有数据先备份，避免直接删除或全局放宽权限 |
| 网络速率始终为 `—` | 确认 `NET_INTERFACE` 与主机上的实际网卡名称一致 |
| 温度或功率为 `—` | 需要可读的 CPU 温度传感器或 Intel RAPL 封装能耗计数器。无需为此启用特权容器 |
| Ping 有断线 | 无响应或缺样都会出现断线。检查 DNS、网络和 ICMP 策略。容器使用 `NET_RAW` 发起探测 |

## 接口与测试

启用 Lite 后，下列两个 JSON 接口都需要密钥。[HTTP、WebSocket 和 JSON-RPC 接入文档](docs/lite.zh-CN.md)提供示例与请求限制。

- `GET /health` 在最近 15 秒内收到系统采样时返回 HTTP 200，否则返回 503。它不检查外部网络是否可达。
- `GET /api/metrics` 返回最新系统指标及最近 5 分钟的速率样本。速率单位为字节每秒。
- `GET /api/ping` 返回按目标分组的时间戳和毫秒延迟。时间戳为 Unix 秒，`null` 表示该次没有收到有效回复。

开发时可在项目根目录用 Python 3.12 执行 `python3 -m unittest discover -s tests -v`。测试使用临时文件，不需要访问外部网络。

## 许可证

本项目使用 [MIT 许可证](LICENSE)。
