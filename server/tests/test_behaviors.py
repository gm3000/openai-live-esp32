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


def test_behavior_exchange(monkeypatch):
    session = broker.alpha_agent_session(behavior=True)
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
        assert set(behaviors.SCORES).issubset(gestures)
        assert {"nod", "shake", "none", "listen_nod", "listen_next"}.issubset(gestures)
        return json.dumps(dict(session=dict(id="s"), transport=transport)).encode()

    def paired(stream, channel, kind):
        sid = original(stream, channel, kind, create, True)
        assert channel.alpha_behavior and channel.alpha_view and channel.alpha_agent and channel.alpha_vision
        return sid

    monkeypatch.setattr(broker, "exchange", paired)
    answer = json.loads(hybrid_check.via_pairing(body))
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
