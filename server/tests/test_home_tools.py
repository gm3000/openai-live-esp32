import json
import time
import pytest

import broker
import home_tools as h
import sideband
from test_broker import OFFER, RESPONSES
from test_keyframes import events


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(h, "DB", tmp_path / "db")
    monkeypatch.setattr(broker, "PROFILE", tmp_path / "profile")


def operation(op="add", text="苹果", kind="shopping", id=0):
    return dict(kind=kind, op=op, id=id, text=text)


def test_permissions_receipts_and_cancel():
    args = operation(kind="memory")
    assert h.household(args, "blocked", lambda: False, {})["error"] == "disabled"
    h.web_update(dict(kind="memory", enabled=True))
    assert h.household(args, "1", lambda: True, {})["error"] == "cancelled"
    assert not h.snapshot()["entries"]
    assert h.household(args, "1", lambda: False, {})["saved"]
    assert h.household(args, "1", lambda: False, {})["error"] == "already_handled"
    h.web_update(dict(kind="memory", enabled=False))
    assert (
        h.household(operation("list", "", "memory"), "2", lambda: False, {})["error"]
        == "disabled"
    )
    assert h.DB.stat().st_mode & 0o777 == 0o600
    assert len(h.snapshot()["entries"]) == 1


def test_shared_edits_and_forget():
    h.web_update(operation())
    h.web_update(operation())
    (r,) = h.snapshot()["entries"]
    d = dict(operation("done", "", id=r["id"]), updated=r["updated"])
    assert h.web_update(d)["ok"]
    assert h.web_update(d)["error"] == "changed_or_missing"
    h.web_update(operation())
    assert not h.snapshot()["entries"][0]["done"]
    h.web_update(dict(kind="shopping", enabled=True))
    delete = operation("delete", "", id=r["id"])
    assert h.household(delete, "1", lambda: False, {})["error"] == "list_first"
    assert (
        h.household(delete, "2", lambda: False, {r["id"]: r["updated"]})["error"]
        == "changed_or_missing"
    )
    (row,) = h.snapshot()["entries"]
    assert h.household(delete, "3", lambda: False, {r["id"]: row["updated"]})["ok"]
    assert not h.snapshot()["entries"]


@pytest.mark.parametrize(
    "args",
    [
        operation("delete", ""),
        operation("done", "", "memory", 1),
        operation("add", ""),
        operation(id=False),
        operation(text="abc\n"),
        operation(kind="other"),
        {},
    ],
)
def test_invalid(args):
    with pytest.raises(ValueError):
        h.web_update(args)


def call(args, **kw):
    seq = events(**kw)
    seq[2]["event"]["item"].update(name="host_home", arguments=json.dumps(args))
    return seq


def test_parked_without_camera(monkeypatch):
    monkeypatch.setattr(sideband.Observer, "run", lambda self: None)
    h.web_update(dict(kind="shopping", enabled=True))
    observer = sideband.Observer("s", sideband.Budget(clock=True))
    observer.resume_until = float("inf")
    inputs = [dict(type="session.input_transcript.delta", delta="测试")] + call(
        operation(text="甲|乙")
    )
    outputs = []
    end = time.monotonic() + 2

    class WS:
        def recv(self, timeout):
            if inputs:
                return json.dumps(inputs.pop(0))
            if (
                time.monotonic() > end
                or outputs
                and outputs[-1]["type"] == "response.create"
            ):
                observer.stop.set()
            time.sleep(0.005)
            raise TimeoutError

        def send(self, data):
            outputs.append(json.loads(data))

    observer.pump(WS())
    assert outputs[-2]["item"]["call_id"] == "call_1"
    assert outputs[-1]["type"] == "response.create"
    assert len(h.snapshot()["entries"]) == 2


def test_no_speech_or_interrupted():
    c = h.Calls("s")
    h.web_update(dict(kind="shopping", enabled=True))
    for e in call(operation()):
        c.event(e, time.monotonic())
    assert "need_new_request" in c.take(time.monotonic())[0]
    c.event(dict(type="session.input_transcript.delta", delta="测试"), time.monotonic())
    seq = call(operation(), cid="c2")
    for e in seq[:-1]:
        c.event(e, time.monotonic())
    c.event(dict(type="session.paused"), time.monotonic())
    c.event(seq[-1], time.monotonic())
    assert c.take(time.monotonic()) is None
    assert not h.snapshot()["entries"]


@pytest.mark.parametrize("profile", [broker.VIEW, broker.AGENT])
def test_capability(profile):
    tools = [dict(type="function", name=n) for n in profile] + [dict(type="web_search")]
    d = json.loads(json.dumps(OFFER))
    d["session"]["delegation"]["responses"] = dict(RESPONSES, tools=tools)
    assert (b"host_home" in broker.checked_offer(json.dumps(d), True)) == (
        profile == broker.AGENT
    )
    assert not broker.valid_tools(tools + [h.SCHEMA])


def test_empty_memory_is_not_failure_or_retry():
    h.web_update(dict(kind="memory", enabled=True))
    c = h.Calls("s")
    c.event(dict(type="session.input_transcript.delta", delta="测试"), time.monotonic())
    for e in call(operation("list", "", "memory")):
        c.event(e, time.monotonic())
    c.future.result(timeout=1)
    output, resume = map(json.loads, c.take(time.monotonic()))
    assert json.loads(output["item"]["output"]) == dict(
        items=[], more=False, status="no_match"
    )
    assert resume["type"] == "response.create"
    assert c.take(time.monotonic()) is None
    assert not h.snapshot()["entries"]


def test_reconnect_notice_once_without_replaying_calls(monkeypatch):
    monkeypatch.setattr(sideband.Observer, "run", lambda self: None)
    observer = sideband.Observer("test", sideband.Budget(clock=True))
    observer.resume_until = float("inf")
    sent = []

    class Socket:
        def send(self, data):
            sent.append(json.loads(data))

        def recv(self, timeout):
            if len(sent) == 1:
                raise ConnectionError
            return json.dumps(dict(type="session.closed"))

    with pytest.raises(ConnectionError):
        observer.pump(Socket())
    observer.pump(Socket())
    assert len(sent) == 2
    assert "刚恢复" not in sent[0]["content"] and "刚恢复" in sent[1]["content"]
    assert all(m["type"] == "session.thinking.append" for m in sent)


def test_memory_with_live_tracking(monkeypatch, capsys):
    monkeypatch.setattr(sideband.Observer, "run", lambda self: None)
    h.web_update(dict(kind="memory", enabled=True))
    observer = sideband.Observer(
        "tracking", sideband.Budget(contextual=True, clock=True)
    )
    observer.context.device(dict(actions=0, tracking=1, mood=0, speaking=0))
    observer.hint = lambda now, turn, key: "画面测试"
    inputs = [dict(type="session.input_transcript.delta", delta="测试")] + call(
        operation(kind="memory", text="虚构的偏好")
    )
    outputs = []
    end = time.monotonic() + 2

    class WS:
        def recv(self, timeout):
            if inputs:
                return json.dumps(inputs.pop(0))
            if time.monotonic() > end:
                pytest.fail("missing tool reply")
            time.sleep(0.005)
            raise TimeoutError

        def send(self, data):
            outputs.append(json.loads(data))
            if outputs[-1]["type"] == "response.create":
                self.recv = self.after

        def after(self, timeout):
            self.recv = lambda timeout: json.dumps(dict(type="session.closed"))
            observer.signals.append((time.monotonic(), "nod"))
            return json.dumps(dict(type="session.thinking.appended"))

    observer.pump(WS())
    assert any("LOCAL_VIEW" in e.get("content", "") for e in outputs)
    assert outputs[-1]["type"] == "response.create"
    assert json.loads(outputs[-2]["item"]["output"])["saved"]
    assert [r["text"] for r in h.snapshot()["entries"]] == ["虚构的偏好"]
    log = capsys.readouterr().out
    assert "memory.add" in log and "虚构的偏好" not in log


def test_observations_resume_after_tool():
    c = h.Calls("s")
    c.did = "d"
    c.awaiting = 10
    assert c.suppress_observations(11)
    assert not c.suppress_observations(16)
    c.event(dict(type="session.input_transcript.delta", delta="新问题"), 12)
    assert not c.suppress_observations(12)
    c.awaiting = 12
    c.event(dict(type="session.output_transcript.delta", delta="好了"), 12.1)
    assert not c.suppress_observations(12.2)


def test_shared_memory_only_in_agent_prompt():
    for profile in (broker.AGENT, broker.VIEW):
        d = json.loads(json.dumps(OFFER))
        session = d["session"]
        session["instructions"] = (
            "Sideband tool: get_visual_context. Sideband tool: get_current_view."
        )
        tools = [dict(type="function", name=n) for n in profile] + [
            dict(type="web_search")
        ]
        session["delegation"]["responses"] = dict(RESPONSES, tools=tools)
        wire = json.loads(broker.checked_offer(json.dumps(d), True))["session"]
        for stage in (wire, wire["delegation"]["responses"]):
            assert ("MEMORY_SAVED" in stage["instructions"]) == (
                profile == broker.AGENT
            )
        assert ("Honor preferences this call only." in wire["instructions"]) == (
            profile == broker.VIEW
        )


@pytest.mark.parametrize("kind,text", [("shopping", "牛奶"), ("todo", "明天浇花")])
def test_web_save_returns_current_list(kind, text):
    args = operation(kind=kind, text=text)
    for _ in range(2):
        saved = h.web_update(args, include_state=True)
        assert saved["state"] == h.snapshot()
        row, = saved["state"]["entries"]
        assert (row["kind"], row["text"], row["id"]) == (kind, text, saved["saved"][0])
    done = dict(kind=kind, op="done", id=row["id"], updated=row["updated"], text="")
    assert h.web_update(done, include_state=True)["state"]["entries"][0]["done"] == 1
    assert h.web_update(done, include_state=True) == {"error": "changed_or_missing"}


def test_direct_home_wire_and_permissions():
    relay = h.DirectHome('test')
    def call(cid, args, did=b'turn'):
        packet = (b'H763'+cid.ljust(65,b'\0')+did.ljust(129,b'\0')+
                  json.dumps(args,ensure_ascii=False).encode()).ljust(960,b'\0')
        r = relay.reply(packet)
        assert len(r)==960 and r[:4]==b'R763'
        result = json.loads(r[5:].rstrip(b'\0'))
        assert r[4] == ('error' not in result)
        return result

    assert call(b'a',operation())['error']=='disabled'
    for kind in ('shopping','todo'):
        h.web_update(dict(kind=kind,enabled=True))
    add=operation(text='苹果|牛奶')
    milk=call(b'b',add)['saved'][1]
    assert call(b'b',add)['error']=='already_handled'
    assert call(b'c',operation(kind='todo',text='浇花'))['saved']
    done=operation('done','',id=milk)
    assert call(b'd',done)['error']=='list_first'
    assert len(call(b'e',operation('list',''))['items'])==2
    assert call(b'f',done,b'other')['error']=='list_first'
    call(b'g',operation('list',''))
    assert call(b'h',done)['ok']
    for i in range(8):
        h.web_update(operation(text=str(i)+'花'*100))
    result=call(b'i',operation('list',''))
    assert result['more'] and result['items']
    assert relay.reply(bytes(960))[4]==0


def test_paired_home_uses_only_bound_session(monkeypatch):
    import os, socket, lan
    session = sideband.Budget(clock=True, contextual=True, demand_only=True)
    session.direct_home = h.DirectHome('current')
    h.web_update(dict(kind='todo',enabled=True))
    nonce, key = os.urandom(32), os.urandom(32)
    client, server = (lan.Channel(key,nonce,i) for i in (0,1))
    a,b = socket.socketpair()
    try:
        with a,b:
            frame=(b'H763'+b'call'.ljust(65,b'\0')+b'turn'.ljust(129,b'\0')+
                   json.dumps(operation(kind='todo')).encode()).ljust(960,b'\0')
            writer,reader=lan.Stream(a),lan.Stream(b)
            for sid in ('previous','current'):
                writer.send(client.pack(lan.EVENT,frame))
                kind, data=server.unpack(reader.recv(1))
                assert kind==lan.EVENT and lan.handle_home(reader,server,data,session,sid)
                if sid=='previous':
                    assert not h.snapshot()['entries']
                    continue
                kind,data=client.unpack(writer.recv(1))
                assert kind==lan.EVENT and data[:5]==b'R763\x01'
                assert len(h.snapshot()['entries'])==1
    finally:
        client.close()
        server.close()
