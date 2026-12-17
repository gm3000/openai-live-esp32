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


def test_only_luminance():
    first,run=map(json.loads,k.commands('call_1',FRAME))
    assert first['type']=='response.item.create' and run['type']=='response.create'
    assert first['item']['type']=='function_call_output' and first['item']['call_id']=='call_1'
    image=first['item']['output'][1]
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


def test_exact_tool_profile():
    tools=[dict(type='function',name=n) for n in broker.VIEW]+[dict(type='web_search')]
    assert broker.valid_tools(tools)
    assert not broker.valid_tools(tools+[dict(type='function',name='drive')])
    assert not broker.valid_tools([dict(type='function',name='set_view')])


def events(text=None, cid='call_1', did='d', rid='r', status='completed'):
    return [dict(type='session.delegation.created',delegation=dict(id='d'))]+[
        dict(type='response.event',delegation_id=did,event=e) for e in [
            dict(type='response.created',response=dict(id='r')),
            (dict(type='response.output_text.done',response_id=rid,text=text) if text else
             dict(type='response.output_item.done',response_id=rid,item=dict(type='function_call',
                  name='get_current_view',arguments='{}',call_id=cid))),
            dict(type='response.'+status,response=dict(id='r'))]]


def ready():
    f=k.Keyframes(k.Limit(k.Minute()))
    f.update(0,FRAME,True,False)
    f.input(1,1)
    for event in events():
        f.event(2,event)
    return f


def test_only_one_fresh_frame_per_requested_turn():
    f=ready()
    assert not f.take(2)
    f.update(2.1,FRAME,True,True)
    assert not f.take(2.1)
    f.update(2.3,FRAME,True,False)
    grant,image,cid=f.take(2.4)
    assert image==FRAME and f.valid(grant)
    f.input(2.6,1)
    for event in events():
        f.event(2.7,event)
    f.update(3,FRAME,True,False)
    assert f.frame and not f.take(3)
    f.clear()
    assert not f.valid(grant)


@pytest.mark.parametrize('change',['clear','small','revoke','new_turn','late','stale','moving'])
def test_demand_cancel(change):
    f=ready()
    f.update(2.2,FRAME,True,False)
    if change=='clear':
        f.clear()
    if change=='new_turn':
        f.input(2.3,2)
    f.update(2.4,FRAME if change!='small' else bytes(19200),change!='revoke',change=='moving')
    assert not f.take(dict(late=6,stale=3).get(change,2.4))


@pytest.mark.parametrize('mode',['no_input','off','pre_grant','old','unrelated','wrong_response',
                                  'wrong_delegation','tool','failed','cancelled','spoken_marker'])
def test_no_implicit_request(mode):
    f=k.Keyframes(k.Limit(k.Minute()))
    f.update(0,FRAME,mode not in ('off','pre_grant'),False)
    if mode!='no_input':
        f.input(1,1)
    if mode=='pre_grant':
        f.update(1.1,FRAME,True,False)
    msgs=events(**dict(unrelated=dict(text='一只杯子'),wrong_response=dict(rid='bad'),
                       wrong_delegation=dict(did='bad'),failed=dict(status='failed'),
                       cancelled=dict(status='cancelled')).get(mode,{}))
    if mode=='tool':
        msgs.insert(2,dict(type='response.event',delegation_id='d',
                    event=dict(type='response.output_item.done',item=dict(type='function_call'))))
    if mode=='spoken_marker':
        msgs=[dict(type='session.input_transcript.delta',delta='get_current_view')]
    for e in msgs:
        f.event(10 if mode=='old' else 2,e)
    f.update(10 if mode=='old' else 2.3,FRAME,mode!='off',False)
    assert not f.requested and not f.take(2.3) and not f.limit.count


@pytest.mark.parametrize('shared,tracking,speaking,paused,ask,expect',[
    (False,1,0,False,True,0),(True,0,0,False,True,0),(True,1,1,False,True,1),
    (True,1,0,True,True,0),(True,1,0,False,False,0),(True,1,0,False,True,1)])
def test_sideband_stays_silent_without_demand(monkeypatch,shared,tracking,speaking,paused,ask,expect):
    monkeypatch.setattr(sideband.threading.Thread,'start',lambda _:None)
    t=[0.]
    monkeypatch.setattr(sideband.time,'monotonic',lambda:t[0])
    obs=sideband.Observer('test',sideband.Budget(True,True,True))
    obs.frames.limit=k.Limit(k.Minute())
    sent=[]
    notices=[]
    queue = [dict(type='session.input_transcript.delta',delta='请看看')]
    if ask:
        queue.extend(events())
        queue[-1]['event']['response']['metadata'] = 'x'*9000
    class Socket:
        def send(self,msg):
            event=json.loads(msg)
            sent.append(event['type'])
            if event.get('event_id','').startswith('view_ready_'):
                assert event['type']=='session.thinking.append'
                assert 'VIEW_READY' in event['content']
                assert 'input_image' not in msg
                notices.append(event)
        def recv(self,timeout):
            t[0]+=.25
            obs.context.device(dict(actions=0,tracking=tracking,speaking=speaking,mood=0))
            if t[0]==.25 and paused:
                return '{"type":"session.paused"}'
            if t[0]>15:
                return '{"type":"session.closed"}'
            obs.frames.update(t[0],bytes([int(t[0])])*76800,shared,False)
            if t[0]>=6 and queue:
                return json.dumps(queue.pop(0))
            raise TimeoutError
    try:
        obs.pump(Socket())
        assert len(notices)==int(shared and tracking and not paused)
        assert 'session.commentary.append' not in sent
        assert [s for s in sent if s.startswith('response.')] == ['response.item.create','response.create']*expect
    finally:
        obs.close()


def test_text_without_response_id_requires_matching_completion():
    for rid in ['r','other']:
        f=k.Keyframes(k.Limit(k.Minute()))
        f.update(0,FRAME,True,False)
        f.input(1,1)
        msgs=events()
        del msgs[2]['event']['response_id']
        msgs[-1]['event']['response']['id']=rid
        for e in msgs:
            f.event(2,e)
        f.update(2.2,FRAME,True,False)
        assert bool(f.take(2.2)) == (rid=='r')


def test_frame_prepared_during_delegation_requires_success():
    for mode in ['completed','failed','cancelled']:
        f=k.Keyframes(k.Limit(k.Minute()))
        f.update(0,FRAME,True,False)
        f.input(1,1)
        start,created,text,done=events(status=mode)
        f.event(1.1,start)
        f.event(1.2,created)
        f.update(1.3,FRAME,True,False)
        f.event(1.4,text)
        assert not f.take(1.4) and f.limit.count==0
        f.event(1.5,done)
        assert bool(f.take(1.5)) == (mode=='completed')
        assert f.frame is None


def test_short_interruption_cancels_even_with_same_turn_id():
    f=ready()
    f.input(2.1,1)
    f.update(2.2,FRAME,True,False)
    assert not f.take(2.3) and not f.limit.count


def test_late_backend_does_not_rearm_on_input():
    f=k.Keyframes(k.Limit(k.Minute()))
    f.update(0,FRAME,True,False)
    f.input(1,1)
    start,created,text,done=events()
    f.event(2,start)
    f.event(3,created)
    f.event(7.9,text)
    f.event(8.1,done)
    f.input(8.2,1)
    f.event(8.3,done)
    f.update(8.4,FRAME,True,False)
    assert not f.requested and not f.take(8.4)


def test_expire_without_camera_does_not_replay():
    f=ready()
    f.expire(3.11)
    assert not f.requested
    f.update(3.2,FRAME,True,False)
    assert not f.take(3.2)


def test_follow_up_needs_new_input_new_decision_and_new_pixels():
    f=ready()
    f.update(2.1,FRAME,True,False)
    assert f.take(2.2)[1] == FRAME
    second = bytes([80])*len(FRAME)
    f.update(6,second,True,False)
    assert not f.take(6)
    f.input(7,2)
    f.update(7.2,second,True,False)
    assert f.frame and not f.take(7.3)
    for e in events(cid='call_2'):
        f.event(8,e)
    assert not f.take(8)
    f.update(8.2,second,True,False)
    assert f.take(8.3)[1] == second
    assert f.limit.count == 2 and not f.take(8.4)


def test_brief_vision_loss_keeps_only_transport_and_limit(monkeypatch):
    monkeypatch.setattr(sideband.threading.Thread,'start',lambda _:None)
    monkeypatch.setattr(sideband.threading.Thread,'is_alive',lambda _:True)
    budget = sideband.Budget(True,True,True)
    budget.limit = k.Limit(k.Minute())
    obs = budget.attach('call')
    f = obs.frames
    f.update(0,FRAME,True,False)
    f.input(1,1)
    for event in events():
        f.event(2,event)
    f.update(2.1,FRAME,True,False)
    grant,_,_ = f.take(2.2)
    f.input(8,2)
    for event in events(cid='call_2'):
        f.event(9,event)
    f.update(9.1,FRAME,True,False)
    assert f.frame
    budget.release(obs)
    assert not f.active and not f.frame and not f.requested and not f.valid(grant)
    f.input(9.2,3)
    assert budget.attach('call') is obs
    f.update(9.3,FRAME,True,False)
    for event in events():
        f.event(9.4,event)
    assert not f.take(9.5) and not f.requested and f.limit.count == 1
    f.input(10,4)
    for event in events(cid='call_3'):
        f.event(11,event)
    f.update(11.2,FRAME,True,False)
    assert f.take(11.3) and f.limit.count == 2
    obs.close()


@pytest.mark.parametrize('reason',['expiry','call','idle','plain','stopped'])
def test_reconnect_never_reuses_stale_observer(monkeypatch,reason):
    monkeypatch.setattr(sideband.threading.Thread,'start',lambda _:None)
    monkeypatch.setattr(sideband.threading.Thread,'is_alive',lambda _:True)
    budget=sideband.Budget(True,True,True)
    obs=budget.attach('old')
    obs.frames.update(0,FRAME,reason!='plain',False)
    budget.release(obs)
    if reason=='expiry':
        obs.resume_until -= 6
    if reason=='idle':
        budget.discard()
    if reason=='stopped':
        obs.close()
    current=budget.attach('new' if reason=='call' else 'old')
    assert obs.stop.is_set() and current is not obs and not current.frames.active
    current.close()


@pytest.mark.parametrize('mode',['timeout','limit','interrupt','revoke'])
def test_lookup_failure_is_scoped_and_once(mode):
    f=ready()
    grant=f.grant
    if mode=='limit':
        f.limit.count=12
        f.update(2.1,FRAME,True,False)
        assert not f.take(2.2)
    else:
        f.expire(3.2)
    if mode=='interrupt':
        f.input(3.3,1)
    if mode=='revoke':
        f.clear()
    assert f.take_failure()=={'timeout':(grant,'no_fresh_frame','call_1'),'limit':(grant,'limit','call_1')}.get(mode)
    assert not f.take_failure()


def test_view_tool_reuses_fresh_cache_but_not_call_id():
    f=k.Keyframes(k.Limit(k.Minute()))
    f.update(1,FRAME,True,False)
    f.input(1.1,1)
    for event in events():
        f.event(1.2,event)
    assert f.take(1.2)==(f.grant,FRAME,'call_1')
    f.update(9,FRAME,True,False)
    f.input(9.1,2)
    for event in events():
        f.event(9.2,event)
    assert not f.take(9.2) and f.limit.count==1


@pytest.mark.parametrize('mode',['invalid','late','limit','no_fresh_frame'])
def test_view_error_result_never_includes_image(mode):
    f=k.Keyframes(k.Limit(k.Minute()))
    f.update(1,FRAME,True,False)
    f.input(1.1,1)
    seq=events()
    if mode=='invalid':
        seq[2]['event']['item']['arguments']='{"unexpected":true}'
    if mode=='limit':
        f.limit.count=12
    for event in seq:
        f.event(10 if mode=='late' else 1.2,event)
    assert not f.take(2.2 if mode=='no_fresh_frame' else 1.3)
    grant,reason,cid=f.take_failure()
    assert f.valid(grant) and reason==mode and cid=='call_1'
    first,run=map(json.loads,k.commands(cid,reason=reason))
    assert first['item']['call_id']==cid and isinstance(first['item']['output'],str)
    assert run['type']=='response.create' and not f.take_failure()


def test_limit_reason_longest_wait_and_reconnect():
    window=k.Minute()
    a=k.Limit(window)
    assert a.take(0)
    assert a.check(.1)=='interval:5'
    assert a.take(5) and a.take(10)
    assert a.check(10.1)=='minute:50'
    b=k.Limit(window)
    assert b.check(59.9)=='minute:1'
    assert not b.check(60) and b.count==0
    assert b.take(60)
    assert a.count==3 and b.count==1
    assert '约50秒' in json.loads(k.commands('id',reason='minute:50')[0])['item']['output']


def test_limit_fails_before_waiting_for_camera():
    f=k.Keyframes(k.Limit(k.Minute()))
    assert f.limit.take(0)
    f.update(.1,FRAME,True,False)
    f.input(1,1)
    for event in events():
        f.event(2,event)
    assert f.take_failure()==(f.grant,'interval:3','call_1')
    assert not f.requested and f.limit.count==1
