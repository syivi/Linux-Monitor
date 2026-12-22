"""Run the original dashboard or add a read-only, authenticated Lite API."""
from collections import deque
import gzip
import hashlib
import hmac
import json
import os
import re
import threading
import time
from urllib.parse import parse_qsl, urlsplit

import app
from . import lite, page, socket_api

JSON = 'application/json; charset=utf-8'
MAX_RESULT = 1200000
DEFAULT_ERRORS = {400: 'Bad request', 401: 'Unauthorized', 403: 'Forbidden', 404: 'Not found',
                405: 'Method not allowed', 413: 'Request too large', 429: 'Too many requests',
                500: 'Internal error', 503: 'Not ready'}
MALFORMED = (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError)


def encode(data):
    return json.dumps(data, allow_nan=False, separators=(',', ':'), ensure_ascii=True).encode()


def error(status):
    return dict(status='error', message=DEFAULT_ERRORS.get(status, 'Request refused'))


def authorize(headers, digest):
    auth = headers.get_all('Authorization', [])
    keys = headers.get_all('X-API-Key', [])
    if len(auth) + len(keys) != 1:
        return False
    if auth:
        scheme, _, val = auth[0].partition(' ')
        if scheme.lower() != 'bearer':
            return False
    else:
        val = keys[0]
    if not val or len(val) > 256 or not val.isascii() or any(c.isspace() for c in val):
        return False
    return hmac.compare_digest(hashlib.sha256(val.encode('ascii')).digest(), digest)


class Limit:
    def __init__(self):
        self.lock = threading.Lock()
        self.hits = deque()

    def allowed(self):
        with self.lock:
            now = time.monotonic()
            while self.hits and now - self.hits[0] >= 60:
                self.hits.popleft()
            if len(self.hits) >= 60:
                return False
            self.hits.append(now)
            return True


class Cache:
    def __init__(self):
        self.lock = threading.Lock()
        self.store = {}

    def get(self, key, age, make):
        with self.lock:
            now = time.monotonic()
            last, result = self.store.get(key, (-1.e20, None))
            if now - last >= age:
                result = make()
                self.store[key] = (now, result)
            return result


HISTORY = Cache()
PAGES = Cache()

def history():
    return HISTORY.get('history', 8, app.history)


def fault(code, message, uid=None):
    return dict(jsonrpc='2.0', id=uid, error=dict(code=code, message=message))


def rpc_one(req):
    if not isinstance(req, dict):
        return fault(-32600, 'Invalid request')
    uid = req.get('id')
    if (req.get('jsonrpc') != '2.0' or not isinstance(req.get('method'), str)
            or uid is not None and (type(uid) not in (int, str) or len(str(uid)) > 128)):
        return fault(-32600, 'Invalid request')
    method = req['method']
    params = req.get('params', {})
    try:
        if not isinstance(params, dict):
            raise ValueError()
        data = lite.method(method, params, history)
        res = dict(jsonrpc='2.0', id=uid, result=data)
    except lite.Missing:
        res = fault(-32601, 'Method not found', uid)
    except lite.NotReady:
        res = fault(-32044, 'Sample not yet available', uid)
    except MALFORMED:
        res = fault(-32602, 'Invalid params', uid)
    return res if 'id' in req else None


def invalid_float(s):
    raise ValueError()


def rpc(message):
    try:
        req = json.loads(message, parse_constant=invalid_float)
    except MALFORMED:
        return encode(fault(-32700, 'Parse error'))
    if isinstance(req, list):
        if not 0 < len(req) <= 16:
            return encode(fault(-32600, 'Invalid batch'))
        parts = []
        size = 0
        for item in req:
            res = rpc_one(item)
            if res is not None:
                part = encode(res)
                size += len(part) + 1
                if size > MAX_RESULT:
                    return encode(fault(-32602, 'Limit query size'))
                parts.append(part)
        return b'[' + b','.join(parts) + b']' if parts else None
    res = rpc_one(req)
    if res is not None:
        b = encode(res)
        return b if len(b) <= MAX_RESULT else encode(fault(-32602, 'Limit query size'))


def ws_clients(message):
    if message.strip() in ('get', 'get ' + lite.NODE):
        try:
            return encode(lite.live())
        except lite.NotReady:
            return encode(lite.ok(dict(online=[], data={})))
    return encode(error(400))


def compressed(content):
    return content, gzip.compress(content, compresslevel=3, mtime=0)


class Handler(app.Handler):
    server_version = 'Monitor'
    sys_version = ''

    def reply(self, body, mime, status=200, compressed=False):
        self.send_response(status)
        self.send_header('Content-Type', mime)
        if status != 204:
            self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'private, no-store, max-age=0')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Content-Security-Policy',
                         "default-src 'self'; object-src 'none'; frame-ancestors 'none'; "
                         "style-src 'self' 'unsafe-inline'; base-uri 'none'; form-action 'none'")
        self.send_header('Vary', 'Accept-Encoding')
        if compressed:
            self.send_header('Content-Encoding', 'gzip')
        if status == 401:
            self.send_header('WWW-Authenticate', 'Bearer realm="Monitor"')
        if status == 429:
            self.send_header('Retry-After', '60')
        self.end_headers()
        if getattr(self, 'command', None) != 'HEAD':
            self.wfile.write(body)

    def failure(self, code):
        return self.reply(encode(error(code)), JSON, code)

    def send_error(self, code, message=None, explain=None):
        self.close_connection = True
        self.failure(code)

    def page(self, key, mime, age, make):
        plain, zipped = PAGES.get(key, age, lambda: compressed(make()))
        use = bool(re.search(r'(?:^|,)\s*gzip\s*(?:,|$)', self.headers.get('Accept-Encoding', ''), re.I))
        self.reply(zipped if use else plain, mime, compressed=use)

    def route(self):
        self.close_connection = True
        if len(self.path) > 4096 or not self.path.startswith('/'):
            return self.failure(400)
        target = urlsplit(self.path)
        path = target.path.rstrip('/') or '/'
        if path == '/api' or path.startswith('/api/'):
            if not authorize(self.headers, self.server.digest):
                return self.failure(401)
            if not self.server.limit.allowed():
                return self.failure(429)
            args = dict(parse_qsl(target.query, keep_blank_values=True, max_num_fields=24))
            if any(k.lower() in ('key', 'api_key', 'x-api-key', 'token', 'authorization') for k in args):
                return self.failure(400)
            if self.command == 'POST':
                if path != '/api/rpc2':
                    return self.failure(405)
                sizes = self.headers.get_all('Content-Length', [])
                if (len(sizes) != 1 or not re.fullmatch(r'[0-9]{1,8}', sizes[0])
                        or self.headers.get('Transfer-Encoding') or self.headers.get('Content-Encoding')):
                    return self.failure(400)
                size = int(sizes[0])
                if size > socket_api.MAX_BODY:
                    return self.failure(413)
                payload = self.rfile.read(size)
                if len(payload) != size:
                    return self.failure(400)
                body = rpc(payload)
                return self.reply(body or b'', JSON, 200 if body else 204)
            if self.command not in ('GET', 'HEAD'):
                return self.failure(405)
            if self.headers.get('Upgrade', '').lower() == 'websocket':
                if path not in ('/api/clients', '/api/rpc2') or self.command != 'GET':
                    return self.failure(404)
                return socket_api.serve(self, rpc if path == '/api/rpc2' else ws_clients)
            return self.reply(encode(lite.http(path, args, history)), JSON)
        if self.command not in ('GET', 'HEAD'):
            return self.failure(405)
        if path == '/':
            return self.page('home', 'text/html; charset=utf-8', 1, lambda: page.render(lite.snapshot()))
        if path == '/latency.svg' and app.PING_ENABLED:
            return self.page('plot', 'image/svg+xml', 12, lambda: page.latency(history()))
        if path in ('/app.js', '/view.js'):
            return self.page(path, 'text/javascript; charset=utf-8', 86400,
                             lambda: page.SCRIPTS[path])
        if path == '/health':
            with app.LOCK:
                fresh = time.time() - app.LATEST.get('ts', 0) < 15
            return self.reply(b'ok' if fresh else b'not ready', 'text/plain', 200 if fresh else 503)
        if path in ('/style.css', '/logo.svg', '/background.jpg'):
            file = (app.DATA / 'background.jpg' if path == '/background.jpg'
                    else app.BASE / 'static' / path[1:])
            if file.is_file():
                return self.reply(file.read_bytes(), {'/style.css': 'text/css; charset=utf-8',
                    '/logo.svg': 'image/svg+xml', '/background.jpg': 'image/jpeg'}[path])
        return self.reply(b'Not found', 'text/plain', 404)

    def dispatch(self):
        try:
            self.route()
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        except lite.NotReady:
            self.failure(503)
        except lite.Missing:
            self.failure(404)
        except MALFORMED:
            self.failure(400)
        except Exception:
            app.logging.error('Monitor HTTP request failed')
            self.failure(500)

    do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = dispatch


class Server(app.ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 32

    def __init__(self, addr, digest):
        if len(digest) != 32:
            raise ValueError('Invalid digest')
        self.limit = Limit()
        self.digest = digest
        self.slots = threading.BoundedSemaphore(32)
        super().__init__(addr, Handler)

    def process_request(self, conn, addr):
        if not self.slots.acquire(False):
            self.shutdown_request(conn)
            return
        try:
            super().process_request(conn, addr)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, conn, addr):
        try:
            super().process_request_thread(conn, addr)
        finally:
            self.slots.release()

    def handle_error(self, request, client_address):
        app.logging.error('Monitor request interrupted')


def read_digest():
    setting = os.environ.pop('MONITOR_READ_API_KEY_SHA256', '')
    if setting == '':
        return None
    if not re.fullmatch('[a-f0-9]{64}', setting):
        raise SystemExit('MONITOR_READ_API_KEY_SHA256 must be 64 lowercase hex digits')
    return bytes.fromhex(setting)


def main():
    digest = read_digest()
    app.prepare_data()
    address = (app.HOST, app.PORT)
    if digest is None:
        with app.ThreadingHTTPServer(address, app.Handler) as server:
            app.serve(server)
        return

    try:
        lite.configure(app.DATA)
    except (ValueError, OSError) as exc:
        raise SystemExit('Cannot initialize lite-node-id in the data directory') from exc
    with Server(address, digest) as server:
        app.logging.info('Lite enabled. API requests require a key. Dashboard remains public.')
        app.serve(server, lite.watch)


if __name__ == '__main__':
    main()
