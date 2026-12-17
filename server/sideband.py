"""Optional, observation-only Live sideband for a paired tracking connection."""
import json
import logging
from collections import deque
import re
import secrets
import threading
import time

from websockets.sync.client import connect

import host
from conversation import Conversation

LOG = logging.Logger('stackchan.sideband')
LOG.addHandler(logging.NullHandler())
FACTS = ('连续未检测到人脸', '检测到一张人脸', '检测到多张人脸')


class Presence:
    def __init__(self):
        self.stable = self.candidate = self.last = None

    def update(self, count, now):
        if self.last is not None and now-self.last > 1.2:
            self.candidate = None
        self.last = now
        if count not in (0, 1, 2) or count == self.stable:
            self.candidate = None
            return
        if count != self.candidate:
            self.candidate, self.since, self.samples = count, now, 1
            return
        self.samples += 1
        if self.samples < 3 or now-self.since < (1.4 if count == 0 else .45):
            return
        previous, self.stable, self.candidate = self.stable, count, None
        if count == 0 and previous is None:
            return
        return FACTS[count]


class Budget:
    """Shared across tracking reconnects within one paired call."""
    def __init__(self, gestures=False, multimodal=False, contextual=False):
        self.contextual = contextual
        self.multimodal = multimodal
        self.gestures = gestures
        self.used = False


class ReturnWindow:
    def __init__(self):
        self.last = self.alone = self.away = None

    def sample(self, count, now):
        if count not in (0, 1) or (self.last is not None and now-self.last > 1.2):
            self.alone = self.away = None
        self.last = now
        if count == 0 and self.alone is not None:
            if self.away is None and now-self.alone >= 2:
                self.away = now
            self.alone = None
        if count == 1:
            if self.alone is None:
                self.alone = now
            if self.away is not None and now-self.away < 8:
                self.away = None

    def returned(self, now):
        away, self.away = self.away, None
        return away is not None and 8 <= self.alone-away <= 18 and now-self.alone >= .45


class Observer:
    def __init__(self, sid, budget=None):
        self.budget = budget
        self.context = Conversation() if budget and budget.contextual else None
        self.window = ReturnWindow()
        self.motion = None
        self.signals = deque(maxlen=1)
        self.signal_lock = threading.Lock()
        self.scene = self.fusion = None
        if budget and budget.multimodal:
            from perception import Fusion
            self.fusion = Fusion()
        if budget and budget.gestures:
            from gestures import HeadMotion
            self.motion = HeadMotion()
        self.social_ack = threading.Event()
        if not re.fullmatch('[a-zA-Z0-9_-]{1,127}', sid):
            raise ValueError('Invalid session')
        self.url = 'wss://api.openai.com/v1/live/sessions/' + sid + '/attach'
        self.presence = Presence()
        self.latest = deque(maxlen=1)
        self.stop = threading.Event()
        self.confirmed = threading.Event()
        self.worker = threading.Thread(target=self.run, daemon=True)
        self.worker.start()

    def scene_update(self, now, pose, geometry, detail):
        if self.fusion is None:
            return
        if self.scene is None:
            from perception import Scene
            self.scene = Scene()
        events = self.scene.update(now, pose, geometry, detail)
        if events:
            with self.signal_lock:
                self.fusion.add(now, events)
            print('Vision cues='+','.join(events), flush=True)

    def observe(self, count, now, pose=None, center_y=None, detail_only=False, geometry=None):
        if self.context:
            self.context.vision(count, now, pose, geometry)
        if self.motion:
            if count != 1 or pose is None:
                with self.signal_lock:
                    self.signals.clear()
                    if self.fusion and not detail_only:
                        self.fusion.clear()
                        self.scene = None
            kind = self.motion.update(now, pose if count == 1 else None, center_y)
            if kind:
                with self.signal_lock:
                    self.signals.append((now, kind))
                print('Vision gesture=%s phase=%s window_ms=%d' %
                      (kind, self.motion.phase, self.motion.duration_ms), flush=True)
        self.window.sample(count, now)
        fact = self.presence.update(count, now)
        if fact:
            returned = count == 1 and self.window.returned(now)
            self.latest.append((now, fact, returned))

    def close(self):
        self.stop.set()

    def run(self):
        for delay in (0, 1, 3):
            if self.stop.wait(delay):
                return
            try:
                with connect(self.url, proxy=None, compression=None, logger=LOG,
                             additional_headers={'Authorization': 'Bearer '+host.api_token()},
                             open_timeout=5, close_timeout=1, max_queue=8, max_size=1048576) as ws:
                    self.pump(ws)
                    return
            except Exception as exc:
                if not self.stop.is_set():
                    print('Sideband unavailable', type(exc).__name__, flush=True)

    def pump(self, ws):
        pending = {}
        last = float('-inf')
        quiet_since = time.monotonic()
        paused = False
        history = deque(maxlen=6)
        input_tick = False
        attached = quiet_since
        measure = None
        print('Sideband attached', flush=True)
        while not self.stop.is_set():
            now = time.monotonic()
            if measure is not None and now-measure >= 6:
                print('Sideband no output transcript within 6s', flush=True)
                measure = None
            pending = {k: t for k, t in pending.items() if now-t < 10}
            content = None
            social = False
            if self.latest:
                at, fact, returned = self.latest.pop()
                if not paused and now-at < 3:
                    social = bool(self.budget and returned and not self.budget.used and
                                  now-quiet_since >= 2 and now-at < 1.5 and
                                  self.presence.stable == 1)
                    if social:
                        content = '一段时间后又看到一张人脸了。'
                        history.clear()
                    elif self.budget:
                        history.append((at, fact))
                    elif now-last >= 1.5:
                        content = '刚才镜头'+fact+'。可能误检，不能判断身份或意图，无需播报。'
            while history and now-history[0][0] > 25:
                history.popleft()
            with self.signal_lock:
                signal = self.signals.pop() if self.signals else None
                combined = None
                if self.fusion:
                    if paused:
                        self.fusion.clear()
                    else:
                        combined = self.fusion.take(now, bool(signal))
            if signal and (paused or now-signal[0] >= 1.2):
                print('Vision gesture skipped: paused or stale', flush=True)
                signal = None
            if signal:
                at, kind = signal
                social = False
                content = '点头' if kind == 'nod' else '摇头'
            elif combined:
                at, content = combined
                social = False
            elif input_tick and not paused and history and now-last >= 1.5:
                at = history[-1][0]
                content = ('最近的镜头记录（可能误检，无法确认身份）：' +
                           '、随后'.join(f for _, f in history) +
                           '。仅在被问及时参考，不要因此问候、播报或调用工具。')
                history.clear()
            input_tick = False
            if self.context and (signal or combined):
                cues = (kind,) if signal else self.fusion.sent
                note = self.context.annotate(at, now, cues)
                content = content+'。'+note if note else None
            if content and not self.stop.is_set():
                key = ('gesture_' if signal else 'scene_' if combined else 'vision_')+secrets.token_hex(8)
                mode = 'commentary' if social else 'thinking'
                ws.send(json.dumps(dict(type='session.'+mode+'.append', event_id=key,
                                        delegation_id=None, content=content)))
                if social:
                    self.budget.used = True
                if signal or combined:
                    measure = now
                last = pending[key] = now
                if combined:
                    print('Sideband cues='+','.join(self.fusion.sent), flush=True)
                print('Sideband mode='+mode+' source='+key.split('_')[0], flush=True)
                print('Sideband sent age_ms=%d' % ((now-at)*1000), flush=True)
            try:
                raw = ws.recv(timeout=.025 if self.motion else .08)
            except TimeoutError:
                continue
            if not isinstance(raw, str) or len(raw) > 8192 or not any(
                    kind in raw for kind in ('session.thinking.appended', 'session.commentary.appended',
                                           'session.closed', 'session.paused', 'session.resumed',
                                           'session.input_transcript.delta', 'session.output_transcript.delta',
                                           'session.delegation.created', '"error"')):
                continue
            event = json.loads(raw)
            kind = event.get('type')
            if self.context:
                self.context.activity(kind, time.monotonic())
            if measure is not None and kind == 'session.output_transcript.delta':
                print('Sideband next output transcript ms=%d' %
                      ((time.monotonic()-measure)*1000), flush=True)
                measure = None
            if kind in ('session.input_transcript.delta', 'session.paused', 'session.resumed'):
                measure = None
            if kind in ('session.input_transcript.delta', 'session.output_transcript.delta',
                        'session.delegation.created', 'session.paused', 'session.resumed'):
                quiet_since = time.monotonic()
                if kind in ('session.paused', 'session.resumed'):
                    paused = kind == 'session.paused'
                    history.clear()
                    self.latest.clear()
                    self.window = ReturnWindow()
                    self.presence = Presence()
                    print('Sideband paused=%d' % paused, flush=True)
                if kind == 'session.input_transcript.delta' and quiet_since-attached > 3:
                    input_tick = True
            if kind == 'session.closed':
                return
            if kind == 'error':
                print('Sideband error', flush=True)
            if kind in ('session.thinking.appended', 'session.commentary.appended'):
                sent = pending.pop(event.get('client_event_id'), None)
                if sent is not None:
                    if kind == 'session.commentary.appended':
                        self.social_ack.set()
                    self.confirmed.set()
                    print('Sideband acknowledged ms=%d' % ((time.monotonic()-sent)*1000), flush=True)
        print('Sideband detached', flush=True)
