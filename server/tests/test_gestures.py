import json
import pytest

from gestures import HeadMotion
import vision
import sideband
from test_vision import packets

BASE = [(1,0), (0,1), (-1,0)]
NOD = BASE + [(10,1), (18,-1), (0,1)]
SHAKE = BASE + [(1,-20), (0,4), (2,20), (1,0)]


@pytest.mark.parametrize('poses,expected', [
    (NOD, ['nod']), (SHAKE, ['shake']), (NOD+NOD, ['nod']),
    (BASE*6, []), (BASE+[(0,24), (0,18), (0,1)], []),
    (BASE+[(18,1), (0,1), (0,1)], []),
    (BASE+[(13,20), (20,18), (0,0)], []),
    (BASE+[(11,1), None, (16,1), (1,0)], []),
    (NOD[:-1]+[(20,0)]*10+[(0,0)], []),
    (BASE+[(1,-18), (1,20), (1,25)], []),
])
def test_pose_sequences(poses, expected):
    detector = HeadMotion()
    assert list(filter(None, (detector.update(i*.3, p) for i,p in enumerate(poses)))) == expected


def test_gap():
    detector = HeadMotion()
    for i, pose in enumerate(NOD[:-1]):
        assert detector.update(i*.3, pose) is None
    assert detector.update(3, (0,0)) is None


def test_pose_blank():
    tracker = vision.Tracker(vision.detect_pose)
    try:
        for packet in packets(bytes(19200)):
            tracker.feed(packet, 1)
        tracker.work[2].result(4)
        assert tracker.poll(1.2)[5] == 0
        assert tracker.pose is None
    finally:
        tracker.close()


@pytest.mark.parametrize('poses,count,expected', [(NOD,1,'点头'),(SHAKE,1,'摇头'),(NOD,2,None)])
def test_sideband(monkeypatch, poses, count, expected):
    monkeypatch.setattr(sideband.threading.Thread, 'start', lambda self: None)
    obs = sideband.Observer('test', sideband.Budget(True))
    now = sideband.time.monotonic()
    sent = []
    for i, pose in enumerate(poses):
        obs.observe(count, now-(len(poses)-1-i)*.3, pose)

    class WS:
        def send(self, raw):
            sent.append(json.loads(raw))

        def recv(self, timeout):
            return '{"type":"session.closed"}'

    obs.pump(WS())
    if expected:
        assert len(sent) == 1
        assert sent[0]['type'] == 'session.thinking.append'
        assert expected in sent[0]['content']
    else:
        assert not sent


@pytest.mark.parametrize('samples,expected', [
    ([(0,0,100),(1,0,101),(16,0,110),(0,0,102)], ['nod']),
    ([(0,0,100),(1,0,101),(16,0,101),(0,0,102)], []),
    ([(0,0,100),(1,0,101),(0,0,115),(0,0,102)], []),
    ([(0,0,100),(0,0,100),(0,-11,100),(0,13,100),(0,2,100)], ['shake']),
    ([(0,0,100),(0,0,100),(0,-11,100),(0,6,100),(0,2,100)], []),
])
def test_fast(samples, expected):
    detector = HeadMotion()
    assert list(filter(None, (detector.update(i*.18, (p,y),cy)
                               for i,(p,y,cy) in enumerate(samples)))) == expected


def test_shake_after_history(monkeypatch):
    monkeypatch.setattr(sideband.threading.Thread, 'start', lambda self: None)
    clock = [0.]
    monkeypatch.setattr(sideband.time, 'monotonic', lambda: clock[0])
    obs = sideband.Observer('test', sideband.Budget(True))
    sent = []

    class WS:
        def send(self, raw):
            sent.append(json.loads(raw)['content'])

        def recv(self, timeout):
            clock[0] += .2
            i = round(clock[0]*5)
            obs.observe(1, clock[0], {19:(0,-15),20:(0,14)}.get(i,(0,0)), 100)
            if i in (17,21):
                return '{"type":"session.input_transcript.delta"}'
            if i > 22:
                return '{"type":"session.closed"}'
            raise TimeoutError
    obs.pump(WS())
    assert len(sent) == 2 and '摇头' in sent[1]


@pytest.mark.parametrize('direction', [-1, 1])
def test_clear_shake_before_center(direction):
    detector = HeadMotion()
    sequence = [0, 0, -18, 2, 17, 10, 0, -16, 0, 16, 0]
    events = [(i, kind) for i, yaw in enumerate(sequence)
              if (kind := detector.update(i*.2, (1, direction*yaw)))]
    assert events == [(4, 'shake')]
    assert detector.phase == 'cross'


def test_lighter_shake_requires_return():
    detector = HeadMotion()
    for i, yaw in enumerate([0, 0, -8, 1, 14]):
        assert detector.update(i*.2, (0, yaw)) is None
    assert detector.update(1., (0, 2)) == 'shake'
    assert detector.phase == 'return'


def test_slow_scan_is_not_shake():
    detector = HeadMotion()
    for i, yaw in enumerate([0,0,-20,-18,-14,-6,1,7,15,20,0]):
        assert detector.update(i*.3, (0, yaw)) is None


def test_nod_partial_return():
    detector = HeadMotion()
    for i, pitch in enumerate([0, 0, 13, 19]):
        assert detector.update(i*.2, (pitch, 0)) is None
    assert detector.update(.8, (9, 0)) == 'nod'
