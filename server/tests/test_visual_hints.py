import json

import pytest
import broker
import sideband
from camera_dashboard import Dashboard
from test_broker import OFFER


def scene(d, session, now, epoch, text):
    d.publish(session, b'jpeg-private')
    d.stamp = now
    d.scene.epoch = epoch
    d.scene.current = now-.3, text, epoch


def test_hint_scope_staleness_and_isolation():
    d = Dashboard()
    local = d.begin(True)
    scene(d,local,1,1,'仅本地')
    assert not d.hint(local,1,1,'a')
    assert 'hints' not in d.snapshot()
    live = d.begin(False)
    assert not d.hint(live,1,1,'a')
    scene(d,live,1,2,'上一件')
    assert not d.hint(live,3,1,'a')
    d.stamp = 5
    assert not d.hint(live,5,1,'a')
    assert d.scene.force
    scene(d,live,6,3,'手机')
    assert not d.hint(local,6,1,'b')
    assert d.hint(live,6,1,'b')=='手机'
    d.end(live)
    assert not d.hint(live,7,2,'c')
    assert 'hints' not in d.snapshot()
    new = d.begin(False)
    assert not d.hint(new,8,1,'c')
    assert d.snapshot()['hints']['sent']==0


def test_hint_deduplication_and_out_of_order_ack():
    d=Dashboard()
    t=d.begin(False)
    scene(d,t,1,1,'杯子')
    assert d.hint(t,1,1,'a')=='杯子'
    scene(d,t,1.2,1,'一只杯子')
    assert not d.hint(t,1.2,1,'b')
    scene(d,t,1.3,2,'手机')
    assert d.hint(t,1.3,1,'c')=='手机'
    scene(d,t,1.4,3,'键盘')
    assert not d.hint(t,1.4,1,'d')
    for event in ('c','a','c','unknown'):
        d.hint(t,1.6,None,event)
    stats=d.snapshot()['hints']
    assert stats['confirmed']==stats['sent']==2 and stats['ack_ms']==300
    assert not d.scene.calls
    scene(d,t,3,4,'手机')
    assert not d.hint(t,3,2,'e')
    scene(d,t,7,4,'手机')
    assert d.hint(t,7,3,'f')=='手机'


@pytest.mark.parametrize('mode',['live','silent','paused','off','view','late','answer','delegate'])
def test_real_pump_sends_only_current_text_during_input(monkeypatch,mode):
    monkeypatch.setattr(sideband.threading.Thread,'start',lambda _:None)
    clock=[1.]
    monkeypatch.setattr(sideband.time,'monotonic',lambda:clock[0])
    d=Dashboard()
    token=d.begin(False)
    obs=sideband.Observer('test',sideband.Budget(True,True,True))
    obs.hint=lambda *a:d.hint(token,*a)
    obs.lookup.source=lambda *a:pytest.fail('unexpected tool')
    if mode=='view':
        obs.frames.update(1,bytes(76800),True,False)
    sent=[]
    raw='一只手拿着“杯子”。'
    if mode not in ('late','answer','delegate'):
        scene(d,token,1,1,raw)
    class Socket:
        def send(self,msg):
            sent.append(json.loads(msg))
        def recv(self,timeout):
            clock[0]=round(clock[0]+.1,1)
            now=clock[0]
            obs.context.device(dict(actions=0,tracking=int(mode!='off'),speaking=0,mood=0))
            if now==1.1 and mode=='paused':
                return '{"type":"session.paused"}'
            if now in (1.2,1.3) and mode!='silent':
                return json.dumps(dict(type='session.input_transcript.delta',delta='请问'))
            if now==1.4 and mode=='answer':
                return json.dumps(dict(type='session.output_transcript.delta',delta='好'))
            if now==1.4 and mode=='delegate':
                return json.dumps(dict(type='session.delegation.created',delegation=dict(id='abc')))
            if now==1.5:
                scene(d,token,now,1,raw)
            if now==1.6 and sent:
                return json.dumps(dict(type='session.thinking.appended',client_event_id=sent[-1]['event_id']))
            if now>2.5:
                return '{"type":"session.closed"}'
            raise TimeoutError
    try:
        obs.pump(Socket())
        hints=[m for m in sent if m.get('event_id','').startswith('local_')]
        if mode in ('live','late'):
            assert len(hints)==1
            assert hints[0]['type']=='session.thinking.append'
            assert raw in hints[0]['content'] and 'jpeg-private' not in str(hints)
            assert d.snapshot()['hints']['confirmed']==1
        else:
            assert not hints
        assert not any(m['type']=='response.create' for m in sent)
    finally:
        obs.close()


def test_preinjection_overrides_legacy_firmware_rule():
    doc=json.loads(json.dumps(OFFER))
    session=doc['session']
    session['delegation']['responses']['tools']=[dict(type='function',name=n) for n in broker.VIEW]+[dict(type='web_search')]
    rule='With tracking on and VIEW off delegate current object questions to get_visual_context.'
    session['instructions']='Sideband tool: get_visual_context. Sideband tool: get_current_view. '+rule
    config=json.loads(broker.checked_offer(json.dumps(doc),True))['session']
    assert rule not in config['instructions']
    assert 'LOCAL_VIEW' in config['instructions'] and 'get_current_view' in config['instructions']


def test_trace_reports_observations_without_claiming_a_spoken_answer():
    from visual_context import Question
    d=Dashboard()
    token=d.begin(False)
    d.progress(token,1,False)
    scene(d,token,1,1,'苹果')
    d.hint(token,1,1,'a')
    assert d.snapshot()['hints']['injected']
    assert d.snapshot()['hints']['dispatch_ms'] is None
    d.lookup(token,1.5,1.5,False,Question('几个',1.5,1.1))
    d.progress(token,1,True)
    trace=d.snapshot()['hints']
    assert trace['dispatch_ms']==400 and trace['output']
    d.progress(token,2,False)
    d.progress(token,1,True)
    trace=d.snapshot()['hints']
    assert not trace['injected'] and not trace['output'] and trace['dispatch_ms'] is None
    assert '苹果' not in str(trace) and '几个' not in str(trace)
