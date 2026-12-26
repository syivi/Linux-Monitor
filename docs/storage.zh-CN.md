# 统计多块硬盘的容量

[English](storage.md) · [Linux Monitor](../README.zh-CN.md) · [Lite API](lite.zh-CN.md)

面板右上角的「单卷」表示只统计 Docker 数据卷或 Compose 探测目录所在的文件系统。「整机」表示汇总当前挂载且符合条件的本地文件系统，包括支持的 USB 移动硬盘。普通面板和 Lite 模式都支持这两种范围。只看单卷时无需安装额外服务。

## 统计方式

采集器读取宿主机挂载表和文件系统容量信息。同一个可写的本地块设备文件系统只计一次，优先选择根挂载点。跳过引导分区、只读卷、网络共享、回环设备和临时文件系统。指向同一底层设备的 Btrfs 子卷也会去重。USB 硬盘挂载后自动计入，卸载后自动移除。未挂载或当前用户无权访问的文件系统不计入。

- **可用**是普通用户可分配的空间。**系统预留**是文件系统保留的空闲空间。
- 使用率按「已用总量 ÷（已用总量 + 可用总量）× 100%」计算。例如已用 60 GiB、可用 30 GiB、系统预留 10 GiB，使用率为 66.7%。
- 磁盘 I/O 单独统计，`DISK_DEVICES` 不影响容量汇总。

## 按需安装宿主机采集器

适用于使用本机 Docker Engine 的 Linux 主机，需要可写的块设备根文件系统、位于 `/usr/bin/python3` 的 Python 3.9 或更高版本，以及 systemd 用户服务。请在[对应版本源码](https://github.com/syivi/Linux-Monitor)根目录中，以**宿主机普通用户**身份在 Bash 执行。采集器不接收路径或命令。容器只需额外挂载套接字目录，无需挂载其他数据盘或增加权限。

```bash
base="$HOME/.local/share/linux-monitor"
install -d -m 0700 "$base"
install -d -m 0711 "$base/run"
install -m 0600 monitor_api/storage.py "$base/storage.py"
mkdir -p "$HOME/.config/systemd/user"
install -m 0644 systemd/linux-monitor-storage.{socket,service} "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
systemctl --user enable --now linux-monitor-storage.socket
systemctl --user is-active linux-monitor-storage.socket
```

外层目录必须保持私有（0700）。里层目录允许容器在不增加权限的情况下连接套接字，请勿共享给其他容器。首次连接时服务会自动启动。退出登录后仍需保持用户级 systemd 管理器运行，否则会回到单卷统计。

### Docker Compose

在原 Compose 项目中使用下面的附加配置。已有安装请先备份数据。

```bash
docker compose -f compose.yaml -f compose.storage.yaml up -d --build
```

### Docker run

在[一行安装命令](../README.zh-CN.md#一条命令安装)的镜像名前加入以下参数。重建已有容器时，保留原数据卷、端口和 API 设置。

```bash
--mount "type=bind,src=$HOME/.local/share/linux-monitor/run,dst=/run/linux-monitor,readonly"
```

## 验证和故障排查

磁盘卡片显示「整机」时，`GET /api/metrics` 返回的 `disk.scope` 为 `host`。开启 Lite 认证后，该接口还会返回各卷容量与挂载路径。公开页面和未启用认证的 JSON 接口只展示容量汇总。

若根文件系统无法采集、连接中断或响应超时，面板会回到「单卷」（`system_only`），并自动重试。可通过 `systemctl --user status linux-monitor-storage.socket`、`journalctl --user -u linux-monitor-storage.service` 及容器的套接字目录挂载情况排查。更新采集器时重新安装文件，执行 `systemctl --user daemon-reload` 并重启用户级采集服务。如需停用整机统计，先去掉附加配置或套接字挂载并重建容器，再停止采集服务并使用 `systemctl --user disable --now linux-monitor-storage.socket` 停用套接字。
