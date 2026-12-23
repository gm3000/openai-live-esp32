"""Local IPC with the optional TURN service. No TURN secret is stored on disk."""
import ipaddress
import json
from pathlib import Path
import secrets
import socket
import time


def control(**command):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as ctl:
        ctl.settimeout(1.5)
        ctl.connect(str(Path.home()/'.local/share/stackchan-mobile/turn.sock'))
        ctl.sendall(json.dumps(command).encode()+b'\n')
        with ctl.makefile("rb") as reply:
            if reply.readline(16) != b'true\n':
                raise RuntimeError("TURN request denied")


def endpoints(answer):
    # Only the SDP returned over the authenticated upstream connection is used.
    peers = set()
    for line in answer.splitlines():
        fields = line.split()
        if (line.startswith('a=candidate:') and len(fields)>=8 and fields[2].lower()=='udp'
                and fields[6]=='typ'):
            try:
                ip = ipaddress.IPv4Address(fields[4])
                port = int(fields[5])
            except ValueError:
                continue
            if ip.is_global and not ip.is_multicast and 0<port<=65535:
                peers.add(f'{ip}:{port}')
    if not peers or len(peers)>32:
        raise RuntimeError('No suitable Live UDP address')
    return sorted(peers)


class Grants:
    """Methods used under the mobile server's session lock."""
    def __init__(self):
        self.pending = {}

    def issue(self, device, source, host):
        now = time.monotonic()
        self.pending = {k:v for k,v in self.pending.items() if v[2]>now}
        user, password = secrets.token_hex(16), secrets.token_urlsafe(32)
        control(op='issue', user=user, password=password, source=source)
        self.pending[user] = (device,source,now+90)
        return dict(urls=f'turn:{host}:3478?transport=udp',username=user,credential=password)

    def consume(self, user, device, source):
        row = self.pending.get(user)
        if not row or row[:2]!=(device,source) or row[2]<=time.monotonic():
            return False
        del self.pending[user]
        return True


def close(session):
    if session and session[3]:
        try:
            control(op='drop', user=session[3])
        except (OSError,RuntimeError):
            pass  # Relay restart also drops all allocations.
