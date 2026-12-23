import json
import os
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from threading import Thread

import pytest

import behaviors
import broker
import camera_dashboard
import hybrid_check
import lan


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(behaviors, "FILE", tmp_path / "tuning.json")
    monkeypatch.setattr(
        broker, "read_profile", lambda: dict(name="名" * 12, household="家" * 50)
    )


@pytest.mark.parametrize("modern", [False, True])
def test_behavior_exchange(monkeypatch, modern):
    session = broker.alpha_agent_session(behavior=True, modern=modern)
    tools = session["delegation"]["responses"]["tools"][:-1]
    assert (
        len(tools) == 10
        and len(json.dumps(tools, separators=(",", ":")).encode()) <= 4096
    )
    transport = dict(type="webrtc", sdp="v=0\r\n" + "a" * 3200)
    body = json.dumps(dict(session=session, transport=transport)).encode()
    key = os.urandom(32)
    monkeypatch.setattr(lan, "key", lambda: key)
    original = broker.exchange

    def create(offer):
        assert len(offer) < 16384
        assert '没有本轮成功回执' in json.loads(offer)['session']['instructions'] and b'"beats"' not in offer
        config = json.loads(offer)["session"]
        response = config["delegation"]["responses"]
        assert max(len(i["instructions"].encode()) for i in [config, response]) <= 4096
        expr = next(t for t in response["tools"] if t.get("name") == "set_expression")
        gestures = expr["parameters"]["properties"]["gesture"]["enum"]
        assert set(behaviors.SCORES if modern else behaviors.LEGACY).issubset(gestures)
        assert ("arc_l" in gestures) == modern
        assert ("用户邀请你听" in config["instructions"]) == modern
        if modern:
            assert "仅本轮输入以[QUIET_FACE]" in config["instructions"]
            assert "Only on [QUIET_FACE] input" in response["instructions"]
            assert "打开眼神追踪=set_tracking(true)" in response["instructions"]
            assert "actions=1 优先 listen_nod" in config["instructions"]
            assert "otherwise listen_next" in response["instructions"]
        if modern:
            assert "无调用或无回执禁止说完成" in config["instructions"]
            assert "分享喜讯" in config["instructions"]
            for phrase in ("左侧环弧", "右侧环弧", "arc_l", "arc_r"):
                assert all(phrase in layer["instructions"] for layer in (config, response))
        assert ("listen_nod only if explicitly requested" in response["instructions"]) != modern
        assert {"nod", "shake", "none", "listen_nod", "listen_next"}.issubset(gestures)
        return json.dumps(dict(session=dict(id="s"), transport=transport)).encode()

    def paired(stream, channel, kind):
        sid = original(stream, channel, kind, create, True)
        assert channel.alpha_behavior and channel.alpha_view and channel.alpha_agent and channel.alpha_vision
        return sid

    monkeypatch.setattr(broker, "exchange", paired)
    answer = json.loads(hybrid_check.via_pairing(body))
    assert len(answer["beats"]) == (26 if modern else 10)
    assert answer["beats"]["cheer"] == [100, 0, *behaviors.SCORES["cheer"][2]]
    session["instructions"] = broker.ALPHA_VOLUME
    with pytest.raises(ValueError):
        broker.checked_offer(
            json.dumps(dict(session=session, transport=transport)), True
        )


@pytest.mark.parametrize(
    "invalid",
    [[59, 100], [101, 100], [70, 201], [80, -1], [True, 1], [90, 0.5], [80, 1, 1]],
)
def test_limits(invalid):
    with pytest.raises(ValueError):
        behaviors.save(
            dict(
                before=behaviors.defaults(),
                settings=dict(behaviors.defaults(), cheer=invalid),
            )
        )
    assert not behaviors.FILE.exists()


def test_motion_http():
    with ThreadingHTTPServer(("127.0.0.1", 0), camera_dashboard.Handler) as server:
        server.host = f"127.0.0.1:{server.server_port}"
        server.dashboard = camera_dashboard.Dashboard()
        t = Thread(target=server.serve_forever, daemon=True)
        t.start()

        def request(path, doc=None, origin=None):
            c = HTTPConnection(server.host, timeout=3)
            try:
                if doc is None:
                    c.request("GET", path)
                else:
                    c.request(
                        "POST",
                        path,
                        json.dumps(doc),
                        {
                            "Content-Type": "application/json",
                            "Origin": origin or "http://" + server.host,
                        },
                    )
                r = c.getresponse()
                return r.status, r.read()
            finally:
                c.close()

        try:
            assert request("/motion")[0] == 200
            status, data = request("/behaviors")
            before = json.loads(data)["settings"]
            assert status == 200 and before == behaviors.defaults()
            doc = dict(before=before, settings=dict(before, cheer=[80, 100]))
            assert request("/behaviors", doc, "http://other.invalid")[0] == 403
            assert request("/behaviors", doc)[0] == 200
            assert request("/behaviors", doc)[0] == 409
            assert not behaviors.FILE.stat().st_mode & 0o077
            assert json.loads(behaviors.attach(b"{}"))["beats"]["cheer"][:2] == [
                80,
                100,
            ]
            behaviors.FILE.write_text("bad")
            assert behaviors.attach(b"{}") == b"{}"
        finally:
            server.shutdown()
            t.join()


def test_community_and_device_agree():
    import re
    from pathlib import Path

    source = (Path(__file__).parents[2] / "tools/stackchan_alpha/Behaviors.hpp").read_text()
    names = source.split("names[] = {")[1].split("};")[0]
    assert re.findall(r'"(\w+)"', names) == list(behaviors.SCORES)
    assert len(behaviors.IMPORTED) == 9
    assert behaviors.IMPORTED["nod_l"][2][0][0] == -behaviors.IMPORTED["nod_r"][2][0][0]
    assert all(len(p) == 3 for v in behaviors.IMPORTED.values() for p in v[2])
    assert behaviors.validate(behaviors.defaults())


def test_edit_and_migrate():
    old = behaviors.FILE.with_name("behaviors.json")
    data = {k: [90, 10] for k in behaviors.LEGACY}
    old.write_text(json.dumps(data))
    before = behaviors.read()
    assert before["cheer"] == [90, 10] and len(before) == 26
    custom = [88, 80, [-14, 4, 80], [20, 7, 40]]
    after = dict(before, arc_l=custom)
    behaviors.save(dict(before=before, settings=after))
    assert json.loads(behaviors.attach(b"{}"))["beats"]["arc_l"] == custom
    assert json.loads(old.read_text()) == data
    assert behaviors.save(dict(before=before, settings=before)) is None


@pytest.mark.parametrize("points", [
    [[37, 0, 10]], [[-37, 0, 10]], [[3, -17, 0]], [[3, 27, 0]],
    [[0, 0, 0]], [[2, 9, 401]], [[True, 3, 0]], [[2, 3, 0]] * 5,
    [[36, 10, 0], [-36, 10, 0]] * 2,
])
def test_reject_unsafe_edits(points):
    with pytest.raises(ValueError):
        behaviors.validate(dict(behaviors.defaults(), hello=[100, 0, *points]))
