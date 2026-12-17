import json
from concurrent.futures import Future
import pytest
import sideband
import vision
from spatial import Change, Objects, Spatial, grid, difference


def frame(width=160, light=50, patch=False):
    pitch = width//10
    return b''.join(bytes([light+90])*pitch*3+bytes([light])*(width-pitch*3)
                    if patch and pitch<=y<3*pitch else bytes([light])*width
                    for y in range(width*3//4))


def test_grid_and_exposure():
    assert grid(frame()) == grid(frame(320))
    assert difference(grid(frame()),grid(frame(light=120))) == (0,'')
    assert difference(grid(frame()),grid(frame(patch=True)))[1]=='左侧'
    with pytest.raises(ValueError):
        grid(b'')


def test_change_needs_stability_and_no_gap():
    c = Change()
    assert [c.step(frame(),t) for t in [1,1.2,1.5]] == [None,None,'初始画面']
    assert not c.step(frame(patch=True),2)
    for t in (2.2,2.5,2.8,3.1):
        assert not c.step(frame(light=90),t)
    assert [c.step(frame(patch=True),t) for t in (3.4,3.6,3.9)] == [None,None,'左侧变化']
    assert not c.step(frame(patch=True),4.2)
    assert not c.step(frame(),7)
    assert not c.step(frame(),7.2)
    assert c.step(frame(),7.5)=='初始画面'


def test_no_identity_or_stale_geometry():
    s=Spatial()
    for i in (1,1.2,1.4):
        s.observe(i,1,250,55,(22,0))
    s.mark(1.4,'左侧变化')
    text=s.describe(1.5,1)
    assert '右侧偏上' in text and '较小' in text and '左侧变化' in text
    assert not s.describe(1.6,1)
    assert not s.describe(5,1)
    s.observe(6,2,0,0,None)
    assert '无法确定' in s.describe(6,2)


def test_classifier_filters_results_and_drops_old_jobs(monkeypatch):
    o=Objects(lambda _: None)
    jobs=[]
    def submit(*args):
        f=Future()
        jobs.append(f)
        return f
    monkeypatch.setattr(o.worker,'submit',submit)
    try:
        o.step(b'',0)
        o.step(b'',.9)
        assert len(jobs)==1
        jobs[0].set_result('书')
        o.step(b'',1.01)
        assert o.late==1 and not o.current(1.01)
        jobs[1].set_result('杯子')
        o.step(b'',1.8)
        assert not o.current(1.8)
        jobs[2].set_result('杯子')
        o.step(b'',2.)
        assert o.current(2.)=='杯子'
        assert o.current(4.) is None
        o.step(b'',2.6,reset=True)
        assert not o.current(2.6)
        jobs[3].set_result('杯子')
        o.step(b'',2.9,reset=True)
        assert o.late==2 and not o.current(2.9)
    finally:
        o.close()


def test_vision_is_local_and_bound_to_turn(monkeypatch):
    monkeypatch.setattr(sideband.threading.Thread,'start',lambda _:None)
    monkeypatch.setattr(vision,'detect_object',lambda _:None)
    clock=[0.]
    monkeypatch.setattr(sideband.time,'monotonic',lambda:clock[0])
    obs=sideband.Observer('test',sideband.Budget(True,True,True))
    sent=[]
    class WS:
        def send(self,raw):
            sent.append(json.loads(raw))
        def recv(self,timeout):
            clock[0]+=.25
            t=clock[0]
            if t<4:
                obs.observe(1,t,(0,0),120,geometry=(22,0))
                obs.view(t,1,59,120,(22,0),frame())
            if t==3.5:
                return json.dumps(dict(type='session.input_transcript.delta',delta='private'))
            if t==4:
                return json.dumps(dict(type='session.paused'))
            if t>4:
                return json.dumps(dict(type='session.closed'))
            raise TimeoutError
    try:
        obs.pump(WS())
        assert len(sent)==1 and '右侧' in sent[0]['content']
        assert sent[0]['type']=='session.thinking.append'
        assert 'private' not in str(sent) and 'image' not in str(sent)
        assert obs.spatial is None
    finally:
        obs.close()


def test_native_blank_and_invalid():
    for size in (19200,76800):
        assert not vision.classify_object(bytes(size))
    with pytest.raises(RuntimeError):
        vision.classify_object(b'')


def test_change_forgets_old_object_on_motion():
    o = Objects(lambda _: None)
    try:
        o.accept('杯子',1)
        o.accept('杯子',1.8)
        assert '杯子' in o.describe(2)
        o.last = 1.8
        o.step(b'',2,moving=True)
        assert not o.current(2) and o.work is None
        o.accept('书',3)
        assert not o.current(3)
        o.accept('书',3.8)
        text = o.describe(4)
        assert '此前可能有杯子' in text and '当前灰度分类可能有书' in text
        o.accept('书',4.5)
        o.clear()
        assert '书' not in o.describe(5) and not o.prior
    finally:
        o.close()


def test_zone_history_stops_with_multiple_faces():
    s=Spatial()
    for i,x in enumerate([60]*4+[260]*4):
        s.observe(i*.2,1,x,120,None)
    assert '右侧，此前在左侧' in s.describe(1.5,1)
    s.observe(1.6,2,0,0,None)
    assert not s.zones
    assert s.position is None


def test_one_spatial_hint_per_turn_and_no_retention(monkeypatch):
    monkeypatch.setattr(sideband.threading.Thread,'start',lambda _:None)
    obs=sideband.Observer('test',sideband.Budget(True,True,True))
    try:
        obs.spatial=Spatial()
        obs.objects=Objects(lambda _: None)
        for i in range(22):
            now=1+i*.25
            obs.spatial.observe(now,0,0,0,None)
            obs.context.vision(0,now)
            obs.context.activity('session.input_transcript.delta',now)
            if i==4:
                assert obs.view_note(now)
        assert not obs.view_note(now)
        obs.context.activity('session.output_transcript.delta',now+.1)
        obs.context.activity('session.input_transcript.delta',now+.5)
        assert not obs.view_note(now+.5)  # A pause alone is not a new view.
        for i in range(1,17):
            t=now+i*.25
            obs.spatial.observe(t,2,0,0,None)
            obs.context.vision(2,t)
        obs.context.activity('session.input_transcript.delta',t)
        assert '多张脸' in obs.view_note(t)
        obs.reset_view()
        assert obs.spatial is obs.objects is None
    finally:
        obs.close()


def test_local_object_without_face_then_direction_correction(monkeypatch):
    monkeypatch.setattr(sideband.threading.Thread, 'start', lambda _: None)
    obs = sideband.Observer('test', sideband.Budget(True, True, True))
    try:
        obs.spatial = Spatial()
        obs.objects = Objects(lambda _: None)
        obs.context.activity('session.input_transcript.delta', 1)
        obs.spatial.observe(1, 0, 0, 0, None)
        obs.objects.accept('杯子', .1)
        obs.objects.accept('杯子', .9)
        first = obs.view_note(1)
        assert '杯子' in first and '方向未知' in first
        for t in (1.6, 1.9, 2.15):
            obs.observe(1, t, (0, 0), 120, geometry=(30, 0))
            obs.spatial.observe(t, 1, 205, 120, (30, 0))
        second = obs.view_note(2.15)
        assert '右侧' in second and '此前在' not in second
        for t in (2.6, 2.9, 3.2):
            obs.spatial.observe(t, 1, 110, 120, (30, 0))
        assert '左侧' in obs.spatial.position and not obs.view_note(3.2)
    finally:
        obs.close()


def test_small_motion_retains_local_candidate_but_blocks_sharing():
    c = Change()
    c.step(frame(), 1)
    c.step(frame(patch=True), 1.2)
    assert c.moving and not c.displaced
    c.step(bytes([150])*9600 + bytes([50])*9600, 1.4)
    assert c.moving and c.displaced


@pytest.mark.parametrize('x,answer', [(80,'你在我的左侧'), (160,'你在我正前方'), (240,'你在我的右侧')])
def test_direction_script(x, answer):
    spatial = Spatial()
    for t in (1,1.2,1.4):
        spatial.observe(t,1,x,120,None)
    assert answer in spatial.describe(1.5,1,current=True)


def test_weak_object_needs_three_hits_and_resets():
    obj = Objects(lambda _: None)
    try:
        for t in (1,1.8):
            obj.accept('~书',t)
            assert obj.current(t) is None
        obj.accept('~杯子',2.6)
        assert obj.current(2.6) is None
        obj.accept('~杯子',3.4)
        assert obj.current(3.4) is None
        obj.accept('~杯子',4.2)
        assert obj.current(4.2) == '杯子' and '~' not in obj.describe(4.2)
        obj.clear()
        obj.accept('~杯子',5)
        assert obj.current(5) is None
    finally:
        obj.close()


def test_calibrated_stream_direction_does_not_mirror_twice(monkeypatch):
    monkeypatch.setattr(sideband.threading.Thread, 'start', lambda _: None)
    monkeypatch.setattr(Objects, 'step', lambda *args, **kwargs: None)
    obs = sideband.Observer('test', sideband.Budget(True, True, True))
    try:
        for i, (sensor_x, expected) in enumerate([(65,'右侧'),(254,'左侧')]):
            for dt in (0, .25, .5):
                now = 1 + i*2 + dt
                obs.observe(1,now,(0,0),120,geometry=(30,0))
                obs.view(now,1,sensor_x,120,(30,0),frame())
            obs.context.activity('session.input_transcript.delta',now)
            assert '你在我的'+expected in obs.view_note(now)
    finally:
        obs.close()


@pytest.mark.parametrize('label', ['杯子', '瓶子', '手机'])
def test_missed_detection_does_not_extend_or_erase_confirmation(label):
    obj = Objects(lambda _: None)
    try:
        obj.accept(label, 1)
        obj.accept(None, 1.4)
        obj.accept(label, 1.8)
        assert obj.current(1.8) == label
        obj.accept(None, 2.2)
        assert obj.current(2.25) == label
        assert obj.current(3.5) is None
        obj.accept(label, 3.6)
        assert obj.current(3.6) is None
    finally:
        obj.close()


def test_conflicting_or_displaced_object_invalidates_votes():
    obj = Objects(lambda _: None)
    try:
        for i, name in enumerate(('~杯子', None, '~杯子', '~杯子')):
            obj.accept(name, 1+.4*i)
        assert obj.current(2.3) == '杯子'
        obj.accept('瓶子', 2.5)
        assert obj.current(2.5) is None
        obj.last = 2.5
        obj.step(b'', 2.6, moving=True)
        obj.accept('瓶子', 2.9)
        assert obj.current(2.9) is None
        obj.accept('瓶子', 3.3)
        assert obj.current(3.3) == '瓶子'
    finally:
        obj.close()


def test_live_object_location_follows_box_not_face(monkeypatch):
    monkeypatch.setattr(sideband.threading.Thread,'start',lambda _:None)
    obs=sideband.Observer('test',sideband.Budget(True,True,True))
    try:
        obs.spatial=Spatial()
        obs.objects=Objects(lambda _:None)
        obs.objects.accept(('杯子',True),.3)
        obs.objects.accept(('杯子',True),.8)
        obs.spatial.observe(1,0,0,0,None)
        obs.context.activity('session.input_transcript.delta',1)
        hint=obs.view_note(1)
        assert '画面中央附近检测到的物品可能是杯子' in hint
        obs.objects.accept(('杯子',False),1.2)
        assert '中央' not in obs.objects.describe(1.3,live=True)
        obs.objects.accept(('手机',True),1.6)
        assert not obs.objects.current(1.6)
        obs.objects.accept(('手机',True),2)
        assert '杯子' not in obs.objects.describe(2,live=True)
        assert '手机' in obs.objects.describe(2,live=True)
    finally:
        obs.close()


def test_missing_local_label_does_not_override_view(monkeypatch):
    monkeypatch.setattr(sideband.threading.Thread,'start',lambda _:None)
    obs=sideband.Observer('test',sideband.Budget(True,True,True))
    try:
        obs.spatial=Spatial()
        obs.objects=Objects(lambda _:None)
        obs.frames.update(1,frame(320),True,None,False)
        obs.spatial.observe(1,0,0,0,None)
        obs.context.activity('session.input_transcript.delta',1)
        assert '没有可靠物品' not in obs.view_note(1)
    finally:
        obs.close()
