"""Offline regression tests. All files live in private temporary directories."""

import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import app


class MonitorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        settings = patch.multiple(
            app,
            PROC=self.root,
            SYS=self.root,
            DB=self.root / "ping.db",
            TRAFFIC_DB=self.root / "traffic.db",
            IFACE="eth0",
            DISKS=set(),
            PING_ENABLED=True,
        )
        settings.start()
        self.addCleanup(settings.stop)

    def test_lowest_metric_active_default_route(self):
        route = self.root / "route"
        route.write_text(
            "Iface Destination Gateway Flags RefCnt Use Metric Mask\n"
            "eth1 00000000 00000000 0003 0 0 90 00000000\n"
            "ignored 00000000 00000000 0000 0 0 1 00000000\n"
            "other 00000000 00000000 0003 0 0 2 00FFFFFF\n"
            "eth0 00000000 00000000 0003 0 0 30 00000000\n"
        )
        self.assertEqual(app.choose_interface(route), "eth0")

    def test_no_default_route(self):
        route = self.root / "route"
        self.assertEqual(app.choose_interface(route), "")
        route.write_text("header\ntruncated\nlo 00000000 0 0001 0 0 0 00000000\n")
        self.assertEqual(app.choose_interface(route), "")

    def test_disk_selection_excludes_partitions_by_default(self):
        row = "8 0 {} 7 0 10 0 8 0 15 0 0 12 0\n"
        (self.root / "diskstats").write_text(
            "blank\n" + row.format("sda") + row.format("sda1")
        )
        self.assertEqual(app.disk_raw(), {"sda": (5120, 7680, 7, 8, 12)})
        with patch.object(app, "DISKS", {"sda1"}):
            self.assertEqual(list(app.disk_raw()), ["sda1"])

    def test_rates_ignore_missing_samples_and_counter_resets(self):
        self.assertEqual(app.delta([10, 8], [6, 2], 2), [2, 3])
        self.assertIsNone(app.delta([1], [2], 1))
        self.assertIsNone(app.delta(None, [1], 2))

    def test_memory_uses_available(self):
        (self.root / "meminfo").write_text(
            "MemTotal: 100 kB\nMemFree: 8 kB\nMemAvailable: 60 kB\n"
        )
        self.assertEqual(app.mem()["used"], 40 * 1024)
        self.assertEqual(app.mem()["percent"], 40)

    def test_temperature_excludes_disk_sensors(self):
        hw = self.root / "class/hwmon/hwmon0"
        hw.mkdir(parents=True)
        (hw / "temp1_input").write_text("46000")
        (hw / "name").write_text("nvme")
        self.assertIsNone(app.hardware()["cpu_temp_c"])
        (hw / "name").write_text("coretemp")
        self.assertEqual(app.hardware()["cpu_temp_c"], 46)

    def test_history_retention_and_packet_loss(self):
        app.init_db()
        now = int(time.time())
        target = app.TARGETS[0]
        with app.db() as conn:
            conn.executemany(
                "INSERT INTO ping VALUES(?,?,?)",
                [
                    (now - 90000, target, 1.0),
                    (now - 30, target, 2.5),
                    (now, target, None),
                ],
            )
        app.init_db()
        self.assertEqual(
            app.history()["series"][target], [[now - 30, 2.5], [now, None]]
        )
        with app.db() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM ping").fetchone()[0], 2)

    def test_disabled_ping_reads_no_database(self):
        with patch.object(app, "PING_ENABLED", False):
            self.assertEqual(app.history(), {"enabled": False, "series": {}})
            self.assertFalse(app.DB.exists())

    def test_traffic_counters_survive_interface_reset_but_not_reboot(self):
        index = self.root / "class/net/eth0/ifindex"
        index.parent.mkdir(parents=True)
        index.write_text("2")
        real_read = Path.read_text
        boot = "test-boot"

        def read(path):
            if path.name == "boot_id":
                return boot
            return real_read(path)

        with patch.object(Path, "read_text", read):
            self.assertEqual(app.boot_traffic((100, 40)), (100, 40))
            self.assertEqual(app.boot_traffic((130, 50)), (130, 50))
            index.write_text("3")
            self.assertEqual(app.boot_traffic((1, 4)), (131, 54))
            boot = "new-boot"
            self.assertEqual(app.boot_traffic((3, 6)), (3, 6))


if __name__ == "__main__":
    unittest.main()
