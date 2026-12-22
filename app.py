import concurrent.futures
import json
import logging
import os
import re
import sqlite3
import subprocess
import threading
import time
from collections import deque
from contextlib import closing, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

# Keep the original CLI, but import the collector under one canonical module
# name so the HTTP adapters and sampling threads share the same state.
if __name__ == "__main__":
    from monitor_api.__main__ import main

    raise SystemExit(main())


BASE = Path(__file__).resolve().parent
DATA = Path(os.getenv("DATA_DIR", "/data"))
PROC = Path(os.getenv("PROC_DIR", "/host/proc"))
SYS = Path(os.getenv("SYS_DIR", "/sys"))
HOST = os.getenv("BIND_IP", "127.0.0.1")
PORT = int(os.getenv("PORT", "8091"))


def choose_interface(routes=Path("/proc/net/route")):
    """Pick the active IPv4 default route with the lowest metric."""
    candidates = []
    try:
        lines = routes.read_text().splitlines()[1:]
    except OSError:
        return ""
    for line in lines:
        fields = line.split()
        if len(fields) < 8 or fields[1] != "00000000" or fields[7] != "00000000":
            continue
        try:
            flags, metric = int(fields[3], 16), int(fields[6])
        except ValueError:
            continue
        if flags & 1 and not flags & 0x200 and fields[0] != "lo":
            candidates.append((metric, fields[0]))
    return min(candidates)[1] if candidates else ""


IFACE = os.getenv("NET_INTERFACE", "").strip() or choose_interface()
PING_ENABLED = os.getenv("PING_ENABLED", "true").strip().lower() in {
    "true",
    "1",
    "yes",
    "on",
}
DISK_PATH = os.getenv("DISK_PATH", "/host/disk")
DISKS = {x.strip() for x in os.getenv("DISK_DEVICES", "").split(",") if x.strip()}
DOWN = float(os.getenv("DOWNLOAD_MBPS", "0"))
UP = float(os.getenv("UPLOAD_MBPS", "0"))
INTERVAL = 30
TARGETS = ("1.1.1.1", "8.8.8.8", "google.com", "bilibili.com")
LOCK = threading.Lock()
LATEST = {}
RECENT = deque(maxlen=155)
DB = DATA / "ping.sqlite3"
TRAFFIC_DB = DATA / "boot-traffic.sqlite3"
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


@contextmanager
def db():
    c = sqlite3.connect(DB, timeout=10)
    try:
        with c:
            yield c
    finally:
        c.close()


def init_db():
    with db() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.execute(
            "CREATE TABLE IF NOT EXISTS ping (ts INTEGER NOT NULL, target TEXT NOT NULL, ms REAL, PRIMARY KEY(ts,target))"
        )
        c.execute("DELETE FROM ping WHERE ts < ?", (int(time.time()) - 86400,))


def read_proc(name):
    return (PROC / name).read_text()


def cpu_raw():
    vals = list(map(int, read_proc("stat").splitlines()[0].split()[1:9]))
    return sum(vals), vals[3] + vals[4]


def mem():
    m = {
        k: int(v.split()[0]) * 1024
        for k, v in (line.split(":", 1) for line in read_proc("meminfo").splitlines())
    }
    total = m["MemTotal"]
    available = m["MemAvailable"]
    return {
        "total": total,
        "used": max(0, total - available),
        "percent": 100 * (total - available) / total,
    }


def disk_space():
    s = os.statvfs(DISK_PATH)
    total = s.f_blocks * s.f_frsize
    used = (s.f_blocks - s.f_bfree) * s.f_frsize
    avail = s.f_bavail * s.f_frsize
    return {
        "total": total,
        "used": used,
        "available": avail,
        "percent": 100 * used / (used + avail) if used + avail else 0,
    }


def disk_raw():
    out = {}
    for line in read_proc("diskstats").splitlines():
        a = line.split()
        if len(a) < 14:
            continue
        name = a[2]
        if DISKS:
            if name not in DISKS:
                continue
        elif not re.fullmatch(
            r"(?:sd[a-z]+|vd[a-z]+|xvd[a-z]+|nvme\d+n\d+|mmcblk\d+|hd[a-z]+)", name
        ):
            continue
        out[name] = (int(a[5]) * 512, int(a[9]) * 512, int(a[3]), int(a[7]), int(a[12]))
    return out


def net_raw():
    # Host networking means this namespace sees the real Linux interfaces.
    for line in Path("/proc/net/dev").read_text().splitlines()[2:]:
        name, data = line.split(":", 1)
        if name.strip() == IFACE:
            a = list(map(int, data.split()))
            return a[0], a[8]
    return None


def boot_traffic(raw):
    # A single row stores only the active boot and selected interface.
    if raw is None:
        return None
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    try:
        ifindex = int((SYS / "class/net" / IFACE / "ifindex").read_text().strip())
    except (OSError, ValueError):
        return None
    with closing(sqlite3.connect(TRAFFIC_DB, timeout=5)) as c, c:
        c.execute(
            "CREATE TABLE IF NOT EXISTS traffic (id INTEGER PRIMARY KEY CHECK(id=1), boot TEXT NOT NULL, iface TEXT NOT NULL, ifindex INTEGER NOT NULL, raw_rx INTEGER NOT NULL, raw_tx INTEGER NOT NULL, total_rx INTEGER NOT NULL, total_tx INTEGER NOT NULL)"
        )
        row = c.execute(
            "SELECT boot,iface,ifindex,raw_rx,raw_tx,total_rx,total_tx FROM traffic WHERE id=1"
        ).fetchone()
        if row is None or row[0] != boot or row[1] != IFACE:
            rx, tx = raw
        else:
            same = row[2] == ifindex
            rx = row[5] + (raw[0] - row[3] if same and raw[0] >= row[3] else raw[0])
            tx = row[6] + (raw[1] - row[4] if same and raw[1] >= row[4] else raw[1])
        c.execute(
            "INSERT OR REPLACE INTO traffic VALUES (1,?,?,?,?,?,?,?)",
            (boot, IFACE, ifindex, raw[0], raw[1], rx, tx),
        )
    return rx, tx


def rapl_raw():
    # Package energy is in microjoules; a time delta yields average CPU package watts.
    zone = SYS / "devices/virtual/powercap/intel-rapl/intel-rapl:0"
    try:
        if (zone / "name").read_text().strip() != "package-0":
            return None
        energy = int((zone / "energy_uj").read_text())
        limit = int((zone / "max_energy_range_uj").read_text())
        return (energy, limit) if limit > 0 else None
    except (OSError, ValueError):
        return None


def delta(a, b, dt):
    if a is None or b is None or any(x < y for x, y in zip(a, b)):
        return None
    return [(x - y) / dt for x, y in zip(a, b)]


def host_activity():
    try:
        processes = sum(1 for p in PROC.iterdir() if p.name.isdigit())
    except OSError:
        processes = None
    try:
        ssh = 0
        for name in ("tcp", "tcp6"):
            file = Path("/proc/net") / name
            if not file.exists():
                continue
            for line in file.read_text().splitlines()[1:]:
                fields = line.split()
                if (
                    len(fields) > 3
                    and fields[1].rsplit(":", 1)[-1].upper() == "0016"
                    and fields[3] == "01"
                ):
                    ssh += 1
    except (OSError, ValueError, IndexError):
        ssh = None
    return {"ssh_connections": ssh, "processes": processes, "commands_today": None}


def metric_worker():
    prev = None
    while True:
        start = time.monotonic()
        try:
            cpu = cpu_raw()
            disks = disk_raw()
            net = net_raw()
            totals = boot_traffic(net)
            rapl = rapl_raw()
            load = list(map(float, read_proc("loadavg").split()[:3]))
            cores = sum(
                1
                for line in read_proc("stat").splitlines()
                if re.match(r"^cpu\d+\s", line)
            )
            result = {
                "ts": int(time.time()),
                "cpu": None,
                "memory": mem(),
                "disk": disk_space(),
                "io": None,
                "network": None,
                "interface": IFACE,
                "load": load,
                "cores": cores,
                "uptime": float(read_proc("uptime").split()[0]),
                "disks": list(disks),
                "hardware": hardware(),
            }
            result["activity"] = host_activity()
            result["hardware"]["cpu_power_w"] = None
            if prev:
                t, oldcpu, olddisks, oldnet, oldrapl = prev
                dt = max(0.001, start - t)
                if rapl is not None and oldrapl is not None and rapl[1] == oldrapl[1]:
                    watts = ((rapl[0] - oldrapl[0]) % rapl[1]) / 1_000_000 / dt
                    if 0 <= watts <= 200:
                        result["hardware"]["cpu_power_w"] = round(watts, 2)
                ct = cpu[0] - oldcpu[0]
                ci = cpu[1] - oldcpu[1]
                if ct > 0 and ci >= 0:
                    result["cpu"] = max(0, min(100, 100 * (ct - ci) / ct))
                rates = [
                    d
                    for k, v in disks.items()
                    if k in olddisks and (d := delta(v, olddisks[k], dt)) is not None
                ]
                if rates:
                    result["io"] = {
                        "read": sum(d[0] for d in rates),
                        "write": sum(d[1] for d in rates),
                        "read_iops": sum(d[2] for d in rates),
                        "write_iops": sum(d[3] for d in rates),
                        "read_total": sum(v[0] for v in disks.values()),
                        "write_total": sum(v[1] for v in disks.values()),
                        "busy": min(100, max(d[4] for d in rates) / 10),
                    }
                n = delta(net, oldnet, dt)
                if n is not None:
                    result["network"] = {
                        "rx": n[0],
                        "tx": n[1],
                        "rx_total": totals[0] if totals else None,
                        "tx_total": totals[1] if totals else None,
                        "rx_percent": n[0] * 8 / 1e6 / DOWN * 100 if DOWN > 0 else None,
                        "tx_percent": n[1] * 8 / 1e6 / UP * 100 if UP > 0 else None,
                    }
            prev = start, cpu, disks, net, rapl
            with LOCK:
                LATEST.update(result)
                d = result["io"] or {}
                n = result["network"] or {}
                RECENT.append(
                    [
                        result["ts"],
                        d.get("read"),
                        d.get("write"),
                        n.get("rx"),
                        n.get("tx"),
                    ]
                )
                while RECENT and RECENT[0][0] < result["ts"] - 300:
                    RECENT.popleft()
        except Exception:
            logging.exception("metrics collection failed")
        time.sleep(max(0.1, 2 - (time.monotonic() - start)))


def sensor_int(path):
    try:
        return int(path.read_text().strip())
    except (OSError, ValueError):
        return None


def sensor_text(path, default=""):
    try:
        return path.read_text().strip()
    except OSError:
        return default


def hardware():
    temps = []
    fans = []
    for hw in sorted((SYS / "class/hwmon").glob("hwmon*")):
        name = sensor_text(hw / "name", hw.name)
        for item in hw.glob("temp*_input"):
            value = sensor_int(item)
            if name not in (
                "coretemp",
                "k10temp",
                "zenpower",
                "cpu_thermal",
                "cpu-thermal",
                "x86_pkg_temp",
            ):
                continue
            if value is None or not -20_000 <= value <= 125_000:
                continue
            label = sensor_text(
                item.with_name(item.name.replace("_input", "_label")), name
            )
            priority = (
                0
                if name == "coretemp" and "Package" in label
                else 1
                if name == "coretemp" or label in ("Tdie", "Tctl")
                else 3
            )
            temps.append((priority, label, value / 1000))
        for item in hw.glob("fan*_input"):
            rpm = sensor_int(item)
            if rpm is None or not 0 <= rpm <= 20000:
                continue
            label = sensor_text(
                item.with_name(item.name.replace("_input", "_label")), name
            )
            fans.append((label, rpm))
    if not temps:
        for zone in (SYS / "class/thermal").glob("thermal_zone*"):
            kind = sensor_text(zone / "type")
            value = sensor_int(zone / "temp")
            if (
                value is not None
                and kind in ("x86_pkg_temp", "cpu-thermal")
                and -20_000 <= value <= 125_000
            ):
                temps.append((2, kind, value / 1000))
    temps.sort(key=lambda x: x[0])
    fans.sort(key=lambda x: (x[1] == 0, x[0]))
    return {
        "cpu_temp_c": temps[0][2] if temps else None,
        "cpu_temp_source": temps[0][1] if temps else None,
        "fan_rpm": fans[0][1] if fans else None,
        "fan_source": fans[0][0] if fans else None,
    }


def ping(target):
    try:
        p = subprocess.run(
            ["ping", "-4", "-n", "-c", "1", "-W", "2", "-w", "3", target],
            capture_output=True,
            text=True,
            timeout=6,
            env={**os.environ, "LC_ALL": "C"},
        )
        match = re.search(r"time[=<]\s*([\d.]+)\s*ms", p.stdout)
        return float(match.group(1)) if p.returncode == 0 and match else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def ping_worker():
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        while True:
            start = time.monotonic()
            ts = int(time.time())
            try:
                rows = list(zip(TARGETS, pool.map(ping, TARGETS)))
                with db() as c:
                    c.executemany(
                        "INSERT OR REPLACE INTO ping VALUES(?,?,?)",
                        [(ts, k, v) for k, v in rows],
                    )
                    c.execute("DELETE FROM ping WHERE ts < ?", (ts - 86400,))
            except Exception:
                logging.exception("ping collection failed")
            time.sleep(max(0.1, INTERVAL - (time.monotonic() - start)))


def history():
    if not PING_ENABLED:
        return {"enabled": False, "series": {}}
    end = int(time.time())
    start = end - 86400
    data = {k: [] for k in TARGETS}
    with db() as c:
        for t, k, v in c.execute(
            "SELECT ts,target,ms FROM ping WHERE ts>=? AND ts<=? ORDER BY ts",
            (start, end),
        ):
            if k in data:
                data[k].append([t, v])
    return {
        "enabled": True,
        "start": start,
        "end": end,
        "interval": INTERVAL,
        "series": data,
    }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def send(self, body, mime, status=200, cache="no-store"):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlsplit(self.path).path
        try:
            if path == "/api/metrics":
                with LOCK:
                    data = {**LATEST, "recent": list(RECENT)}
                data["has_wallpaper"] = (DATA / "background.jpg").is_file()
                self.send(
                    json.dumps(data, allow_nan=False).encode(), "application/json"
                )
            elif path == "/api/ping":
                self.send(json.dumps(history()).encode(), "application/json")
            elif path == "/health":
                with LOCK:
                    ok = time.time() - LATEST.get("ts", 0) < 15
                self.send(
                    b"ok" if ok else b"not ready", "text/plain", 200 if ok else 503
                )
            elif path in ("/", "/app.js", "/style.css", "/logo.svg"):
                f, mime = {
                    "/": ("index.html", "text/html; charset=utf-8"),
                    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
                    "/style.css": ("style.css", "text/css; charset=utf-8"),
                    "/logo.svg": ("logo.svg", "image/svg+xml"),
                }[path]
                self.send((BASE / "static" / f).read_bytes(), mime)
            elif path == "/background.jpg" and (DATA / "background.jpg").is_file():
                self.send(
                    (DATA / "background.jpg").read_bytes(),
                    "image/jpeg",
                    cache="public, max-age=3600",
                )
            else:
                self.send(b"Not found", "text/plain", 404)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        except Exception:
            logging.exception("HTTP request failed")
            self.send(b"Internal server error", "text/plain", 500)


def prepare_data():
    DATA.mkdir(parents=True, exist_ok=True)
    if not os.access(DATA, os.W_OK | os.X_OK):
        raise SystemExit(
            f"Cannot write to {DATA}. Check the owner and permissions of the data directory. "
            "For a new installation, let Docker Compose create it."
        )
    if PING_ENABLED:
        init_db()
    if not IFACE:
        logging.warning(
            "No default IPv4 route. Set NET_INTERFACE to enable network monitoring."
        )


def serve(server, *extra_workers):
    threading.Thread(target=metric_worker, daemon=True).start()
    if PING_ENABLED:
        threading.Thread(target=ping_worker, daemon=True).start()
    for worker in extra_workers:
        threading.Thread(target=worker, daemon=True).start()
    logging.info("Listening on %s:%s, monitoring %s", HOST, PORT, IFACE)
    server.serve_forever()
