"""Fixed-size robot events. No audio or captions are written to disk."""
import json
import time

MOODS = 'Calm Happy Laugh Curious Thinking Surprise Sad Shy Confused Sleepy Sleep'.split()
GESTURES = 'none nod shake bow glance_left glance_right ponder lift'.split()
EXPRESSION = dict(type='function', name='set_expression', strict=True,
    description='Set a face and matching lights, with an optional small gesture if locally enabled.',
    parameters=dict(type='object', additionalProperties=False,
        required=['emotion', 'gesture', 'duration_ms', 'intensity'],
        properties=dict(emotion=dict(type='string', enum=MOODS),
                        gesture=dict(type='string', enum=GESTURES),
                        duration_ms=dict(type='integer', minimum=1000, maximum=8000),
                        intensity=dict(type='number', minimum=0, maximum=1))))
TRACKING = dict(type='function', name='set_tracking', strict=True,
    description='Only on explicit user request, start eyes-only local face tracking or turn it off.',
    parameters=dict(type='object', additionalProperties=False, required=['enabled'],
                    properties=dict(enabled=dict(type='boolean'))))
INSTRUCTIONS = (
    'Speak Mandarin Chinese briefly and naturally. Stop promptly on interruption. '
    'Delegate host checks to get_host_status and requested facial reactions or gestures to '
    'set_expression. In conversation you may choose one subtle reaction when appropriate. '
    'Choose emotion and gesture from context. Use ponder for looking diagonally upward, '
    'lift for surprise, bow for shyness. Default 4000 ms and intensity 0.8. '
    'Keep incidental reactions silent. Never retry skipped actions or infer overheating. '
    'Head gestures require the local action switch. Only for explicit requests to turn face tracking on or off, '
    'delegate to set_tracking. Enabling starts eyes only and turns head actions off. '
    'Head follow requires the user to enable actions on screen afterward. '
    'You cannot see the camera image or infer whether a face is locked.')


def expression(args):
    if (not isinstance(args, dict) or set(args) != set(EXPRESSION['parameters']['required'])
            or args['emotion'] not in MOODS or args['gesture'] not in GESTURES
            or type(args['duration_ms']) is not int or not 1000 <= args['duration_ms'] <= 8000
            or type(args['intensity']) not in (int, float) or not 0 <= args['intensity'] <= 1):
        return None
    return json.dumps(args, separators=(',', ':'))


class Robot:
    def __init__(self, sock):
        self.sock = sock
        sock.setblocking(False)
        self.serial = 0

    def send(self, kind, number, text):
        data = kind + number.to_bytes(4, 'big') + text.encode()
        if len(data) >= 960:
            return False
        try:
            return self.sock.send(data.ljust(960, b'\0')) == 960
        except OSError:
            return False

    def caption(self, name, text, elapsed):
        if not text:
            return
        role = b'U' if name == 'session.input_transcript.delta' else b'A'
        for i in range(0, len(text), 230):
            if not self.send(role, int(elapsed*1000), text[i:i+230]):
                break

    def request(self, args, kind=b'E'):
        self.serial += 1
        if self.send(kind, self.serial, args):
            return self.serial, time.monotonic()+5

    def result(self, ticket):
        number, deadline = ticket
        try:
            packet = self.sock.recv(961)
        except BlockingIOError:
            packet = b''
        if len(packet) == 960 and packet[:5] == b'R'+number.to_bytes(4, 'big'):
            return packet[5:].split(b'\0', 1)[0].decode('utf8', 'replace') or 'No result'
        if time.monotonic() >= deadline:
            return 'Device result timeout. Do not retry.'
