"""Linux mount and capacity tests using local fixtures only."""

import json
import os
from pathlib import Path
import socket
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from monitor_api import storage


ROOT = '22 1 8:1 / / rw,relatime - ext4 /dev/sda1 rw'
USB = r'38 1 8:17 / /media/USB\040Disk rw - ext4 /dev/sdb1 rw'


def volume(path, dev, source, filesystem):
    if path == '/removed':
        raise FileNotFoundError()
    totals = storage.capacity(100, 45, 45) if path == '/' else storage.capacity(300, 30, 270)
    return dict(totals, mountpoint=path, device=Path(source).name,
                filesystem=filesystem, usb=dev == '8:17')


class StorageTests(unittest.TestCase):
    def test_filters_and_escaped_names(self):
        ignored = [
            'malformed', ROOT.replace('/ / ', '/ /boot '),
            ROOT.replace('/ / ', '/ /boot/efi '), ROOT.replace('/ / ', '/ /efi '),
            ROOT.replace('rw,', 'ro,'), ROOT.replace('ext4', 'squashfs'),
            '36 1 0:5 / /backup rw - nfs host:/backup rw',
            '37 1 0:7 / /run rw - tmpfs tmpfs rw',
        ]
        self.assertEqual(list(storage.mounts(ignored + [USB])),
                         [('/media/USB Disk', '8:17', '/dev/sdb1', 'ext4')])

    @patch.object(storage, 'sample_volume', side_effect=volume)
    def test_combines_bytes_not_percentages(self, sample):
        duplicate = ROOT.replace('/ / ', '/ /bind ')
        removed = '23 1 8:33 / /removed rw - ext4 /dev/sdc1 rw'
        disk = storage.collect([duplicate, removed, USB, ROOT, USB])
        self.assertEqual(sample.call_count, 3)
        self.assertEqual(disk['volumes'][0]['mountpoint'], '/')
        self.assertTrue(disk['volumes'][1]['usb'])
        self.assertEqual(storage.summary(disk), {
            'total': 400, 'used': 75, 'available': 315, 'reserved': 10,
            'usable': 390, 'percent': 100 * 75 / 390, 'scope': 'host',
        })
        with self.assertRaises(OSError):
            storage.collect([USB])

    def test_shared_btrfs_pool(self):
        with patch.object(storage, 'sample_volume', side_effect=volume):
            disk = storage.collect([
                '1 0 0:22 /@ / rw - btrfs /dev/vda2 rw',
                '2 0 0:30 /@home /home rw - btrfs /dev/vda2 rw',
            ])
        self.assertEqual(len(disk['volumes']), 1)
        self.assertEqual(disk['total'], 100)

    def test_device_check_and_open_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            actual = os.stat(directory).st_dev
            dev = f'{os.major(actual)}:{os.minor(actual)}'
            with patch.object(Path, 'resolve', return_value=Path('/sys/devices/usb1/block/sdb/sdb1')):
                with patch.object(storage.stat, 'S_ISBLK', return_value=True):
                    result = storage.sample_volume(directory, dev, directory, 'ext4')
                self.assertTrue(result['usb'])
                self.assertGreater(result['total'], 0)
                self.assertIsNone(storage.sample_volume(directory, '777:777', '/dev/missing', 'ext4'))
            with patch.object(Path, 'resolve', return_value=Path('/sys/devices/virtual/block/loop1')):
                self.assertIsNone(storage.sample_volume(directory, '7:1', '/dev/loop1', 'ext4'))

    def test_reserved_and_zero_space(self):
        v = SimpleNamespace(f_blocks=100, f_bfree=25, f_bavail=10, f_frsize=0, f_bsize=4096)
        disk = storage.space_from_stat(v)
        self.assertEqual(disk['reserved'], 15 * 4096)
        self.assertEqual(disk['usable'], 85 * 4096)
        self.assertAlmostEqual(disk['percent'], 100 * 75 / 85)
        self.assertEqual(storage.capacity(0, 0, 0)['percent'], 0)

    def test_socket_loss_and_recovery(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'storage.sock'
            probe = storage.DiskProbe(path)
            with self.assertLogs(level='WARNING'):
                self.assertEqual(probe(directory)['scope'], 'system_only')
            with patch.object(storage, 'sample_volume', side_effect=volume):
                expected = storage.collect([ROOT, USB])
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
                server.bind(str(path))
                server.listen()
                server.settimeout(3)

                def reply():
                    for payload in (b'{', b'{}', b'{"scope":"host","volumes":[{}]}',
                                    json.dumps(expected).encode()):
                        conn, _ = server.accept()
                        with conn:
                            conn.sendall(payload)

                worker = threading.Thread(target=reply, daemon=True)
                worker.start()
                for _ in range(3):
                    self.assertEqual(probe(directory)['scope'], 'system_only')
                with self.assertLogs(level='INFO'):
                    self.assertEqual(probe(directory), expected)
                worker.join(3)
                self.assertFalse(worker.is_alive())
            with self.assertLogs(level='WARNING'):
                self.assertEqual(probe(directory)['volumes'], [])
