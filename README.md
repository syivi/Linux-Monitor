![Linux Monitor — Self-hosted monitoring in one Docker command](docs/images/cover.jpg)

**English** · [简体中文](README.zh-CN.md) · [Mobile view](docs/images/mobile-en.png) · [Configuration](#configuration) · [Troubleshooting](#troubleshooting)

[![Latest release](https://img.shields.io/github/v/release/syivi/linux-monitor?style=for-the-badge&color=167d70)](https://github.com/syivi/linux-monitor/releases/latest)
[![GHCR downloads](https://ghcr-badge.elias.eu.org/shield/syivi/linux-monitor)](https://github.com/users/syivi/packages/container/package/linux-monitor)
[![Linux amd64 and arm64](https://img.shields.io/badge/Linux-amd64%20%7C%20arm64-4667a4?style=for-the-badge)](https://github.com/users/syivi/packages/container/package/linux-monitor)
[![MIT license](https://img.shields.io/badge/license-MIT-7350a2?style=for-the-badge)](LICENSE)

**Linux Monitor** puts CPU load, memory, disk I/O, network traffic and 24 hours of ping history on one dashboard. It runs in a single Docker container and stores history locally in SQLite.

## Quick start

Run this on the Linux host you want to monitor with Docker Engine installed (amd64 or arm64). No sign-in or source checkout is required. For an existing installation, read the [upgrade notes](#data-backups-and-upgrades) first.

```bash
docker run -d --pull=always --name linux-monitor --restart unless-stopped --network host --read-only --cap-drop ALL --cap-add NET_RAW --security-opt no-new-privileges -v /proc:/host/proc:ro -v /sys:/host/sys:ro -v linux-monitor-data:/data ghcr.io/syivi/linux-monitor:latest
```

Open [http://127.0.0.1:8091](http://127.0.0.1:8091/) on the host. The dashboard binds to loopback and has no login. Use an [SSH tunnel](#view-the-dashboard-remotely) to view it remotely. To change the port, insert `-e PORT=18091` before the image name.

The container shares the host network, mounts `/proc` and `/sys` read-only and uses `NET_RAW` to ping `1.1.1.1`, `8.8.8.8`, `google.com` and `bilibili.com` every 30 seconds. To disable external probes, insert `-e PING_ENABLED=false` before the image name.

**Want to connect Lite?** [Enable the read-only API](docs/lite.md) with a key digest. The same image serves both modes. No key is required for the quick start above.

**Monitoring multiple drives?** The storage card shows total, used, available and reserved space. [Enable host totals](docs/storage.md) to include eligible mounted drives such as USB disks. The one-line install monitors a single filesystem.

## Dashboard

![Linux Monitor in English showing system resources, traffic, disk activity and latency](docs/images/dashboard-en.png)

The screenshots use sample data. Switch languages in the top right. Your browser remembers the selection and displays chart times in its local time zone.

## Reading the dashboard

| Panel | Measurements | Details |
| --- | --- | --- |
| System overview | CPU, memory, filesystem usage, process count and load | Samples every 2 seconds. Load averages cover 1, 5 and 15 minutes |
| Hardware | CPU temperature and package power | Availability depends on sensors and permissions. A dash means no reading |
| Network activity | Current rates and traffic since boot | Tracks one interface. The five-minute chart uses 20-second averages |
| Disk I/O | Read and write rates and cumulative totals | Combines selected devices and plots the last five minutes |
| Network quality | Latency, 24-hour average and no-response rate for four targets | Samples every 30 seconds. Select a card to toggle its line, or choose 1H, 6H or 24H to adjust the chart |

## Compatibility

Designed for 64-bit Linux hosts with Docker Engine. GitHub-hosted Ubuntu runners check native amd64 and emulated arm64 using QEMU. Debian, Fedora and RHEL expose the same Linux interfaces but have not been individually verified. There is no 32-bit ARM image.

The container needs host networking, readable `/proc` and `/sys` mounts and a writable data volume. Restricted NAS platforms, nested containers and VM-based engines may hide the physical host. CPU temperature and power depend on drivers and permissions. Disable ping if the network blocks ICMP.

### Image versions

- `latest` tracks stable releases. Pin a version with `ghcr.io/syivi/linux-monitor:v1.3.2`.
- `dev` tracks tested builds on the main branch. Published images expose the application code and static assets. Keep private information out of those files.
- GitHub-hosted Actions run unit tests and container checks for both architectures before publishing. Pushing a `vMAJOR.MINOR.PATCH` tag updates the versioned tag and `latest`. A manual workflow run only checks anonymous pulls and startup of the public image.

## Build from source with Compose

Run the service **on the Linux host you want to monitor**. Install Docker Engine for Linux with the Docker Compose plugin and confirm that `docker compose` is available. The service uses host networking and read-only mounts of the host's Linux `/proc` and `/sys`. A Mac can view the dashboard in a browser without running the collector.

> The default listener is `127.0.0.1:8091`. The dashboard and wallpaper are visible to anyone who can reach the listener. The two original JSON routes are public until you enable Lite. Keep the loopback binding and use SSH forwarding for remote access. Do not expose the port directly to the internet.

1. Clone or extract the project into a **new directory** and enter the folder containing `compose.yaml`. For an existing installation, see the upgrade notes below.
2. Copy the [configuration template](.env.example) to `.env` and edit it as needed. By default, the host sends IPv4 pings to `1.1.1.1`, `8.8.8.8`, `google.com` and `bilibili.com`. To prevent these outbound probes, set `PING_ENABLED=false` before the first start.

   ```bash
   cp -n .env.example .env
   ```

3. Let Docker create `data/` and `disk-probe/`. If you create `data/` yourself and only your account can write to it, SQLite may fail to open the database.

   ```bash
   docker compose config -q
   docker compose up -d --build --wait
   docker compose ps
   curl -fsS http://127.0.0.1:8091/health
   ```

When the health check returns `ok`, open the [local dashboard](http://127.0.0.1:8091/) on the host. CPU usage and rates need two samples. Allow a few seconds for the initial readings. Adjust the URLs if you changed the address or port.

### View the dashboard remotely

On the viewing computer, replace `user@server` with your SSH login and host. Keep the terminal open while viewing the dashboard.

```bash
ssh -N -L 127.0.0.1:18091:127.0.0.1:8091 user@server
```

Open [http://127.0.0.1:18091/](http://127.0.0.1:18091/). Closing the tunnel ends the forwarding session. The host continues collecting metrics.

## Configuration

After editing `.env`, run `docker compose up -d` to apply changes. A simple `restart` keeps the existing container environment.

| Variable | Default | Purpose |
| --- | --- | --- |
| `BIND_IP` | `127.0.0.1` | Local IPv4 address. If you bind to a LAN address, anyone who can reach the port can view the dashboard |
| `PORT` | `8091` | An unused TCP port on the host |
| `NET_INTERFACE` | Empty | Selects the active IPv4 default route with the lowest metric at startup. Set a name such as `enp3s0` to override |
| `DOWNLOAD_MBPS` | `0` | Downstream capacity in Mbps. Positive values enable a download utilization percentage in the API |
| `UPLOAD_MBPS` | `0` | Upstream capacity in Mbps. Positive values enable an upload utilization percentage in the API |
| `DISK_DEVICES` | Empty | Auto-detects common whole disks. For a specific list, use names such as `nvme0n1,sda` without `/dev/`. Avoid counting a disk together with its partitions |
| `MONITOR_READ_API_KEY_SHA256` | Empty | A 64-digit lowercase SHA-256 hex digest enables Lite and protects every `/api/` route. [Setup](docs/lite.md) |
| `MONITOR_NODE_NAME` | `Linux Monitor` | Display name in Lite |
| `PING_ENABLED` | `true` | Set to `false` to stop outbound pings and hide the network quality panel. Existing history stays on disk |

Check interfaces with `ip -br link` and `ip -4 route show default`. Use `lsblk -o NAME,TYPE,SIZE,MOUNTPOINTS` to identify disks. Choose the interface explicitly for hosts with a VPN, multiple routes or no IPv4 default route.

**Filesystem capacity and I/O use separate inputs.** By default the storage card reports the filesystem containing `disk-probe/`. To measure another filesystem, change the host side of `./disk-probe:/host/disk:ro` in Compose to a dedicated empty directory on that filesystem. The `DISK_DEVICES` setting controls I/O only.

## Data, backups and upgrades

The named Docker volume `linux-monitor-data` holds application data. By default disk usage reflects the filesystem containing this volume. To upgrade, back up your data and pull the desired version, then stop and remove the old container and recreate it with the same volume and options. Compose data from `./data` does not migrate automatically. To reuse it, stop the original instance and replace `linux-monitor-data:/data` with the absolute path to the original data directory followed by `:/data`.

When migrating from `ubuntu-monitor`, keep the original bind mount or named volume `ubuntu-monitor-data`. Stop the original instance before sharing its port or storage. Legacy images are available at `ghcr.io/syivi/ubuntu-monitor`. New releases use `ghcr.io/syivi/linux-monitor`.

| Path | Contents |
| --- | --- |
| `.env` | Configuration for this host |
| `data/ping.sqlite3` | The last 24 hours of latency samples. Expired rows are pruned while probes are enabled |
| `data/boot-traffic.sqlite3` | Counters for the current boot and interface. Rebooting the host or changing the interface starts a new count |
| `data/lite-node-id` | Created on first Lite start. Preserve this UUID when restoring the same node |
| `data/background.jpg` | Optional JPEG wallpaper. The default background is a local CSS gradient |

Git and the Docker build context exclude these files. The short-term charts live in memory and refill after a container restart. To add a wallpaper after installation, place a readable JPEG at the path above. Refresh the browser cache after replacing it. Everyone with dashboard access can also retrieve that image.

Before upgrading, stop the collector and copy `.env` and the entire `data/` directory, including SQLite sidecar files, to private storage outside the repository. Preserve the configuration and data while replacing the source files. Run `docker compose up -d --build --wait` and check the health endpoint and history.

**Migrating an older installation** requires checking the previous bind address and interface. Explicit values in an existing `.env` override the new defaults. Compose now assigns the container name. Stop the old instance and confirm that the port is free before starting the replacement. Avoid simultaneous writers to the same data directory.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Container fails to start | Read `docker compose logs --tail=60 monitor`. Check that the address belongs to the host and the port is free |
| SQLite cannot open its database | Check ownership and write access for `data/` and its files. On a fresh install, move an empty pre-created directory aside and let Docker create it. Back up existing data before changing permissions |
| Network rates stay blank | Match `NET_INTERFACE` to the interface name on the host |
| Temperature or power shows a dash | CPU sensors and Intel RAPL package energy counters must be readable. Keep the container unprivileged if readings are unavailable |
| Gaps in the latency chart | Missing samples and unanswered probes both produce gaps. Check DNS, connectivity and ICMP policy. The container uses `NET_RAW` for probes |

## API and tests

Both JSON routes below require a key in Lite mode. See the [HTTP, WebSocket and JSON-RPC reference](docs/lite.md) for examples and limits.

- `GET /health` returns HTTP 200 if the collector has sampled the system in the last 15 seconds and 503 otherwise. It does not check external reachability.
- `GET /api/metrics` returns the most recent system metrics and five minutes of rate samples. Rates are in bytes per second.
- `GET /api/ping` returns timestamps in Unix seconds and latency in milliseconds, grouped by target. A value of `null` indicates no valid response.

For development, run `python3 -m unittest discover -s tests -v` from the project root with Python 3.12. The tests use temporary files and require no external network access.

## License

[MIT](LICENSE) © 2026 syivi.
