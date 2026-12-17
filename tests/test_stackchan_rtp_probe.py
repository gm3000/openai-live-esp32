"""Synthetic packet headers only. No network access required."""
import io
import socket
import struct
import unittest
from tools.stackchan_rtp_probe import read_headers


def capture(order, headers):
    wire = struct.pack(order+'IHHIIII', 0xa1b2c3d4, 2, 4, 0, 0, 54, 1)
    for i, (seq, dest, payload, source) in enumerate(headers):
        p = bytearray(54)
        p[12:15] = b'\x08\x00\x45'
        p[23] = 17
        p[30:34] = socket.inet_aton(dest)
        p[42:54] = struct.pack('!BBHII', 128, payload, seq, 960*i, source)
        wire += struct.pack(order+'IIII', 10, 20000*i, 54, 160)+p
    return io.BytesIO(wire)


class ProbeTest(unittest.TestCase):
    def test_wrap_reorder_duplicates_and_gaps(self):
        headers = [(s, '192.168.0.231', 239, 9) for s in [65534,0,65535,0,2]]
        for order in '<>':
            reports = []
            read_headers(capture(order, headers), reports.append)
            window, = reports[-1]
            self.assertEqual(window['unique'], 4)
            self.assertEqual(window['missing'], 1)
            self.assertEqual(window['reordered'], 1)
            self.assertEqual(window['duplicates'], 1)
            self.assertEqual(window['loss_pct'], 20.0)

    def test_separate_streams_and_ignore_other_traffic(self):
        headers = [(1, '192.168.0.231', 111, 8), (2, '192.168.0.232', 111, 8),
                   (3, '192.168.0.231', 112, 8), (4, '192.168.0.231', 111, 9)]
        reports = []
        read_headers(capture('<', headers), reports.append)
        self.assertEqual([s['unique'] for s in reports[-1]], [1,1])
        self.assertEqual([s['missing'] for s in reports[-1]], [0,0])
