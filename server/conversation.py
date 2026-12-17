"""Transient, non-identifying timing and observation context for one Live session."""
from collections import deque
from math import isfinite
from threading import Lock


class Conversation:
    def __init__(self):
        self.lock = Lock()
        self.turn = 0
        self.clear()

    def clear(self):
        with self.lock:
            self.last_in = self.last_out = self.started = float('-inf')
            self.history = deque(maxlen=6)
            self.robot = {}
            self._forget_view()

    def device(self, values):
        with self.lock:
            self.robot = {k: values[k] for k in ('actions','tracking','mood','speaking')}

    def _forget_view(self):
        self.view = None
        self.samples = 0
        self.seen = float('-inf')
        self.direction = self.scale = 'unknown'

    def vision(self, count, now, pose=None, geometry=None):
        with self.lock:
            if count not in (0, 1, 2):
                self._forget_view()
                return
            self.samples = self.samples+1 if count == self.view and now-self.seen < 1.2 else 1
            self.view, self.seen = count, now
            self.direction = self.scale = 'unknown'
            if count == 1 and pose and all(isfinite(x) for x in pose):
                pitch, yaw = pose
                self.direction = 'frontal' if abs(pitch)<=22 and abs(yaw)<=18 else 'turned'
                if geometry and isfinite(geometry[0]):
                    self.scale = 'small' if geometry[0]<25 else 'large' if geometry[0]>46 else 'medium'

    def activity(self, kind, now):
        if kind in ('session.closed', 'session.paused', 'session.resumed'):
            self.clear()
            return
        with self.lock:
            if kind == 'session.input_transcript.delta':
                if now-self.last_in > 1.4 or self.last_out >= self.last_in:
                    self.turn += 1
                    self.started = now
                self.last_in = now
            elif kind == 'session.output_transcript.delta':
                self.last_out = now

    def _snapshot(self, now):
        fresh = now-self.seen <= 1.2 and self.samples >= 3
        role = ('input' if self.last_in>self.last_out and now-self.last_in<1.1 else
                'output' if now-self.last_out<1.1 else 'quiet')
        return dict(turn=self.turn, phase=role, robot=dict(self.robot),
                    input_ms=int((now-self.started)*1000) if role=='input' else 0,
                    faces=self.view if fresh else None,
                    head=self.direction if fresh else 'unknown',
                    face_size=self.scale if fresh else 'unknown',
                    recent=[cue for at,turn,cue in self.history if now-at<6 and turn==self.turn])

    def snapshot(self, now):
        with self.lock:
            return self._snapshot(now)

    def annotate(self, at, now, cues):
        with self.lock:
            if at < self.started or now-at > 2.4:
                return None
            if self.history and self.history[-1][1:] == (self.turn,cues) and now-self.history[-1][0]<.55:
                return None
            self.history.append((at,self.turn,cues))
            state = self._snapshot(now)
            phase = dict(input='用户正在讲话，勿插话',output='机器人正在回答',quiet='近期没有语音转写')
            head = dict(frontal='脸部大致朝前',turned='脸部偏转',unknown='朝向不确定')
            switches = '动作关。' if state['robot'].get('actions') == 0 else ''
            return f"第{self.turn}轮，{phase[state['phase']]}，{head[state['head']]}。{switches}"
