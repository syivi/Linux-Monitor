"""Small bounded RFC 6455 transport for two authenticated, text-only endpoints."""
import base64
import hashlib
import struct
import threading
import time

SLOTS = threading.BoundedSemaphore(8)
MAX_BODY = 32768
GUID = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11'


class End(Exception):
    pass


def frame(out, opcode, body):
    n = len(body)
    if n < 126:
        head = bytes((0x80 | opcode, n))
    elif n <= 65535:
        head = struct.pack('!BBH', 0x80 | opcode, 126, n)
    else:
        head = struct.pack('!BBQ', 0x80 | opcode, 127, n)
    out.write(head + body)


def serve(h, respond):
    key = h.headers.get('Sec-WebSocket-Key', '')
    try:
        valid = len(base64.b64decode(key, validate=True)) == 16
    except (ValueError, TypeError):
        valid = False
    if (not valid or h.headers.get('Sec-WebSocket-Version') != '13'
            or 'upgrade' not in [s.strip().lower() for s in h.headers.get('Connection', '').split(',')]
            or h.request_version != 'HTTP/1.1' or h.headers.get('Transfer-Encoding')
            or h.headers.get('Content-Length', '0') != '0'):
        return h.failure(400)
    if not SLOTS.acquire(False):
        return h.failure(429)
    try:
        accept = base64.b64encode(hashlib.sha1((key + GUID).encode(), usedforsecurity=False).digest()).decode()
        h.protocol_version = 'HTTP/1.1'
        h.close_connection = True
        h.send_response(101)
        h.send_header('Upgrade', 'websocket')
        h.send_header('Connection', 'Upgrade')
        h.send_header('Sec-WebSocket-Accept', accept)
        h.end_headers()
        h.connection.settimeout(90)
        def stop(code):
            frame(h.wfile, 8, struct.pack('!H', code))
            raise End()
        def read(n):
            buf = h.rfile.read(n)
            if len(buf) != n:
                raise End()
            return buf
        buf = None
        start = time.monotonic()
        count = 0
        while True:
            a, b = read(2)
            now = time.monotonic()
            if now - start >= 1:
                start, count = now, 0
            count += 1
            if count > 20:
                stop(1008)
            op, final, size = a & 15, bool(a & 128), b & 127
            if a & 112 or not b & 128 or op not in (0, 1, 2, 8, 9, 10):
                stop(1002)
            if op >= 8 and (not final or size > 125):
                stop(1002)
            if size == 126:
                size = int.from_bytes(read(2), 'big')
                if size < 126:
                    stop(1002)
            elif size == 127:
                stop(1009)
            if size > MAX_BODY:
                stop(1009)
            mask = read(4)
            data = bytes(c ^ mask[i % 4] for i, c in enumerate(read(size)))
            if op == 8:
                stop(1002 if size == 1 else 1000)
            if op == 9:
                frame(h.wfile, 10, data)
                continue
            if op == 10:
                continue
            if op == 2:
                stop(1003)
            if op == 1:
                if buf is not None:
                    stop(1002)
                buf = bytearray()
            elif buf is None:
                stop(1002)
            if len(buf) + size > MAX_BODY:
                stop(1009)
            buf.extend(data)
            if not final:
                continue
            try:
                msg = buf.decode('utf-8')
            except UnicodeDecodeError:
                stop(1007)
            buf = None
            reply = respond(msg)
            if reply is not None:
                frame(h.wfile, 1, reply)
    except (End, OSError):
        pass
    finally:
        SLOTS.release()
