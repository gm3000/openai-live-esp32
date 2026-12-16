import json
import socket
import sys
import threading
import time

import pytest
import lan
from host import Tools, SINK, native, offer
from robot import Robot, expression
from test_host import nested

ARGS = dict(emotion='Happy', gesture='nod', intensity=.8, duration_ms=4000)


def test_terminal_offer():
    lib = native()
    cb = SINK(lambda *_: None)
    try:
        data = offer(lib, cb, '127.0.0.1', True)
        assert b'set_expression' in data and b'gpt-live-1.1' in data
        assert b'No physical robot' not in data
    finally:
        lib.sc_free()


@pytest.mark.parametrize('bad', [dict(intensity=True), dict(duration_ms=9000),
                       dict(gesture='look_at'), dict(emotion='unknown'), dict(yaw=90)])
def test_invalid(bad):
    assert expression({**ARGS, **bad}) is None


def test_caption_utf8_and_tool():
    a,b = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
    with a,b:
        b.settimeout(1)
        device = Robot(a)
        device.caption('session.output_transcript.delta', '你好😀'*100, 2.5)
        frames = [b.recv(961) for _ in range(2)]
        assert all(len(f)==960 and f[0:5]==b'A'+(2500).to_bytes(4,'big') for f in frames)
        assert ''.join(f[5:].rstrip(b'\0').decode() for f in frames) == '你好😀'*100
        tools = Tools(device)
        tools.receive(nested('created', response={'id':'r'}))
        item = dict(type='function_call', name='set_expression', arguments=json.dumps(ARGS), call_id='id')
        tools.receive(nested('output_item.done', item=item))
        assert not tools.receive(nested('completed', response={'id':'r'}))
        req = b.recv(961)
        assert req[:1] == b'E' and json.loads(req[5:].rstrip(b'\0')) == ARGS
        b.send(b'R'+bytes(959))
        assert not tools.poll()
        b.send((b'R'+req[1:5]+b'actions_disabled').ljust(960,b'\0'))
        assert json.loads(tools.poll()[0])['output']=='actions_disabled'
        assert not tools.poll()


def test_encrypted_control_and_stop():
    secret = bytes(range(32))
    client, server = [lan.Channel(secret, secret, side) for side in (False,True)]
    a,b = socket.socketpair()
    with a,b:
        peer = lan.Stream(a)
        cmd = [sys.executable, '-c', """
import os,socket,sys
s=socket.socket(fileno=int(sys.argv[-1]))
os.write(1,bytes(960))
s.send(b'E'+bytes(959))
s.settimeout(2)
if s.recv(960)==b'R'+bytes(959):
    os.write(1,b'x'*960)
os.read(0,1)
"""]
        thread = threading.Thread(target=lan.call, args=(lan.Stream(b),server,cmd))
        thread.start()
        deadline = time.monotonic()+3
        replied = False
        while time.monotonic()<deadline:
            kind,data = client.unpack(peer.recv(2))
            if kind==lan.EVENT:
                assert data==b'E'+bytes(959)
                peer.send(client.pack(lan.EVENT,b'R'+bytes(959)))
            if data==b'x'*960:
                replied = True
                break
        peer.send(client.pack(lan.STOP))
        thread.join(2)
        assert replied and not thread.is_alive()
    client.close()
    server.close()


def test_old_device_cannot_start_call():
    secret = bytes(range(32))
    pairing = lan.Pairing(secret)
    hello = lan.sign(secret,b'H'+bytes(16))
    answer = pairing.receive(hello, 'device', 0)
    client = lan.Channel(secret, answer[1:33], False)
    assert pairing.receive(client.pack(lan.LEGACY_JOIN), 'device', 1) is None
    client.close()
    pairing.pending[-1].close()
