"""One-shot downlink probe. Parse only Ethernet/IP/UDP/RTP headers in memory."""
import collections
import json
import os
from pathlib import Path
import signal
import socket
import struct
import subprocess
import sys
import time

FILTER = ('ip and ip[0] = 0x45 and dst host 192.168.0.231 and udp and '
          'udp[8] & 0xc0 = 0x80 and udp[9] & 0x7f = 111')
OUTPUT = Path('rtp-summary.json')


class Window:
    def __init__(self):
        self.seen = set()
        self.high = self.first = self.last = None
        self.duplicates = self.reordered = self.worst = 0
        self.seconds = collections.Counter()

    def add(self, at, seq):
        if self.high is None:
            self.high = seq
            self.first = self.last = at
        diff = (seq - self.high + 32768) % 65536 - 32768
        extended = self.high + diff
        if extended in self.seen:
            self.duplicates += 1
            return
        self.reordered += int(diff < 0)
        self.high = max(self.high, extended)
        self.seen.add(extended)
        self.worst = max(self.worst, at - self.last)
        self.seconds[int(at)] += 1
        self.last = at

    def report(self):
        if not self.seen:
            return {}
        span = self.high - min(self.seen) + 1
        return dict(unique=len(self.seen), missing=span-len(self.seen),
                    loss_pct=round(100*(1-len(self.seen)/span), 2),
                    duplicates=self.duplicates, reordered=self.reordered,
                    first=round(self.first,3), last=round(self.last,3),
                    max_gap_ms=round(1000*self.worst), per_second=self.seconds)


def read_headers(stream, emit):
    magic = stream.read(4)
    order = {b'\xd4\xc3\xb2\xa1':'<', b'\xa1\xb2\xc3\xd4':'>'}[magic]
    *_, snap, link = struct.unpack(order+'HHIIII',stream.read(20))
    if link != 1 or snap != 54:
        raise ValueError('Expected Ethernet with 54-byte snapshot')
    windows = {}
    while True:
        head = stream.read(16)
        if not head:
            return
        sec, usec, size, _ = struct.unpack(order+'IIII',head)
        if size > snap:
            raise ValueError('Oversized snapshot')
        packet = stream.read(size)
        if (len(packet) != 54 or packet[12:15] != b'\x08\x00\x45' or packet[23] != 17
                or packet[30:34] != socket.inet_aton('192.168.0.231')
                or packet[42] >> 6 != 2 or packet[43] & 127 != 111):
            continue
        source = packet[50:54]
        if source not in windows:
            windows[source] = Window()
        windows[source].add(sec+usec/1e6, int.from_bytes(packet[44:46],'big'))
        emit([w.report() for w in windows.values()])


def main():
    if os.geteuid() == 0:
        sys.exit('Run as your normal account.')
    os.umask(0o077)
    def save(state, reports):
        tmp = OUTPUT.with_suffix('.tmp')
        tmp.write_text(json.dumps(dict(state=state, updated=time.time(), streams=reports)))
        tmp.replace(OUTPUT)
    save('starting', [])
    import pwd
    cmd = ['sudo', '/usr/sbin/tcpdump', '-i', 'en0', '-p', '-n', '-Z', pwd.getpwuid(os.getuid()).pw_name,
           '-y', 'EN10MB', '-s', '54', '-U', '-c', '600', '-w', '-', FILTER]
    reports = []
    def update(stats):
        reports[:] = stats
        if sum(w['unique']+w['duplicates'] for w in reports) % 50 == 0:
            save('receiving',reports)
    def timeout(*_):
        raise TimeoutError('Probe deadline')
    signal.signal(signal.SIGALRM, timeout)
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    try:
        signal.alarm(180)
        time.sleep(1)
        if proc.poll() is not None:
            raise RuntimeError('tcpdump failed to start')
        save('waiting', [])
        print('等待音频包头，看到 listening on en0 后请回复已就绪。按 Ctrl+C 可停止。', flush=True)
        read_headers(proc.stdout, update)
        rc = proc.wait(timeout=4)
        save('done' if not rc else 'error',reports)
        print('采集结束', [(w['unique'],w['missing']) for w in reports])
    except (KeyboardInterrupt, TimeoutError):
        save('stopped',reports)
        print('已停止。如终端仍在采集，请按 Ctrl+C。')
    finally:
        signal.alarm(0)
        proc.stdout.close()
        if proc.poll() is None:
            try:
                proc.send_signal(signal.SIGINT)
            except PermissionError:
                pass


if __name__ == '__main__':
    main()
