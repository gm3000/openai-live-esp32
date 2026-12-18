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
