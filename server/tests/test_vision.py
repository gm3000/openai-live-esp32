import json
import socket
import struct
import threading

import pytest

import vision
from host import Tools
from robot import Robot
from test_host import nested


def packets(image, key=b'abcd'):
    return [(b'V'+key+bytes([i])+image[j:j+954]).ljust(960, b'\0')
            for i, j in enumerate(range(0,len(image),954))]


def test_mac_blank():
    assert vision.detect(bytes(19200)) == (0,0,0)
    assert vision.detect(bytes(19199))[0] == -1


@pytest.mark.parametrize('point,expected', [
    ((1,319,239),(1,319,239)), ((0,10,20),(0,0,0)), ((2,90,50),(2,0,0)),
    ((1,320,100),(255,0,0)), ((-1,0,0),(255,0,0))])
def test_frame(point,expected):
    frame = bytes(range(256))*75
    def detector(data):
        assert data == frame
        return point
    t = vision.Tracker(detector)
    try:
        for packet in packets(frame):
            t.feed(packet, 1)
        t.work[2].result(timeout=1)
        reply = t.poll(1.2)
        assert struct.unpack('!c4sBHH',reply[:10]) == (b'G',b'abcd',*expected)
        assert not any(reply[10:])
        assert t.poll(1.3) is None
    finally:
        t.close()


def test_no_mixed_or_partial_frames():
    t = vision.Tracker()
    data = packets(bytes(19200))
    try:
        for packet in data[:5]+data[6:]:
            t.feed(packet, 0)
        for packet in data[:10]+packets(bytes(19200), b'next')[10:]:
            t.feed(packet, .1)
        assert not t.frames and not t.image
        t.feed(data[0], 1)
        t.poll(1.6)
        assert not t.image
    finally:
        t.close()


def test_slow_detector_no_backlog_or_stale_result():
    gate = threading.Event()
    t = vision.Tracker(lambda _: (int(gate.wait(1)),20,20))
    try:
        for i in range(5):
            for packet in packets(bytes(19200)):
                t.feed(packet, i*.1)
            assert t.poll(i*.1) is None
        assert t.frames == 1
        gate.set()
        t.work[2].result(timeout=1)
        assert t.poll(.5) is None and t.expired == 1
    finally:
        gate.set()
        t.close()


@pytest.mark.parametrize('enabled',[True,False,1,'true'])
def test_tracking_tool(enabled):
    a,b = socket.socketpair(socket.AF_UNIX,socket.SOCK_DGRAM)
    with a,b:
        b.settimeout(.3)
        tools = Tools(Robot(a))
        tools.receive(nested('created',response={'id':'r'}))
        args = dict(enabled=enabled)
        item = dict(type='function_call', name='set_tracking', arguments=json.dumps(args), call_id='t')
        tools.receive(nested('output_item.done',item=item))
        out = tools.receive(nested('completed',response={'id':'r'}))
        if type(enabled) is not bool:
            assert 'Invalid' in json.loads(out[0])['output']
            return
        assert not out
        req = b.recv(961)
        assert req[:1] == b'T' and json.loads(req[5:].rstrip(b'\0')) == args
        b.send((b'R'+req[1:5]+b'ok').ljust(960,b'\0'))
        assert json.loads(tools.poll()[0])['output']=='ok'


def test_windowed_slow_jpeg_and_late_fragment(monkeypatch):
    image = b'x'*1400
    monkeypatch.setattr(vision, 'decode_jpeg', lambda data: data)
    t=vision.Tracker(lambda data: (1,11,12))
    t.windowed=True
    def packet(i):
        return (b'Jabcd'+bytes([i])+len(image).to_bytes(2,'big')+
                image[i*952:(i+1)*952]).ljust(960,b'\0')
    try:
        t.feed(packet(0),0)
        t.poll(.51)
        t.feed(packet(1),.678)
        t.work[2].result(timeout=1)
        assert t.poll(.74)[:6]==b'Gabcd\x01'
        t.feed(packet(0),1)
        t.feed(packet(1),2.25)
        assert not t.work and not t.image
    finally:
        t.close()


def test_windowed_detector_keeps_only_latest_pending_frame():
    gate=threading.Event()
    t=vision.Tracker(lambda data: (int(gate.wait(2)),data[0],1))
    t.windowed=True
    try:
        for i in range(3):
            for packet in packets(bytes([i])*19200,bytes([i])*4):
                t.feed(packet,i*.2)
        assert t.frames==1 and t.expired==1
        gate.set()
        t.work[2].result(timeout=1)
        assert t.poll(.7)[1:5]==bytes(4)
        t.work[2].result(timeout=1)
        assert t.poll(.8)[1:8]==bytes([2]*4+[1,0,2])
        assert t.frames==2 and not t.work and not t.pending
    finally:
        gate.set()
        t.close()
