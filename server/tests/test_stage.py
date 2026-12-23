import json
import os
import behaviors
import lan
import hybrid_check

import pytest

import broker
import stage


@pytest.mark.parametrize("profile", [stage.PROFILE, stage.WATCH, stage.DYNAMIC])
def test_stage_offer(monkeypatch,tmp_path,profile):
    monkeypatch.setattr(behaviors,"FILE",tmp_path/"tuning.json")
    monkeypatch.setattr(broker, 'read_profile', lambda: dict(name='名'*12, household='家'*50))
    session = broker.alpha_agent_session(behavior=True)
    session['instructions'] = profile
    tools = session['delegation']['responses']['tools']
    search = tools.pop()
    stage.declare(tools)
    assert len(tools)==11 and len(json.dumps(tools,separators=(',',':')).encode())<=4096
    tools.append(search)
    doc = dict(session=session,transport=dict(type='webrtc',sdp='v=0\r\n'+'a'*3200))
    payload = broker.checked_offer(json.dumps(doc), True)
    assert len(payload)<16384
    config = json.loads(payload)['session']
    response = config['delegation']['responses']
    assert all(len(x['instructions'].encode())<=4096 for x in (config,response))
    assert 'stage story' in config['instructions']
    names = {t.get('name'):t for t in response['tools']}
    ops = names['stage']['parameters']['properties']['op']['enum']
    assert ('watch_start' in ops) == (profile != stage.PROFILE)
    assert 'watch_start' not in stage.OPS
    assert 'narration' in names['stage']['description']
    assert {'host_home','countdown','set_expression','get_current_view','set_volume','set_tracking'}<=names.keys()
    assert 'QUIET_FACE' in response['instructions']
    key=os.urandom(32)
    monkeypatch.setattr(lan,'key',lambda:key)
    original=broker.exchange

    def create(offer):
        assert offer==payload
        return json.dumps(dict(session=dict(id='s'),transport=doc['transport'])).encode()

    def paired(stream,channel,kind):
        sid=original(stream,channel,kind,create,True)
        assert channel.semantic and channel.alpha_agent and channel.alpha_behavior and channel.alpha_view
        return sid

    monkeypatch.setattr(broker,'exchange',paired)
    result=json.loads(hybrid_check.via_pairing(json.dumps(doc).encode()))
    assert len(result['beats'])==26
    tools[-2]['name']='other'
    with pytest.raises(ValueError):
        broker.checked_offer(json.dumps(doc), True)
