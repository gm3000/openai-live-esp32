import base64
import json
import zlib
import pytest

import broker
import keyframes as k
import sideband
import vision
from test_wireless import fixture, packets


FRAME = bytes(320*240)


def test_rolling_limit_survives_reconnect_and_next_call():
    window=k.Minute()
    a=k.Limit(window)
    for t in [0,5,10]:
        assert a.take(t)
    assert not a.take(59.99)
    b=k.Limit(window)
    assert not b.take(59.99)
    assert b.take(60)
    assert not b.take(64)
    for i in range(9):
        assert a.take(130+i*22)
    assert not a.take(1000) and a.count==12


def test_no_view_before_grant_or_after_revoke():
    limit=k.Limit(k.Minute())
    f=k.Keyframes(limit)
    f.update(1,FRAME,False,True,False)
    assert not f.take(1)
    f.update(2,FRAME,True,True,True)
    assert not f.take(2)
    f.update(2.5,FRAME,True,False,False)
    assert f.take(2.55)==(2.5,FRAME)
    assert not f.take(2.55)
    f.update(12,FRAME,True,False,False)
    assert not f.take(12)
    f.update(13,FRAME,True,True,False)
    f.update(13.1,FRAME,False,False,False)
    assert not f.take(13.1) and not f.frame
    f.update(14,FRAME,True,True,False)
    assert not f.take(14.5)
    f.clear()
    assert not f.active and f.frame is None and limit.count==1


def test_only_luminance():
    first,run=map(json.loads,k.commands(FRAME))
    assert first['type']=='response.item.create' and run['type']=='response.create'
    image=first['item']['content'][1]
    assert image['type']=='input_image' and image['detail']=='low'
    header,raw=image['image_url'].split(',')
    assert header=='data:image/png;base64'
    data=base64.b64decode(raw)
    assert data[24:26]==bytes([8,0])
    assert zlib.decompress(data[41:-16])==bytes(321*240)
    with pytest.raises(ValueError):
        k.picture(b'bad')


def test_mixed_consent_invalidates_frame(tmp_path):
    parts=packets(fixture(tmp_path))
    assert len(parts)>1
    tracker=vision.Tracker(vision.detect_scene)
    try:
        for packet in [b'K'+parts[0][1:],*parts[1:]]:
            tracker.feed(packet,0)
        assert not tracker.work and not tracker.shared
        for tag in [b'K',b'J']:
            for packet in parts:
                tracker.feed(tag+packet[1:],1)
            tracker.work[2].result(2)
            assert tracker.poll(1.2)
            assert tracker.shared==(tag==b'K')
    finally:
        tracker.close()


@pytest.mark.parametrize('shared,tracking,speaking,paused,expect',[
    (False,1,0,False,0),(True,0,0,False,0),(True,1,1,False,0),
    (True,1,0,True,0),(True,1,0,False,1)])
def test_sideband_permission(monkeypatch,shared,tracking,speaking,paused,expect):
    monkeypatch.setattr(sideband.threading.Thread,'start',lambda _:None)
    monkeypatch.setattr(k,'minute',k.Minute())
    t=[0.]
    monkeypatch.setattr(sideband.time,'monotonic',lambda:t[0])
    obs=sideband.Observer('test',sideband.Budget(True,True,True))
    obs.frames.limit=k.Limit(k.Minute())
    sent=[]
    class Socket:
        def send(self,msg):
            sent.append(json.loads(msg)['type'])
        def recv(self,timeout):
            t[0]+=.25
            obs.context.device(dict(actions=0,tracking=tracking,speaking=speaking,mood=0))
            if t[0]==.25 and paused:
                return '{"type":"session.paused"}'
            if t[0]>2:
                return '{"type":"session.closed"}'
            obs.frames.update(t[0],FRAME,shared,False,False)
            raise TimeoutError
    try:
        obs.pump(Socket())
        assert sent==['response.item.create','response.create']*expect
    finally:
        obs.close()


def test_exact_tool_profile():
    tools=[dict(type='function',name=n) for n in broker.VIEW]+[dict(type='web_search')]
    assert broker.valid_tools(tools)
    assert not broker.valid_tools(tools+[dict(type='function',name='drive')])
    assert not broker.valid_tools([dict(type='function',name='set_view')])
