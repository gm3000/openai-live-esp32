import pytest
import json
import time
import metrics
import sideband
import tool_receipts
from test_visual_context import query


@pytest.mark.parametrize("alpha", [False, True])
def test_spoken_question_only_and_no_narration_on_scene_change(monkeypatch, alpha):
    monkeypatch.setattr(sideband.Observer, "run", lambda self: None)
    obs = sideband.Observer("test", sideband.Budget(not alpha, not alpha, True, demand_only=True))
    obs.hint = lambda *a: (_ for _ in ()).throw(
        AssertionError("unrequested description")
    )
    obs.context.device(dict(actions=1, tracking=1, speaking=0, mood=0))
    calls = []

    def lookup(*args):
        calls.append(args)
        return dict(observation="杯子")

    obs.lookup.source = lookup
    sent = []
    speech = dict(type="session.input_transcript.delta", delta="手里是什么")
    queue = [
        speech,
        *query(),
        dict(type="session.output_transcript.delta", delta="杯子"),
        *query(cid="duplicate"),
        dict(type="session.input_transcript.delta", delta="请点头"),
        dict(type="session.closed"),
    ]

    class WS:
        def send(self, msg):
            sent.append(json.loads(msg))

        def recv(self, timeout):
            obs.latest.append((time.monotonic(), "画面变化", True))
            if sent and not alpha:
                obs.signals.append((time.monotonic(), "nod"))
            return json.dumps(queue.pop(0))

    obs.pump(WS())
    assert len(calls) == 1
    assert [s["type"] for s in sent] == ["response.item.create", "response.create"]
    assert "杯子" in sent[0]["item"]["output"]


def test_follow_frame(monkeypatch):
    rows = []
    monkeypatch.setattr(metrics, "record", lambda **sample: rows.append(sample))
    fields = [0] * len(metrics.NATURAL)
    fields[0] = 12000
    base = b"T205" + metrics.NATURAL_FORMAT.pack(*fields) + bytes(tool_receipts.SIZE)

    def packet(status):
        return (base + metrics.FOLLOW.pack(4, 3, status, 11000)).ljust(960, b"\0")

    assert metrics.receive(packet(2))
    assert rows[0]["follow_steps"] == 3 and rows[0]["follow_attempts"] == 4
    assert rows[0]["follow_result"] == 2 and rows[0]["follow_age_ms"] == 1000
    assert not metrics.receive(packet(7))
    assert not metrics.receive(packet(0)[:-1] + b"x")


def test_camera_disconnect_returns_one_failure_and_never_reads_replacement(monkeypatch):
    monkeypatch.setattr(sideband.Observer, "run", lambda self: None)
    for reconnect in (True, False):
        obs = sideband.Observer("test", sideband.Budget(True, True, True, demand_only=True))
        obs.context.device(dict(actions=0, tracking=1, speaking=0, mood=0))
        sent = []
        queue = [dict(type="session.input_transcript.delta", delta="能看到我吗"),
                 *query(cid="lost"), dict(type="session.closed")]

        class WS:
            def send(self, msg):
                sent.append(json.loads(msg))

            def recv(self, timeout):
                if len(queue) == 2:
                    obs.disconnect()
                    if reconnect:
                        obs.resume_until = 0
                        obs.context.device(dict(actions=0, tracking=1, speaking=0, mood=0))
                        obs.lookup.source = lambda *a: dict(observation="replacement")
                return json.dumps(queue.pop(0))

        obs.pump(WS())
        assert [s["type"] for s in sent] == ["response.item.create", "response.create"]
        assert sent[0]["item"]["call_id"] == "lost"
        assert json.loads(sent[0]["item"]["output"])["error"] == "inactive"


@pytest.mark.parametrize('case', ['retry','off','manual','expired','issued','interrupted'])
def test_alpha_pending_delegation_only_after_proven_retry(monkeypatch, case):
    monkeypatch.setattr(sideband.Observer, 'run', lambda self: None)
    budget = sideband.Budget(contextual=True,clock=True,demand_only=True)
    budget.alpha_vision = True
    obs = sideband.Observer('test', budget)
    status = dict(peer=1,tracking=1,actions=0,misses=8,uptime_ms=5000)
    budget.report_switches(status)
    q=obs.lookup
    now=time.monotonic()
    q.input(now, 1, '上一条')
    events=query()
    split=3 if case=='issued' else 2
    for event in events[:split]:
        q.event(now,event)
    obs.disconnect()
    lost=time.monotonic()
    for event in events[split:]:
        q.event(lost,event)
    assert obs.recover_lookup(lost) == (case!='issued')
    obs.resume_until=0
    q.source=lambda *a:dict(observation='fresh')
    budget.report_switches(dict(status,misses=8 if case=='manual' else 9,
                                tracking=int(case!='off'),uptime_ms=6200))
    if case=='interrupted':
        q.input(lost+.1, 2, '新问题')
    if case=='retry':
        assert obs.recover_lookup(lost+.1)
    obs.frame_at=lost+.2
    assert not obs.recover_lookup(lost+(1.1 if case=='expired' else .3))
    result=q.take(lost+.4, True)
    if case=='interrupted':
        assert result is None
        return
    output=json.loads(json.loads(result[0])['item']['output'])
    if case=='retry':
        assert output['observation']=='fresh'
    else:
        assert output['error']=='inactive'


@pytest.mark.parametrize('stage', ['after_frame','before_frame','during_gap','manual','repeat_failure'])
def test_alpha_retry_before_delegation(monkeypatch, stage):
    """Observed Alpha 7.6.4 timing: input, socket loss, reconnect, delegation."""
    monkeypatch.setattr(sideband.Observer, 'run', lambda self: None)
    ticks = [0.]
    monkeypatch.setattr(sideband.time, 'monotonic', lambda: ticks[0])
    budget = sideband.Budget(contextual=True, clock=True, demand_only=True)
    budget.alpha_vision = True
    obs = sideband.Observer('test', budget)
    old = dict(peer=1, tracking=1, actions=0, misses=15, uptime_ms=6189797)
    budget.report_switches(old)
    q = obs.lookup
    if stage != 'during_gap':
        q.input(.1, 1, '这个呢')
    ticks[0] = .76
    obs.disconnect()
    if stage == 'during_gap':
        obs.parked_input(.8)
    assert not q.transcript
    ticks[0] = .939
    obs.resume_until = 0
    q.source = lambda *a: dict(observation='fresh')
    budget.report_switches(dict(old, uptime_ms=6190729,
                                misses={'manual':15,'repeat_failure':17}.get(stage,16)))
    events = query()
    events[2]['event']['item']['arguments'] = json.dumps(dict(compare=False, question='手里是什么'))
    if stage == 'before_frame':
        q.event(.95,events.pop(0))
    obs.frame_at = 1.121
    assert not obs.recover_lookup(1.13)
    for event in events:
        q.event(3.24,event)
    result = q.take(3.25, True)
    output = json.loads(json.loads(result[0])['item']['output'])
    if stage in ('manual','repeat_failure'):
        assert output['error']=='inactive'
    else:
        assert output['observation']=='fresh'


def test_t206_diagnostics_and_padding(monkeypatch):
    rows=[]
    monkeypatch.setattr(metrics,'record',lambda **sample:rows.append(sample))
    base=b'T206'+bytes(metrics.NATURAL_FORMAT.size+tool_receipts.SIZE+metrics.FOLLOW.size)
    def packet(reason):
        return (base+metrics.VISION.pack(8,70,22,678,3,1,2,0,7,reason)).ljust(960,b'\0')
    assert metrics.receive(packet(4))
    assert rows[0]['vision_wait_ms']==678 and rows[0]['vision_slow']==3
    assert not metrics.receive(packet(8))
    assert not metrics.receive(packet(4)[:-1]+b'x')


def test_t207_image_counters(monkeypatch):
    rows=[]
    monkeypatch.setattr(metrics,'record',lambda **sample:rows.append(sample))
    base=b'T207'+bytes(metrics.NATURAL_FORMAT.size+tool_receipts.SIZE+metrics.FOLLOW.size)
    frame=(base+metrics.VISION.pack(1,2,3,4,5,6,7,8,9,2)+
           metrics.IMAGE.pack(10,52000,60,2500,560000,2**32+7,4800,2**33,9,680000,123)).ljust(960,b'\0')
    assert metrics.receive(frame)
    assert rows[0]['image_seal_us']==2**32+7
    assert rows[0]['image_tcp_us']==4800 and rows[0]['image_open_us']==123
    assert rows[0]['vision_reconnect_reason']==2
    assert not metrics.receive(frame[:-1]+b'x')


def test_t208_audio_priority(monkeypatch):
    rows = []
    monkeypatch.setattr(metrics, 'record', lambda **sample: rows.append(sample))
    base = b'T208'+bytes(metrics.NATURAL_FORMAT.size+tool_receipts.SIZE+metrics.FOLLOW.size+
                         metrics.VISION.size+metrics.IMAGE.size)
    def packet(level):
        return (base+metrics.AUDIO.pack(10,3,2,1,8,15300,5,7,0,level)).ljust(960,b'\0')
    assert metrics.receive(packet(2))
    assert rows[0]['rtp_playout_gaps'] == 8 and rows[0]['rtp_jitter_us'] == 15300
    assert rows[0]['vision_pressure'] == 2
    assert not metrics.receive(packet(3))
    assert not metrics.receive(packet(0)[:-1]+b'x')


def test_t210_playback_supply(monkeypatch):
    rows = []
    monkeypatch.setattr(metrics, 'record', lambda **sample: rows.append(sample))
    base = b'T210'+bytes(metrics.NATURAL_FORMAT.size+tool_receipts.SIZE+metrics.FOLLOW.size+
                         metrics.VISION.size+metrics.IMAGE.size+metrics.AUDIO.size+metrics.RECOVERY.size)
    def packet(queued=1, prime=240, phase=3):
        return (base+metrics.SUPPLY.pack(4,2,1,70,5,2,queued,90000,3,5,prime,1,48000,2,
                                          960,9000,24000,300000,2,phase,13)).ljust(960,b'\0')
    assert metrics.receive(packet())
    assert rows[0]['rtp_expired_gaps'] == 4 and rows[0]['rtp_pressure_gaps'] == 2
    assert rows[0]['supply_queued'] == 1 and rows[0]['last_prime_ms'] == 240
    assert rows[0]['voiced_samples'] == 960 and rows[0]['rx_queue_age_max_us'] == 300000
    assert rows[0]['audio_trial'] == 3 and rows[0]['trial_steps'] == 13
    assert not metrics.receive(packet(phase=6))
    assert not metrics.receive(packet(6))
    assert not metrics.receive(packet(prime=421))
    assert not metrics.receive(packet()[:-1]+b'x')


def test_t209_recovery(monkeypatch):
    rows = []
    monkeypatch.setattr(metrics, 'record', lambda **sample: rows.append(sample))
    base = b'T209'+bytes(metrics.NATURAL_FORMAT.size+tool_receipts.SIZE+metrics.FOLLOW.size+
                         metrics.VISION.size+metrics.IMAGE.size+metrics.AUDIO.size)
    def packet(wait):
        return (base+metrics.RECOVERY.pack(42,125,1,0,wait,240,3,0,1,4,71000)).ljust(960,b'\0')
    assert metrics.receive(packet(80))
    assert rows[0]['udp_packets'] == 42 and rows[0]['plc_frames'] == 3
    assert rows[0]['cut_packets'] == 4 and rows[0]['control_cycle_max_us'] == 71000
    assert not metrics.receive(packet(200))
    assert not metrics.receive(packet(40)[:-1]+b'x')
