"""Pace 24 kHz mono PCM for the 12-frame prebuffer on StackChan."""
from collections import deque

FRAME = 960
SILENCE = bytes(FRAME)


class Playout:
    TICK = .020
    # 560 ms on the host plus up to 140 ms from the existing 240 ms
    # device prebuffer. Preserve the original PCM timeline through a burst.
    RESERVE = 28
    BORROW = 7
    LIMIT = 80
    FAST = 8

    def __init__(self):
        self.partial = bytearray()
        self.frames = deque()
        self.due = None
        self.next_send = 0
        self.peak = self.pad = self.drop = 0
        self.resets = 0
        self.max_late_ms = 0
        self.last_voice = self.last_input = None
        self.fast = False
        self.interruptions = self.removed = self.refill = 0

    @staticmethod
    def voiced(frame):
        return any(abs(v) > 250 for v in memoryview(frame).cast('h'))

    def user_speech(self, now):
        # First input transcript of a new utterance, never a literal keyword.
        previous, self.last_input = self.last_input, now
        if previous is not None and now-previous < 1.2:
            return 0
        if self.last_voice is None or now-self.last_voice > .32:
            return 0
        # Keep a new onset if a whole pause already separates it from the
        # interrupted speech. Preserve the last 160 ms of any trailing quiet.
        silence = 0
        cut = len(self.frames)
        for i, frame in enumerate(self.frames):
            if self.voiced(frame):
                if silence >= self.FAST:
                    cut = i
                    break
                silence = 0
            else:
                silence += 1
        cut -= min(silence, self.FAST)
        if cut <= 0:
            return 0
        for _ in range(cut):
            self.frames.popleft()
        self.removed += cut
        self.interruptions += 1
        self.fast = True
        self.last_voice = None
        return cut

    def feed(self, block, now):
        self.partial.extend(block)
        while len(self.partial) >= FRAME:
            if self.due is None:
                self.due = now + self.RESERVE*self.TICK
            self.frames.append(bytes(self.partial[:FRAME]))
            del self.partial[:FRAME]
            if len(self.frames) > self.LIMIT:
                self.frames.popleft()
                self.drop += 1
            self.peak = max(self.peak, len(self.frames))

    def take(self, now):
        if self.due is None or now < self.next_send or now < self.due:
            return None
        # Ordinary poll jitter must never shift the playback clock, including
        # when padding. Only rebase after missing the entire terminal prebuffer.
        late = now - self.due
        self.max_late_ms = max(self.max_late_ms, round(1000*late))
        if late > 12*self.TICK:
            self.resets += 1
            self.due = now - self.BORROW*self.TICK
        if (self.fast and self.last_voice is not None and now-self.last_voice > 1.2
                and self.last_input is not None and now-self.last_input > 1.2):
            # Rebuild reserve only in sustained silence after the short reply.
            if len(self.frames) >= self.RESERVE or any(map(self.voiced, self.frames)):
                self.fast = False
            else:
                self.refill += 1
                self.due += self.TICK
                self.next_send = now + .008
                return SILENCE
        if not self.frames:
            if now - self.due < self.BORROW*self.TICK - 1e-6:
                return None
            self.pad += 1
            frame = SILENCE
        else:
            frame = self.frames.popleft()
            if self.voiced(frame):
                self.last_voice = now
        self.due += self.TICK
        self.next_send = now + .008
        return frame
