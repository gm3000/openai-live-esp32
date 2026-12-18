import json
import time
from camera_dashboard import Dashboard
from visual_context import Scene, Lookup
from test_keyframes import events
from test_broker import OFFER
import broker
import sideband

A = bytes(76800)
B = bytes([170])*38400 + bytes(38400)


def test_scene_change_rejects_old_jobs_and_compares_only_when_requested():
    s = Scene()
    s.observe(A, 0)
    s.start(1,0)
    assert not s.read(.15,.1,.15,False)
    assert s.finish(1, 'cup', .3)
    assert not s.due(1) and s.due(3)
    assert s.read(.5,.4,.5,False) == dict(observation='cup', age_ms=500)
    assert not s.read(1.5,1.4,1.5,False) and s.due(1.5)
    s.start(2,1.5)
    s.observe(B,1.6)
    assert not s.finish(2,'cup',1.7)
    assert not s.read(1.8,1.7,1.8,False)
    s.start(3,1.9)
    assert s.finish(3,'phone',2.3)
    assert s.read(2.4,2.3,2.4,True)['previous'][0]['text']=='cup'
    assert not s.read(5,2.3,2.4,False)
    assert not s.recent(25)


def test_independent_is_private_and_closed_stream_cannot_read_replacement():
    d = Dashboard()
    first = d.begin(True)
    now = time.monotonic()
    d.publish(first,b'jpeg',A)
    assert d.job(0)
    d.scene.start(1,now)
    d.scene.finish(1,'private',now)
    assert 'error' in d.lookup(first,now,now,True)
    d.end(first)
    second = d.begin(False)
    assert 'error' in d.lookup(first,now,now,True)
    assert not d.lookup(second,now,now,True)
    assert not d.snapshot()['history']


def test_broker_capability():
    doc = json.loads(json.dumps(OFFER))
    session = doc['session']
    session['delegation']['responses']['tools'] = [dict(type='function',name=n) for n in broker.VIEW]+[dict(type='web_search')]
    def names(social):
        r=json.loads(broker.checked_offer(json.dumps(doc),social))['session']
        return [t.get('name') for t in r['delegation']['responses']['tools']]
    assert 'get_visual_context' not in names(True)
    session['instructions'] += 'Sideband tool: get_visual_context.'
    assert 'get_visual_context' not in names(False)
    assert names(True).count('get_visual_context')==1


def query(**kwargs):
    msgs=events(**kwargs)
    msgs[2]['event']['item'].update(name='get_visual_context',arguments='{"compare":false}')
    return msgs


def test_interrupt_and_timeout():
    q=Lookup()
    q.source=lambda *args: None
    for kwargs in [dict(status='failed'),dict(did='wrong'),dict(rid='no'),dict(cid='call2')]:
        q.reset(1)
        for e in query(**kwargs):
            q.event(2,e)
        assert not q.take(2,True)
        q.reset(2.1)
        assert not q.take(4,True)
    for e in query(cid='call3'):
        q.event(3,e)
    assert 'error' in q.take(5,True)[0]
    assert not q.take(5,True)


def test_real_pump_text_only(monkeypatch):
    monkeypatch.setattr(sideband.threading.Thread,'start',lambda _:None)
    t=[0.]
    monkeypatch.setattr(sideband.time,'monotonic',lambda:t[0])
    obs=sideband.Observer('test',sideband.Budget(True,True,True))
    obs.lookup.source=lambda *args: dict(observation='phone')
    sent=[]
    queue=[dict(type='session.input_transcript.delta',delta='这个呢')] + query()
    class Socket:
        def send(self,msg):
            sent.append(json.loads(msg))
        def recv(self,timeout):
            t[0]+=.25
            obs.context.device(dict(actions=0,tracking=1,speaking=0,mood=0))
            return json.dumps(queue.pop(0) if queue else dict(type='session.closed'))
    obs.pump(Socket())
    obs.close()
    assert [e['type'] for e in sent]==['response.item.create','response.create']
    assert json.loads(sent[0]['item']['output'])=={'observation':'phone'}
    assert not obs.frames.limit.count


def test_live_session_event_budget():
    doc = json.loads(json.dumps(OFFER))
    session = doc['session']
    session['instructions'] = 'Sideband tool: get_visual_context. Sideband tool: get_current_view.' + 'x'*1600
    responses = session['delegation']['responses']
    responses['instructions'] = 'x'*2600
    responses['tools'] = [dict(type='function',name=n) for n in broker.VIEW]+[dict(type='web_search')]
    responses['tools'][0]['description']='x'*3500
    wire=json.loads(broker.checked_offer(json.dumps(doc),True))['session']
    assert len(json.dumps(wire,ensure_ascii=False).encode()) < 13*1024
    assert {'get_current_view','get_visual_context'} <= {t.get('name') for t in wire['delegation']['responses']['tools']}
    assert '未确认开启' in wire['instructions']


def targeted(text, at=10, compare=False):
    d = Dashboard()
    token = d.begin(False)
    lookup = Lookup()
    lookup.source = lambda *a: d.lookup(token, *a)
    lookup.reset(at-.5)
    messages = query()
    messages[2]['event']['item']['arguments'] = json.dumps(dict(compare=compare, question=text))
    for message in messages:
        lookup.event(at, message)
    return d, token, lookup


def frame_at(d, token, stamp, pixels=A):
    d.publish(token, b'privatejpeg', pixels)
    d.stamp = stamp


def finish(d, job, answer, now):
    session, frame, raw, prompts, question = job
    d.accept(session, frame, raw, {'Qwen':{'answer':answer,'ms':400}}, d.revision, question, now)


def test_detail_bypasses_cached_description_while_reusing_same_frame():
    d,t,q = targeted('杯子旁边是什么？')
    frame_at(d,t,9.9)
    d.scene.start(1,9.9)
    d.scene.finish(1,'杯子',10)
    d.apply({'Qwen':'untrusted'})
    assert q.take(10,True) is None
    job = d.schedule(1,10)
    assert '杯子旁边' in job[3]['Qwen'] and 'untrusted' not in str(job[3])
    finish(d,job,'手机',10.5)
    output, run = q.take(10.55,True)
    assert json.loads(json.loads(output)['item']['output'])['observation']=='手机'
    assert 'privatejpeg' not in output and 'input_image' not in output
    assert json.loads(run)['type']=='response.create'
    assert d.scene.current[1]=='杯子'
    assert d.scene.answered == 1 and d.scene.calls == 1
    assert '手机' not in str(d.snapshot()) and '杯子旁边' not in str(d.snapshot())
    assert not q.take(11,True)


def test_changed_frame_replaces_late_answer():
    d,t,q = targeted('有几个物品？')
    frame_at(d,t,10)
    assert not q.take(10,True)
    job = d.schedule(0,10)
    frame_at(d,t,10.3,B)
    finish(d,job,'一个',10.4)
    assert not q.take(10.5,True)
    job = d.schedule(0,10.5)
    assert job[1]==2
    finish(d,job,'两个',11)
    assert '两个' in json.loads(q.take(11.1,True)[0])['item']['output']


def test_interruption_timeout_and_closed_connection_discard_private_answer():
    for action in ('interrupt','timeout','close','view'):
        d,t,q = targeted('物品朝向？')
        frame_at(d,t,10)
        assert not q.take(10,True)
        job=d.schedule(0,10)
        if action=='interrupt':
            q.reset(10.3)
        if action=='close':
            d.end(t)
            d.begin(False)
        finish(d,job,'朝上',10.6)
        events=q.take(13 if action=='timeout' else 11,action!='view')
        assert not events or 'error' in events[0]
        assert not d.scene.answered and not job[-1].text and not job[-1].answer


def test_question_never_uses_stale_frame_or_invalid_input():
    for bad in ['x'*161, '<image>', '   ', 1, None, '<|im_start|>', '\ud800']:
        d,t,q=targeted(bad)
        assert 'error' in q.take(10,True)[0]
        assert d.scene.question is None
    d,t,q=targeted('有几件？')
    frame_at(d,t,8)
    assert not q.take(10,True)
    assert d.schedule(0,10) is None
    assert 'error' in q.take(13,True)[0]


def test_empty_question_uses_summary_and_previous_only_for_comparison():
    d,t,q=targeted('',compare=True)
    frame_at(d,t,9)
    d.scene.start(1,9)
    d.scene.finish(1,'杯子',9.4)
    frame_at(d,t,9.8,B)
    d.scene.start(2,9.8)
    d.scene.finish(2,'手机',10)
    result=json.loads(json.loads(q.take(10,True)[0])['item']['output'])
    assert result['observation']=='手机' and result['previous'][0]['text']=='杯子'
    assert not d.scene.answered and d.scene.calls==1


def test_specific_question_from_sideband_to_worker_and_back(monkeypatch):
    monkeypatch.setattr(sideband.threading.Thread, 'start', lambda _: None)
    now = [0.]
    monkeypatch.setattr(sideband.time, 'monotonic', lambda: now[0])
    obs = sideband.Observer('test', sideband.Budget(True,True,True))
    d = Dashboard()
    token = d.begin(False)
    obs.lookup.source = lambda *args: d.lookup(token, *args)
    sequence = [dict(type='session.input_transcript.delta', delta='它旁边呢')] + query()
    sequence[-2]['event']['item']['arguments'] = json.dumps(dict(compare=False,question='杯子旁边是什么？'))
    sent = []

    class Socket:
        def send(self, message):
            sent.append(json.loads(message))

        def recv(self, timeout):
            now[0] += .1
            obs.context.device(dict(actions=0,tracking=1,speaking=0,mood=0))
            d.publish(token,b'privatejpeg',A)
            if sequence:
                return json.dumps(sequence.pop(0))
            if sent:
                return '{"type":"session.closed"}'
            assert now[0] < 1
            job = d.schedule(0,now[0])
            assert '杯子旁边是什么' in job[3]['Qwen']
            finish(d,job,'旁边有手机',now[0])
            raise TimeoutError

    try:
        obs.pump(Socket())
        assert [m['type'] for m in sent] == ['response.item.create','response.create']
        assert json.loads(sent[0]['item']['output'])['observation']=='旁边有手机'
        assert d.snapshot()['answers'] == 1 and not obs.frames.limit.count
    finally:
        obs.close()
        d.end(token)


def test_low_fps_can_use_frame_from_speech_but_not_previous_turn():
    for text in ('', '手机旁边是什么？'):
        d,t,q=targeted(text)
        q.reset(10)
        msgs=query(cid='slower')
        msgs[2]['event']['item']['arguments']=json.dumps(dict(compare=False,question=text))
        for m in msgs:
            q.event(12.4,m)
        frame_at(d,t,9.1)
        assert not q.take(12.4,True)
        assert not d.schedule(0,12.4)
        frame_at(d,t,10.1)
        job=d.schedule(2,12.5)
        assert job
        finish(d,job,'一个杯子',13)
        assert '一个杯子' in json.loads(q.take(13,True)[0])['item']['output']


def test_delayed_summary_can_reuse_same_turn_caption():
    d,t,q=targeted('')
    q.reset(8)
    for m in query(cid='waiting'):
        q.event(10,m)
    frame_at(d,t,8.1)
    d.scene.start(1,8.1)
    d.scene.finish(1,'台灯',9)
    assert '台灯' in json.loads(q.take(10,True)[0])['item']['output']
    assert not d.scene.question and not d.scene.answered


def test_explicit_failure_notice_for_missing_frame():
    d,token,q = targeted('画面左右分别是什么？')
    assert q.take(10,True) is None
    first, run = q.take(12.7,True)
    data = json.loads(json.loads(first)['item']['output'])
    assert data['error']=='no_frame' and '没收到新画面' in data['message']
    assert json.loads(run)['type']=='response.create'
    assert not q.take(13,True)


def test_slow_delegation_uses_current_turn_with_fresh_image_only():
    d,t,q=targeted('有几只鼠标？')
    q.reset(1)
    messages=query(cid='slow')
    messages[2]['event']['item']['arguments']=json.dumps(dict(compare=False,question='有几只鼠标？'))
    for e in messages:
        q.event(16.234,e)
    frame_at(d,t,1.5)
    assert not q.take(16.24,True)
    assert d.schedule(0,16.24) is None
    frame_at(d,t,16.25)
    job=d.schedule(0,16.3)
    assert job
    finish(d,job,'两只',16.9)
    assert '两只' in json.loads(q.take(17,True)[0])['item']['output']


def test_no_question_argument_recovers_only_latest_input_after_model_call():
    q=Lookup()
    q.input(1,1,'前一句话')
    q.input(3,2,'有几只')
    q.input(3.3,2,'鼠标？')
    assert q.take(3.4,True) is None
    for e in query():
        q.event(4,e)
    assert q.question.text=='有几只鼠标？'
    old=q.question
    q.input(4.2,3,'停')
    assert old.cancelled and not old.text and q.take(4.5,True) is None
    q.reset()
    assert not q.transcript


def test_no_dispatch_after_superseded_request_and_no_retained_fallback():
    q=Lookup()
    q.input(0,1,'左边有什么')
    for e in query()[:3]:
        q.event(1,e)
    q.input(1.1,2,'不用了')
    q.event(1.2,query()[-1])
    assert not q.take(1.3,True)
    q.expire(22)
    assert not q.transcript
    q.source=lambda *a: (_ for _ in ()).throw(AssertionError('late lookup'))
    for e in query(cid='expired'):
        q.event(23,e)
    assert 'late' in q.take(23,True)[0]


def test_model_question_takes_priority_and_fallback_stays_local():
    q=Lookup()
    q.input(1,1,'请看看这边')
    msgs=query()
    msgs[2]['event']['item']['arguments']=json.dumps(dict(compare=False,question='左边是什么？'))
    for msg in msgs:
        q.event(2,msg)
    assert q.question.text=='左边是什么？' and not q.transcript
    q.source=lambda *a:dict(observation='杯子')
    payload=json.loads(q.take(2,True)[0])['item']['output']
    assert '这边' not in payload and '左边' not in payload


def test_detail_includes_only_fresh_same_scene_description():
    for stamp, pixels, expected in [(9.9, A, True), (6, A, False), (9.9, B, False)]:
        d, token, lookup = targeted('手里拿着什么？')
        frame_at(d, token, stamp)
        d.scene.start(1, stamp)
        assert d.scene.finish(1, '手里拿着鼠标', stamp + .1)
        frame_at(d, token, 10, pixels)
        assert lookup.take(10, True) is None
        job = d.schedule(1, 10)
        finish(d, job, '看不清', 10.4)
        output, _ = lookup.take(10.5, True)
        data = json.loads(json.loads(output)['item']['output'])
        assert data['observation'] == '看不清'
        assert ('手里拿着鼠标' in str(data)) == expected
        if expected:
            assert data['scene_description'] == '手里拿着鼠标'
            assert data['scene_age_ms'] == 600
        assert not lookup.take(11, True)
