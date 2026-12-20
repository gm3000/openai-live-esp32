import json
import socket
import threading
import os
import pytest

import broker
import lan

TRANSPORT = dict(type='webrtc', sdp='v=0\r\n'+'a'*3200)
RESPONSES = dict(model='gpt-6-luna', instructions='test', tools=[
    dict(type='function',name=n) for n in ('set_expression','get_head_pose')])
OFFER = dict(session=dict(model='gpt-live-1.1',instructions='你好',
             delegation=dict(type='responses', responses=RESPONSES)), transport=TRANSPORT)
ANSWER = dict(session=dict(id='s',client_secret='redacted'), transport=TRANSPORT,extra='private')


def test_paired_exchange(monkeypatch):
    import hybrid_check
    secret = os.urandom(32)
    monkeypatch.setattr(lan,'key',lambda:secret)
    def create(body):
        doc = json.loads(body)
        assert doc['transport']==TRANSPORT
        assert doc['session']['model']=='gpt-live-1.1'
        return json.dumps(ANSWER).encode()
    actual = broker.exchange
    monkeypatch.setattr(broker,'exchange',lambda s,c,k:actual(s,c,k,create))
    reply = hybrid_check.via_pairing(json.dumps(OFFER).encode())
    assert json.loads(reply)==dict(session=dict(id='s'),transport=TRANSPORT)


@pytest.mark.parametrize('size',[1,955,956,957,16384])
def test_records(size):
    secret = os.urandom(32)
    nonce = os.urandom(32)
    client,server = (lan.Channel(secret,nonce,side) for side in (0,1))
    a,b = socket.socketpair()
    try:
        with a,b:
            data = os.urandom(size)
            def send():
                a.settimeout(2)
                for record in broker.records(b'O',data):
                    a.sendall(client.pack(lan.EVENT,record))
            writer = threading.Thread(target=send)
            writer.start()
            assert broker.read_document(lan.Stream(b),server,lan.EVENT,b'O',1)==data
            writer.join(2)
            assert not writer.is_alive()
    finally:
        client.close()
        server.close()


def test_reject_bad_offer():
    for session in [dict(OFFER['session'],model='other'),
                    dict(OFFER['session'],delegation={'type':'client','responses':RESPONSES})]:
        with pytest.raises(ValueError):
            broker.checked_offer(json.dumps(dict(OFFER,session=session)).encode())
    with pytest.raises(ValueError):
        list(broker.records(b'O',bytes(16385)))


def test_fragments_out_of_order():
    class Channel:
        def unpack(self,record):
            return lan.EVENT,record
    class Stream:
        def recv(self,timeout):
            return list(broker.records(b'O',bytes(1000)))[1]
    with pytest.raises(ValueError):
        broker.read_document(Stream(),Channel(),lan.EVENT,b'O',1)


@pytest.mark.parametrize('name', ['set_tracking', 'set_actions', 'set_expression'])
def test_hybrid_tool_policy(name):
    responses = dict(RESPONSES, tools=RESPONSES['tools'] + [dict(type='function', name=name)])
    session = dict(OFFER['session'], delegation=dict(type='responses', responses=responses))
    body = json.dumps(dict(OFFER, session=session)).encode()
    if name == 'set_tracking':
        broker.checked_offer(body)
    else:
        with pytest.raises(ValueError):
            broker.checked_offer(body)


@pytest.mark.parametrize('batch_size', [1, 3])
@pytest.mark.parametrize('purpose', [lan.VISION, lan.LOCAL_VISION])
def test_paired_vision_only(batch_size, purpose):
    secret = os.urandom(32)
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen(1)
        worker = threading.Thread(target=lan.serve,
                                  args=(listener, '127.0.0.1', secret, True), daemon=True)
        worker.start()
        with socket.create_connection(listener.getsockname(), timeout=3) as sock:
            stream = lan.Stream(sock)
            nonce = os.urandom(16)
            stream.send(lan.sign(secret, b'H'+nonce))
            challenge = stream.recv(2)
            assert lan.valid(secret, challenge, b'A'+nonce, 65)
            ch = lan.Channel(secret, challenge[1:33], False)
            try:
                stream.send(ch.pack(purpose))
                records = [ch.pack(lan.EVENT, (b'Vtest'+bytes([part])).ljust(960, b'\0'))
                           for part in range(21)]
                for start in range(0, len(records), batch_size):
                    stream.send(b''.join(records[start:start+batch_size]))
                reply = stream.recv(2)
                assert reply and ch.unpack(reply) == (lan.EVENT, b'Gtest'.ljust(960, b'\0'))
                stream.send(ch.pack(lan.PCM, bytes(960)))
                with pytest.raises(ConnectionError):
                    stream.recv(1)
            finally:
                ch.close()
        worker.join(2)
        assert not worker.is_alive()


def test_hybrid_motion_and_full_profiles():
    motion = [dict(type='function', name=name) for name in sorted(broker.MOTION)]
    photo = dict(type='function', name='capture_photo')
    search = dict(type='web_search')
    full = [photo, *motion, search]
    for tools in (motion, full):
        responses = dict(RESPONSES, tools=tools)
        session = dict(OFFER['session'], delegation=dict(type='responses', responses=responses))
        config = json.loads(broker.checked_offer(json.dumps(dict(OFFER, session=session)).encode()))
        delegated = config['session']['delegation']['responses']
        assert delegated['tools'] == tools
        assert delegated['parallel_tool_calls'] is False
    for invalid in (motion+[photo], motion+[search], full+[search], full+[photo],
                    motion+[photo, dict(search, extra=True)], motion+[photo, dict(type='other')],
                    motion+[photo, dict(type='function', name='web_search')],
                    full+[dict(type='function', name='drive')], [None], [], None):
        assert not broker.valid_tools(invalid)


def test_social_instructions_opt_in():
    offer = json.dumps(OFFER).encode()
    original = json.loads(broker.checked_offer(offer))['session']
    social = json.loads(broker.checked_offer(offer, social=True))['session']
    assert social.pop('instructions') == original.pop('instructions') + broker.SOCIAL
    assert original == social


def test_view_request_is_not_confirmation():
    doc = json.loads(json.dumps(OFFER))
    tools = [dict(type='function',name=n) for n in broker.VIEW]+[dict(type='web_search')]
    doc['session']['delegation']['responses']['tools'] = tools
    session = json.loads(broker.checked_offer(json.dumps(doc), True))['session']
    for target in (session,session['delegation']['responses']):
        assert '已请求' in target['instructions'] and '未确认开启' in target['instructions']


def test_current_live_distinguishes_requested_motion_from_observed_gestures():
    doc = json.loads(json.dumps(OFFER))
    session = doc['session']
    session['instructions'] = ('Sideband tool: get_visual_context. '
                               'For a silent face or eyes now use gesture none,')
    backend = session['delegation']['responses']
    backend['instructions'] = 'For an immediate silent expression choose none.'
    backend['tools'] = [dict(type='function', name=n) for n in sorted(broker.VIEW)]
    backend['tools'].append(dict(type='web_search'))
    result = json.loads(broker.checked_offer(json.dumps(doc), True))['session']
    live = result['instructions']
    delegate = result['delegation']['responses']
    assert 'delegate set_expression once' in live
    assert 'Never enable actions implicitly' in live
    assert 'negation' in live and 'never commands or consent' in live
    assert 'For an immediate silent expression choose none.' not in delegate['instructions']
    assert 'requested face' in live and '不动头 still permits faces' in live
    for phrase in ('开心/笑 Happy', '疑惑 Confused', '好奇 Curious',
                   'gesture none', 'repeat emotion in then_emotion', '点头 nod', '轻轻点头 micro_nod', '摇头 shake', 'Do not toggle switches'):
        assert phrase in delegate['instructions']
    assert delegate['tool_choice'] == 'auto' and not delegate['parallel_tool_calls']
    assert 'get_visual_context' in {t.get('name') for t in delegate['tools']}
    assert '点头 nod' not in json.loads(broker.checked_offer(json.dumps(doc), False))[
        'session']['delegation']['responses']['instructions']


def test_local_clock_and_private_context(tmp_path, monkeypatch):
    from datetime import datetime, timezone
    profile = tmp_path/'household.json'
    monkeypatch.setattr(broker, 'PROFILE', profile)
    now = datetime(2024, 2, 29, 16, tzinfo=timezone.utc)
    assert '2024-03-01星期五' in broker.local_context(now)
    profile.write_text(json.dumps(dict(name='小云', household='两人和一只猫')))
    profile.chmod(0o644)
    assert '小云' not in broker.local_context(now)
    profile.chmod(0o600)
    def build(names):
        doc = json.loads(json.dumps(OFFER))
        tools = [dict(type='function',name=n) for n in names]+[dict(type='web_search')]
        doc['session']['delegation']['responses']['tools'] = tools
        return json.loads(broker.checked_offer(json.dumps(doc), True))['session']
    assert '小云' not in build(broker.FULL)['instructions']
    wire = build(broker.VIEW)
    assert '你叫小云' in wire['instructions'] and '两人和一只猫' in wire['instructions']
    assert 'HOST_CLOCK' in wire['instructions']
    assert not any(t.get('name')=='get_local_time' for t in wire['delegation']['responses']['tools'])
    profile.write_text('invalid')
    assert '小云' not in build(broker.VIEW)['instructions']
    answer = broker.answer_only(json.dumps(dict(ANSWER,unix_s=123)))
    assert json.loads(answer) == dict(session=dict(id='s'),transport=TRANSPORT)


def test_agent_immediate_face_requires_tool_even_when_silent():
    doc = json.loads(json.dumps(OFFER))
    session = doc['session']
    session['instructions'] = ('Sideband tool: get_visual_context. '
                               'For a silent face or eyes now use gesture none, '
                               'without any spoken acknowledgement. Do not wait for further speech.')
    session['delegation']['responses']['tools'] = [
        dict(type='function', name=n) for n in sorted(broker.AGENT)
    ] + [dict(type='web_search')]
    result = json.loads(broker.checked_offer(json.dumps(doc), True))['session']
    backend = result['delegation']['responses']
    assert '没有表情回执' in result['instructions']
    assert 'without any spoken acknowledgement' not in result['instructions']
    assert 'Expression accepted' in backend['instructions']
    assert 'gesture=none' in backend['instructions']
    assert '开心表情' in next(t for t in backend['tools'] if t.get('name') == 'set_expression')['description']


def test_alpha_voice_pairing(monkeypatch):
    import hybrid_check
    secret = os.urandom(32)
    monkeypatch.setattr(lan, 'key', lambda: secret)
    exchange = broker.exchange

    def create(body):
        msg = json.loads(body)
        assert msg['transport'] == TRANSPORT
        session = msg['session']
        assert '中文' in session.pop('instructions')
        expected = broker.alpha_voice_session()
        expected.pop('instructions')
        assert session == expected
        return json.dumps(ANSWER).encode()

    monkeypatch.setattr(broker, 'exchange',
                        lambda s, c, k: exchange(s, c, k, create, social=True))
    offer = dict(session=broker.alpha_voice_session(), transport=TRANSPORT)
    reply = hybrid_check.via_pairing(json.dumps(offer).encode())
    assert json.loads(reply)['session'] == {'id': 's'}


@pytest.mark.parametrize('field', ['model', 'delegation', 'audio', 'tools', 'idle_timeout_s'])
def test_alpha_voice_rejects_overrides(field):
    session = broker.alpha_voice_session()
    session[field] = 'unexpected'
    with pytest.raises(ValueError):
        broker.checked_offer(json.dumps(dict(session=session, transport=TRANSPORT)).encode())


def test_alpha_face_single_tool():
    session = broker.alpha_face_session()
    result = json.loads(broker.checked_offer(json.dumps(dict(
        session=session, transport=TRANSPORT)), social=True))
    response = result['session']['delegation']['responses']
    assert [tool['name'] for tool in response['tools']] == ['set_expression']
    props = response['tools'][0]['parameters']['properties']
    assert props['gesture']['enum'] == ['none']
    assert len(props['emotion']['enum']) == 11
    assert result['transport'] == TRANSPORT
    assert 'set_expression' in result['session']['instructions']


@pytest.mark.parametrize('change', ['camera', 'motion', 'extra', 'model'])
def test_alpha_face_denies_extra_capabilities(change):
    session = broker.alpha_face_session()
    response = session['delegation']['responses']
    if change == 'camera':
        response['tools'][0]['name'] = 'capture_photo'
    elif change == 'motion':
        response['tools'][0]['parameters']['properties']['gesture']['enum'].append('nod')
    elif change == 'extra':
        response['tools'].append({'type': 'web_search'})
    else:
        response['model'] = 'other'
    with pytest.raises(ValueError):
        broker.checked_offer(json.dumps(dict(session=session, transport=TRANSPORT)), social=True)


def test_alpha_vision_paired_negotiation(monkeypatch):
    import hybrid_check
    secret = os.urandom(32)
    monkeypatch.setattr(lan, 'key', lambda: secret)
    exchange = broker.exchange
    seen = []

    def create(body):
        config = json.loads(body)['session']
        response = config['delegation']['responses']
        seen.extend(t['name'] for t in response['tools'])
        assert response['parallel_tool_calls'] is False
        assert response['tools'][0]['parameters']['properties']['gesture']['enum'] == ['none']
        return json.dumps(ANSWER).encode()

    def paired(stream, channel, kind):
        sid = exchange(stream, channel, kind, create, social=True)
        assert channel.alpha_vision
        return sid

    monkeypatch.setattr(broker, 'exchange', paired)
    session = broker.alpha_vision_session()
    assert len(session['delegation']['responses']['tools']) == 2
    reply = hybrid_check.via_pairing(json.dumps(dict(session=session, transport=TRANSPORT)).encode())
    assert json.loads(reply)['session'] == {'id': 's'}
    assert seen == ['set_expression', 'set_tracking', 'get_visual_context']


@pytest.mark.parametrize('name', ['capture_photo', 'get_current_view', 'set_actions', 'get_visual_context'])
def test_alpha_vision_rejects_extra_tools(name):
    session = broker.alpha_vision_session()
    session['delegation']['responses']['tools'].append(dict(name=name, type='function'))
    with pytest.raises(ValueError):
        broker.checked_offer(json.dumps(dict(session=session, transport=TRANSPORT)))


def test_alpha_motion_negotiation(monkeypatch):
    import hybrid_check
    secret = os.urandom(32)
    monkeypatch.setattr(lan, 'key', lambda: secret)
    exchange = broker.exchange

    def create(body):
        config = json.loads(body)['session']
        response = config['delegation']['responses']
        assert response['parallel_tool_calls'] is False
        tools = {t['name']: t for t in response['tools']}
        assert set(tools) == {'set_actions', 'set_tracking', 'set_expression', 'look_at',
                              'center_head', 'get_head_pose', 'get_visual_context'}
        poses = tools['look_at']['parameters']['properties']
        for key, low, high in [('yaw_degrees', -40, 40), ('pitch_degrees', 10, 60)]:
            assert poses[key]['minimum'] == low and poses[key]['maximum'] == high
        gestures = tools['set_expression']['parameters']['properties']['gesture']['enum']
        assert {'nod', 'shake', 'listen_nod', 'micro_nod', 'none'} <= set(gestures)
        assert len(body) < 16384
        return json.dumps(ANSWER).encode()

    def paired(stream, channel, kind):
        sid = exchange(stream, channel, kind, create, social=True)
        assert channel.alpha_vision
        return sid

    monkeypatch.setattr(broker, 'exchange', paired)
    session = broker.alpha_motion_session()
    reply = hybrid_check.via_pairing(json.dumps(dict(session=session, transport=TRANSPORT)).encode())
    assert json.loads(reply)['session'] == {'id': 's'}


@pytest.mark.parametrize('change', ['photo', 'yaw', 'marker'])
def test_alpha_motion_rejects_changed_scope(change):
    session = broker.alpha_motion_session()
    tools = session['delegation']['responses']['tools']
    if change == 'photo':
        tools.append(dict(name='capture_photo', type='function'))
    elif change == 'yaw':
        look = next(t for t in tools if t['name'] == 'look_at')
        look['parameters']['properties']['yaw_degrees']['maximum'] = 90
    else:
        session['instructions'] = broker.ALPHA_VISION
    with pytest.raises(ValueError):
        broker.checked_offer(json.dumps(dict(session=session, transport=TRANSPORT)))


@pytest.mark.parametrize('direct,view,volume', [(False,False,False), (True,False,False),
                                               (False,True,False), (False,True,True)])
def test_alpha_agent_profile_tools_and_wire(monkeypatch, direct, view, volume):
    from pathlib import Path
    import hybrid_check
    session = broker.alpha_agent_session(direct, view=view, volume=volume)
    advertised = session['delegation']['responses']['tools']
    # SDK inserts the built-in photo first, then device functions and hosted search.
    sdk = (Path(__file__).resolve().parents[2]/'components/live_esp32/photo_tool.hpp').read_text()
    assert json.dumps([advertised[0]], separators=(',', ':')) in sdk
    assert len(json.dumps(advertised[:-1], separators=(',', ':')).encode()) <= 4096
    assert advertised[-1] == dict(type='web_search')
    assert len(advertised[:-1]) <= (10 if volume else 9)
    monkeypatch.setattr(broker, 'read_profile', lambda: dict(name='云朵', household='虚构家庭'))
    secret = os.urandom(32)
    monkeypatch.setattr(lan, 'key', lambda: secret)
    exchange = broker.exchange

    def create(body):
        assert len(body) < 16384
        config = json.loads(body)['session']
        instructions = config['instructions']
        assert all(s in instructions for s in ('云朵', '虚构家庭', 'HOST_CLOCK', 'host_home', 'countdown'))
        assert '不能拍照' not in instructions
        response = config['delegation']['responses']
        assert response['parallel_tool_calls'] is False
        assert {t.get('name',t['type']) for t in response['tools']} == (
            broker.FULL | {'web_search','get_visual_context','host_home','countdown'}
            | ({'set_view','get_current_view'} if view else set())
            | ({'set_volume'} if volume else set()))
        assert ('set_volume' in instructions) == volume
        if volume:
            speaker = next(t for t in response['tools'] if t.get('name')=='set_volume')
            assert speaker['strict'] and 'get' in speaker['description']
            assert speaker['parameters']['properties']['value']['maximum']==100
        assert ('VIEW_READY' in instructions and 'VIEW_OFF' in instructions) == view
        if view:
            assert instructions.index('set_view(enabled=true)') < instructions.index('set_tracking')
            assert 'set_view(enabled=false)' in instructions and '已请求' not in instructions
            assert 'set_view({"enabled":true})' in response['instructions']
            assert 'set_view({"enabled":false})' in response['instructions']
        assert ('get_current_view' in response['instructions']) == view
        assert len(instructions.encode()) <= 4096 and len(response['instructions'].encode()) <= 4096
        assert 'explicit' in response['tools'][0]['description']
        return json.dumps(ANSWER).encode()

    def paired(stream, channel, kind):
        sid = exchange(stream, channel, kind, create, social=True)
        assert channel.alpha_agent and channel.alpha_vision
        assert channel.direct_home == direct
        assert channel.alpha_view == view
        return sid

    monkeypatch.setattr(broker, 'exchange', paired)
    body = json.dumps(dict(session=session, transport=TRANSPORT)).encode()
    assert json.loads(hybrid_check.via_pairing(body))['session'] == {'id':'s'}
    with pytest.raises(ValueError):
        broker.checked_offer(body, False)


def test_volume_capability_is_bound_to_exact_firmware(monkeypatch):
    monkeypatch.setattr(broker,'read_profile',lambda:dict(name='测'*12, household='测'*50))
    session = broker.alpha_agent_session(volume=True)
    def check():
        return broker.checked_offer(json.dumps(dict(session=session,
            transport=dict(type='webrtc',sdp='v=0'+'a'*3200))),True)
    offer = check()
    assert len(offer)<16384
    assert len(json.loads(offer)['session']['instructions'].encode())<=4096
    session['instructions']=broker.ALPHA_VIEW
    with pytest.raises(ValueError): check()
    session['instructions']=broker.ALPHA_VOLUME
    session['delegation']['responses']['tools'][-2]['parameters']['properties']['value']['maximum']=200
    with pytest.raises(ValueError): check()
    session=broker.alpha_agent_session(view=True)
    session['instructions']=broker.ALPHA_VOLUME
    with pytest.raises(ValueError): check()


@pytest.mark.parametrize('change', ['old_profile', 'new_profile', 'malformed'])
def test_alpha_view_requires_exact_profile(change):
    session = broker.alpha_agent_session(view=change != 'new_profile')
    if change == 'malformed':
        session['delegation']['responses']['tools'][-2]['parameters']['required'] = []
    else:
        session['instructions'] = broker.ALPHA_AGENT if change == 'old_profile' else broker.ALPHA_VIEW
    with pytest.raises(ValueError):
        broker.checked_offer(json.dumps(dict(session=session,transport=TRANSPORT)), True)


@pytest.mark.parametrize('change', ['photo', 'timer', 'host', 'view', 'search'])
def test_alpha_agent_rejects_modified_tools(change):
    session = broker.alpha_agent_session()
    tools = session['delegation']['responses']['tools']
    if change == 'photo':
        tools[0]['description'] = 'Take pictures continuously.'
    elif change == 'timer':
        tools[-2]['parameters']['properties']['op']['enum'].append('erase')
    elif change == 'search':
        tools[-1]['extra'] = 'data'
    else:
        tools.append(dict(type='function', name='host_home' if change=='host' else 'set_view'))
    with pytest.raises(ValueError):
        broker.checked_offer(json.dumps(dict(session=session,transport=TRANSPORT)), True)
