import json
from concurrent.futures import Future

import pytest

from perception import Expression, Fusion, Hands, Scene, features, hand_shape, heart
import sideband
import vision
from test_vision import packets


def series(scene, steps, start=0):
    events = []
    for i, (size, roll, yaw) in enumerate(steps):
        events.extend(scene.update(start+i*.25, (0,yaw), (size,roll)))
    return events


BASE = [(40,0,0)]*6


def test_distance_and_orientation():
    assert series(Scene(), BASE+[(56,0,0)]*7+BASE) == ['closer','farther']
    assert series(Scene(), BASE+[(28,0,0)]*7) == ['farther']
    assert series(Scene(), BASE+[(34,20,0)]*9) == ['tilt']
    assert series(Scene(), BASE+[(28,0,30)]*7+BASE) == ['away','front']
    assert series(Scene(), BASE+[(25,0,30),(30,0,-30)]+BASE) == []
    assert series(Scene(), BASE+[(45,0,0),(36,0,0)]*7) == []
    scene = Scene()
    series(scene, BASE)
    assert series(scene, [(60,0,0)]*8, start=5) == []


def palm(x=60, curled=False):
    points = [(x,20),(x-8,28),(x-10,40),(x-10,48)]
    for dx in (-5,0,5,9):
        points.extend([(x+dx,34),(x+dx,41),(x+dx,35 if curled else 49)])
    return points


def test_hand_shape_and_hold():
    assert hand_shape([None]*16) is None
    assert hand_shape(palm())[0] == 'palm'
    assert hand_shape(palm(curled=True))[0] == 'thumb'
    hands = Hands()
    events = [hands.update(t*.25,[palm(curled=True)]) for t in range(9)]
    assert [e for e in events if e] == ['thumb']
    assert Hands().update(0, []) is None


@pytest.mark.parametrize('xs,expected', [
    ([60,80,60], 'wave'),([60,40,60], 'wave'),
    ([60,70,80],None),([60,63,59],None)])
def test_wave(xs, expected):
    hands = Hands()
    for i,x in enumerate(xs):
        event = hands.update(i*.3,[palm(x)])
    assert event == expected


def test_two_hand_heart():
    a,b = palm(60),palm(94)
    assert not heart(a,b)
    a[3],b[3] = (76,30),(78,30)
    a[6],b[6] = (76,44),(78,44)
    assert heart(a,b)
    hands = Hands()
    assert not hands.update(0,[a,b])
    assert hands.update(.4,[a,b]) == 'heart'
    a[6] = None
    assert not heart(a,b)


def test_landmark_geometry():
    face = [[(20,50),(24,50)],[(40,50),(44,50)],[(20,55),(28,55)],
            [(36,55),(44,55)],[(24,40),(32,41),(40,40),(32,39)]]
    assert features(face) == pytest.approx((.8,0,.4,.25))
    assert features([[(x*2+14,y*2+20) for x,y in region] for region in face]) == pytest.approx((.8,0,.4,.25))
    face[1] = face[0]
    assert features(face) is None


@pytest.mark.parametrize('values,label', [
    ((.9,.04,.4,.25),'smile'), ((.8,0,.33,.2),'brow'),
    ((.8,.04,.4,.25),None), ((.92,0,.4,.25),None), (None,None)])
def test_change_from_neutral(values,label):
    f = Expression()
    for i in range(4):
        assert f.update(i*.6,(.8,0,.4,.25)) is None
    assert f.update(2.4,values) is None
    assert f.update(3.,values) == label


def test_latest_and_priority():
    f = Fusion()
    f.add(0, ['closer','tilt','not-valid'])
    f.add(.1,['farther','wave','thumb'])
    assert not f.take(.11)
    _, text = f.take(.3)
    assert '竖大拇指' in text and '远离' in text and '靠近' not in text
    f.add(2,['heart'])
    assert not f.take(2.5,answer=True)
    assert not f.take(4.)
    f.add(5,['smile'])
    assert not f.take(8)


def test_pipeline_and_reset(monkeypatch):
    monkeypatch.setattr(sideband.threading.Thread,'start',lambda _:None)
    clock = [0.]
    monkeypatch.setattr(sideband.time,'monotonic',lambda:clock[0])
    obs = sideband.Observer('test', sideband.Budget(True,True))
    sent = []

    class WS:
        def send(self,raw):
            sent.append(json.loads(raw))

        def recv(self,timeout):
            clock[0] += .25
            now = clock[0]
            if now > 5:
                return '{"type":"session.closed"}'
            obs.observe(1,now,(0,0))
            obs.scene_update(now,(0,0),(40 if now < 2 else 56,0),None)
            raise TimeoutError

    obs.pump(WS())
    assert len(sent) == 1 and '靠近' in sent[0]['content']
    assert sent[0]['type'] == 'session.thinking.append'
    obs.fusion.add(6,['thumb'])
    obs.observe(2,6.1)
    assert obs.scene is None and not obs.fusion.pending


def test_secondary_busy_and_stale(monkeypatch):
    worker = vision.Details()
    future = Future()
    tasks = []
    def submit(*args):
        tasks.append(1)
        return future
    monkeypatch.setattr(worker.pool, 'submit', submit)
    try:
        assert worker.step(0,b'',True) is None
        assert worker.step(.4,b'',True) is None
        assert len(tasks)==1
        worker.reset()
        future.set_result([])
        assert worker.step(.5,b'',True) is None
        assert worker.late == 1
        assert worker.step(2,b'',True) is None
        assert worker.late == 2
    finally:
        worker.close()


def test_native_no_subject():
    import scene_check
    scene_check.check()


def test_pose_packet_unchanged():
    t=vision.Tracker(vision.detect_scene)
    try:
        for packet in packets(bytes(19200)):
            t.feed(packet,1)
        t.work[2].result(4)
        reply=t.poll(1.25)
        assert reply == b'Gabcd'.ljust(960,b'\0')
        assert t.image_for_detail is None
    finally:
        t.close()


def test_single_observer_discards_pending_on_pause(monkeypatch):
    monkeypatch.setattr(sideband.threading.Thread, 'start', lambda _: None)
    clock = [0.]
    monkeypatch.setattr(sideband.time, 'monotonic', lambda: clock[0])
    obs = sideband.Observer('test', sideband.Budget(True, True))
    obs.fusion.add(0, ['thumb'])
    sent = []

    class WS:
        def send(self, raw):
            sent.append(raw)

        def recv(self, timeout):
            clock[0] += .25
            if clock[0] == .25:
                return '{"type":"session.paused"}'
            if clock[0] == .5:
                return '{"type":"session.resumed"}'
            if clock[0] > 3:
                return '{"type":"session.closed"}'
            raise TimeoutError

    obs.pump(WS())
    assert not sent


def test_hand_pipeline_no_raw_data(monkeypatch):
    monkeypatch.setattr(sideband.threading.Thread, 'start', lambda _: None)
    clock = [0.]
    monkeypatch.setattr(sideband.time, 'monotonic', lambda: clock[0])
    budget = sideband.Budget(True, True)
    obs = sideband.Observer('test', budget)
    sent = []

    class WS:
        def send(self, raw):
            sent.append(json.loads(raw))

        def recv(self, timeout):
            clock[0] += .25
            t = clock[0]
            if t > 3:
                return '{"type":"session.closed"}'
            obs.observe(1,t,(0,0),120)
            obs.scene_update(t,(0,0),(44,0),('hands',t,[palm(64,curled=True)]))
            raise TimeoutError

    obs.pump(WS())
    assert len(sent) == 1
    assert sent[0]['content'] == '镜头疑似：竖大拇指'
    assert set(sent[0]) == {'type','event_id','delegation_id','content'}
    assert sent[0]['type'] == 'session.thinking.append'
    obs.fusion.add(3, ['smile'])
    obs.close()
    fresh = sideband.Observer('test', budget)
    assert fresh.scene is None and fresh.fusion.take(4) is None


def test_secondary_detector_error_backoff(monkeypatch):
    worker = vision.Details()
    failed = Future()
    failed.set_exception(RuntimeError())
    monkeypatch.setattr(worker.pool, 'submit', lambda *args: failed)
    try:
        assert worker.step(0,b'',True) is None
        assert worker.step(.3,b'',True) is None
        assert worker.errors == 1 and not worker.work
        worker.step(1,b'',True)
        assert worker.work is None
        worker.step(2.4,b'',True)
        assert worker.work is not None
    finally:
        worker.close()


def test_smile_survives_close_followup():
    f = Fusion()
    f.add(0, ['closer'])
    assert '靠近' in f.take(.6)[1]
    f.add(.7, ['smile'])
    assert f.take(1.4) is None
    assert '微笑' in f.take(2.3)[1]


def test_moderate_turn_and_retreat():
    assert series(Scene(), BASE+[(40,0,-19)]*5+BASE) == ['away','front']
    assert series(Scene(), BASE+[(33,0,0)]*6) == ['farther']
    assert series(Scene(), BASE+[(40,13,0)]*4) == ['tilt']


def test_landmark_tilt_with_missing_roll():
    from perception import eye_angle
    angle = eye_angle([[(10,10),(12,10)],[(30,15),(32,15)]])
    assert 13 < angle < 15
    s = Scene()
    assert not s.update(0.,(0,0),(42,float('nan')),('landmarks',0.,(angle,None)))
    assert s.update(.4,(0,0),(42,0)) == ['tilt']
    assert not s.update(.7,(0,0),(42,0))


def test_partial_wrist_heart():
    a,b = palm(60),palm(94)
    a[3],b[3] = (73,30),(81,30)
    a[6],b[6] = (74,44),(80,44)
    a[0] = None
    assert heart(a,b)
    b[6] = (80,23)
    assert not heart(a,b)


def test_wave_one_missed_sample():
    h = Hands()
    assert not h.update(0,[palm(60)])
    assert not h.update(.3,[palm(74)])
    assert not h.update(.55,[])
    assert h.update(.85,[palm(62)]) == 'wave'


def test_brow_requires_multiple_observations():
    f = Expression()
    for i in range(4):
        assert not f.update(.8*i,(.8,0,.4,.25))
    assert not f.update(3.2,(.8,0,.368,.224))
    assert not f.update(4.1,None)
    assert f.update(5.0,(.8,0,.368,.224)) == 'brow'
    assert not f.update(5.8,(.8,0,.368,.224))


def test_heart_occluded_tip_and_missed_sample():
    from perception import heart_candidate
    a,b = palm(60),palm(94)
    a[3], b[3] = (76,29),(79,29)
    a[6], b[6] = None,(79,46)
    a[5] = (72,43)
    assert heart_candidate(a,b)
    hands = Hands()
    assert not hands.update(0,[a,b])
    assert not hands.update(.23,[])
    assert hands.update(.48,[a,b]) == 'heart'
    assert not hands.update(.74,[a,b])
    b[6] = None
    assert not heart_candidate(a,b)
    assert not heart_candidate(palm(),palm(90))


def test_short_loss_background_only(monkeypatch):
    from concurrent.futures import Future
    monkeypatch.setattr(vision, 'detect_scene', lambda _: None)
    tracker=vision.Tracker(vision.detect_scene)
    image = bytes(19200)
    def sample(t,count):
        result = Future()
        result.set_result((count,140,100,(0,0) if count==1 else None,(44,0),image))
        tracker.work = b'test',t-.1,result
        return tracker.poll(t)
    try:
        sample(1,1)
        assert sample(1.5,0) == b'Gtest'.ljust(960,b'\0')
        assert tracker.image_for_detail is image and tracker.pose is None
        assert tracker.geometry is None
        sample(3.5,0)
        assert tracker.image_for_detail is None
        sample(4,1)
        sample(4.1,2)
        assert tracker.image_for_detail is None
        sample(4.2,0)
        assert tracker.image_for_detail is None
    finally:
        tracker.close()


def test_no_pose_preserves_expression_and_hand_not_head(monkeypatch):
    monkeypatch.setattr(sideband.threading.Thread, 'start', lambda _:None)
    obs = sideband.Observer('test',sideband.Budget(True,True))
    for i in range(4):
        t = i*.5
        obs.observe(1,t,(0,0),120)
        obs.scene_update(t,(0,0),(45,0),('face',t,(.8,0,.4,.25)))
    for t in (2,2.6):
        obs.observe(0,t,detail_only=True)
        obs.scene_update(t,None,None,('face',t,(.9,.04,.4,.25)))
    assert 'smile' in obs.fusion.pending and not obs.motion.samples
    assert not obs.signals
    obs.observe(0,4.5)
    assert obs.scene is None and not obs.fusion.pending


def test_hand_delivery_does_not_wait_for_wave():
    f = Fusion()
    f.add(0,['heart'])
    assert '比心' in f.take(.06)[1]
    f.add(.45,['wave'])
    assert not f.take(.5)
    assert '挥手' in f.take(.63)[1]
    assert f.sent == ('wave',)


def test_thumb_with_another_hand_and_a_miss():
    h = Hands()
    thumb = palm(60,True)
    assert not h.update(0,[thumb,palm(95)])
    assert not h.update(.3,[])
    assert h.update(.6,[palm(95),thumb]) == 'thumb'
    assert not h.update(.9,[thumb])


def test_partial_thumb_needs_three_votes():
    h = Hands()
    thumb = palm(60,True)
    thumb[12] = thumb[15] = None
    assert hand_shape(thumb)[0] == 'partial'
    assert not h.update(0,[thumb])
    assert not h.update(.3,[thumb])
    assert not h.update(.6,[])
    assert h.update(.9,[thumb]) == 'thumb'


def test_release_then_raise_again_within_four_seconds():
    s = Scene()
    thumb = [palm(60,True)]
    events = []
    for i,data in enumerate([thumb,thumb,thumb,[],thumb,thumb,[],[],thumb,thumb,thumb]):
        events.extend(s.update(i*.3,(0,0),(45,0),('hands',i*.3,data)))
    assert events == ['thumb','thumb']


@pytest.mark.parametrize('bad', ['closed','sideways','pointing','open'])
def test_not_thumb(bad):
    points = palm(60,bad != 'open')
    if bad == 'closed':
        points[3] = (55,34)
    elif bad == 'sideways':
        points[3] = (40,43)
    elif bad == 'pointing':
        points[6] = (55,49)
    h = Hands()
    assert all(h.update(i*.3,[points]) is None for i in range(6))


def test_thumb_not_combined_across_distant_hands():
    h = Hands()
    assert not h.update(0,[palm(35,True)])
    assert not h.update(.4,[palm(120,True)])


def test_thumb_during_nod_is_sent_only_once():
    f = Fusion()
    f.add(0,['thumb','tilt'])
    assert not f.take(.1,answer=True)
    assert not f.take(.3)
    assert '竖大拇指' in f.take(.5)[1]
    assert not f.take(2.)
