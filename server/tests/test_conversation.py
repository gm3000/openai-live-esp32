import json

from conversation import Conversation
import sideband

USER = 'session.input_transcript.delta'
AGENT = 'session.output_transcript.delta'


def test_timing_and_absence():
    c = Conversation()
    for t in (0,.25,.5):
        c.vision(1,t,(4,8),(30,0))
    c.activity(USER,.6)
    c.activity(USER,1.2)
    state = c.snapshot(1.2)
    assert state['head']=='frontal' and state['face_size']=='medium'
    assert state['turn']==1 and state['phase']=='input' and state['input_ms']==600
    assert c.snapshot(1.9)['faces'] is None
    c.vision(255,2)
    assert c.snapshot(2)['faces'] is None
    for t in (2,2.4,2.9):
        c.vision(0,t)
    assert c.snapshot(3)['faces']==0


def test_turn_and_stale():
    c = Conversation()
    c.activity(USER,1)
    assert c.annotate(.95,1.1,('wave',)) is None
    assert '勿插话' in c.annotate(1.1,1.2,('wave',))
    assert not c.annotate(1.3,1.4,('wave',))
    assert c.snapshot(1.4)['recent']==[('wave',)]
    c.activity(AGENT,1.45)
    assert c.snapshot(1.5)['phase']=='output'
    c.activity(USER,1.6)
    assert c.snapshot(1.7)['turn']==2 and not c.snapshot(1.7)['recent']
    assert not c.annotate(2,5,('nod',))
    c.activity('session.paused',6)
    assert c.snapshot(6)['phase']=='quiet'
    assert not c.snapshot(6)['recent']


def test_injection_has_timing_without_transcript(monkeypatch):
    monkeypatch.setattr(sideband.threading.Thread,'start',lambda _:None)
    clock = [1.]
    monkeypatch.setattr(sideband.time,'monotonic',lambda:clock[0])
    obs = sideband.Observer('test',sideband.Budget(True,True,True))
    sent = []

    class WS:
        def send(self, raw):
            sent.append(json.loads(raw))

        def recv(self, timeout):
            clock[0] += .2
            if clock[0]<1.3:
                obs.signals.append((clock[0],'nod'))
                return json.dumps(dict(type=USER,delta='private'))
            return json.dumps(dict(type='session.closed'))

    obs.pump(WS())
    assert len(sent)==1 and sent[0]['type']=='session.thinking.append'
    assert '点头' in sent[0]['content'] and '勿插话' in sent[0]['content']
    assert 'private' not in sent[0]['content']
