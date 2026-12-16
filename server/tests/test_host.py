import json
import pytest
from host import Tools, SINK, native, offer
from media import Audio, FRAME, SILENCE


def nested(kind, **payload):
    return dict(type='response.event', delegation_id='d', event=dict(type='response.'+kind, **payload))


def batch(name='get_host_status', args='{}'):
    tools = Tools()
    tools.receive(dict(type='session.delegation.created', delegation={'id': 'd'}))
    tools.receive(nested('created', response={'id': 'r'}))
    item = dict(type='function_call', name=name, arguments=args, call_id='call_1')
    for _ in range(2):
        assert not tools.receive(nested('output_item.done', item=item))
    return tools


def test_results_once_and_in_order():
    tools = batch()
    assert not tools.receive(nested('completed', response={'id': 'other'}))
    end = nested('completed', response={'id': 'r'})
    result, = tools.receive(end)
    item = json.loads(result)
    assert item['call_id'] == 'call_1' and 'V0.5.0' in item['output']
    assert not tools.receive(end)


@pytest.mark.parametrize('kind', ['cancelled','failed','incomplete'])
def test_cancel(kind):
    tools = batch()
    tools.receive(nested(kind))
    assert not tools.receive(nested('completed', response={'id': 'r'}))


@pytest.mark.parametrize('tool,args', [('unknown','{}'),('get_host_status','[]'),('get_host_status','bad')])
def test_refuse_unknown(tool, args):
    tools = batch(tool, args)
    out, = tools.receive(nested('completed', response={'id': 'r'}))
    assert 'Invalid' in json.loads(out)['output']


def test_pcm():
    io = Audio('mic')
    io.play(SILENCE*11, 0)
    assert io.consume() == SILENCE and len(io.output) == 11*FRAME
    assert not io.play(b'\x01\x08'*480, 1, True)
    for _ in range(12):
        assert len(io.consume()) == FRAME
    assert not io.underflows
    io.consume()
    assert io.underflows == 1
    io.play(SILENCE*51, 2)
    assert io.overflows == 1 and len(io.output) == FRAME*12


def test_offer():
    lib = native()
    cb = SINK(lambda *_: None)
    try:
        body = offer(lib, cb, '127.0.0.1')
        assert json.loads(body)['transport']['type'] == 'webrtc'
        assert b'gpt-live-1.1' in body and b'get_host_status' in body
        assert lib.sc_answer(b'{}', 2) != 0
    finally:
        lib.sc_free()


def test_simulated_playout():
    io = Audio('mic')
    io.mode = 'probe'
    for i in range(50):
        io.play(SILENCE, .02*i)
    assert io.underflows == 0 and io.overflows == 0
    io.play(SILENCE, 1.5)
    assert io.underflows == 1 and io.max_jitter_ms > 0


def test_new_delegation_discards_old_call():
    tools = batch()
    tools.receive(dict(type='session.delegation.created', delegation={'id': 'new'}))
    assert not tools.receive(nested('completed', response={'id': 'r'}))
    assert not tools.calls


def test_ssh_partial_frames():
    io = Audio('mic')
    data = (b'\x02\x08' * (FRAME//2)) * 12
    for i in range(0, len(data), 73):
        io.enqueue(data[i:i+73])
    assert b''.join(io.consume() for _ in range(12)) == data


def test_wait_for_audio_after_interruption(monkeypatch):
    from collections import deque
    import media
    monkeypatch.setattr(media, 'synth', lambda text: deque([SILENCE]))
    io = Audio('interrupt')
    io.read(1)
    io.read(1.02)
    io.play(b'\x00\x05'*480, 2)
    io.read(4.1)
    io.read(4.12)
    io.read(8)
    assert not io.done and not io.reply_frames
    io.play(b'\x00\x05'*480, 9)
    io.read(12.5)
    assert io.done and io.reply_frames == 1
