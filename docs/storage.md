# Monitor multiple drives

[简体中文](storage.zh-CN.md) · [Linux Monitor](../README.md) · [Lite API](lite.md)

**Single volume** shows the filesystem containing the Docker data volume or the Compose probe directory. **Host** adds up eligible local filesystems currently mounted on the Linux machine, including supported USB drives. Both the standard and Lite dashboards work in either mode. No extra service is needed for single-volume monitoring.

## How totals are calculated

The sampler reads the host mount table and uses filesystem statistics. It counts each writable local block filesystem once, prioritizing the root mount, skipping boot mounts, read-only volumes, network shares, loop devices and temporary filesystems. It also groups Btrfs subvolumes backed by the same resolved device. USB drives appear when mounted and disappear when unmounted. Unmounted drives and filesystems the user cannot access are excluded.

- **Available** is the space available to ordinary users. **Reserved** is the remaining free space reserved by the filesystem.
- Usage is `100 × sum(used) / sum(used + available)`. For example, 60 GiB used, 30 GiB available and 10 GiB reserved gives 66.7% usage.
- Disk I/O selection remains independent. `DISK_DEVICES` does not filter capacity totals.

## Optional Linux host setup

Use a local Docker Engine, a Linux host with a writable block-backed root filesystem, Python 3.9+ at `/usr/bin/python3` and a systemd user manager. Run these Bash commands **as the host user** in the [matching source checkout](https://github.com/syivi/Linux-Monitor). The sampler accepts no commands or paths. Docker receives only the socket directory. No additional host data directories or privileges are needed.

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

Keep the parent directory private (0700). The inner directory permits traversal so the container can connect to the socket without extra capabilities. Do not share this directory with other containers. A user service needs an active user manager to run after logout. The service starts on first connection.

### Docker Compose

Use this overlay with the existing Compose project. Back up data before recreating an existing container.

```bash
docker compose -f compose.yaml -f compose.storage.yaml up -d --build
```

### Docker run

Insert the following option before the image name in the [quick start](../README.md#quick-start). Preserve the original data volume, port and API settings when recreating an existing container.

```bash
--mount "type=bind,src=$HOME/.local/share/linux-monitor/run,dst=/run/linux-monitor,readonly"
```

## Check and recover

Look for **Host** on the storage card. `GET /api/metrics` returns `disk.scope: "host"`. With Lite authentication enabled, this endpoint also returns the per-volume breakdown, including mount paths. The public dashboard and unauthenticated JSON only show capacity totals.

If the sampler cannot report the root filesystem, disconnects or takes too long, the card reports **Single volume** (`system_only`) and retries automatically. Check `systemctl --user status linux-monitor-storage.socket`, `journalctl --user -u linux-monitor-storage.service`, and the socket directory mount. For a sampler update, reinstall its files, run `systemctl --user daemon-reload` and restart the user service. To return to single-volume mode, recreate the container without the overlay or socket mount, then stop the service and disable the socket with `systemctl --user disable --now linux-monitor-storage.socket`.
