"""Exercise the authenticated handler on loopback with synthetic samples."""

import base64
import hashlib
import http.client
import json
import os
from pathlib import Path
import socket
import struct
import tempfile
import threading
import time
import unittest
import uuid
from unittest.mock import patch

import app
from monitor_api import __main__ as api, lite

KEY = "fixture-only-client-key"
DIGEST = hashlib.sha256(KEY.encode()).digest()
AUTH = {"Authorization": "Bearer " + KEY}


class LiteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        now = int(time.time())
        sample = dict(
            ts=now, cpu=25.5, cores=4, load=[0.1, 0.2, 0.3], uptime=500,
            memory=dict(total=5000, used=1000, percent=20),
            disk=dict(total=10000, used=500, available=9500, percent=5),
            activity=dict(processes=123, ssh_connections=999),
            hardware=dict(cpu_temp_c=37.5, cpu_temp_source="private-sensor-name"),
            network=dict(rx=200, tx=30, rx_total=1200000, tx_total=45000),
            interface='test<em>&', disks=['disk0'],
        )
        history = dict(enabled=True, end=now, interval=30, series={
            name: [[now - 90, 10], [now - 60, None], [now - 30, 20], [now, 30]]
            for name in app.TARGETS
        })
        for override in (
            patch.multiple(app, DATA=self.data, LATEST=sample, RECENT=[[now, 5, 6, 7, 8]],
                           PING_ENABLED=True),
            patch.object(app, "history", return_value=history),
            patch.multiple(api, HISTORY=api.Cache(), PAGES=api.Cache()),
            patch.multiple(lite, NODE=None, ME={}, REPORTS=lite.deque(maxlen=155)),
            patch.object(lite, "extras", return_value=(
                dict(total=400, used=40), dict(tcp=7, udp=3))),
        ):
            override.start()
            self.addCleanup(override.stop)
        lite.configure(self.data)
        self.server = api.Server(("127.0.0.1", 0), DIGEST)
        self.addCleanup(self.server.server_close)
        thread = threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 3)
        self.addCleanup(self.server.shutdown)

    def request(self, path, headers=None, body=None, method=None):
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=5)
        try:
            conn.request(method or ("POST" if body is not None else "GET"),
                         path, body=body, headers=headers or {})
            res = conn.getresponse()
            return res.status, res.read()
        finally:
            conn.close()

    def get(self, path):
        status, body = self.request(path, AUTH)
        self.assertEqual(status, 200, path)
        return json.loads(body)

    def call(self, method, **params):
        status, body = self.request("/api/rpc2", AUTH, json.dumps(
            dict(id=3, jsonrpc="2.0", method=method, params=params)))
        self.assertEqual(status, 200)
        return json.loads(body)["result"]

    def test_configuration_and_persistent_identity(self):
        with patch.dict(os.environ, {"MONITOR_READ_API_KEY_SHA256": ""}):
            self.assertIsNone(api.read_digest())
            for invalid in ("bad", " ", "Z" * 64, KEY):
                os.environ["MONITOR_READ_API_KEY_SHA256"] = invalid
                with self.assertRaises(SystemExit):
                    api.read_digest()
            os.environ["MONITOR_READ_API_KEY_SHA256"] = DIGEST.hex()
            self.assertEqual(api.read_digest(), DIGEST)
            self.assertNotIn("MONITOR_READ_API_KEY_SHA256", os.environ)
        node, reader = lite.NODE, lite.ME["uuid"]
        self.assertEqual(uuid.UUID(node).version, 4)
        lite.configure(self.data)
        self.assertEqual((lite.NODE, lite.ME["uuid"]), (node, reader))
        with tempfile.TemporaryDirectory() as other:
            lite.configure(Path(other))
            self.assertNotEqual(lite.NODE, node)
            self.assertNotEqual(lite.ME["uuid"], reader)

    def test_key_required_for_all_api_routes(self):
        for path in ("/api", "/api/metrics", "/api/ping", "/api/nodes", "/api/clients",
                     "/api/admin/client/list", "/api/rpc2", "/api/me", "/api/unknown"):
            self.assertEqual(self.request(path)[0], 401)
        for headers in ({"X-API-Key": "wrong"}, {"Authorization": "Basic " + KEY},
                        {"X-API-Key": DIGEST.hex()}, {**AUTH, "X-API-Key": KEY}):
            self.assertEqual(self.request("/api/metrics", headers)[0], 401)
        self.assertEqual(self.request("/api/rpc2", body=b"{}")[0], 401)
        self.assertEqual(self.request("/api/clients", {"Upgrade": "websocket"})[0], 401)
        self.assertEqual(self.request("/api/nodes?token=" + KEY)[0], 401)
        self.assertEqual(self.request("/api/nodes?token=unused", AUTH)[0], 400)
        self.assertEqual(self.request("/api/me", {"X-API-Key": KEY})[0], 200)
        self.assertEqual(self.request("/api/me", AUTH, method="HEAD"), (200, b""))
        self.assertEqual(self.request("/api/clients", AUTH, b"{}")[0], 405)
        self.assertEqual(self.request("/api/unsupported", AUTH)[0], 404)
        self.assertEqual(self.request("/api/rpc2", AUTH, b"x" * 32769)[0], 413)

    def test_shared_rate_limit(self):
        with patch.object(api.time, "monotonic", return_value=10):
            for _ in range(60):
                self.assertTrue(self.server.limit.allowed())
            self.assertEqual(self.request("/api/nodes", AUTH)[0], 429)
        with patch.object(api.time, "monotonic", return_value=70):
            self.assertEqual(self.request("/api/nodes", AUTH)[0], 200)

    def test_html_without_key_or_private_fields(self):
        (self.data / "background.jpg").write_bytes(b"mock wallpaper")
        status, body = self.request("/")
        self.assertEqual(status, 200)
        html = body.decode()
        for expected in ("data-wallpaper", "data-rendered", "25.5%", "test&lt;em&gt;&amp;",
                         'id="rx" data-live>200 B/s', 'id="tx" data-live>30 B/s',
                         'id="ioChart"', 'id="netChart"', '/view.js', "status online"):
            self.assertIn(expected, html)
        for path in ("/", "/view.js", "/app.js", "/latency.svg", "/health", "/background.jpg"):
            status, body = self.request(path)
            self.assertEqual(status, 200, path)
            for hidden in (KEY, DIGEST.hex(), "private-sensor-name", "ssh_connections", lite.NODE):
                self.assertNotIn(hidden.encode(), body)
        for path in ("/lite-node-id", "/data/lite-node-id", "/.env", "/monitor_api/lite.py"):
            self.assertEqual(self.request(path)[0], 404)

    def test_lite_readers_and_rate_units(self):
        node = self.get("/api/nodes")["data"][0]
        self.assertEqual(node["uuid"], lite.NODE)
        self.assertEqual(node["os"], "Linux")
        current = self.get("/api/clients")["data"]
        self.assertEqual(current["online"], [lite.NODE])
        self.assertEqual(current["data"][lite.NODE]["connections"]["tcp"], 7)
        latest = self.call("common:getNodesLatestStatus", uuid=lite.NODE)
        self.assertEqual((latest["net_in"], latest["net_out"]), (200, 30))
        self.assertEqual((latest["net_total_down"], latest["net_total_up"]), (1200000, 45000))
        self.assertEqual((latest["swap"], latest["connections_udp"]), (40, 3))
        self.assertEqual(self.get("/api/records/load")["data"]["count"], 1)
        self.assertEqual(self.get("/api/recent/" + lite.NODE)["data"][0]["cpu"]["usage"], 25.5)
        self.assertEqual(self.call("common:getNodes", uuid="different"), [])
        self.assertEqual(self.get("/api/admin/client/" + lite.NODE)["name"], lite.NAME)
        self.assertEqual(self.get("/api/metrics")["cpu"], 25.5)

    def test_host_storage_projection(self):
        app.LATEST['disk'].update(
            scope="host", available=9400, usable=9900, reserved=100,
            percent=100 * 500 / 9900, volumes=[{"mountpoint": "/private-fixture"}],
        )
        self.assertEqual(self.get("/api/metrics")["disk"]["volumes"][0]["mountpoint"],
                         "/private-fixture")
        for route in ("/", "/api/nodes", "/api/clients", "/api/records/load",
                      "/api/recent/" + lite.NODE):
            self.assertNotIn(b"private-fixture", self.request(route, AUTH)[1])
        node = self.get("/api/nodes")["data"][0]
        latest = self.call("common:getNodesLatestStatus", uuid=lite.NODE)
        for row in (node, latest):
            self.assertEqual(row["disk_scope"], "host")
            self.assertEqual(row["disk_used"], 500)
            self.assertEqual(row["disk_reserved"], 100)
            self.assertEqual(row["disk_available"], 9400)
        self.assertEqual(latest["disk"], 500)
        fields = ["disk." + k for k in ("used", "total", "available", "reserved", "usable", "percent")]
        series = self.call("public:queryMetrics", metric_keys=fields)["series"]
        self.assertEqual([r["points"][0]["value"] for r in series],
                         [500, 10000, 9400, 100, 9900, 100 * 500 / 9900])
        self.assertEqual(series[-1]["unit"], "%")
        live = self.websocket("/api/clients", "get")["data"]["data"][lite.NODE]
        self.assertNotIn("volumes", live["disk"])
        self.assertEqual(live["disk"]["reserved"], 100)

    def test_rpc_and_history(self):
        stats = self.call("public:getPingMetricStats", task_id=1)["stats"][0]
        self.assertEqual((stats["loss"], stats["p50"], stats["p99"]), (25, 20, 30))
        result = self.call("public:queryMetrics", metric_keys=["net.in.rate", "ping.loss"],
                           max_points=1, task_id=1)
        speed, loss = result["series"]
        self.assertEqual(speed["unit"], "bytes/s")
        self.assertEqual(loss["points"][0]["value"], 25)
        self.assertEqual(self.get("/api/records/ping?task_id=1")["data"]["count"], 4)
        notice = dict(jsonrpc="2.0", method="common:getMe")
        self.assertEqual(self.request("/api/rpc2", AUTH, json.dumps(notice)), (204, b""))
        batch = [notice, dict(notice, id=1), dict(notice, id=2, method="unsupported")]
        status, body = self.request("/api/rpc2", AUTH, json.dumps(batch))
        self.assertEqual(status, 200)
        first, second = json.loads(body)
        self.assertEqual(first["result"]["uuid"], lite.ME["uuid"])
        self.assertEqual(second["error"]["code"], -32601)
        for invalid, code in (("{", -32700), ("[]", -32600), (json.dumps(batch * 6), -32600)):
            body = self.request("/api/rpc2", AUTH, invalid)[1]
            self.assertEqual(json.loads(body)["error"]["code"], code)

    def test_disabled_ping(self):
        with patch.object(app, "PING_ENABLED", False):
            app.history.return_value = dict(enabled=False, series={})
            self.assertIn(b'id="quality" hidden', self.request("/")[1])
            self.assertEqual(self.request("/latency.svg")[0], 404)
            self.assertEqual(self.get("/api/task/ping")["data"], [])
            self.assertEqual(self.get("/api/ping")["enabled"], False)
            self.assertEqual(self.call("public:getPingMetricStats")["stats"], [])
            self.assertEqual(self.call("public:queryMetrics", metric_key="ping.loss")["series"], [])
            self.assertEqual(self.get("/api/records/ping")["data"]["count"], 0)

    def websocket(self, path, message):
        with socket.create_connection(self.server.server_address, timeout=5) as sock:
            key = base64.b64encode(os.urandom(16)).decode()
            sock.sendall((
                f"GET {path} HTTP/1.1\r\nHost: localhost\r\nAuthorization: Bearer {KEY}\r\n"
                f"Connection: Upgrade\r\nUpgrade: websocket\r\nSec-WebSocket-Key: {key}\r\n"
                "Sec-WebSocket-Version: 13\r\n\r\n"
            ).encode())
            with sock.makefile("rb") as stream:
                self.assertIn(b" 101 ", stream.readline())
                while stream.readline() not in (b"", b"\r\n"):
                    pass
                payload = message.encode()
                self.assertLess(len(payload), 126)
                mask = os.urandom(4)
                masked = bytes(c ^ mask[i % 4] for i, c in enumerate(payload))
                sock.sendall(bytes([129, 128 | len(payload)]) + mask + masked)
                opcode, size = stream.read(2)
                self.assertEqual(opcode, 129)
                if size == 126:
                    size = struct.unpack("!H", stream.read(2))[0]
                return json.loads(stream.read(size))

    def test_websocket(self):
        live = self.websocket("/api/clients", "get " + lite.NODE)
        self.assertIn(lite.NODE, live["data"]["data"])
        rpc = self.websocket("/api/rpc2", '{"jsonrpc":"2.0","id":1,"method":"common:getNodes"}')
        self.assertEqual(rpc["result"][0]["uuid"], lite.NODE)
