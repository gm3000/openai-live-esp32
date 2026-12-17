"""Short, anonymous single-face pose windows. Angles in degrees, positive pitch down."""
from collections import deque
from statistics import median


def shake_phase(travel):
    """Strong crossing with an intermediate sample, or confirmed return."""
    turns = [row[2] for row in travel]
    if len(turns) < 3 or max(abs(row[1]) for row in travel) > 15:
        return
    lo, hi = min(turns), max(turns)
    if lo > -8 or hi < 8 or hi-lo < 21:
        return
    first, second = sorted((turns.index(lo), turns.index(hi)))
    sweep = travel[second][0]-travel[first][0]
    if sweep > 1.5:
        return
    # Require motion through the middle. Two isolated extremes need a return.
    if (second == len(turns)-1 and .16 <= sweep <= .9 and
            lo <= -12 and hi >= 12 and hi-lo >= 28 and
            any(abs(b) <= 8 for b in turns[first+1:second]) and
            max(abs(row[1]) for row in travel) <= 10):
        return 'cross'
    if second < len(turns)-1:
        back = abs(turns[second])-abs(turns[-1])
        if abs(turns[-1]) <= 10 or (back >= 6 and abs(turns[-1]) <= 17):
            return 'return'


class HeadMotion:
    def __init__(self):
        self.samples = deque(maxlen=24)
        self.cool_until = 0
        self.phase = None
        self.duration_ms = 0

    def update(self, now, pose, center_y=None):
        s = self.samples
        if pose is None or now < self.cool_until or not (
                abs(pose[0]) <= 45 and abs(pose[1]) <= 50):
            s.clear()
            return
        if s and not 0 < now-s[-1][0] <= .75:
            s.clear()
        s.append((now, *pose, center_y))
        while s and now-s[0][0] > 3.6:
            s.popleft()
        if len(s) < 4:
            return
        samples = list(s)
        for start in range(len(samples)-4, -1, -1):
            base = samples[start:start+2]
            p, y = (median(row[i] for row in base) for i in (1, 2))
            if abs(y) > 14 or abs(p) > 22 or any(
                    abs(a-p) > 3 or abs(b-y) > 4 for _, a, b, _ in base):
                continue
            travel = [(t, a-p, b-y, cy) for t, a, b, cy in samples[start+2:]]
            duration = now-base[-1][0]
            if not .23 <= duration <= 2.8:
                continue
            peak = max(travel, key=lambda row: row[1])
            pitch = travel[-1][1]
            down = sum(a >= 6 for _, a, _, _ in travel[:-1])
            # A single pitch spike needs independent vertical movement and return.
            heights = [row[3] for row in base]
            dip = False
            if None not in heights + [peak[3], center_y]:
                neutral = median(heights)
                dip = peak[3]-neutral >= 5 and peak[3]-center_y >= 4 and abs(center_y-neutral) <= 8
            turns = [b for _, _, b, _ in travel]
            lo, hi = min(turns), max(turns)
            shake = shake_phase(travel)
            if (abs(pitch) <= 9 and peak[1]-pitch >= 8 and peak[1] >= 10 and
                    (down >= 2 or (dip and peak[1] >= 12)) and
                    max(abs(lo), abs(hi)) <= 12 and min(a for _, a, _, _ in travel) >= -10):
                kind = 'nod'
            elif shake:
                kind = 'shake'
            else:
                continue
            s.clear()
            self.phase = shake or 'return'
            self.duration_ms = round(1000*duration)
            self.cool_until = now+1.6
            return kind
