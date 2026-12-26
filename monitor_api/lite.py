"""Read-only projection of the existing Monitor samples into Lite wire formats."""
from collections import deque
from datetime import datetime, timezone
from math import ceil, isfinite
import statistics
import os
import threading
import time
import uuid

import app
from . import storage

# The protocol reports one local node and a synthetic read-only user.
# Neither identifier is an authentication credential.
NODE = None
ME = {}
NAME = os.environ.get('MONITOR_NODE_NAME', '').strip()[:100] or 'Linux Monitor'


def configure(data_dir):
    global NODE
    path = data_dir / 'lite-node-id'
    try:
        with path.open('x', encoding='ascii') as fp:
            fp.write(str(uuid.uuid4()) + '\n')
    except FileExistsError:
        pass
    node = uuid.UUID(path.read_text(encoding='ascii').strip())
    NODE = str(node)
    ME.update(username='monitor-reader', logged_in=True,
              uuid=str(uuid.uuid5(node, 'reader')), sso_type='', sso_id='',
              avatar_url='', **{'2fa_enabled': False})


# Lite compatibility version, independent of the Linux Monitor release tag.
VERSION = dict(version='2.3.10-monitor-readonly', hash='', deployment='docker')
PUBLIC = dict(sitename='Linux Monitor', description='Read-only Linux Monitor', private_site=True,
              disable_password_login=True, oauth_enable=False, oauth_provider='',
              record_enabled=True, record_preserve_time=0, ping_record_preserve_time=24 if app.PING_ENABLED else 0,
              theme='monitor', theme_settings={}, custom_head='', custom_body='',
              visitor_audit_enabled=False, cors_origin_check_enabled=True)
LOCK = threading.Lock()
REPORTS = deque(maxlen=155)
START = int(time.time())


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat().replace('+00:00', 'Z')


def cpu_name():
    try:
        with open('/proc/cpuinfo') as fp:
            for line in fp:
                if line.startswith('model name'):
                    return line.partition(':')[2].strip()[:100]
    except OSError:
        pass
    return ''


CPU_NAME = cpu_name()


def ok(data):
    return dict(status='success', message='', data=data)


def snapshot():
    with app.LOCK:
        data = {**app.LATEST, 'recent': list(app.RECENT)}
    data['has_wallpaper'] = (app.DATA / 'background.jpg').is_file()
    return data


def extras():
    swap, connections = {}, {}
    try:
        values = {k: int(v.split()[0])*1024 for k, v in
                  (s.split(':', 1) for s in app.read_proc('meminfo').splitlines()) if k in ('SwapTotal', 'SwapFree')}
        swap = dict(total=values['SwapTotal'], used=max(0, values['SwapTotal'] - values['SwapFree']))
    except (KeyError, ValueError, OSError):
        pass
    for kind in ('tcp', 'udp'):
        count = 0
        for suffix in ('', '6'):
            try:
                with open('/proc/net/' + kind + suffix) as table:
                    next(table, None)
                    count += sum(1 for _ in table)
            except OSError:
                continue
        connections[kind] = count
    return swap, connections


def report(m):
    mem, disk, net = m['memory'], m['disk'], m.get('network') or {}
    swap, connections = extras()
    obj = dict(cpu={'usage': m['cpu'] or 0}, ram=dict(total=mem['total'], used=mem['used']),
               swap=swap, load=dict(zip(('load1', 'load5', 'load15'), m['load'])),
               disk=storage.summary(disk),
               network={name: int(net.get(key) or 0) for name, key in
                        [('up', 'tx'), ('down', 'rx'), ('totalUp', 'tx_total'), ('totalDown', 'rx_total')]},
               connections=connections, uptime=int(m['uptime']), process=m['activity']['processes'] or 0,
               message='', updated_at=iso(m['ts']))
    temp = m['hardware'].get('cpu_temp_c')
    if temp is not None:
        obj['temperature'] = temp
    return obj


def capture():
    with app.LOCK:
        m = dict(app.LATEST)
    if not m.get('ts'):
        return
    with LOCK:
        if REPORTS and REPORTS[-1][0] >= m['ts']:
            return
        REPORTS.append((m['ts'], report(m)))
        while REPORTS and REPORTS[0][0] < m['ts'] - 300:
            REPORTS.popleft()


def watch():
    while True:
        capture()
        time.sleep(1)


def current():
    capture()
    with LOCK:
        if not REPORTS:
            raise NotReady()
        return REPORTS[-1]


def disk_fields(report):
    return {'disk_' + key: value for key, value in storage.summary(report['disk']).items()}


def node(detail=False):
    t, r = current()
    with app.LOCK:
        cores = app.LATEST.get('cores', 0)
    item = dict(uuid=NODE, name=NAME, cpu_name=CPU_NAME, cpu_cores=cores,
                cpu_physical_cores=0, arch=os.uname().machine, os='Linux', kernel_version='',
                virtualization='', gpu_name='', mem_total=r['ram']['total'],
                swap_total=r['swap'].get('total', 0), **disk_fields(r),
                region='', region_override='', public_remark='', group='', tags='', bandwidth='',
                weight=0, hidden=False, price=-1, currency='', billing_cycle=0, auto_renewal=False,
                expired_at=None, expiry_timezone='UTC', traffic_limit=0,
                traffic_limit_type='sum', effective_traffic_limit=0, effective_traffic_type='sum',
                traffic_reset_day=0, traffic_reset_time='00:00:00', traffic_reset_timezone='UTC')
    if detail:
        item.update(created_at=iso(START), updated_at=iso(t))
    return item


def flat(r):
    n = r['network']
    return dict(client=NODE, uuid=NODE, time=r['updated_at'], updated_at=r['updated_at'],
                cpu=r['cpu']['usage'], ram=r['ram']['used'], ram_total=r['ram']['total'],
                mem_used=r['ram']['used'], mem_total=r['ram']['total'],
                swap=r['swap'].get('used', 0), swap_total=r['swap'].get('total', 0),
                disk=r['disk']['used'], **disk_fields(r),
                load=r['load']['load1'], load1=r['load']['load1'], load5=r['load']['load5'],
                load15=r['load']['load15'],
                # Lite expects B/s here, not cumulative counters.
                net_in=n['down'], net_out=n['up'],
                net_total_up=n['totalUp'], net_total_down=n['totalDown'],
                net_in_speed=n['down'], net_out_speed=n['up'], process=r['process'],
                connections=r['connections']['tcp'], connections_udp=r['connections']['udp'],
                uptime=r['uptime'], temp=r.get('temperature'))


def latest():
    t, r = current()
    return dict(**flat(r), online=time.time() - t < 15, last_updated=iso(t))


def live():
    t, r = current()
    return ok(dict(online=[NODE] if time.time() - t < 15 else [], data={NODE: r}))


def recent():
    now = time.time()
    capture()
    with LOCK:
        return [r for t, r in REPORTS if now - t <= 60]


class NotReady(Exception):
    pass


class Missing(Exception):
    pass


def window(p):
    def date(a, b, default):
        value = p.get(a) or p.get(b)
        if not value:
            return default
        if isinstance(value, (float, int)):
            return int(value)
        if isinstance(value, str) and value.isdigit():
            return int(value)
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            raise ValueError()
        return int(parsed.timestamp())
    end = date('end', 'end_time', int(time.time()))
    hours = min(24, max(.001, float(p.get('hours') or 4)))
    start = date('start', 'start_time', end - round(hours*3600))
    if start >= end or start < 0 or end > 253402300799:
        raise ValueError()
    return max(start, end - 86400), end


def selected(p):
    for k in ('uuid', 'client', 'entity_id'):
        if p.get(k) and p[k] != NODE:
            return False
    for k in ('entity_ids', 'uuids'):
        if p.get(k) and (not isinstance(p[k], list) or NODE not in p[k]):
            return False
    return True


def ping_series(p, hist, start, end):
    if not app.PING_ENABLED:
        return
    ids = p.get('task_ids') or []
    one = p.get('task_id') or (p.get('tags') or {}).get('task_id')
    if not isinstance(ids, list):
        raise ValueError()
    if selected(p):
        for i, name in enumerate(app.TARGETS, 1):
            if one and str(one) != str(i) or ids and str(i) not in ids and i not in ids:
                continue
            yield i, name, [(ts, v) for ts, v in hist['series'].get(name, []) if start <= ts <= end]


def stats(p, hist):
    start, end = window(p)
    out = []
    for i, name, a in ping_series(p, hist, start, end):
        if not a:
            continue
        good = [v for t, v in a if v is not None]
        obj = dict(entity_id=NODE, task_id=str(i), name=name, type='icmp', interval=app.INTERVAL,
                 tags={'task_id': str(i)}, total=len(a), valid=len(good),
                 loss=round(100*(1 - len(good)/len(a)), 2))
        if good:
            values = sorted(good)
            median = statistics.median(good)
            high = values[ceil(len(good)*.99) - 1]
            obj.update(min=values[0], max=values[-1], avg=round(sum(values)/len(values), 2),
                       latest=good[-1], p50=median, p99=high, stddev=round(statistics.pstdev(good), 2),
                       p99_p50_ratio=round((high - median)/max(10, min(50, median)), 3))
        out.append(obj)
    return dict(stats=out, count=len(out), start=iso(start), end=iso(end), interval_seconds=app.INTERVAL)


def reports(start, end):
    capture()
    start = max(start, time.time() - 300)
    with LOCK:
        return [(t, flat(r)) for t, r in REPORTS if start <= t <= end]


FIELDS = {'cpu.usage': ('cpu', '%'), 'memory.used': ('ram', 'bytes'), 'swap.used': ('swap', 'bytes'),
        'load.average': ('load', ''), 'disk.used': ('disk', 'bytes'),
        'disk.total': ('disk_total', 'bytes'), 'disk.available': ('disk_available', 'bytes'),
        'disk.reserved': ('disk_reserved', 'bytes'), 'disk.usable': ('disk_usable', 'bytes'),
        'disk.percent': ('disk_percent', '%'), 'net.in.rate': ('net_in_speed', 'bytes/s'),
        'net.out.rate': ('net_out_speed', 'bytes/s'), 'net.total.up': ('net_total_up', 'bytes'),
        'net.total.down': ('net_total_down', 'bytes'), 'process.count': ('process', 'count'),
        'connections.tcp': ('connections', 'count'), 'connections.udp': ('connections_udp', 'count'),
        'ping.latency_ms': (None, 'ms'), 'ping.loss': (None, '%')}


def query(p, history):
    keys = p.get('metric_keys') or p.get('metrics') or p.get('metric_key')
    if isinstance(keys, str):
        keys = [keys]
    if not isinstance(keys, list) or not keys or len(keys) > 32:
        raise ValueError()
    start, end = window(p)
    limit = max(1, min(600, int(p.get('max_points') or 500)))
    out = []
    samples = reports(start, end) if selected(p) else []

    def series(key, unit, values, interval, tags):
        if not values:
            return
        stride = max(1, ceil(len(values)/limit))
        points = []
        for j in range(0, len(values), stride):
            chunk = values[j: j + stride]
            valid = [v for _, v in chunk if v is not None and isfinite(v)]
            value = None
            if valid:
                agg = p.get('aggregation', 'avg')
                if agg == 'min':
                    value = min(valid)
                elif agg == 'max':
                    value = max(valid)
                elif agg == 'sum':
                    value = sum(valid)
                elif agg == 'last':
                    value = valid[-1]
                elif agg == 'first':
                    value = valid[0]
                elif agg == 'count':
                    value = len(valid)
                elif agg == 'avg':
                    value = sum(valid)/len(valid)
                else:
                    raise ValueError()
            points.append(dict(time=iso(chunk[0][0]), value=value))
        out.append(dict(metric_key=key, entity_id=NODE, unit=unit, tags=tags,
                        downsampled=stride > 1, interval_seconds=interval*stride, points=points))
    for k in dict.fromkeys(keys):
        if k not in FIELDS or (not app.PING_ENABLED and k.startswith('ping.')):
            continue
        field, unit = FIELDS[k]
        if field:
            series(k, unit, [(t, f.get(field)) for t, f in samples], 2, {})
        else:
            for i, name, a in ping_series(p, history(), start, end):
                if k == 'ping.loss':
                    a = [(t, 100 if v is None else 0) for t, v in a]
                series(k, unit, a, app.INTERVAL, {'task_id': str(i)})
    return dict(start=iso(start), end=iso(end), series=out)


def records(p, history):
    start, end = window(p)
    limit = max(1, min(1200, int(p.get('maxCount') or p.get('max_count') or 1000)))
    if p.get('type') == 'ping':
        items = []
        for i, name, a in ping_series(p, history(), start, end):
            for t, v in a[::max(1, ceil(len(a)/limit))]:
                items.append(dict(client=NODE, task_id=i, time=iso(t), value=-1 if v is None else v))
    else:
        items = [r for t, r in reports(start, end)] if selected(p) else []
        items = items[::max(1, ceil(len(items)/limit))]
    return dict(count=len(items), records=items)


def tasks():
    if not app.PING_ENABLED:
        return []
    return [dict(id=i, name=name, type='icmp', interval=app.INTERVAL, clients=[NODE], weight=i)
            for i, name in enumerate(app.TARGETS, 1)]


def method(name, p, history):
    if name in ('public:getMe', 'common:getMe'):
        return ME
    if name in ('public:getVersion', 'common:getVersion'):
        return VERSION
    if name in ('public:getPublicSettings', 'common:getPublicInfo'):
        return PUBLIC
    if name == 'public:getPublicReturnRoutes':
        return []
    if name in ('public:getNodesInformation', 'common:getNodes', 'admin:listClients', 'admin:getClients'):
        return [node(name != 'common:getNodes')] if selected(p) else []
    if name == 'common:getNodesLatestStatus':
        if p.get('uuid'):
            if not selected(p):
                raise Missing()
            return latest()
        return {NODE: latest()} if selected(p) else {}
    if name in ('common:getNodeRecentStatus', 'public:getClientRecentRecords'):
        if not selected(p):
            raise Missing()
        values = recent()
        return dict(count=len(values), records=values) if name.startswith('common:') else values
    if name in ('admin:listPingTasks', 'public:getPingTasks'):
        return tasks()
    if name == 'public:getPingMetricStats':
        return stats(p, history())
    if name == 'common:getRecords':
        return records(p, history)
    if name == 'public:queryMetrics':
        return query(p, history)
    if name == 'public:listMetricDefinitions':
        return [dict(metric_key=k, unit=u, type='gauge', retention_hours=24 if k.startswith('ping.') else 5/60)
                for k, (_, u) in FIELDS.items() if app.PING_ENABLED or not k.startswith('ping.')]
    raise Missing()


def http(path, p, history):
    if path == '/api/metrics':
        return snapshot()
    if path == '/api/ping':
        return history()
    if path == '/api/me':
        return ME
    if path == '/api/public':
        return ok(PUBLIC)
    if path == '/api/version':
        return ok(VERSION)
    if path == '/api/nodes':
        return ok([node(True)])
    if path == '/api/clients':
        return live()
    if path == '/api/admin/client/list':
        return [node(True)]
    if path == '/api/admin/client/' + NODE:
        return node(True)
    if path == '/api/recent/' + NODE:
        return ok(recent())
    if path == '/api/task/return-route':
        return ok([])
    if path in ('/api/task/ping', '/api/admin/ping/list'):
        return ok(tasks())
    if path in ('/api/records/load', '/api/records/ping'):
        return ok(records(dict(p, type=path.rsplit('/', 1)[-1]), history))
    raise Missing()
