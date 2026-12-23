"""Paired LAN endpoint for signaling, vision and legacy audio sessions."""
import argparse
import metrics
import ui_apps
import mic_compare
import ctypes as C
import hashlib
import hmac
import os
from pathlib import Path
import secrets
import select
import socket
import subprocess
import sys
import time

from playout import Playout

HERE = Path(__file__).resolve().parent
PAIR = Path.home()/'.config/openai-live-esp32/terminal.key'
LEGACY_JOIN, WAIT, READY, PCM, STOP, PING, EVENT, JOIN, SIGNAL, VISION, METRICS, LOCAL_VISION = range(1, 13)
dashboard = None
FRAME, MAX = 960, 981
LIB = C.CDLL(str(HERE/'build/libstackchan_lan.dylib'))
P, B, N = C.c_void_p, C.c_char_p, C.c_size_t
LIB.sc_channel.argtypes = [B, B, C.c_int]
LIB.sc_channel.restype = P
LIB.sc_release.argtypes = [P]
LIB.sc_release.restype = None
LIB.sc_open_packet.argtypes = [P, B, N, B]
LIB.sc_seal.argtypes = [P, C.c_int, B, N, B]


def key():
    if PAIR.is_symlink() or PAIR.stat().st_mode & 0o077:
        raise RuntimeError('Expected a private pairing file')
    result = PAIR.read_bytes()
    if len(result) != 32:
        raise RuntimeError('Invalid pairing key')
    return result


def sign(secret, body):
    return body + hmac.digest(secret, body, hashlib.sha256)


def valid(secret, data, prefix, size):
    return (len(data) == size and data.startswith(prefix) and
            hmac.compare_digest(data, sign(secret, data[:-32])))


class Channel:
    def __init__(self, secret, nonces, server):
        if len(secret) != 32 or len(nonces) != 32:
            raise ValueError('Invalid handshake length')
        self.handle = LIB.sc_channel(secret, nonces, int(server))
        if not self.handle:
            raise RuntimeError('Cipher initialization failed')
        self.buf = C.create_string_buffer(MAX)

    def close(self):
        LIB.sc_release(self.handle)
        self.handle = None

    def pack(self, kind, data=b''):
        if not self.handle:
            raise ValueError('Closed')
        n = LIB.sc_seal(self.handle, kind, data, len(data), self.buf)
        if n < 0:
            raise ValueError('Invalid message')
        return self.buf.raw[:n]

    def unpack(self, data):
        if not self.handle:
            return None
        kind = LIB.sc_open_packet(self.handle, data, len(data), self.buf)
        if kind < 0:
            return None
        return kind, self.buf.raw[:FRAME] if kind in (PCM, EVENT) else b''


class Pairing:
    def __init__(self, secret):
        self.local_vision = self.metrics_only = self.signal_only = self.vision_only = False
        self.secret = secret
        self.pending = None

    def receive(self, data, addr, now):
        if self.pending and now >= self.pending[0]:
            self.pending[-1].close()
            self.pending = None
        if valid(self.secret, data, b'H', 49):
            if self.pending and self.pending[1:3] == (addr, data):
                return self.pending[3]
            if self.pending:
                self.pending[-1].close()
            nonces = data[1:17] + secrets.token_bytes(16)
            response = sign(self.secret, b'A'+nonces)
            self.pending = (now+7, addr, data, response, Channel(self.secret, nonces, True))
            return response
        if self.pending and self.pending[1] == addr:
            ch = self.pending[-1]
            message = ch.unpack(data)
            if message in ((JOIN, b''), (SIGNAL, b''), (VISION, b''), (METRICS, b''), (LOCAL_VISION, b'')):
                self.metrics_only = message[0] == METRICS
                self.signal_only = message[0] == SIGNAL
                self.local_vision = message[0] == LOCAL_VISION
                self.vision_only = message[0] in (VISION, LOCAL_VISION)
                self.pending = None
                return ch
        return None


class Stream:
    """Reassemble fixed-size records. A partial frame never extends a deadline."""
    def __init__(self, sock):
        self.sock = sock
        self.buf = bytearray()
        sock.settimeout(.25)
        if sock.family == socket.AF_INET:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    def send(self, packet):
        self.sock.sendall(packet)

    def recv(self, timeout):
        deadline = time.monotonic()+timeout
        while True:
            if self.buf:
                size = {ord('H'): 49, ord('A'): 65, PCM: MAX, EVENT: MAX}.get(self.buf[0], 21)
                if len(self.buf) >= size:
                    packet = bytes(self.buf[:size])
                    del self.buf[:size]
                    return packet
            remaining = deadline-time.monotonic()
            if remaining <= 0 or not select.select([self.sock], [], [], remaining)[0]:
                return None
            data = self.sock.recv(8192)
            if not data:
                raise ConnectionError('Peer closed')
            self.buf.extend(data)


def call(stream, ch, command):
    events, worker = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
    with events, worker:
        events.setblocking(False)
        pump(stream, ch, command, events, worker)


def pump(stream, ch, command, events, worker):
    from vision import Tracker
    # The pipe carries PCM only. First decoded audio proves session.started.
    started = last = time.monotonic()
    heartbeat = 0
    ready = False
    audio = Playout()
    tracker = Tracker()
    uplink = downlink = discarded = 0
    child = subprocess.Popen(command + ['--robot-fd', str(worker.fileno())],
                             pass_fds=(worker.fileno(),), stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, bufsize=0)
    worker.close()
    try:
        os.set_blocking(child.stdin.fileno(), False)
        os.set_blocking(child.stdout.fileno(), False)
        while child.poll() is None:
            now = time.monotonic()
            if now-last > 3 or (not ready and now-started > 34):
                break
            if now >= heartbeat:
                stream.send(ch.pack(READY if ready else WAIT))
                heartbeat = now+.25
            packet = stream.recv(.004)
            if packet:
                decoded = ch.unpack(packet)
                if not decoded:
                    break
                kind, pcm = decoded
                last = now
                if kind == STOP:
                    break
                if ready and kind == EVENT and pcm[:1] == b'R':
                    try:
                        events.send(pcm)
                    except BlockingIOError:
                        pass
                if ready and kind == EVENT and pcm[:1] == b'V':
                    tracker.feed(pcm, now)
                if ready and kind == PCM:
                    n = child.stdin.write(pcm)
                    if n == FRAME:
                        uplink += 1
                    elif n:
                        raise BrokenPipeError('Partial PCM write')
                    else:
                        discarded += 1
            if ready:
                for _ in range(4):
                    try:
                        event = events.recv(FRAME+1)
                    except BlockingIOError:
                        break
                    if len(event) == FRAME and event[:1] in (b'U', b'A', b'E', b'T'):
                        if event[:1] == b'U':
                            cut = audio.user_speech(time.monotonic())
                            if cut:
                                print('Interruption removed_ms=%d' % (cut*20), flush=True)
                        stream.send(ch.pack(EVENT, event))
            block = child.stdout.read(16*FRAME)
            if block == b'':
                break
            if block:
                if not ready:
                    ready = True
                    stream.send(ch.pack(READY))
                    print('Live ready', flush=True)
                audio.feed(block, time.monotonic())
            frame = audio.take(time.monotonic())
            if frame is not None:
                stream.send(ch.pack(PCM, frame))
                downlink += 1
            result = tracker.poll(time.monotonic())
            if result:
                stream.send(ch.pack(EVENT, result))
    finally:
        tracker.close()
        try:
            stream.send(ch.pack(STOP))
        except OSError:
            pass
        child.stdin.close()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.terminate()
            try:
                child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        child.stdout.close()
        print('Interruptions count=%d removed=%d refill=%d' %
              (audio.interruptions, audio.removed, audio.refill), flush=True)
        print('Playout clock_resets=%d max_late_ms=%d' %
              (audio.resets, audio.max_late_ms), flush=True)
        print('Playout peak=%d padded=%d reserve_ms=%d overflow=%d' %
              (audio.peak, audio.pad, round(audio.RESERVE*audio.TICK*1000), audio.drop), flush=True)
        print('Closed tx=%d rx=%d dropped=%d child=%d' %
              (downlink, uplink, discarded, child.returncode), flush=True)


def handle_home(stream, channel, data, budget, sid):
    if data.startswith(b'U150'):
        stream.send(channel.pack(EVENT, ui_apps.packet(data)))
        return True
    if not data.startswith(b'H763'):
        return False
    relay = getattr(budget, 'direct_home', None)
    if relay and sid and relay.sid == sid:
        stream.send(channel.pack(EVENT, relay.reply(data)))
    return True


def take_audio_trial():
    """Local operator only. One new Live vision connection within 90 seconds."""
    marker = HERE / '.audio-trial-once'
    try:
        age = time.time() - marker.lstat().st_mtime
        marker.unlink()
    except OSError:
        return False
    return 0 <= age <= 90


def track_only(stream, channel, sid=None, social=None):
    """A paired vision connection can exchange grayscale chunks, counters and gaze."""
    from vision import Details, Tracker, detect_pose, detect_scene
    rich = bool(sid and social and social.multimodal)
    tracker = Tracker(detect_scene if rich else detect_pose) if social and social.gestures else Tracker()
    details = Details() if rich else None
    observer = None
    alpha_view = bool(sid and getattr(social, 'alpha_view', False))
    sharing = False

    def heartbeat(values):
        nonlocal sharing
        if social and social.clock:
            social.report_switches(values)
        if not alpha_view:
            return
        # The device, not the model or a dashboard client, reports when
        # the indicator has been drawn in this paired call.
        allowed = bool(values.get('view'))
        if allowed != sharing:
            sharing = allowed
            if not sharing:
                tracker.revoke_shared()
                if observer:
                    observer.frames.clear()
            elif observer and not observer.paused.is_set():
                observer.frames.arm()

    first_report = True
    padding_until = 0
    phase = 'waiting'
    started = step = time.monotonic()
    transfer_ms = detect_ms = -1
    if dashboard:
        session = dashboard.begin(local=not sid)
        tracker.preview = lambda raw, pixels: dashboard.publish(session, raw, pixels)
    try:
        if sid:
            try:
                from sideband import Observer
                observer = social.attach(sid) if social else Observer(sid)
                if dashboard:
                    observer.lookup.source = lambda *args: dashboard.lookup(session, *args)
                    observer.hint = lambda *args: dashboard.hint(session, *args)
                    observer.progress = lambda *args: dashboard.progress(session, *args)
            except (ImportError, ValueError, RuntimeError):
                print('Sideband disabled', flush=True)
        # The robot sends metrics every two seconds even if audio recovery
        # suspends video. One delayed report must not tear down the session.
        timeout = 6 if rich else 3
        deadline = time.monotonic()+timeout
        while time.monotonic() < deadline:
            packet = stream.recv(.004 if tracker.work else .1)
            now = time.monotonic()
            if packet:
                message = channel.unpack(packet)
                if not message or message[0] != EVENT:
                    return
                if handle_home(stream, channel, message[1], social, sid):
                    continue
                if metrics.receive(message[1], observer.context if observer else None,
                                   heartbeat=heartbeat):
                    tracker.windowed = message[1][:4] in (b'T206', b'T207', b'T208', b'T209', b'T210', b'T211')
                    if (first_report and sid and getattr(social, 'alpha_vision', False)
                            and not sharing and message[1][:4] in (b'T210', b'T211') and take_audio_trial()):
                        stream.send(channel.pack(EVENT, b'B770'.ljust(FRAME, b'\0')))
                        padding_until = now + 30
                    first_report = False
                    deadline = now+timeout
                    continue
                if now < padding_until and message[1] == b'D770'.ljust(FRAME, b'\0'):
                    # Never treat synthetic traffic as a frame, observation or heartbeat.
                    continue
                if getattr(social, 'alpha_vision', False) and message[1][:1] != (b'K' if sharing else b'J'):
                    return
                if not sid and message[1][:1] == b'K':
                    return
                if message[1][:1] not in (b'V', b'J', b'K'):
                    return
                if observer and message[1][:1] != b'K' and message[1][5] == 0:
                    observer.frames.clear()
                if message[1][5] == 0:
                    phase = 'receiving'
                    started = step = now
                    transfer_ms = detect_ms = -1
                tracker.feed(message[1], now)
                if tracker.work and phase == 'receiving':
                    phase, step = 'detecting', now
                    transfer_ms = round((now-started)*1000)
                deadline = now+timeout
            result = tracker.poll(now)
            if result:
                detect_ms = round((now-step)*1000)
                phase, step = 'sending', time.monotonic()
                stream.send(channel.pack(EVENT, result))
                phase, step = 'sent', time.monotonic()
                if observer:
                    observer.observe(result[5], now, tracker.pose, int.from_bytes(result[8:10], 'big'),
                                     detail_only=tracker.pose is None and tracker.image_for_detail is not None,
                                     geometry=tracker.geometry)
                    if alpha_view and tracker.frame is not None:
                        if sharing and tracker.shared and not observer.paused.is_set() and not observer.stop.is_set():
                            observer.frames.update(tracker.frame_at, tracker.frame, True, False)
                        tracker.frame = None
                    elif observer.context and tracker.frame is not None:
                        observer.view(now, result[5], int.from_bytes(result[6:8],'big'),
                                      int.from_bytes(result[8:10],'big'), tracker.geometry, tracker.frame, tracker.shared)
                        tracker.frame = None
                    if details:
                        image, tracker.image_for_detail = tracker.image_for_detail, None
                        if image is None:
                            details.reset()
                        else:
                            # Landmark analysis has its own single-face confidence check.
                            frontal = True
                            if tracker.pose:
                                pitch, yaw = tracker.pose
                                size, roll = tracker.geometry
                                frontal = size >= (18 if len(image)==320*240 else 34) and abs(pitch) < 25 and abs(yaw) < 19
                                details.tilted += int(abs(roll) >= 11)
                                details.turned += int(abs(yaw) >= 17)
                            try:
                                detail = details.step(now, image, frontal)
                                observer.scene_update(now, tracker.pose, tracker.geometry, detail)
                            except Exception as exc:
                                print('Vision detail disabled', type(exc).__name__, flush=True)
                                details.close()
                                details = None
                            finally:
                                del image
    finally:
        if getattr(social, 'alpha_vision', False):
            print('Vision final phase=%s phase_ms=%d receive_ms=%d detect_ms=%d' %
                  (phase, (time.monotonic()-step)*1000, transfer_ms, detect_ms), flush=True)
        if observer:
            if social:
                social.release(observer)
            else:
                observer.close()
        if details:
            details.close()
        if dashboard:
            dashboard.end(session)
        tracker.close()


def serve(sock, device, secret, once=False, perception=False, social=False, gestures=False, multimodal=False):
    budget = None
    sid = None
    command = [sys.executable, str(HERE/'host.py'), 'pipe', '--seconds', '3600']
    sock.listen(2)
    print('Listening', sock.getsockname(), flush=True)
    while True:
        conn, addr = sock.accept()
        with conn:
            if addr[0] != device:
                continue
            pairing = Pairing(secret)
            channel = None
            try:
                stream = Stream(conn)
                hello = stream.recv(3)
                if not hello:
                    continue
                answer = pairing.receive(hello, addr, time.monotonic())
                if not isinstance(answer, bytes):
                    continue
                stream.send(answer)
                join = stream.recv(3)
                if not join:
                    continue
                channel = pairing.receive(join, addr, time.monotonic())
                if not isinstance(channel, Channel):
                    continue
                if budget and not pairing.vision_only and not pairing.metrics_only:
                    budget.discard()
                if pairing.metrics_only:
                    packet = stream.recv(1)
                    message = channel.unpack(packet) if packet else None
                    if message and message[0] == EVENT:
                        if message[1] == mic_compare.START:
                            import json
                            try:
                                summary = mic_compare.receive(stream,channel,EVENT)
                            except (OSError,ValueError) as exc:
                                print('MicCompare aborted',type(exc).__name__,flush=True)
                            else:
                                print('MicCompare result',json.dumps(summary),flush=True)
                        elif not handle_home(stream, channel, message[1], budget, sid):
                            metrics.receive(message[1], heartbeat=(
                                (lambda values: budget.heartbeat(sid, values)) if budget else None))
                elif pairing.local_vision:
                    # An idle camera must never inherit the previous conversation.
                    sid = None
                    if budget:
                        budget.discard()
                        budget = None
                    track_only(stream, channel, None)
                elif pairing.vision_only:
                    track_only(stream, channel, sid if perception else None, budget)
                elif pairing.signal_only:
                    from broker import exchange
                    sid = None
                    if social:
                        from sideband import Budget
                        budget = Budget(gestures, multimodal, contextual=multimodal, clock=multimodal, demand_only=multimodal)
                        sid = exchange(stream, channel, EVENT, social=True)
                        if getattr(channel, 'alpha_vision', False):
                            # Older Alpha profiles remain local-only. Only the exact
                            # VIEW profile can mark frames for an on-demand lookup.
                            budget = Budget(contextual=True, demand_only=True,
                                            clock=getattr(channel, 'alpha_agent', False))
                            if getattr(channel, 'semantic', False):
                                from semantic_listener import Listener
                                budget.listener = Listener()
                            budget.alpha_vision = True
                            budget.alpha_view = channel.alpha_view
                            budget.alpha_behavior = getattr(channel, "alpha_behavior", False)
                            if sid and getattr(channel, 'direct_home', False):
                                from home_tools import DirectHome
                                budget.direct_home = DirectHome(sid)
                    else:
                        sid = exchange(stream, channel, EVENT)
                else:
                    sid = None
                    call(stream, channel, command)
            except OSError as exc:
                print('Link closed', type(exc).__name__, flush=True)
            finally:
                if isinstance(channel, Channel):
                    channel.close()
                if pairing.pending:
                    pairing.pending[-1].close()
            if once:
                return


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--bind', required=True)
    parser.add_argument('--device', required=True)
    parser.add_argument('--port', default=45151, type=int)
    parser.add_argument('--once', action='store_true')
    parser.add_argument('--perception', action='store_true')
    parser.add_argument('--social', action='store_true')
    parser.add_argument('--gestures', action='store_true')
    parser.add_argument('--multimodal', action='store_true')
    parser.add_argument('--console', action='store_true')
    args = parser.parse_args()
    if args.console:
        import camera_dashboard
        dashboard = camera_dashboard.start(args.bind)
        metrics.on_sample = dashboard.telemetry
    args.gestures |= args.multimodal
    if args.multimodal:
        import vision
        if vision.load_objects():
            print("Local object detector ready", flush=True)
        metrics.configure(HERE)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind((args.bind, args.port))
        serve(listener, args.device, key(), args.once, args.perception or args.social or args.gestures,
              args.social or args.gestures, args.gestures, args.multimodal)
