"""The public site only renders the values, units and graphs visible on screen."""
from html import escape
import re
import time
from pathlib import Path

import app

STATIC = app.BASE / 'static'
HERE = Path(__file__).parent
TEMPLATE = (STATIC / 'index.html').read_text(encoding='utf-8').replace(
    '<script defer src="/app.js"></script>',
    '<script defer src="/view.js"></script><script defer src="/app.js"></script>',
)
SCRIPTS = {
    '/view.js': (HERE / 'view.js').read_bytes(),
    '/app.js': (STATIC / 'app.js').read_bytes(),
}
EMPTY = '—'
COLORS = ('#60a5fa', '#45e5b0', '#fbbf6b', '#f08ab5')


def size(value, rate=False, net=False):
    if value is None:
        return EMPTY
    base = 1000 if net else 1024
    units = ('B', 'KB', 'MB') if net else ('B', 'KiB', 'MiB', 'GiB', 'TiB')
    i = 0
    while value >= base and i < len(units) - 1:
        value /= base
        i += 1
    digits = 0 if value >= 100 or i == 0 else 1 if value >= 10 else 2
    return f'{value:.{digits}f} {units[i]}' + ('/s' if rate else '')


def spark(samples, end, network):
    start = max(end - 300, samples[0][0]) if network and samples else end - 300
    if network:
        # Only show the 20-second averages, never the raw network samples.
        points = []
        for left in range(start, end, 20):
            right = min(left + 20, end)
            block = [s for s in samples if (left < s[0] or s[0] == left == start) and s[0] <= right]
            avg = []
            for j in (3, 4):
                vals = [s[j] for s in block if s[j] is not None]
                avg.append(sum(vals)/len(vals) if vals else None)
            if not points and any(v is not None for v in avg):
                points.append([start, *avg])
            points.append([right, *avg])
        colors = (COLORS[1], '#c4a0ff')
    else:
        points = [s[:3] for s in samples]
        colors = (COLORS[0], COLORS[3])
    values = [v for p in points for v in p[1:] if v is not None]
    high = max([1, *values])
    span = max(1, end - start)
    label = size(high, True, network) if values else EMPTY
    out = [f'<small>{label}</small><svg viewBox="0 0 600 100" width="100%" height="68%" '
           'preserveAspectRatio="none" style="display:block;overflow:visible" aria-hidden="true">',
           '<path d="M0 1H600M0 50H600M0 99H600" stroke="#d8e8ff" stroke-opacity=".12" fill="none"/>']
    for j, color in enumerate(colors, 1):
        gradient = ('net' if network else 'io') + str(j)
        out.append(f'<defs><linearGradient id="{gradient}" x2="0" y2="1">'
                   f'<stop stop-color="{color}" stop-opacity=".16"/><stop offset="1" stop-color="{color}" '
                   'stop-opacity="0"/></linearGradient></defs>')
        segments = []
        last = None
        for p in points:
            t, v = p[0], p[j]
            if v is None or not start <= t <= end:
                last = None
                continue
            if last is None or t - last > (30 if network else 7):
                segments.append([])
            segments[-1].append((round(600*(t - start)/span), round(98 - 96*v/high, 1)))
            last = t
        for seg in segments:
            path = 'M' + 'L'.join(f'{x},{y}' for x, y in seg)
            out.append(f'<path d="{path}V100H{seg[0][0]}Z" fill="url(#{gradient})"/>'
                       f'<path d="{path}" stroke="{color}" stroke-width="1.8" '
                       'vector-effect="non-scaling-stroke" fill="none"/>')
        if last and end - last <= 8:
            x, y = segments[-1][-1]
            out.append(f'<ellipse cx="{x}" cy="{y}" rx="3" ry="3" fill="{color}"/>')
    age = '5 分钟前' if span >= 300 else f'{span//60} 分 {span%60} 秒前'
    ago = '5 min ago' if span >= 300 else f'{span//60}m {span%60}s ago'
    out.append(f'</svg><span data-zh="{age}" data-en="{ago}">{age}</span>'
               '<span style="float:right" data-zh="现在" data-en="Now">现在</span>')
    return ''.join(out)


# Each replacement is part of the existing page, never a serialized collector object.
CELL = re.compile(r'<(?P<tag>strong|b|small|span|div|canvas)\b(?P<attrs>[^>]*?\bid="(?P<id>[\w-]+)"[^>]*)>'
                  r'(?P<content>[^<>]*|<i></i>[^<>]*)</(?P=tag)\s*>')


def disk_size(n):
    if n is not None and 100 * 2**30 <= n < 2**40:
        return f'{n / 2**30:.1f} GiB'
    return size(n)


def render(m):
    stamp = int(m.get('ts', 0))
    fresh = time.time() - stamp < 15
    mem, disk = m.get('memory', {}), m.get('disk', {})
    hw, activity = m.get('hardware', {}), m.get('activity', {})
    io, net = m.get('io') or {}, m.get('network') or {}
    minutes = int(m.get('uptime', 0)//60)
    d, h, mins = minutes//1440, minutes//60%24, minutes%60
    cores = m.get('cores', EMPTY)
    disks = ', '.join(m.get('disks', []))
    words = {
        'uptime': (f'运行 {d}天 {h}小时 {mins}分', f'Uptime {d}d {h}h {mins}m'),
        'cores': (f'{cores} 核', f'{cores} cores'),
        'diskSource': ('整机', 'Host') if disk.get('scope') == 'host' else ('单卷', 'Single volume'),
        'diskNames': (disks or '未检测', disks or 'Not detected'),
    }

    def decimal(n, unit):
        return EMPTY if n is None else f'{n:.1f}{unit}'
    vals = {
        'cpu': decimal(m.get('cpu'), '%'), 'mem': decimal(mem.get('percent'), '%'),
        'disk': decimal(disk.get('percent'), '%'), 'cpuTemp': decimal(hw.get('cpu_temp_c'), ' °C'),
        'cpuPower': decimal(hw.get('cpu_power_w'), ' W'),
        'processCount': activity.get('processes') if activity.get('processes') is not None else EMPTY,
        'memSize': size(mem.get('used'))+' / ' + size(mem.get('total')),
        'diskSize': disk_size(disk.get('total')), 'diskUsed': disk_size(disk.get('used')),
        'diskFree': disk_size(disk.get('available')), 'diskReserved': disk_size(disk.get('reserved')),
        'read': size(io.get('read'), True), 'write': size(io.get('write'), True),
        'readSum': '↓ ' + size(io.get('read_total')), 'writeSum': '↑ ' + size(io.get('write_total')),
        'iface': m.get('interface', EMPTY), 'rx': size(net.get('rx'), True, True),
        'tx': size(net.get('tx'), True, True), 'rxSum': '↓ ' + size(net.get('rx_total')),
        'txSum': '↑ ' + size(net.get('tx_total')), 'clock': '',
    }
    for key, n in zip(('load1', 'load5', 'load15'), m.get('load', [])):
        vals[key] = f'{n:.2f}'

    def cell(match):
        tag, attrs, key = match['tag'], match['attrs'], match['id']
        if key in ('ioChart', 'netChart'):
            tag = 'div'
            attrs += ' style="font:11px system-ui;color:#c0cee0" role="img"'
            content = spark(m.get('recent', []), stamp, key == 'netChart')
        elif key == 'status':
            attrs = attrs.replace('class="status"', 'class="status '+('online' if fresh else 'offline')+'"')
            content = '<i></i> ' + ('采集在线' if fresh else '采集离线')
        elif key in words:
            zh, en = (escape(s) for s in words[key])
            attrs += f' data-zh="{zh}" data-en="{en}"'
            content = zh
        elif key in vals:
            content = escape(str(vals[key]))
        else:
            return match[0]
        return f'<{tag}{attrs} data-live>{content}</{tag}>'
    flags = 'data-rendered'
    if m.get('has_wallpaper'):
        flags += ' data-wallpaper'
    page = CELL.sub(cell, TEMPLATE).replace('<html ', f'<html {flags} ', 1)
    if not app.PING_ENABLED:
        page = page.replace('id="quality"', 'id="quality" hidden')
    for key in ('cpu', 'mem', 'disk'):
        val = vals[key] if vals[key] != EMPTY else '0%'
        page = page.replace(f'id="{key}Ring"', f'id="{key}Ring" style="--p:{val}"')
    return page.encode()


def latency(hist):
    """Render an actual public SVG. One column per display interval, 0.1 ms labels.
    No request can specify a probe target or obtain the raw timestamps here.
    """
    step = app.INTERVAL
    cols = 86400 // step
    end = hist['end'] // step * step
    series = []
    top = 100
    for name in app.TARGETS:
        points = {}
        for ts, v in hist['series'].get(name, []):
            x = cols + (ts - end)//step
            if 0 <= x <= cols:
                points[x] = None if v is None else max(0, round(v*10))
                top = max(top, points[x] or 0)
        series.append(points)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {cols} {top}" '
           'preserveAspectRatio="none" fill="none" stroke-width="1.7" stroke-linecap="round">',
           f'<title>ICMP · {time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(end))}</title>']
    for points, color in zip(series, COLORS):
        path = []
        lost = []
        prev = -2
        for x, v in points.items():
            if v is None:
                lost.append(f'M{x},{top}v-1')
                continue
            move = 'M' if x != prev + 1 else 'L'
            if move == 'M':
                path.append(f'M{x},{top-v}l.01,0')
            else:
                path.append(f'L{x},{top-v}')
            prev = x
        out.append(f'<g stroke="{color}"><path vector-effect="non-scaling-stroke" d="{"".join(path)}"/>'
                   f'<path opacity=".35" vector-effect="non-scaling-stroke" d="{"".join(lost)}"/></g>')
    out.append('</svg>')
    return ''.join(out).encode()
