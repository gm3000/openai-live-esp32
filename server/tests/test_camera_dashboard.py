import time
from camera_dashboard import Dashboard, HOME
from ipaddress import ip_address


def test_matching_and_expiry():
    d = Dashboard()
    session = d.begin(True)
    d.publish(session, b'first')
    assert d.job(0) == (session,1,b'first')
    assert d.snapshot()['mode'] == 'local'
    assert d.job(0) == (session,1,b'first')
    d.publish(session, b'second')
    d.complete(session,1,b'first',{'Apple':{'answer':'随意物品'}})
    assert d.image('/pair/1') == b'first'
    assert d.image('/frame/2') == b'second'
    assert d.snapshot()['results']['Apple']['answer'] == '随意物品'
    d.stamp = time.monotonic()-5
    assert d.job(1) is None
    d.end(session)
    next_session = d.begin(False)
    d.complete(session,1,b'first',{})
    d.publish(session,b'late')
    d.end(session)
    assert not d.image('/pair/1') and not d.image('/frame/2')
    assert d.session is next_session and d.snapshot()['mode'] == 'live'


def test_console_scope_and_metrics():
    assert ip_address('192.168.0.122') in HOME
    assert ip_address('192.168.1.122') not in HOME
    d = Dashboard()
    d.telemetry({'rssi':-30,'node':'hidden'})
    assert d.snapshot()['online'] and 'node' not in d.snapshot()['stats']
    d.last_sample -= 40
    assert not d.snapshot()['online']


def test_stream_snapshot_skips_overwritten_frames_and_clears_on_end():
    import base64
    d = Dashboard()
    session = d.begin(True)
    d.publish(session, b'one')
    cursor, event = d.event((-1, None, None))
    assert base64.b64decode(event['jpeg']) == b'one'
    d.publish(session, b'two')
    d.publish(session, b'three')
    d.first(session, 1, {'answer':'杯子','ms':360})
    cursor, event = d.event(cursor)
    assert event['frame'] == 3 and base64.b64decode(event['jpeg']) == b'three'
    assert event['fast']['frame'] == 1 and 'pair' not in event
    d.complete(session, 1, b'one', {'Apple':{'answer':'cup'}})
    cursor, event = d.event(cursor)
    assert 'jpeg' not in event and base64.b64decode(event['compared']) == b'one'
    assert event['pair'] == 1
    d.end(session)
    d.first(session, 3, {'answer':'late'})
    _, event = d.event(cursor)
    assert event['mode'] == 'off'
    assert not {'jpeg','compared','frame','pair','results','fast'}.intersection(event)


def test_prompt_change_discards_old_work_and_persists(tmp_path):
    from visual_prompts import DEFAULTS
    path = tmp_path/'prefs.json'
    d = Dashboard(path)
    session = d.begin(True)
    d.publish(session, b'one')
    d.first(session, 1, {'answer':'old'})
    d.complete(session, 1, b'one', {'Qwen':{}})
    d.apply({'Qwen':' 请描述动作 '})
    assert d.prompts == {**DEFAULTS, 'Qwen':'请描述动作'}
    assert Dashboard(path).prompts == d.prompts
    d.first(session, 1, {'answer':'late'})
    d.complete(session, 1, b'one', {'Apple':{}})
    assert not {'fast','results','pair'}.intersection(d.snapshot())
    assert d.image('/frame/1') == b'one'
    d.complete(session, 2, b'two', {'Qwen':{}}, d.revision)
    assert d.snapshot()['pair'] == 2
    d.apply({'Apple':'Only name the action.'})
    d.apply({'Qwen':None})
    assert d.prompts == {**DEFAULTS,'Apple':'Only name the action.'}
    d.apply({'Apple':None})
    assert Dashboard(path).prompts == DEFAULTS


def test_prompt_validation():
    import pytest
    d = Dashboard()
    for invalid in ({}, [], {'Foo':'test'}, {'Qwen':'  '}, {'Apple':False},
                    {'Qwen':'x'*401}, {'Apple':'<|im_end|>'}, {'Apple':'<image>'}):
        with pytest.raises(ValueError):
            d.apply(invalid)
    assert d.revision == 0
