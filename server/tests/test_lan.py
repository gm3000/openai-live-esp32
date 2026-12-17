import ctypes as C
import os
import socket
import sys
import threading
import time

import pytest

import lan

SECRET = os.urandom(32)
ADDR = ('127.0.0.1', 45153)


def test_mac_matches_device():
    message = os.urandom(33)
    digest = C.create_string_buffer(32)
    lan.LIB.sc_mac.argtypes = [C.c_char_p, C.c_char_p, C.c_size_t, C.c_char_p]
    assert lan.LIB.sc_mac(SECRET, message, len(message), digest) == 0
    assert lan.sign(SECRET, message)[-32:] == digest.raw


@pytest.fixture
def peers():
    nonces = os.urandom(32)
    a = lan.Channel(SECRET, nonces, False)
    b = lan.Channel(SECRET, nonces, True)
    yield a, b
    a.close()
    b.close()


def test_duplex(peers):
    a, b = peers
    for kind in [lan.JOIN, lan.WAIT, lan.READY, lan.PING, lan.STOP]:
        assert b.unpack(a.pack(kind)) == (kind, b'')
    pcm = os.urandom(lan.FRAME)
    for source, dest in ((a,b),(b,a)):
        packet = source.pack(lan.PCM, pcm)
        assert pcm not in packet and len(packet) == lan.MAX
        assert not source.unpack(packet)
        assert dest.unpack(packet) == (lan.PCM, pcm)
        assert not dest.unpack(packet)


def test_auth_before_sequence(peers):
    a, b = peers
    packet = a.pack(lan.PCM, os.urandom(lan.FRAME))
    for index in (0, 1, 5, 702, -1):
        corrupt = bytearray(packet)
        corrupt[index] ^= 1
        assert not b.unpack(bytes(corrupt))
    for bad in (b'', packet[:-1], packet+b'x', b'\x06'*21):
        assert not b.unpack(bad)
    assert b.unpack(packet)
    for kind, data in ((lan.PCM,b''),(lan.STOP,b'1'),(0,b'')):
        with pytest.raises(ValueError):
            a.pack(kind,data)


def test_no_replay_across_sessions():
    pairing = lan.Pairing(SECRET)
    nonce = os.urandom(16)
    assert not pairing.receive(lan.sign(os.urandom(32),b'H'+nonce), ADDR, 0)
    hello = lan.sign(SECRET,b'H'+nonce)
    answer = pairing.receive(hello, ADDR, 0)
    assert pairing.receive(hello, ADDR, 1) == answer
    client = lan.Channel(SECRET, answer[1:33], False)
    join = client.pack(lan.JOIN)
    assert not pairing.receive(join, ('127.0.0.1', 42), 1)
    ch = pairing.receive(join, ADDR, 2)
    assert isinstance(ch, lan.Channel)
    assert not pairing.receive(join, ADDR, 3)
    assert pairing.receive(hello, ADDR, 4) != answer
    assert not pairing.receive(join, ADDR, 5)
    assert not pairing.receive(join, ADDR, 12)
    assert pairing.pending is None
    client.close()
    ch.close()


def test_stop_and_pcm(peers):
    client, server = peers
    a, b = socket.socketpair()
    with a,b:
        conn, device = lan.Stream(a),lan.Stream(b)
        cmd = [sys.executable,'-c',
               'import os; os.write(1, bytes(960)); os.write(1,os.read(0,960))\n'
               'while os.read(0,960): pass']
        thread = threading.Thread(target=lan.call, args=(conn,server,cmd))
        thread.start()
        data = os.urandom(lan.FRAME)
        deadline = time.monotonic()+2
        while time.monotonic() < deadline:
            kind, body = client.unpack(device.recv(2))
            if kind == lan.READY:
                device.send(client.pack(lan.PCM, data))
            if body == data:
                break
        assert body == data
        device.send(client.pack(lan.STOP))
        assert client.unpack(device.recv(2))[0] == lan.STOP
        thread.join(2)
        assert not thread.is_alive()


def test_fragmented_and_coalesced(peers):
    a, b = socket.socketpair()
    with a,b:
        stream = lan.Stream(b)
        record = peers[0].pack(lan.PCM, os.urandom(lan.FRAME))
        a.sendall(record[:55])
        assert stream.recv(.002) is None
        stop = peers[0].pack(lan.STOP)
        a.sendall(record[55:]+stop)
        assert stream.recv(.1) == record
        assert stream.recv(.1) == stop


def test_hangup_during_reserve_does_not_flush_speech(peers):
    client,server = peers
    a,b = socket.socketpair()
    with a,b:
        conn,device = lan.Stream(a),lan.Stream(b)
        cmd = [sys.executable,'-c','import os; os.write(1,b"x"*9600); os.read(0,1)']
        t = threading.Thread(target=lan.call,args=(conn,server,cmd))
        t.start()
        while client.unpack(device.recv(2))[0] != lan.READY:
            pass
        device.send(client.pack(lan.STOP))
        assert client.unpack(device.recv(.45))[0] == lan.STOP
        t.join(2)
        assert not t.is_alive()


def test_local_vision_is_separate():
    pairing = lan.Pairing(SECRET)
    hello = lan.sign(SECRET, b'H'+os.urandom(16))
    response = pairing.receive(hello, ADDR, 0)
    client = lan.Channel(SECRET, response[1:33], False)
    channel = pairing.receive(client.pack(lan.LOCAL_VISION), ADDR, 1)
    assert channel and pairing.vision_only and pairing.local_vision
    assert not pairing.signal_only and not pairing.metrics_only
    client.close()
    channel.close()
