import json
import time

import sideband
import pytest


def test_presence():
    p = sideband.Presence()
    events = [p.update(c, i*.3) for i, c in enumerate(
        [0]*7+[1]*12+[0]*4+[255]+[1]*3+[0]*7+[1]*4+[2]*5)]
    assert [e for e in events if e] == [sideband.FACTS[i] for i in (1, 0, 1, 2)]


def test_missing_frames_do_not_count_as_absence():
    p = sideband.Presence()
    for t in (0, .3, .6):
        p.update(1, t)
    for t in (1, 1.3, 4, 4.3, 4.6):
        assert p.update(0, t) is None
    assert p.stable == 1


def test_quiet_context_only(monkeypatch, capsys):
    class Socket:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def send(self, raw):
            self.msg = json.loads(raw)

        def recv(self, timeout):
            if not hasattr(self, 'msg'):
                time.sleep(.005)
                raise TimeoutError
            if not hasattr(self, 'played'):
                self.played = True
                return '{"type":"session.output_audio.delta","audio":"private"}'
            if not hasattr(self, 'ack'):
                self.ack = True
                return json.dumps(dict(type='session.thinking.appended',
                                       client_event_id=self.msg['event_id']))
            return '{"type":"session.closed"}'

    ws = Socket()
    monkeypatch.setattr(sideband.host, 'api_token', lambda: 'private')
    monkeypatch.setattr(sideband, 'connect', lambda *a, **kw: ws)
    observer = sideband.Observer('test')
    now = time.monotonic()
    for t in (now-.6, now-.3, now):
        observer.observe(1, t)
    observer.worker.join(2)
    assert observer.confirmed.is_set()
    assert not observer.worker.is_alive()
    assert ws.msg['type'] == 'session.thinking.append'
    assert ws.msg['delegation_id'] is None
    assert sideband.FACTS[1] in ws.msg['content']
    assert 'private' not in capsys.readouterr().out


def test_return_window():
    def eligible(middle):
        window = sideband.ReturnWindow()
        samples = [1]*12 + middle + [1]*4
        for index, count in enumerate(samples):
            window.sample(count, index*.2)
        return window.returned(index*.2)

    assert not eligible([0]*20)
    assert eligible([0]*45)
    assert not eligible([])
    assert not eligible([0]*12)
    assert not eligible([0]*100)
    assert not eligible([0]*10+[255]+[0]*10)
    assert not eligible([0]*10+[2]+[0]*10)


def test_camera_gap_never_means_return():
    window = sideband.ReturnWindow()
    for i in range(15):
        window.sample(1, i*.2)
    window.sample(0, 3)
    window.sample(1, 7)
    assert not window.returned(8)


def test_social_only_on_quiet_return(monkeypatch):
    monkeypatch.setattr(sideband.threading.Thread, 'start', lambda self: None)
    clock = [0.]
    monkeypatch.setattr(sideband.time, 'monotonic', lambda: clock[0])
    budget = sideband.Budget()

    def simulate(activity=None, end=12):
        obs = sideband.Observer('test', budget)
        modes = []
        start = clock[0]
        class WS:
            def send(self, raw):
                modes.append(json.loads(raw)['type'])

            def recv(self, timeout):
                clock[0] += .2
                age = clock[0]-start
                obs.observe(int(not 3 <= age < end), clock[0])
                if age > 14:
                    return '{"type":"session.closed"}'
                if activity and 11 < age < 12:
                    return json.dumps(dict(type=activity))
                raise TimeoutError

        obs.pump(WS())
        return modes

    assert simulate(end=7) == []
    assert simulate('session.input_transcript.delta', end=7) == ['session.thinking.append']
    assert simulate('session.input_transcript.delta') == ['session.thinking.append']
    assert simulate('session.output_transcript.delta') == []
    assert simulate('session.paused') == []
    assert simulate() == ['session.commentary.append']
    clock[0] += 90
    assert simulate() == []


def test_clock_survives_tracking_toggle_without_frames(monkeypatch):
    monkeypatch.setattr(sideband.threading.Thread,'start',lambda _:None)
    monkeypatch.setattr(sideband.threading.Thread,'is_alive',lambda _:True)
    budget = sideband.Budget(True, True, True, clock=True)
    budget.heartbeat('call', {'peer':1})
    obs = budget.parked
    assert obs.resume_until
    budget.heartbeat('call', {'peer':1})
    assert budget.attach('call') is obs and not obs.resume_until
    budget.release(obs)
    assert budget.parked is obs and not obs.frames.active and obs.resume_until
    budget.heartbeat('call', {'peer':0})
    assert obs.stop.is_set() and budget.parked is None


def test_clock_once_per_minute_without_vision(monkeypatch):
    monkeypatch.setattr(sideband.threading.Thread,'start',lambda _:None)
    budget = sideband.Budget(True, True, True, clock=True)
    budget.heartbeat('test', {'peer':1})
    ticks = [100.]
    monkeypatch.setattr(sideband.time, 'monotonic', lambda: ticks[0])
    stamps = iter(['星期日 23:59','星期日 23:59','星期一 00:00','星期一 00:01'])
    monkeypatch.setattr(sideband,'get_local_time',lambda:next(stamps))
    speech = dict(type='session.input_transcript.delta', delta='private')
    queue=[speech, speech, dict(type='session.paused'), speech,
           dict(type='session.resumed'),dict(type='session.closed')]
    sent = []
    class Socket:
        def recv(self, timeout):
            ticks[0]+=1.1
            return json.dumps(queue.pop(0))
        def send(self, text):
            sent.append(json.loads(text))
    budget.parked.pump(Socket())
    assert len(sent)==3 and all(t in msg['content'] for t,msg in zip(('23:59','00:00','00:01'),sent))
    assert all(s['type']=='session.thinking.append' for s in sent)


@pytest.mark.parametrize("behavior", [False, True])
def test_switch_reports_follow_heartbeat_and_camera_without_controlling_robot(monkeypatch,behavior):
    monkeypatch.setattr(sideband.threading.Thread, 'start', lambda _: None)
    ticks = [10.]
    monkeypatch.setattr(sideband.time, 'monotonic', lambda: ticks[0])
    monkeypatch.setattr(sideband, 'get_local_time', lambda: '09:00')
    budget = sideband.Budget(clock=True, contextual=True)
    budget.alpha_behavior = budget.alpha_view = behavior
    budget.heartbeat('test', dict(peer=1, tracking=0, actions=0))
    observer = budget.parked
    updates = iter([(0,0), (1,0), (1,1), (1,1), (2,1), (0,0)])
    sent = []

    class Socket:
        def send(self, message):
            sent.append(json.loads(message))

        def recv(self, timeout):
            ticks[0] += 1.1
            values = next(updates, None)
            if values is None:
                return json.dumps(dict(type='session.closed'))
            budget.report_switches(dict(peer=1, tracking=values[0], actions=values[1]))
            raise TimeoutError

    observer.pump(Socket())
    assert len(sent) == 4
    for event, pair in zip(sent, [(0,0), (1,0), (1,1), (0,0)]):
        assert event['type'] == 'session.thinking.append'
        assert 'SWITCHES tracking=%d actions=%d' % pair in event['content']
        assert ('center_head' in event['content']) == (behavior and bool(pair[1]))
        if behavior and pair[1]:
            assert '尚未执行' in event['content'] and 'set_expression' in event['content']


def test_alpha_tracking_reconnect_requires_recent_paired_peer(monkeypatch, capsys):
    monkeypatch.setattr(sideband.threading.Thread, 'start', lambda _: None)
    monkeypatch.setattr(sideband.host, 'api_token', lambda: 'private')
    budget = sideband.Budget(clock=True, contextual=True, demand_only=True)
    budget.alpha_vision = True
    obs = sideband.Observer('test', budget)
    delays = []
    monkeypatch.setattr(obs.stop, 'wait', lambda delay: delays.append(delay))
    attempts = []

    def offline(*args, **kw):
        attempts.append(True)
        if len(attempts) == 4:
            budget.switches = (time.monotonic()-10, 1, 0)
        raise TimeoutError('private')

    monkeypatch.setattr(sideband, 'connect', offline)
    budget.report_switches(dict(peer=1, tracking=1, actions=0))
    obs.run()
    assert len(attempts) == 4 and delays == [0,1,3,5,8]
    assert 'private' not in capsys.readouterr().out
