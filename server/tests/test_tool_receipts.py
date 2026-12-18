import json
import time
import pytest
import metrics
import tool_receipts as tr
import home_tools
from test_home_tools import call, operation


@pytest.fixture
def log(monkeypatch):
    store = tr.History()
    monkeypatch.setattr(tr, "history", store)
    return store


def event(name="set_expression", cid="call_1"):
    return dict(
        type="response.event",
        event=dict(
            type="response.output_item.done",
            item=dict(
                type="function_call", call_id=cid, name=name, arguments="sensitive"
            ),
        ),
    )


def packet(code=1):
    data = (
        b"T204"
        + bytes(metrics.NATURAL_FORMAT.size)
        + tr.ENTRY.pack(0x970624995EBFE0A9, code, 42300)
    )
    return data.ljust(960, b"\0")


@pytest.mark.parametrize("early", [True, False])
@pytest.mark.parametrize("code", range(1, 8))
def test_binary_receipt_and_duplicate_order(log, monkeypatch, early, code):
    samples = []
    monkeypatch.setattr(metrics, "record", lambda **k: samples.append(k))
    assert tr.tag("call_1") == 0x970624995EBFE0A9
    t = tr.Turn()
    if early:
        assert metrics.receive(packet(code))
    t.event(event(), time.monotonic())
    assert metrics.receive(packet(code))
    assert metrics.receive(packet(2))
    t.event(event(), time.monotonic())
    snapshot = log.snapshot()
    (row,) = snapshot["rows"]
    assert row["state"] == tr.STATUS[code] and row["ms"] == 42 and snapshot["device"]
    for private in ("sensitive", "call_1", str(tr.tag("call_1"))):
        assert private not in json.dumps([samples, snapshot])


def test_invalid_never_marks_device(log):
    assert not metrics.receive(packet(9))
    assert not metrics.receive(packet()[:-1] + b"x")
    assert not metrics.receive(b"T093" + packet()[4:])
    assert not log.snapshot()["device"]


def test_timeout_once_and_late_receipt(log):
    now = time.monotonic()
    t = tr.Turn()
    t.event(event(), now)
    assert not t.notice(now + 9)
    assert "超时未确认" in t.notice(now + 10)
    assert t.notice(now + 11) is None
    log.device([(tr.tag("call_1"), "已接受", 21)], now + 12)
    (row,) = log.snapshot()["rows"]
    assert row["state"] == "已接受" and row["late"] and row["ms"] == 21


def test_interrupt_no_late_notice(log):
    now = time.monotonic()
    t = tr.Turn()
    t.event(event(), now)
    t.event(dict(type="session.input_transcript.delta", delta="private"), now + 1)
    log.device([(tr.tag("call_1"), "失败", 44)], now + 2)
    assert not t.notice(now + 3)
    assert not log.snapshot()["observed"]
    assert "private" not in json.dumps(log.snapshot())


def test_home_and_device_isolation(log, tmp_path, monkeypatch):
    monkeypatch.setattr(home_tools, "DB", tmp_path / "temp.db")
    t = tr.Turn()
    c = home_tools.Calls("test")
    for e in [dict(type="session.input_transcript.delta", delta="private")] + call(
        operation(kind="memory", text="private")
    ):
        t.event(e, time.monotonic())
        c.event(e, time.monotonic())
    c.future.result(timeout=1)
    assert metrics.receive(packet())
    assert log.snapshot()["rows"][0]["state"] == "待确认"
    assert "disabled" in c.take(time.monotonic())[0]
    (row,) = log.snapshot()["rows"]
    assert row["tool"] == "记忆 · 添加" and row["state"] == "已禁用"
    assert "private" not in json.dumps(row)


def test_history_bound_and_untrusted_name(log):
    t = tr.Turn()
    for i in range(50):
        t.event(event("countdown", str(i)), time.monotonic())
    t.event(event("private", "untrusted"), time.monotonic())
    assert len(log.snapshot()["rows"]) == 40
    assert "private" not in json.dumps(log.snapshot())


def test_search(log):
    t = tr.Turn()
    now = time.monotonic()
    for stage in ("added", "done"):
        t.event(
            dict(
                type="response.event",
                event=dict(
                    type="response.output_item." + stage,
                    item=dict(type="web_search_call", id="ws_1", status="completed"),
                ),
            ),
            now,
        )
        now += 0.75
    (row,) = log.snapshot()["rows"]
    assert row["state"] == "完成" and row["ms"] == 750
