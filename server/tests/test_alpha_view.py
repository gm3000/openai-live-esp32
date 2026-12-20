"""Alpha VIEW admission, in-flight revocation and return to text-only Q&A."""
import json
import socket
import struct
import threading
import time

import pytest

import keyframes
import lan
import metrics
import sideband
import tool_receipts
import vision
from test_keyframes import events
from test_visual_context import query
from test_wireless import fixture, packets


def report(view, **changes):
    fields = dict(busy=1, peer=1, tracking=1)
    fields.update(changes)
    base = metrics.NATURAL_FORMAT.pack(*(fields.get(k, 0) for k in metrics.NATURAL))
    extra = bytes(tool_receipts.SIZE + metrics.FOLLOW.size + metrics.VISION.size +
                  metrics.IMAGE.size + metrics.AUDIO.size + metrics.RECOVERY.size)
    supply = metrics.SUPPLY.pack(*(fields.get(k, 0) for k in metrics.SUPPLY_FIELDS))
    return (b'T211'+base+extra+supply+struct.pack('<I',view)).ljust(960,b'\0')


def test_visible_requires_active_live_eyes(monkeypatch):
    rows = []
    monkeypatch.setattr(metrics, 'record', lambda **sample: rows.append(sample))
    assert metrics.receive(report(1)) and rows[-1]['view'] == 1
    assert metrics.receive(report(0, peer=0, tracking=0)) and rows[-1]['view'] == 0
    for changes in [dict(peer=0), dict(tracking=0), dict(busy=0), dict(standby=1), dict(audio_trial=2)]:
        assert not metrics.receive(report(1, **changes))
    assert not metrics.receive(report(2))
    assert not metrics.receive(b'T210'+report(1)[4:])


def observer(monkeypatch):
    monkeypatch.setattr(sideband.Observer, 'run', lambda self: None)
    budget = sideband.Budget(contextual=True, demand_only=True, clock=True)
    budget.alpha_vision = budget.alpha_view = True
    budget.limit = keyframes.Limit(keyframes.Minute())
    obs = sideband.Observer('test', budget)
    budget.attach = lambda sid: obs
    return obs


@pytest.mark.parametrize('consent', [False, True])
def test_paired_j_k_j_switch(monkeypatch, tmp_path, consent):
    obs = observer(monkeypatch)
    data = fixture(tmp_path)
    jpeg = packets(data)
    secret = bytes(range(32))
    client = lan.Channel(secret, bytes(32), False)
    server = lan.Channel(secret, bytes(32), True)
    a,b = socket.socketpair()
    worker = threading.Thread(target=lan.track_only, args=(lan.Stream(b),server,'test',obs.budget),daemon=True)
    stream = lan.Stream(a)

    def send_frame(tag):
        stream.send(b''.join(client.pack(lan.EVENT,tag+part[1:]) for part in jpeg))

    def reply():
        assert client.unpack(stream.recv(3))[1][:6] == b'Gabcd\0'

    try:
        worker.start()
        stream.send(client.pack(lan.EVENT,report(0)))
        send_frame(b'J')
        reply()
        assert not obs.frames.active and obs.frames.frame is None
        if consent:
            stream.send(client.pack(lan.EVENT,report(1)))
        send_frame(b'K')
        if not consent:
            worker.join(2)
            assert not worker.is_alive() and not obs.frames.active
            return
        reply()
        until = time.monotonic()+1
        while obs.frames.frame is None and time.monotonic()<until:
            time.sleep(.005)
        assert obs.frames.active and obs.frames.frame[1] == vision.decode_jpeg(data)
        assert not obs.frames.requested and obs.budget.limit.count == 0
        grant = obs.frames.grant
        stream.send(client.pack(lan.EVENT,report(0)))
        send_frame(b'J')
        reply()
        assert not obs.frames.valid(grant) and obs.frames.frame is None
        assert obs.context.snapshot(time.monotonic())['robot']['tracking'] == 1
        # An attempted shared frame after the OFF report must end the stream.
        stream.send(client.pack(lan.EVENT,b'K'+jpeg[0][1:]))
        worker.join(2)
        assert not worker.is_alive() and not obs.frames.active
    finally:
        a.close()
        worker.join(4)
        b.close()
        client.close()
        server.close()
        obs.close()


def test_revoke_while_detector_has_two_frames(monkeypatch):
    tracker = vision.Tracker()
    tracker.windowed = True
    gate = threading.Event()
    def decode(data):
        assert gate.wait(2)
        return bytes(76800)
    monkeypatch.setattr(vision, 'decode_jpeg', decode)
    try:
        for key in (b'aaaa',b'bbbb'):
            tracker.feed(b'K'+key+packets(b'jpeg')[0][5:],1)
        assert tracker.work and tracker.pending
        tracker.revoke_shared()
        gate.set()
        tracker.work[2].result(3)
        assert tracker.poll(1.1)
        assert not tracker.shared and tracker.frame is None and not tracker.pending
    finally:
        gate.set()
        tracker.close()


@pytest.mark.parametrize('words,active,wanted',[
    ('请开启看物模式。',False,True), ('打开看物',False,True), ('请关闭看物模式',True,True),
    ('打开看物模式',True,False), ('不要打开看物模式',False,False), ('开启看物模式？',False,False),
    ('他说打开看物模式',False,False), ('我手里是什么',False,False), ('关闭看物模式',False,False),
])
def test_switch_status_is_only_for_standalone_request(words,active,wanted):
    note = sideband.view_switch_status(words,active)
    assert bool(note) is wanted
    if note:
        assert f'view={int(active)}' in note
        assert 'enabled=' + ('false' if active else 'true') in note


@pytest.mark.parametrize('next_event,wanted',[
    (None,1), (dict(type='session.delegation.created',delegation={'id':'d'}),0),
    (dict(type='session.paused'),0), (dict(type='session.input_transcript.delta',delta='是什么意思'),0)
])
def test_missing_switch_only_sends_one_silent_status(monkeypatch,next_event,wanted):
    obs = observer(monkeypatch)
    ticks = [10.]
    monkeypatch.setattr(sideband.time,'monotonic',lambda: ticks[0])
    sent = []
    queue = iter([dict(type='session.input_transcript.delta',delta='请开启'),
                  dict(type='session.input_transcript.delta',delta='看物'),
                  None,None,None,dict(type='session.input_transcript.delta',delta='模式'),
                  next_event,None,None,None,None,None,dict(type='session.closed')])

    class WS:
        def send(self,msg):
            sent.append(json.loads(msg))

        def recv(self,timeout):
            ticks[0] += .08
            event = next(queue)
            if event is None:
                raise TimeoutError
            return json.dumps(event)

    obs.pump(WS())
    assert all(m['type']=='session.thinking.append' for m in sent)
    assert sum(m['event_id'].startswith('view_check_') for m in sent)==wanted
    assert not obs.frames.active and not obs.budget.limit.count


def test_tracking_does_not_imply_view_in_live_status(monkeypatch):
    obs = observer(monkeypatch)
    ticks = [10.]
    monkeypatch.setattr(sideband.time, 'monotonic', lambda: ticks[0])
    monkeypatch.setattr(sideband, 'get_local_time', lambda: '09:00')
    obs.budget.report_switches(dict(peer=1, tracking=1, actions=0))
    obs.context.device(dict(actions=0,tracking=1,speaking=0,mood=0))
    states = iter([False, True, True, False, None])
    sent = []

    class WS:
        def send(self, msg):
            sent.append(json.loads(msg))

        def recv(self, timeout):
            ticks[0] += 1.1
            value = next(states)
            if value is None:
                return json.dumps(dict(type='session.closed'))
            if value:
                obs.frames.arm()
            else:
                obs.frames.clear()
            raise TimeoutError

    obs.pump(WS())
    assert all(m['type']=='session.thinking.append' for m in sent)
    notices = [m['content'] for m in sent]
    assert len(notices)==3
    assert 'SWITCHES tracking=1 actions=0' in notices[0] and 'view=0' in notices[0]
    assert 'VIEW_READY view=1' in notices[1] and 'get_current_view' in notices[1]
    assert 'VIEW_OFF view=0' in notices[2] and 'get_visual_context' in notices[2]
    assert not obs.budget.limit.count


def test_sideband_local_then_view_then_local(monkeypatch):
    obs = observer(monkeypatch)
    obs.context.device(dict(actions=0,tracking=1,speaking=0,mood=0))
    obs.lookup.source = lambda *args: dict(observation='本地')
    speech = dict(type='session.input_transcript.delta',delta='这个呢')
    reply = dict(type='session.output_transcript.delta',delta='好')
    queue = [speech, *query(cid='local1'), reply, 'on', speech, *events(cid='cloud'), reply,
             'off', speech, *query(cid='local2'), dict(type='session.closed')]
    sent = []

    class WS:
        def send(self, msg):
            sent.append(json.loads(msg))

        def recv(self, timeout):
            event = queue.pop(0)
            if event == 'on':
                obs.frames.arm()
                assert not obs.budget.limit.count
                raise TimeoutError
            if event == 'off':
                obs.frames.clear()
                raise TimeoutError
            if obs.frames.active:
                obs.frames.update(time.monotonic(), bytes(76800), True, False)
            return json.dumps(event)

    obs.pump(WS())
    results = [m['item'] for m in sent if m['type']=='response.item.create']
    assert [r['call_id'] for r in results] == ['local1','cloud','local2']
    assert all('本地' in results[i]['output'] for i in (0,2))
    assert results[1]['output'][1]['type']=='input_image' and obs.budget.limit.count == 1
    assert sum(m['type']=='response.create' for m in sent)==3
    assert not any(m['type']=='session.commentary.append' for m in sent)
    for label in ('VIEW_READY','VIEW_OFF'):
        assert sum(label in m.get('content','') for m in sent)==1
