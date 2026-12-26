"""Host-side filesystem sampler and optional Unix socket client for Linux Monitor."""

import json
import logging
import os
from pathlib import Path
import re
import socket
import stat

SOCKET = Path("/run/linux-monitor/storage.sock")
SUMMARY_FIELDS = ("total", "used", "available", "reserved", "usable", "percent", "scope")
MAX_BYTES = 256 * 1024


def capacity(total, used, available):
    # Match df and the original Monitor: unprivileged users cannot allocate reserved blocks.
    usable = used + available
    return dict(
        total=total, used=used, available=available,
        reserved=max(0, total - usable), usable=usable,
        percent=100 * used / usable if usable else 0,
    )


def space_from_stat(v):
    unit = v.f_frsize or v.f_bsize
    return capacity(v.f_blocks * unit, (v.f_blocks - v.f_bfree) * unit,
                    max(0, v.f_bavail) * unit)


def summary(disk):
    # Mount paths and device metadata belong only in authenticated /api/metrics.
    return {key: disk[key] for key in SUMMARY_FIELDS if key in disk}


def unescape(field):
    return re.sub(r'\\([0-7]{3})', lambda m: chr(int(m[1], 8)), field)


def mounts(lines):
    for line in lines:
        left, sep, right = line.partition(' - ')
        fields, fs = left.split(), right.split()
        if not sep or len(fields) < 6 or len(fs) < 3:
            continue
        path, source = unescape(fields[4]), unescape(fs[1])
        if (path in ('/boot', '/boot/efi', '/efi') or 'rw' not in fields[5].split(',')
                or not source.startswith('/dev/') or fs[0] in ('squashfs', 'iso9660', 'tmpfs')):
            continue
        yield path, fields[2], source, fs[0]


def sample_volume(path, dev, source, fstype):
    # btrfs and ntfs-3g can use anonymous mount IDs. Identify their backing block device.
    block = dev
    if dev.startswith('0:'):
        info = os.stat(source)
        if not stat.S_ISBLK(info.st_mode):
            return
        block = f'{os.major(info.st_rdev)}:{os.minor(info.st_rdev)}'
    device = (Path('/sys/dev/block') / block).resolve(strict=True)
    if any(re.fullmatch(r'(?:loop|zram|ram|sr|fd)\d+', part) for part in device.parts):
        return
    fd = os.open(path, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        # Do not count the underlying directory if the device was just unmounted.
        actual = os.fstat(fd).st_dev
        if f'{os.major(actual)}:{os.minor(actual)}' != dev:
            return
        v = os.fstatvfs(fd)
    finally:
        os.close(fd)
    if not v.f_blocks or v.f_flag & os.ST_RDONLY:
        return
    space = space_from_stat(v)
    return dict(space, mountpoint=path, device=device.name, filesystem=fstype,
                usb=any(re.fullmatch(r'usb\d+', part) for part in device.parts))


def collect(lines):
    volumes = []
    seen = set()
    btrfs_devices = set()
    # Prefer / to a bind mount of the same filesystem.
    for entry in sorted(mounts(lines), key=lambda e: (e[0] != '/', len(e[0]), e[0])):
        dev = entry[1]
        if dev in seen:
            continue
        try:
            item = sample_volume(*entry)
        except OSError:
            continue  # Inaccessible or disconnected since reading mountinfo.
        if item is None:
            continue
        # Different Btrfs subvolumes can share the same pool but have distinct st_dev.
        if item['filesystem'] == 'btrfs':
            if item['device'] in btrfs_devices:
                continue
            btrfs_devices.add(item['device'])
        seen.add(dev)
        volumes.append(item)
    if not volumes or volumes[0]['mountpoint'] != '/':
        raise OSError('system volume unavailable')
    totals = capacity(*(sum(v[k] for v in volumes) for k in ('total', 'used', 'available')))
    return dict(totals, volumes=volumes, scope='host')


def serve():
    # systemd owns this private Unix socket. Clients cannot supply a path or a command.
    with socket.socket(fileno=3) as listener:
        while True:
            conn, _ = listener.accept()
            with conn:
                conn.settimeout(0.5)
                try:
                    with open('/proc/self/mountinfo', errors='surrogateescape') as f:
                        result = collect(f)
                    payload = json.dumps(result, separators=(',', ':')).encode()
                    if len(payload) <= MAX_BYTES:
                        conn.sendall(payload)
                except (BrokenPipeError, ConnectionResetError, TimeoutError):
                    pass
                except OSError:
                    logging.exception('Volume sampling failed')


def read_host(path):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        conn.settimeout(0.7)
        conn.connect(str(path))
        with conn.makefile('rb') as stream:
            payload = stream.read(MAX_BYTES + 1)
    if len(payload) > MAX_BYTES:
        raise ValueError('Volume report too large')
    data = json.loads(payload)
    if not isinstance(data, dict) or data.get('scope') != 'host':
        raise ValueError('Invalid host report')
    volumes = data.get('volumes')
    if not isinstance(volumes, list) or not volumes:
        raise ValueError('Missing host volumes')
    if not all(isinstance(v, dict) for v in volumes) or volumes[0].get('mountpoint') != '/':
        raise ValueError('Missing system volume')
    for key in ('total', 'used', 'available'):
        value = data.get(key)
        if type(value) is not int or not 0 <= value < 2**80:
            raise ValueError('Invalid capacity')
    if not data['total'] or data['used'] > data['total'] or data['available'] > data['total']:
        raise ValueError('Inconsistent capacity')
    totals = capacity(data['total'], data['used'], data['available'])
    return dict(totals, volumes=volumes, scope='host')


class DiskProbe:
    """A directory bind keeps the client connected across socket recreation."""

    def __init__(self, path=SOCKET):
        self.path = path
        self.failed = False

    def __call__(self, fallback_path):
        if self.path.parent.is_dir():
            try:
                disk = read_host(self.path)
            except (OSError, ValueError, RecursionError):
                if not self.failed:
                    logging.warning('Storage sampler unavailable, using one filesystem')
                    self.failed = True
            else:
                if self.failed:
                    logging.info('Host storage sampler restored')
                    self.failed = False
                return disk
        return dict(space_from_stat(os.statvfs(fallback_path)), volumes=[], scope='system_only')


if __name__ == '__main__':
    serve()
