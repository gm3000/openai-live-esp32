import json
import pytest
from semantic_listener import Listener

USER = dict(type='session.input_transcript.delta', delta='未保存的原话')
DONE = dict(type='response.event',event=dict(type='response.completed'))


def tick(listener, t, shown=1, blocked=False, **changes):
    listener.heartbeat(t, dict({'peer':1,'displayed':shown,'actions':0}, **changes))
    return listener.event(t, USER, blocked)


def armed():
    listener = Listener()
    tick(listener,0,0)
    for t in range(1,5):
        assert tick(listener,t) is None
    return listener


def test_live_only_current_context():
    listener = armed()
    msg, run = map(json.loads,tick(listener,5))
    assert msg['type']=='response.item.create' and run['type']=='response.create'
    text = msg['item']['content'][0]['text']
    assert 'Gesture none only' in text and 'micro_nod' not in text
    assert USER['delta'] not in text
    for t in range(6,15):
        assert not tick(listener,t)
    listener.event(14,DONE)
    assert 'micro_nod' in tick(listener,15,actions=1)[0]


@pytest.mark.parametrize('event',['session.paused','session.closed','session.resumed',
                                   'session.output_transcript.delta','error'])
def test_turn_ends(event):
    listener=armed()
    listener.event(4,dict(type=event,delta='答'))
    for t in range(5,18):
        assert not tick(listener,t)


@pytest.mark.parametrize('flag',['view','standby','speaking','audio_trial'])
def test_state_gates(flag):
    listener=armed()
    assert not tick(listener,5,**{flag:1})
    assert not tick(listener,6)


def test_no_replay_on_gap_or_stale_heartbeat():
    listener=armed()
    assert not tick(listener,5,blocked=True)
    assert not tick(listener,9)
    assert not armed().event(11,USER)
    fresh=Listener()
    for t in range(45):
        assert not tick(fresh,t,12)


def test_limits_survive_reconnect():
    listener=armed()
    checks=[]
    for t in range(5,400):
        if t==50:
            listener.reset()
        if tick(listener,t,1 if t<50 else 2):
            checks.append(t)
            listener.event(t,DONE)
    assert len(checks)==20
    assert all(b-a>=7 for a,b in zip(checks,checks[1:]))
    assert all(b-a>=60 for a,b in zip(checks,checks[4:]))
