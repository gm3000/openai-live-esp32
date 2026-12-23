"""Home LAN console with editable inference prompts. No frame persistence or camera controls."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address, ip_network
import base64
import hashlib
import tempfile
import broker
from collections import deque
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import threading
import time
from visual_context import Scene
import sqlite3
import home_tools
import behaviors
import tool_receipts
from visual_prompts import DEFAULTS, updated

HERE = Path(__file__).resolve().parent
RUNTIME = HERE.parent/'v0150'
LIVE_PROMPTS = {'Qwen': '用一句简短中文描述画面，优先说手里拿着或画面中央最显眼的物品和动作。只说可见特征，不猜颜色、身份、文字或品牌。'}
HOME = ip_network('192.168.0.0/24')


class Dashboard:
    def __init__(self, settings=None):
        self.settings = settings
        self.prompts = DEFAULTS.copy()
        self.revision = 0
        if settings and settings.exists():
            try:
                self.prompts = updated(DEFAULTS, json.loads(settings.read_text()))
            except (OSError, ValueError):
                print('Using default vision prompts', flush=True)
        self.lock = threading.Condition()
        self.changes = 0
        self.fast = None
        self.arrivals = deque(maxlen=32)
        self.session = None
        self.frame = self.pair = self.last_sample = 0
        self.latest = self.source = self.results = None
        self.stats = {}
        self.phase = 'idle'
        self.local = False
        self.stamp = 0
        self.scene = Scene()

    def apply(self, change):
        with self.lock:
            prompts = updated(self.prompts, change)
            if prompts != self.prompts:
                if self.settings:
                    temp = self.settings.with_suffix('.tmp')
                    temp.write_text(json.dumps(prompts, ensure_ascii=False))
                    temp.chmod(0o600)
                    temp.replace(self.settings)
                self.prompts = prompts
                self.revision += 1
                if self.local:
                    self.scene = Scene()
                    self.fast = self.results = self.source = None
                self.changed()
            return self.prompts

    def changed(self):
        self.changes += 1
        self.lock.notify_all()

    def telemetry(self, values):
        with self.lock:
            self.stats = {k: values.get(k) for k in
                          ('rssi','peer','tracking','load','internal','psram','rebuffers','vision_ms','fallback','misses','encode_ms',
                           'locked','actions','follow_steps','follow_attempts','follow_result','follow_age_ms')}
            self.last_sample = time.monotonic()
            self.changed()

    def begin(self, local):
        with self.lock:
            self.session = object()
            self.local = local
            self.latest = self.source = self.results = None
            self.fast = None
            self.arrivals.clear()
            self.scene = Scene()
            self.changed()
            return self.session

    def end(self, session):
        with self.lock:
            if self.session is session:
                if self.scene.question:
                    self.scene.question.cancel()
                self.session = self.latest = self.source = self.results = self.fast = None
                self.arrivals.clear()
                self.scene = Scene()
                self.changed()

    def publish(self, session, raw, pixels=None):
        with self.lock:
            if self.session is session and session is not None:
                self.frame += 1
                self.latest = raw
                self.stamp = time.monotonic()
                if pixels is not None:
                    self.scene.observe(pixels, self.stamp)
                self.arrivals.append(self.stamp)
                self.changed()

    def progress(self, session, turn, output):
        with self.lock:
            if session and session is self.session and not self.local:
                hints = self.scene.hints
                if output:
                    if hints.input_turn != turn or hints.output:
                        return
                    hints.output = True
                elif hints.input_turn == turn:
                    return
                else:
                    hints.input(turn)
                self.changed()

    def hint(self, session, now, turn, key):
        with self.lock:
            if not session or session is not self.session or self.local:
                return
            hints = self.scene.hints
            if turn is None:
                hints.acknowledge(key, now)
                self.changed()
                return
            text = hints.offer(self.scene, self.stamp, now, turn, key)
            if text:
                self.changed()
            return text

    def lookup(self, session, now, requested, compare, question=None):
        with self.lock:
            if session is not self.session or self.local or not session:
                return {'error':'Tracking closed'}
            if question:
                if question.input_at is not None:
                    self.scene.hints.dispatch_ms = round((requested-question.input_at)*1000)
                first = self.scene.question is not question
                result = self.scene.ask(question, now, compare)
                if first or result:
                    self.changed()
                return result
            return self.scene.read(now, self.stamp, requested, compare)

    def first(self, session, frame, answer, revision=0):
        with self.lock:
            if session is self.session and session is not None and revision == self.revision:
                self.fast = dict(frame=frame, **answer)
                self.changed()

    def complete(self, session, frame, raw, results, revision=0):
        with self.lock:
            if session is self.session and session is not None and revision == self.revision:
                self.pair, self.source, self.results = frame, raw, results
                self.changed()

    def snapshot(self):
        with self.lock:
            now = time.monotonic()
            online = bool(self.last_sample and now-self.last_sample < 35)
            data = dict(revision=self.revision, online=online, stats=self.stats if online else {}, phase=self.phase,
                        mode=('local' if self.local else 'live') if self.session else 'off')
            if self.session and not self.local:
                data['hints'] = self.scene.hints.stats(now)
            data.update(asking=bool(self.scene.waiting(now)), answers=self.scene.answered,
                        qa_ms=self.scene.qa_ms)
            data.update(history=self.scene.recent(now), calls=self.scene.calls, jobs=self.scene.jobs,
                        scene=self.scene.epoch, current=bool(self.scene.current and now-self.stamp < 1.4
                                                         and now-self.scene.current[0] < 3.5))
            if self.latest:
                data.update(frame=self.frame, age=round(now-self.stamp,1))
                if len(self.arrivals) > 1:
                    elapsed = max(.001, now-self.arrivals[0])
                    data['fps'] = round((len(self.arrivals)-1)/elapsed, 1)
            if self.fast:
                data['fast'] = self.fast
            if self.source:
                data.update(pair=self.pair, results=self.results)
            return data

    def event(self, cursor):
        # Snapshot immutable bytes and their identifiers under one lock. Slow readers
        # skip intermediate revisions without ever blocking the camera or detector.
        revision, live, pair = cursor
        with self.lock:
            self.lock.wait_for(lambda: self.changes != revision, timeout=1)
            data = self.snapshot()
            images = [('jpeg', self.latest if live != self.frame else None),
                      ('compared', self.source if pair != self.pair else None)]
            next_cursor = (self.changes, data.get('frame'), data.get('pair'))
        for key, raw in images:
            if raw:
                data[key] = base64.b64encode(raw).decode('ascii')
        return next_cursor, data

    def image(self, path):
        with self.lock:
            if path == f'/frame/{self.frame}':
                return self.latest
            if path == f'/pair/{self.pair}':
                return self.source

    def job(self, previous):
        with self.lock:
            now = time.monotonic()
            if self.latest and self.scene.due(now) and now-self.stamp < 1.4 and self.frame != previous:
                return self.session, self.frame, self.latest

    def schedule(self, previous, now):
        # One worker. A pending question takes the next slot even for a frame
        # that has already been described by the background task.
        q = self.scene.waiting(now)
        if q:
            if q.answer or q.attempts >= 2 or not self.latest or not q.fresh(self.stamp, now):
                return
            q.attempts += 1
            q.epoch, q.stamp = self.scene.epoch, self.stamp
            self.scene.jobs += 1
            return self.session, self.frame, self.latest, ({'Qwen': q.prompt()} if q.text else LIVE_PROMPTS), q
        job = self.job(previous)
        if job:
            self.scene.start(self.frame, self.stamp)
            return (*job, self.prompts if self.local else LIVE_PROMPTS, None)

    def accept(self, session, frame, raw, result, revision, question, now):
        if session is not self.session or (self.local and revision != self.revision):
            return
        answer = result['Qwen']['answer'].strip()
        if question:
            if (self.scene.waiting(now) is question and question.epoch == self.scene.epoch
                    and question.fresh(question.stamp, now) and answer):
                question.answer = answer[:180]
            return
        if self.scene.finish(frame, answer, now):
            self.first(session, frame, result['Qwen'], self.revision)
            self.complete(session, frame, raw, result, self.revision)

    def process(self):
        proc = None
        previous = 0
        while True:
            try:
                if proc and proc.poll() is not None:
                    raise RuntimeError('worker exited')
                if not proc:
                    self.phase = 'warming'
                    proc = subprocess.Popen([str(RUNTIME/'fast/venv/bin/python'),str(HERE/'camera_compare.py')],
                                            cwd=RUNTIME,bufsize=0,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                            stderr=subprocess.DEVNULL,start_new_session=True)
                    if read_line(proc, 75) != b'ready\n':
                        raise RuntimeError('warmup')
                    self.phase = 'running'
                with self.lock:
                    job = self.schedule(previous, time.monotonic())
                    if not job:
                        self.lock.wait(.1)
                        continue
                    session, frame, raw, prompts, question = job
                    if not question:
                        previous = frame
                    revision = self.revision
                payload = memoryview(json.dumps(prompts).encode() + b'\n' + len(raw).to_bytes(2,'big')+raw)
                while payload:
                    payload = payload[proc.stdin.write(payload):]
                del payload
                result = json.loads(read_line(proc, 20))
                with self.lock:
                    self.accept(session, frame, raw, result, revision, question, time.monotonic())
                del result, raw, job, prompts, question
            except Exception as exc:
                print('Console inference unavailable',type(exc).__name__,flush=True)
                self.phase = 'error'
                if proc:
                    shutdown(proc)
                    proc = None
                job = raw = result = prompts = question = None
                time.sleep(5)


def read_line(proc, seconds):
    if not select.select([proc.stdout], [], [], seconds)[0]:
        raise TimeoutError()
    return proc.stdout.readline(16384)


def shutdown(proc):
    try:
        proc.stdin.close()
        proc.wait(timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        pass
    # The Qwen worker and its private llama-server share a dedicated process group.
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    proc.stdout.close()


class ProfileConflict(Exception):
    pass


class ProfileEditor:
    def __init__(self):
        self.lock = threading.Lock()

    @staticmethod
    def snapshot():
        data = broker.read_profile()
        version = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
        return dict(profile=data, version=version)

    def save(self, request):
        if not isinstance(request, dict) or set(request) != {'profile','version'}:
            raise ValueError('Invalid update')
        profile = broker.validate_profile(request['profile'])
        path = broker.PROFILE
        with self.lock:
            if self.snapshot()['version'] != request['version']:
                raise ProfileConflict()
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            file = tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                               delete=False)
            temp = Path(file.name)
            try:
                with file:
                    json.dump(profile, file, ensure_ascii=False)
                    file.flush()
                    os.fsync(file.fileno())
                temp.replace(path)
            finally:
                temp.unlink(missing_ok=True)
            return self.snapshot()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def log_request(self, code='-', size='-'):
        if self.command == 'POST' and getattr(self, 'path', '') == '/home':
            print('Home web POST', code, flush=True)

    def do_POST(self):
        if self.path not in ('/apps/config','/ui', '/prompts', '/profile', '/home', '/behaviors'):
            return self.send_error(404)
        if (self.headers.get('Host') != self.server.host
                or self.headers.get('Origin') != 'http://' + self.server.host
                or self.headers.get_content_type() != 'application/json'
                or self.headers.get('Transfer-Encoding')):
            return self.send_error(403)
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 12288:
                raise ValueError()
            request = json.loads(self.rfile.read(size).decode('utf-8'))
            if self.path == '/apps/config':
                import apps16
                try:
                    result=apps16.configure(request)
                except FileExistsError:
                    return self.send_error(409)
                return self.reply('application/json',json.dumps(result).encode())
            if self.path == '/ui':
                import ui_apps
                return self.reply('application/json',json.dumps(ui_apps.web('preview',request,preview=True)).encode())
            if self.path == '/behaviors':
                saved = behaviors.save(request)
                if saved is None:
                    return self.send_error(409)
                return self.reply('application/json', json.dumps(saved).encode())
            if self.path == '/home':
                result = home_tools.web_update(request, include_state=True)
                if 'error' in result:
                    return self.send_error(409)
                return self.reply('application/json', json.dumps(result).encode())
            if self.path == '/profile':
                result = self.server.profile.save(request)
                return self.reply('application/json', json.dumps(result).encode())
            self.server.dashboard.apply(request)
        except ProfileConflict:
            return self.send_error(409)
        except (ValueError, RecursionError):
            return self.send_error(400)
        except (OSError, sqlite3.Error):
            return self.send_error(503)
        self.send_response(204)
        self.end_headers()

    def do_GET(self):
        if self.headers.get('Host') != self.server.host or self.headers.get('Sec-Fetch-Site') == 'cross-site' and self.path != '/':
            return self.send_error(403)
        dashboard = self.server.dashboard
        if self.path == '/events':
            self.send_response(200)
            self.send_header('Content-Type','text/event-stream')
            self.send_header('Cache-Control','no-store, no-transform')
            self.send_header('X-Accel-Buffering','no')
            self.send_header('Cross-Origin-Resource-Policy','same-origin')
            self.end_headers()
            cursor = (-1, None, None)
            try:
                self.wfile.write(b'retry: 800\n\n')
                while True:
                    cursor, event = dashboard.event(cursor)
                    self.wfile.write(b'data: '+json.dumps(event).encode()+b'\n\n')
                    del event
            except OSError:
                return
        if self.path == '/':
            data = self.server.page
            mime = 'text/html; charset=utf-8'
        elif self.path in ('/fonts/happy.ttf','/fonts/digits.ttf','/fonts/fredoka.txt','/fonts/zcoolkuaile.txt'):
            data = (HERE/'mobile/public'/self.path[1:]).read_bytes()
            mime = 'font/ttf' if self.path.endswith('.ttf') else 'text/plain; charset=utf-8'
        elif self.path == '/apps/config':
            import apps16
            return self.reply('application/json',json.dumps(apps16.catalog()).encode())
        elif self.path == '/apps':
            data = (HERE/'apps.html').read_bytes()
            mime = 'text/html; charset=utf-8'
        elif self.path == '/motion':
            data = (HERE/'behavior.html').read_bytes()
            mime = 'text/html; charset=utf-8'
        elif self.path == '/behaviors':
            try:
                data = json.dumps(behaviors.snapshot()).encode()
            except (ValueError, OSError, RecursionError):
                return self.send_error(503)
            mime = 'application/json'
        elif self.path == '/tools':
            data = json.dumps(tool_receipts.history.snapshot()).encode()
            mime = 'application/json'
        elif self.path == '/home':
            try:
                data = json.dumps(home_tools.snapshot()).encode()
            except (OSError, sqlite3.Error):
                return self.send_error(503)
            mime = 'application/json'
        elif self.path == '/profile':
            try:
                data = json.dumps(self.server.profile.snapshot()).encode()
            except (OSError, ValueError, RecursionError):
                return self.send_error(503)
            mime = 'application/json'
        elif self.path == '/prompts':
            with dashboard.lock:
                data = json.dumps(dict(prompts=dashboard.prompts, revision=dashboard.revision)).encode()
            mime = 'application/json'
        elif self.path == '/data':
            data = json.dumps(dashboard.snapshot()).encode()
            mime = 'application/json'
        else:
            data = dashboard.image(self.path)
            if not data:
                return self.send_error(404)
            mime = 'image/jpeg'
        self.reply(mime, data)

    def reply(self, mime, data):
        self.send_response(200)
        self.send_header('Content-Type', mime)
        self.send_header('Cache-Control','no-store')
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; font-src 'self'; frame-ancestors 'none'")
        self.send_header('Content-Length',str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class HomeServer(ThreadingHTTPServer):
    def verify_request(self, request, client_address):
        request.settimeout(4)
        return ip_address(client_address[0]) in HOME


def start(bind):
    import apps16
    jobs=apps16.scheduler()
    server = HomeServer((bind,47821),Handler)
    server.jobs=jobs
    server.profile = ProfileEditor()
    server.host = bind+':47821'
    server.page = (HERE/'camera_dashboard.html').read_bytes()
    server.dashboard = Dashboard(Path.home()/'.config/openai-live-esp32/visual-prompts.json')
    for fn in (server.serve_forever, server.dashboard.process):
        threading.Thread(target=fn,daemon=True).start()
    return server.dashboard
