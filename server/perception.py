"""Coarse observations only. No identity, emotion or intent classification."""
from collections import deque
from math import atan2, degrees, dist, isfinite
from statistics import median

LABELS = dict(closer='靠近镜头', farther='远离镜头', tilt='歪头', away='脸转向侧面',
              front='重新面向镜头', wave='挥手', thumb='竖大拇指', heart='双手比心',
              smile='嘴角上扬，可能在微笑', brow='眉头收紧，可能在皱眉')
HANDS = ('heart', 'thumb', 'wave')


class Stable:
    def __init__(self):
        self.current = self.candidate = None
        self.since = self.last = None

    def update(self, label, now, hold):
        if self.last is not None and now-self.last > 1.2:
            self.candidate = self.current = None
        self.last = now
        if label != self.candidate:
            self.candidate, self.since = label, now
        elif label != self.current and self.since is not None and now-self.since >= hold:
            self.current = label
            return label


class Spatial:
    def __init__(self):
        self.scale = deque(maxlen=5)
        self.reference = None
        self.turn, self.tilt, self.distance = Stable(), Stable(), Stable()
        self.side = False
        self.eye_roll = None

    def update(self, now, pose, geometry):
        size, roll = geometry
        pitch, yaw = pose
        if self.eye_roll and now-self.eye_roll[0] <= .95 and (not isfinite(roll) or abs(roll) < 10):
            roll = self.eye_roll[1]
        events = []
        turn = self.turn.update('away' if abs(yaw) >= 17 else
                                'front' if abs(yaw) <= 11 else None, now, .55)
        if turn == 'away' and not self.side:
            self.side = True
            events.append(turn)
        elif turn == 'front' and self.side:
            self.side = False
            events.append(turn)
        frontal = abs(yaw) <= 16 and abs(pitch) <= 20
        if self.tilt.update('tilt' if abs(yaw) <= 23 and 11 <= abs(roll) < 55 else None, now, .34):
            events.append('tilt')
        if not frontal or abs(roll) >= 11 or size < 24 or not isfinite(size):
            self.scale.clear()
            self.distance = Stable()
            return events
        self.scale.append(size)
        if len(self.scale) < 3:
            return events
        current = median(self.scale)
        if self.reference is None:
            self.reference = current
        ratio = current / self.reference
        direction = 'closer' if ratio >= 1.26 else 'farther' if ratio <= .84 else None
        if self.distance.update(direction, now, .28):
            events.append(direction)
            self.reference = current
        return events


def hand_shape(points):
    # Positive y is up. Require visible thumb direction and independent fist evidence.
    wrist, mp, ip, thumb, index, _, _, middle = points[:8]
    knuckles = [points[i] for i in (4,7,10,13) if points[i]]
    if len(knuckles) < 2:
        return
    anchor = middle or index or knuckles[0]
    if wrist:
        scale = dist(wrist, anchor)
    elif index and points[13]:
        scale = 1.15*dist(index, points[13])
    else:
        return
    if scale < 8:
        return
    extended = curled = 0
    for i in (4, 7, 10, 13):
        base, joint, end = points[i:i+3]
        if not base or not end:
            continue
        length = dist(base,end)/scale
        if wrist and joint:
            reach = (dist(wrist,end)-dist(wrist,joint))/scale
            extended += reach > .18 and length > .58
            curled += reach < .09 and length < .8
        else:
            extended += length > .88
            curled += length < .54
    if extended >= 3 and wrist and middle and middle[1] > wrist[1]+scale*.4:
        return ('palm', middle[0], scale)
    joint = ip or mp
    if not thumb or not joint or extended or curled < 2:
        return
    rise = thumb[1]-joint[1]
    height = thumb[1]-max(k[1] for k in knuckles)
    if rise < .13*scale or abs(thumb[0]-joint[0]) > 1.25*rise or height < .42*scale:
        return
    # More missing points require clearer separation and an extra vote.
    strong = wrist and ip and curled >= 3
    if not strong and (height < .53*scale or rise < .18*scale):
        return
    return ('thumb' if strong else 'partial', anchor[0], scale)


class ThumbVotes:
    """Allow one missed sample, latch until a sustained release."""
    def __init__(self):
        self.samples = deque(maxlen=4)
        self.held = False
        self.misses = 0
        self.last_seen = float('-inf')

    def update(self, now, candidates):
        if self.held:
            if candidates:
                self.misses = 0
                self.last_seen = now
            else:
                self.misses += 1
                if self.misses >= 2 and now-self.last_seen >= .55:
                    self.held = False
                    self.samples.clear()
            return False
        self.samples.append((now,candidates))
        for kind,x,size in candidates:
            votes = []
            for at, previous in self.samples:
                if now-at > 1.25:
                    continue
                matching = [k for k,c,s in previous
                            if abs(x-c) <= 1.6*max(s,size) and .5 < size/s < 2]
                if matching:
                    votes.append((at,'thumb' in matching))
            if (len(votes) >= 2 and now-votes[0][0] >= .15 and
                    (sum(strong for _,strong in votes) >= 2 or len(votes) >= 3)):
                self.held = True
                self.last_seen = now
                self.misses = 0
                self.samples.clear()
                return True
        return False


def heart(a, b):
    # Both index tips meet above the two touching thumbs; palms stay apart.
    if any(hand[i] is None for hand in (a,b) for i in (3,4,6)):
        return False
    scales = []
    for h in (a,b):
        if h[0] and h[7]:
            scales.append(dist(h[0], h[7]))
        elif h[13]:
            scales.append(dist(h[4], h[13])*1.25)
        else:
            return False
    size = sum(scales)/2
    return (min(scales) >= 7 and max(scales) < 1.9*min(scales)
            and dist(a[6], b[6]) < .82*size and dist(a[3], b[3]) < .8*size
            and abs(a[4][0]-b[4][0]) > .95*size
            and (a[4][0]-a[6][0])*(b[4][0]-b[6][0]) < 0
            and all(.28*size < h[6][1]-h[3][1] < 2.4*size for h in (a,b)))


def heart_candidate(a, b):
    """A heart may occlude a fingertip. Use the adjacent knuckle for one missing tip."""
    if heart(a,b):
        return True
    if sum(h[i] is None for h in (a,b) for i in (3,6)) > 1:
        return False
    def anchors(h):
        return (h[4] or h[7], h[6] or h[5], h[3] or h[2])
    one, two = anchors(a), anchors(b)
    if None in one+two:
        return False
    (l, li, lt), (r, ri, rt) = sorted((one,two))
    span = r[0]-l[0]
    if span < 16 or abs(r[1]-l[1]) > .45*span:
        return False
    # Inward fingers meet around the midline, above inward thumbs.
    mid = (l[0]+r[0])/2
    return (all(abs(pt[0]-mid) < .31*span for pt in (li,ri,lt,rt))
            and dist(li,ri) < .50*span and dist(lt,rt) < .50*span
            and min(li[1],ri[1])-max(lt[1],rt[1]) > .15*span
            and max(li[1],ri[1])-min(lt[1],rt[1]) < 1.4*span)


class Hands:
    def __init__(self):
        self.path = deque(maxlen=12)
        self.last_palm = None
        self.hearts = deque(maxlen=3)
        self.heart_held = False
        self.thumbs = ThumbVotes()
        self.last = None

    def update(self, now, hands):
        if self.last is not None and now-self.last > 1.3:
            self.path.clear()
            self.thumbs = ThumbVotes()
            self.hearts.clear()
            self.heart_held = False
        self.last = now
        shapes = [hand_shape(hand) for hand in hands]
        shape = shapes[0] if len(shapes) == 1 else None
        match = len(hands) == 2 and heart_candidate(*hands)
        self.hearts.append((now, match))
        if not any(ok for _,ok in self.hearts):
            self.heart_held = False
        if match:
            self.path.clear()
            self.thumbs = ThumbVotes()
            if not self.heart_held and any(ok and .15 <= now-t <= 1.25 for t,ok in self.hearts):
                self.heart_held = True
                return 'heart'
            return
        candidates = [item for item in shapes if item and item[0] in ('thumb','partial')]
        if self.thumbs.update(now, candidates):
            self.path.clear()
            return 'thumb'
        if not shape or shape[0] != 'palm':
            if candidates or len(hands) > 1:
                self.path.clear()
            return
        if self.last_palm is None or now-self.last_palm > .95:
            self.path.clear()
        self.last_palm = now
        _, x, size = shape
        self.path.append((now, x))
        while now-self.path[0][0] > 1.8:
            self.path.popleft()
        xs = [x for _, x in self.path]
        amplitude = max(8, size*.5)
        if any((pivot-xs[0])*(pivot-xs[-1]) > 0 and
               min(abs(pivot-xs[0]), abs(pivot-xs[-1])) >= amplitude
               for pivot in xs[1:-1]):
            self.path.clear()
            return 'wave'


def eye_angle(regions):
    def mean(points):
        return tuple(sum(axis)/len(points) for axis in zip(*points))
    left, right = sorted(map(mean, regions[:2]))
    if dist(left, right) < 12:
        return
    return degrees(atan2(right[1]-left[1], right[0]-left[0]))


def features(regions):
    # Align the face using the eyes, then measure relative to eye separation.
    def center(points):
        return tuple(sum(axis)/len(points) for axis in zip(*points))
    eye1, eye2, brow1, brow2, lips = regions
    l, r = sorted((center(eye1), center(eye2)))
    span = dist(l, r)
    if span < 12 or r[0]-l[0] < .88*span:
        return
    dx, dy = r[0]-l[0], r[1]-l[1]

    def align(point):
        x, y = point[0]-l[0], point[1]-l[1]
        return ((x*dx+y*dy)/span**2, (y*dx-x*dy)/span**2)

    mouth = sorted(map(align,lips))
    width = mouth[-1][0]-mouth[0][0]
    lift = (mouth[0][1]+mouth[-1][1])/2-center(mouth)[1]
    inner = [min(map(align,b), key=lambda pt: abs(pt[0]-.5)) for b in (brow1,brow2)]
    gap = abs(inner[0][0]-inner[1][0])
    height = center(inner)[1]
    if .32 < width < 1.6 and 0 < gap < 1 and 0 < height < .8:
        return width, lift, gap, height


class Expression:
    def __init__(self):
        self.base = deque(maxlen=12)
        self.votes = deque(maxlen=3)
        self.current = None
        self.last = None

    def update(self, now, values):
        if self.last is not None and now-self.last > 3:
            self.base.clear()
            self.votes.clear()
            self.current = None
        self.last = now
        label = None
        if values is not None:
            if len(self.base) >= 3:
                w, lift, gap, height = (median(axis) for axis in zip(*self.base))
                a, b, c, d = values
                if a > w*1.055 and b-lift > .019:
                    label = 'smile'
                elif gap-c > .018 and height-d > .018 and gap-c+height-d > .054:
                    label = 'brow'
            if label is None:
                self.base.append(values)
        self.votes.append((now, label))
        if label and any(v == label and .2 <= now-t <= 2.6 for t,v in self.votes):
            if self.current != label:
                self.current = label
                return label
        elif all(v is None for _,v in self.votes):
            self.current = None


class Scene:
    """One continuous, single-person tracking window."""
    def __init__(self):
        self.last = None
        self.spatial = Spatial()
        self.hands = Hands()
        self.expression = Expression()
        self.cool = {}

    def update(self, now, pose, geometry, detail=None):
        if self.last is not None and now-self.last > 1.2:
            self.__init__()
        self.last = now
        if detail and detail[0] == 'landmarks':
            _, at, (angle, values) = detail
            if angle is not None:
                self.spatial.eye_roll = (at, angle)
            detail = ('face', at, values if angle is not None and abs(angle) <= 12 else None)
        events = self.spatial.update(now, pose, geometry) if pose is not None else []
        if detail:
            mode, at, data = detail
            if mode == 'hands':
                events.append(self.hands.update(at, data))
            else:
                events.append(self.expression.update(at, data))
        result = []
        for event in events:
            if event and now >= self.cool.get(event, 0):
                result.append(event)
                # A held thumb emits once; a genuine second raise must not be lost.
                self.cool[event] = now + (0 if event == 'thumb' else 4 if event in HANDS else 7)
        return result


class Fusion:
    """Coalesce complementary cues and let direct answers take priority."""
    def __init__(self):
        self.pending = {}
        self.sent = ()
        self.last = float('-inf')
        self.thumb_after = float('-inf')
        self.blocked = float('-inf')

    def clear(self):
        self.pending.clear()

    def add(self, now, events):
        for key in events:
            if key not in LABELS:
                continue
            for group in (HANDS, ('closer','farther'), ('away','front'), ('smile','brow')):
                if key in group:
                    for other in group:
                        self.pending.pop(other, None)
            self.pending[key] = now

    def take(self, now, answer=False):
        if answer:
            # A nod may coincide with a thumbs-up. Do not drop an already latched hand.
            self.pending = {k:t for k,t in self.pending.items() if k == 'thumb' and now-t < .6}
            self.blocked = now+1.5
            self.thumb_after = now+.35
        self.pending = {k:t for k,t in self.pending.items() if now-t <= 2.4}
        if not self.pending or (now < self.blocked and
                                ('thumb' not in self.pending or now < self.thumb_after)):
            return
        hand = any(k in HANDS for k in self.pending)
        if now-self.last < (.55 if hand else 1.6):
            return
        first = (max(self.pending[k] for k in HANDS if k in self.pending) if hand
                 else min(self.pending.values()))
        if now-first < (.04 if hand else .30):
            return
        ordered = sorted(self.pending, key=lambda k: (k not in HANDS, -self.pending[k]))
        self.sent = ('thumb',) if now < self.blocked else tuple(ordered[:3])
        for key in self.sent:
            self.pending.pop(key)
        self.last = now
        return first, '镜头疑似：'+'、'.join(LABELS[k] for k in self.sent)
