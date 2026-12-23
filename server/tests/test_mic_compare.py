import json
import math
import os
import random
import socket
import struct
import threading

import pytest

import lan
import mic_compare as mic


def audio(delay):
    def plane(offset):
        return struct.pack('<480h', *(round(sum(260*math.sin(
            math.tau*k*(i-offset)/512+.37*k*k) for k in range(9,123,3)))
            for i in range(480)))
    return plane(0), plane(delay)


@pytest.mark.parametrize('delay',[-1.5,-.254,.008,.285,1.75])
def test_pooled(delay):
    row = mic.spectrum(*audio(delay))
    assert abs(mic.pooled([row]*10)-delay)<.08


def test_no_evidence():
    assert mic.spectrum(bytes(960),bytes(960)) is None
    a,b = audio(.5)
    assert mic.spectrum(a,a) is None
    assert mic.spectrum(a,b'\xff\x7f'+b[2:]) is None
    assert mic.pooled([mic.spectrum(a,b)]*5) is None
    rng = random.Random(42)
    assert mic.pooled([mic.spectrum(*(struct.pack('<480h',*(
        rng.randint(-500,500) for _ in range(480))) for _ in range(2))) for _ in range(25)]) is None


@pytest.mark.parametrize('case',['full','stop','sequence','incomplete'])
def test_paired_probe(case,capsys):
    secret=os.urandom(32)
    with socket.socket() as listener:
        listener.bind(('127.0.0.1',0))
        listener.listen(1)
        worker=threading.Thread(target=lan.serve,args=(listener,'127.0.0.1',secret,True),daemon=True)
        worker.start()
        with socket.create_connection(listener.getsockname(),timeout=3) as sock:
            stream=lan.Stream(sock)
            sock.settimeout(4)
            nonce=os.urandom(16)
            stream.send(lan.sign(secret,b'H'+nonce))
            challenge=stream.recv(2)
            assert lan.valid(secret,challenge,b'A'+nonce,65)
            ch=lan.Channel(secret,challenge[1:33],False)
            try:
                def send(data):
                    stream.send(ch.pack(lan.EVENT,data))
                stream.send(ch.pack(lan.METRICS))
                send(mic.START)
                assert ch.unpack(stream.recv(2))==(lan.EVENT,mic.READY)
                if case=='full':
                    planes=[(bytes(960),bytes(960)),audio(.008),audio(.285),audio(-.254)]
                    for i in range(1150):
                        t=i*20
                        phase=sum(t>=x for x in mic.STARTS[1:])
                        lag=(32767,8,285,-254)[phase]
                        send(mic.HEADER.pack(b'M105',i,t,lag,333).ljust(960,b'\0'))
                        for plane in planes[phase]:
                            send(plane)
                    send(mic.DONE)
                    assert ch.unpack(stream.recv(4))==(lan.EVENT,mic.ACK)
                elif case=='incomplete':
                    send(mic.DONE)
                elif case=='sequence':
                    send(mic.HEADER.pack(b'M105',7,0,0,1).ljust(960,b'\0'))
                else:
                    send(mic.HEADER.pack(b'M105',0,0,0,1).ljust(960,b'\0'))
                    send(bytes(960))
            finally:
                ch.close()
        worker.join(4)
        assert not worker.is_alive()
    logs=capsys.readouterr().out
    if case!='full':
        assert 'MicCompare aborted' in logs and 'MicCompare result' not in logs
        return
    report=json.loads(logs.split('MicCompare result ')[1])
    assert report['frames']==1150
    for name in ('esp','mini'):
        for phase,n in zip(mic.STAGES,(3,9,11,11)):
            row=report[name][phase]
            assert row['n']==n==row['unknown' if phase=='quiet' else phase]
