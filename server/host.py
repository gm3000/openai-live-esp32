"""Single-session Mac host. stdout is reserved for raw PCM in pipe mode."""
import argparse
import ctypes as C
import http.client
import json
from pathlib import Path
import signal
import robot
import socket
import ssl
import sys
import time
from collections import deque

ACTIVE, CLOSED = 3, 5
KEY = Path.home() / ".config/openai-live-esp32/api-key"
LIB = Path(__file__).resolve().parent / "build/libstackchan.dylib"
SINK = C.CFUNCTYPE(None, C.c_int, C.c_void_p, C.c_size_t)
INSTRUCTIONS = ("Speak Mandarin Chinese briefly and naturally. Follow requests to count, "
                "stop promptly when interrupted. For host status or version always delegate "
                "to get_host_status and report its result. No physical robot is attached.")
TOOLS = [{"type": "function", "name": "get_host_status", "strict": True,
          "description": "Read this Mac Live service version and audio format.",
          "parameters": {"type": "object", "properties": {}, "required": [],
                         "additionalProperties": False}}]


def log(*args):
    print(*args, file=sys.stderr, flush=True)


def native():
    lib = C.CDLL(str(LIB))
    ptr, size = C.c_char_p, C.c_size_t
    for name, args in {
        'open': [SINK, ptr, ptr, ptr, ptr, size], 'answer': [ptr, size],
        'mic': [ptr, size, C.c_uint32], 'result': [ptr, size],
        'stats': [C.POINTER(C.c_uint64)], 'poll': [], 'close': [],
        'continue': [], 'free': []
    }.items():
        method = getattr(lib, 'sc_' + name)
        method.argtypes = args
        method.restype = None if name in ('free', 'stats') else C.c_int
    return lib


def check(code, stage):
    if code:
        raise RuntimeError(f'{stage} failed ({code})')


def offer(lib, sink, ip, terminal=False):
    buf = C.create_string_buffer(16385)
    instructions = robot.INSTRUCTIONS if terminal else INSTRUCTIONS
    tools = TOOLS + [robot.EXPRESSION, robot.TRACKING] if terminal else TOOLS
    check(lib.sc_open(sink, ip.encode(), instructions.encode(),
                      json.dumps(tools).encode(), buf, len(buf)), 'offer')
    return buf.value


def api_token():
    # No redirects and no credentials in argv, the Live core or logs.
    if KEY.is_symlink() or KEY.stat().st_mode & 0o077:
        raise RuntimeError('API key must be a private file (chmod 600)')
    token = KEY.read_text().strip()
    if not token:
        raise RuntimeError('Empty API key')
    return token


def signal_offer(body):
    token = api_token()
    try:
        import certifi
        ctx = ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        ctx = ssl.create_default_context()
    conn = http.client.HTTPSConnection('api.openai.com', timeout=20, context=ctx)
    try:
        conn.request('POST', '/v1/live/sessions', body=body, headers={
            'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'})
        response = conn.getresponse()
        if response.status != 201:
            raise RuntimeError(f'Live signaling HTTP {response.status}')
        return response.read(16385)
    finally:
        conn.close()


class Tools:
    def __init__(self, device=None):
        self.device = device
        self.waiting = None
        self.delegation = self.response = None
        self.pending = {}
        self.calls = 0

    def receive(self, event):
        if event['type'] == 'session.delegation.created':
            self.waiting = None
            self.delegation = event['delegation']['id']
            self.response = None
            self.pending.clear()
        if event['type'] != 'response.event':
            return []
        delegation = event.get('delegation_id')
        sub = event['event']
        kind = sub['type']
        if not delegation or self.delegation not in (None, delegation):
            return []
        if kind == 'response.created':
            self.delegation, self.response = delegation, sub['response']['id']
            self.pending.clear()
        elif not self.response or sub.get('response_id', self.response) != self.response:
            return []
        elif kind == 'response.output_item.done':
            item = sub['item']
            if item['type'] == 'function_call':
                cid = item['call_id']
                if not isinstance(cid, str) or not 0 < len(cid) <= 64 or len(self.pending) >= 8:
                    raise RuntimeError('Invalid tool batch')
                try:
                    args = json.loads(item['arguments'])
                    name = item['name']
                except (ValueError, TypeError, KeyError):
                    args = name = None
                value = 'Invalid tool or arguments'
                if name == 'get_host_status' and args == {}:
                    value = ('StackChan Mac V0.5.4.3' if self.device else 'StackChan Mac V0.5.0') + ', PCM 24000 Hz mono'
                elif self.device and name == 'set_expression' and robot.expression(args):
                    value = (robot.expression(args),)
                elif (self.device and name == 'set_tracking' and isinstance(args, dict)
                      and set(args) == {'enabled'} and type(args['enabled']) is bool):
                    value = (json.dumps(args), b'T')
                self.pending[cid] = value
        elif kind in ('response.failed', 'response.cancelled', 'response.incomplete', 'error'):
            self.pending.clear()
            self.response = None
        elif kind == 'response.completed' and sub['response']['id'] == self.response:
            self.response = None
            sent = False
            for cid, value in self.pending.items():
                if isinstance(value, tuple):
                    self.pending[cid] = 'Skipped second device action' if sent else 'Device unavailable'
                    if not sent:
                        ticket = self.device.request(*value)
                        if ticket:
                            self.waiting = (cid, ticket)
                        sent = True
            return self.poll() if self.waiting else self.outputs()
        return []

    def poll(self):
        if not self.waiting:
            return []
        cid, ticket = self.waiting
        result = self.device.result(ticket)
        if result is None:
            return []
        self.pending[cid] = result
        self.waiting = None
        return self.outputs()

    def outputs(self):
        results = [json.dumps(dict(type='function_call_output', call_id=cid,
                                   output=value)).encode() for cid, value in self.pending.items()]
        self.calls += len(results)
        self.pending.clear()
        return results


def stats(lib):
    counts = (C.c_uint64 * 5)()
    lib.sc_stats(counts)
    return dict(zip(('rx', 'max_gap_ms', 'skipped', 'reordered', 'late'), counts))


def run(args, io):
    lib = native()
    events = deque()
    device = robot.Robot(socket.socket(fileno=args.robot_fd)) if args.robot_fd is not None else None
    tools = Tools(device)

    def respond(results):
        for item in results:
            check(lib.sc_result(item, len(item)), 'tool output')
        if results:
            check(lib.sc_continue(), 'response.create')
            log('tool_outputs', len(results))

    stop = False
    start = time.monotonic()

    def request_stop(*_):
        nonlocal stop
        stop = True
    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)

    @SINK
    def receive(kind, data, size):
        events.append((kind, C.string_at(data, size)))

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
        route.connect(('api.openai.com', 443))
        ip = route.getsockname()[0]
    try:
        answer = signal_offer(offer(lib, receive, ip, device is not None))
        check(lib.sc_answer(answer, len(answer)), 'answer')
        connected = closing = None
        first_audio = None
        next_report = time.monotonic() + 5
        frame = tx = missed = 0
        while True:
            state = lib.sc_poll()
            now = time.monotonic()
            elapsed = now - (connected or start)
            if state < 0:
                raise RuntimeError(f'peer poll {state}')
            while events:
                kind, data = events.popleft()
                if kind != 1:
                    # Ignore pre-session RTP before starting the playback clock.
                    if connected is None or closing:
                        continue
                    if io.play(data, elapsed, kind == 2) and first_audio is None:
                        first_audio = round(elapsed, 3)
                        log('first_voice_s', first_audio)
                    continue
                event = json.loads(data)
                name = event['type']
                if name == 'error':
                    raise RuntimeError('Live error: ' + str(event.get('error', {}).get('code')))
                if name in ('session.started', 'session.closed', 'session.paused', 'session.resumed'):
                    log(round(elapsed, 2), name)
                if name in ('session.input_transcript.delta', 'session.output_transcript.delta'):
                    io.transcript(name, event.get('delta', ''), elapsed)
                    if device and not closing:
                        device.caption(name, event.get('delta', ''), elapsed)
                if state == ACTIVE and not closing:
                    respond(tools.receive(event))
            if state == ACTIVE and not closing:
                respond(tools.poll())
            if state == CLOSED:
                break
            if not connected:
                if state == ACTIVE:
                    connected = now
                    elapsed = 0
                    io.start()
                    log('ready startup_ms', round(1000*(now-start)))
                elif stop or elapsed > 35:
                    raise RuntimeError('Session not ready')
            if closing:
                if now - closing > 4:
                    raise RuntimeError('No session.closed acknowledgement')
            elif connected and (stop or elapsed >= args.seconds or io.done):
                check(lib.sc_close(), 'session.close')
                closing = now
            elif state == ACTIVE and elapsed >= frame * .02:
                due = int(elapsed * 50)
                missed += max(0, due-frame)
                frame = max(frame, due)
                pcm = io.read(elapsed)
                check(lib.sc_mic(pcm, len(pcm), frame*960), 'mic')
                frame += 1
                tx += 1
            if now >= next_report:
                log(round(elapsed, 2), stats(lib))
                next_report = now + 5
            time.sleep(.001)
        summary = dict(stats(lib), tx=tx, missed=missed, tools=tools.calls,
                       first_voice_s=first_audio, **io.metrics())
        log(json.dumps(summary))
        if args.mode in ('probe', 'count', 'interrupt', 'tool'):
            if first_audio is None or not summary['output_chars']:
                raise RuntimeError('No voice or output transcript')
            if args.mode == 'tool' and not tools.calls:
                raise RuntimeError('Model did not invoke tool')
            if args.mode == 'interrupt' and not (summary['barge_s'] and summary['reply_frames']):
                raise RuntimeError('No voice detected after interruption')
        if not connected or not summary['rx']:
            raise RuntimeError('No inbound audio')
    finally:
        lib.sc_free()


if __name__ == '__main__':
    from media import Audio
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['mic', 'pipe', 'probe', 'interrupt', 'tool', 'count'])
    parser.add_argument('--robot-fd', type=int)
    parser.add_argument('--seconds', type=int, default=40)
    parser.add_argument('--captions', action='store_true')
    args = parser.parse_args()
    if not 5 <= args.seconds <= 3600:
        parser.error('Use 5..3600 seconds')
    try:
        with Audio(args.mode, args.captions) as audio:
            run(args, audio)
    except (RuntimeError, OSError, ValueError, http.client.HTTPException) as exc:
        sys.exit(str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__)
