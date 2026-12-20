import socket
import struct
import subprocess
import threading
import zlib
import pytest

import lan
import metrics
import vision


def fixture(tmp_path, width=320):
    def chunk(tag, payload):
        return struct.pack('>I', len(payload))+tag+payload+struct.pack('>I', zlib.crc32(tag+payload))
    image = b''.join(b'\0'+bytes([y])*width for y in range(240))
    png = (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR', struct.pack('>IIBBBBB',width,240,8,0,0,0,0))
           +chunk(b'IDAT',zlib.compress(image))+chunk(b'IEND',b''))
    path = tmp_path/'test.png'
    path.write_bytes(png)
    out = tmp_path/'test.jpg'
    subprocess.run(['sips','-s','format','jpeg',str(path),'--out',str(out)],check=True)
    return out.read_bytes()


def packets(data):
    return [(b'Jabcd'+bytes([i])+len(data).to_bytes(2,'big')+data[j:j+952]).ljust(960,b'\0')
            for i,j in enumerate(range(0,len(data),952))]


def test_qvga(tmp_path):
    data = fixture(tmp_path)
    image = vision.decode_jpeg(data)
    assert len(image) == 76800 and image[0] < image[-1]
    tracker = vision.Tracker(vision.detect_scene)
    try:
        for packet in packets(data):
            tracker.feed(packet,1)
        tracker.work[2].result(timeout=3)
        assert tracker.poll(1.2)[:6] == b'Gabcd\0'
        assert not vision.analyze(image,'hands')
        assert not vision.analyze(image,'face')
        for packet in packets(fixture(tmp_path,160)):
            tracker.feed(packet,2)
        tracker.pool.submit(lambda: None).result(timeout=2)
        assert tracker.poll(2.1)[5] == 255
    finally:
        tracker.close()


def test_mixed_frames():
    t = vision.Tracker()
    try:
        data = packets(bytes(2000))
        for part in (data[0],data[2],data[1],data[0],packets(bytes(1999))[1],
                     data[0],b'V'+data[1][1:]):
            t.feed(part,1)
        assert not t.frames and not t.image
    finally:
        t.close()


def test_paired_metrics(monkeypatch):
    rows = []
    monkeypatch.setattr(metrics,'record',lambda **fields: rows.append(fields))
    fields = dict(attenuation=73,failures=1,failure_stage=2,frames=7)
    payload = (b'T084'+metrics.FORMAT.pack(*(fields.get(k,0) for k in metrics.FIELDS))).ljust(960,b'\0')
    assert not metrics.receive(payload[:-1]+b'x')
    assert not metrics.receive(b'V'+payload[1:])
    secret = bytes(range(32))
    with socket.socket() as listener:
        listener.bind(('127.0.0.1',0))
        listener.listen()
        worker = threading.Thread(target=lan.serve,args=(listener,'127.0.0.1',secret,True),daemon=True)
        worker.start()
        with socket.create_connection(listener.getsockname(),timeout=2) as sock:
            stream = lan.Stream(sock)
            stream.send(lan.sign(secret,b'H'+bytes(16)))
            reply = stream.recv(2)
            channel = lan.Channel(secret,reply[1:33],False)
            try:
                stream.send(channel.pack(lan.METRICS))
                stream.send(channel.pack(lan.EVENT,payload))
            finally:
                channel.close()
        worker.join(2)
    assert len(rows)==1 and rows[0]['failure_stage']=='challenge'
    assert rows[0]['rssi']==-73 and rows[0]['frames']==7


def test_recent_rotated(tmp_path):
    import json
    from datetime import datetime
    def put(name,ms,n):
        (tmp_path/name).write_text(json.dumps(dict(time=datetime.now().astimezone().isoformat(),
            event='sample',uptime_ms=ms,frames=n,wire_bytes=n*4905))+'\n')
    put('metrics.jsonl.1',1000,5)
    put('metrics.jsonl',3000,17)
    assert list(metrics.recent(tmp_path,10))[-1]['fps']==6
    put('metrics.jsonl',200,0)
    assert 'fps' not in list(metrics.recent(tmp_path,10))[-1]


def test_natural_state(monkeypatch):
    from conversation import Conversation
    c = Conversation()
    rows = []
    monkeypatch.setattr(metrics,'record',lambda **fields: rows.append(fields))
    fields = dict(actions=0,mood=3,tracking=1,planned=1,displayed=1,movements=0)

    def sample():
        return (b'T093'+metrics.NATURAL_FORMAT.pack(*(fields.get(k,0) for k in metrics.NATURAL))).ljust(960,b'\0')

    assert len(metrics.NATURAL)==44
    assert metrics.receive(sample(), c)
    assert rows[0]['displayed']==1
    assert c.snapshot(2)['robot']==dict(actions=0,mood=3,tracking=1,speaking=0)
    assert '动作关' in c.annotate(2,2.1,('smile',))
    fields['actions']=2
    assert not metrics.receive(sample(), c)
    assert len(rows)==1
    c.activity('session.closed',3)
    assert not c.snapshot(4)['robot']


def test_private_audio_trial_expires_and_is_consumed_once(monkeypatch, tmp_path):
    import os
    monkeypatch.setattr(lan, 'HERE', tmp_path)
    marker = tmp_path / '.audio-trial-once'
    assert not lan.take_audio_trial()
    marker.touch()
    assert lan.take_audio_trial() and not lan.take_audio_trial()
    marker.touch()
    os.utime(marker, (1, 1))
    assert not lan.take_audio_trial() and not marker.exists()


@pytest.mark.parametrize('trial', [False, True])
def test_alpha_vision_text_only_stream(monkeypatch, tmp_path, trial):
    from camera_dashboard import Dashboard
    import sideband
    import time

    dashboard = Dashboard()
    monkeypatch.setattr(lan, 'dashboard', dashboard)
    monkeypatch.setattr(lan, 'HERE', tmp_path)
    monkeypatch.setattr(sideband.Observer, 'run', lambda self: None)
    budget = sideband.Budget(contextual=True, demand_only=True)
    budget.alpha_vision = True
    observer = sideband.Observer('test', budget)
    context = observer.context
    released = []
    budget.attach = lambda sid: observer
    budget.release = released.append
    data = fixture(tmp_path)
    info = dict(tracking=1, peer=1, busy=1)
    payload = (b'T093'+metrics.NATURAL_FORMAT.pack(
        *(info.get(k, 0) for k in metrics.NATURAL))).ljust(960, b'\0')
    secret = bytes(range(32))
    nonces = bytes(32)
    client = lan.Channel(secret, nonces, False)
    server = lan.Channel(secret, nonces, True)
    a, b = socket.socketpair()
    try:
        with a, b:
            worker = threading.Thread(target=lan.track_only,
                                      args=(lan.Stream(b), server, 'test', budget), daemon=True)
            worker.start()
            stream = lan.Stream(a)
            if trial:
                (tmp_path / '.audio-trial-once').touch()
                payload = b'T210' + payload[4:]
                stream.send(client.pack(lan.EVENT, payload))
                assert client.unpack(stream.recv(2)) == (lan.EVENT, b'B770'.ljust(960, b'\0'))
                for _ in range(6):
                    stream.send(client.pack(lan.EVENT, b'D770'.ljust(960, b'\0')))
                assert not dashboard.image('/frame/1')
            stream.send(client.pack(lan.EVENT, payload))
            stream.send(b''.join(client.pack(lan.EVENT,p) for p in packets(data)))
            kind, reply = client.unpack(stream.recv(2))
            assert kind == lan.EVENT and reply[:6] == b'Gabcd\0'
            assert dashboard.snapshot()['mode'] == 'live'
            assert dashboard.image('/frame/1') == data
            assert context.snapshot(time.monotonic())['robot']['tracking'] == 1
            # An upload-authorizing frame is invalid for this session.
            stream.send(client.pack(lan.EVENT,b'K'+packets(data)[0][1:]))
            worker.join(2)
            assert released == [observer] and not worker.is_alive()
            assert dashboard.snapshot()['mode'] == 'off'
            assert not dashboard.image('/frame/1')
    finally:
        server.close()
        client.close()


def test_paired_t206_split_record_slow_frame_and_next_jpeg(tmp_path):
    import time
    data = packets(fixture(tmp_path))
    assert len(data) > 1
    secret = bytes(range(32))
    with socket.socket() as listener:
        listener.bind(('127.0.0.1',0))
        listener.listen()
        worker = threading.Thread(target=lan.serve,args=(listener,'127.0.0.1',secret,True),daemon=True)
        worker.start()
        with socket.create_connection(listener.getsockname(), timeout=3) as sock:
            stream = lan.Stream(sock)
            nonce = bytes(range(16))
            stream.send(lan.sign(secret,b'H'+nonce))
            challenge = stream.recv(2)
            assert lan.valid(secret,challenge,b'A'+nonce,65)
            ch = lan.Channel(secret,challenge[1:33],False)
            try:
                stream.send(ch.pack(lan.LOCAL_VISION))
                stream.send(ch.pack(lan.EVENT,b'T206'.ljust(960,b'\0')))
                first = b''.join(ch.pack(lan.EVENT,p) for p in data)
                second = b''.join(ch.pack(lan.EVENT,b'Jnext'+p[5:]) for p in data)
                split = lan.MAX+93
                stream.send(first[:split])
                time.sleep(.678)
                stream.send(first[split:]+second)
                for key in (b'abcd',b'next'):
                    event,body=ch.unpack(stream.recv(2))
                    assert event==lan.EVENT and body[:6]==b'G'+key+b'\0'
            finally:
                ch.close()
        worker.join(2)
        assert not worker.is_alive()
