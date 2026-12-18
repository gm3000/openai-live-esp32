"""Paid Live smoke test on Mac mini. Synthetic speech, simulated device only."""
from collections import deque
import ctypes
import json
import socket
import time
import argparse

import broker
import host
import media


def probe(motion=False):
    audio = media.synth('你好，只回答好。')
    commands = ('请打开动作。', '请开心地点一下头。', '请关闭动作。') if motion else (
        '请打开眼神追踪。', '请关闭眼神追踪。')
    for command in commands:
        audio.extend([bytes(960)] * 395)
        audio.extend(media.synth(command))
    events = deque()
    calls = []
    pending = []

    @host.SINK
    def receive(kind, data, size):
        if kind == 1:
            event = json.loads(ctypes.string_at(data, size))
            if event['type'] in ('session.input_transcript.delta', 'session.output_transcript.delta'):
                print(event.get('delta', ''), end='', flush=True)
            if event['type'] == 'response.event':
                events.append(event['event'])

    lib = host.native()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(('api.openai.com', 443))
            doc = json.loads(host.offer(lib, receive, sock.getsockname()[0]))
        doc['session'] = broker.alpha_motion_session() if motion else broker.alpha_vision_session()
        offer = broker.checked_offer(json.dumps(doc), True)
        answer = broker.answer_only(host.signal_offer(offer))
        host.check(lib.sc_answer(answer, len(answer)), 'answer')
        deadline = time.monotonic() + 65
        start = None
        closing = False
        n = 0
        while time.monotonic() < deadline:
            state = lib.sc_poll()
            now = time.monotonic()
            if state == host.ACTIVE and not closing:
                if start is None:
                    start = now
                if now - start >= n * .02:
                    pcm = audio.popleft() if n >= 140 and audio else bytes(960)
                    host.check(lib.sc_mic(pcm, 960, n * 960), 'speech')
                    n += 1
                if now - start > (46 if motion else 34):
                    host.check(lib.sc_close(), 'close')
                    closing = True
            while events:
                sub = events.popleft()
                if sub['type'] == 'response.output_item.done':
                    item = sub['item']
                    if item['type'] == 'function_call':
                        name = item['name']
                        args = json.loads(item['arguments'])
                        if name == 'set_expression' and motion:
                            calls.append((args.get('emotion'), args.get('gesture')))
                            result = 'Expression accepted. Gesture sequence completed, torque released.'
                        elif name == ('set_actions' if motion else 'set_tracking'):
                            if set(args) != {'enabled'} or type(args['enabled']) is not bool:
                                raise RuntimeError('Invalid switch arguments')
                            enabled = args['enabled']
                            calls.append(enabled)
                            if motion:
                                result = json.dumps(dict(actions_enabled=enabled, tracking_enabled=False))
                            else:
                                result = ('Tracking requested. Wait for a local frame before describing.'
                                          if enabled else 'Tracking disabled.')
                        else:
                            raise RuntimeError('Unexpected tool: ' + name)
                        print(name, calls[-1], flush=True)
                        pending.append(dict(type='function_call_output',
                                            call_id=item['call_id'], output=result))
                if sub['type'] == 'response.completed' and pending:
                    for output in pending:
                        raw = json.dumps(output).encode()
                        host.check(lib.sc_result(raw, len(raw)), 'simulated receipt')
                    pending.clear()
                    host.check(lib.sc_continue(), 'continue')
            if state == host.CLOSED:
                break
            time.sleep(.002)
        if not closing or state != host.CLOSED:
            raise RuntimeError('Incomplete Live session')
        expected = [True, ('Happy', 'nod'), False] if motion else [True, False]
        if calls != expected or pending:
            raise RuntimeError(f'Unexpected switch calls: {calls}')
    finally:
        lib.sc_free()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--motion', action='store_true', help='Use Alpha 6 simulated action tools')
    probe(parser.parse_args().motion)
