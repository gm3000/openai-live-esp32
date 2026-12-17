"""Transient view geometry. Never identify people or infer a speaker."""
from collections import deque
from math import isfinite
from statistics import median


def grid(image):
    """Sample 16 x 12 tile means in either supported grayscale layout."""
    if len(image) not in (19200, 76800):
        raise ValueError('Unexpected grayscale frame')
    pitch = 160 if len(image) == 19200 else 320
    step = pitch // 16
    rows = [image[y*pitch:(y+1)*pitch] for y in range(step//4, step*12, step//2)]
    return tuple((sum(a[x:x+step])+sum(b[x:x+step]))//(2*step)
                 for a,b in zip(rows[::2],rows[1::2]) for x in range(0,pitch,step))


def difference(a,b):
    # Ignore a global auto-exposure step. The centroid is in sensor coordinates.
    delta = [x-y for x,y in zip(a,b)]
    offset = median(delta)
    changed = [i for i,x in enumerate(delta) if abs(x-offset) >= 23]
    if not changed:
        return 0, ''
    x = sum(i%16 for i in changed)/len(changed)
    return len(changed), '左侧' if x<5 else '右侧' if x>10 else '中部'


class Change:
    """Only accept a new view after motion has stopped. Keep no full frames."""
    def __init__(self):
        self.last = self.since = self.emitted = float('-inf')
        self.base = self.previous = None
        self.samples = 0
        self.moving = False
        self.displaced = False

    def step(self, image, now):
        current = grid(image)
        gap = now-self.last
        self.last = now
        self.displaced = False
        if self.previous is None or gap>1.2 or gap<=0:
            self.base = None
            self.moving = True
            self.previous, self.since, self.samples = current, now, 1
            return
        delta = difference(current,self.previous)[0]
        # A hand, face or object can wobble while the object remains readable.
        # Keep the stricter stability gate for cloud keyframes.
        self.displaced = delta >= 24
        if delta > 5:
            self.samples, self.since = 0, now
            self.moving = True
        self.previous = current
        self.samples += 1
        if self.samples < 3 or now-self.since < .42:
            return
        self.moving = False
        if self.base is None:
            self.base, self.emitted = current, now
            return '初始画面'
        count, where = difference(current,self.base)
        if count >= 13 and now-self.emitted >= 2:
            self.base, self.emitted = current, now
            return '整体变化' if count>86 else where+'变化'


class Spatial:
    def __init__(self):
        self.samples = deque(maxlen=3)
        self.events = deque(maxlen=4)
        self.last = self.sent = float('-inf')
        self.position = None
        self.zones = deque(maxlen=3)

    def observe(self, now, count, x, y, geometry):
        if now-self.last>1.2 or now<self.last:
            self.samples.clear()
            self.events.clear()
            self.zones.clear()
            self.position = None
        self.last = now
        if count != 1 or not (0<=x<320 and 0<=y<240):
            self.samples.clear()
            self.zones.clear()
            self.position = None
            return
        size = geometry[0] if geometry and isfinite(geometry[0]) else 0
        self.samples.append((x,y,size))
        if len(self.samples)<3:
            return
        x,y,size = map(median,zip(*self.samples))
        zone = '左侧' if x<130 else '右侧' if x>190 else '中间'
        height = '偏上' if y<80 else '偏下' if y>160 else ''
        scale = '' if not size else '，脸框较小' if size<25 else '，脸框较大' if size>46 else ''
        self.position = zone+height+scale
        if not self.zones or self.zones[-1][1] != zone:
            self.zones.append((now,zone))

    def mark(self, now, event):
        if event and event != '初始画面':
            self.events.append((now,event))

    def describe(self, now, faces, *, current=False):
        if now-self.last>1.2 or now-self.sent < (1 if current else 3):
            return
        if faces == 1 and self.position:
            desc = '当前一张脸在机器人自己的'+self.position
            if current:
                side = self.zones[-1][1]
                answer = '你在我正前方' if side == '中间' else '你在我的'+side
                desc += '。按机器人视角回答方位时直接说“'+answer+'”，已换算，勿再次翻转'
            if not current and len(self.zones)>1 and now-self.zones[-1][0]<5:
                desc += '，此前在'+self.zones[-2][1]
        elif faces == 2:
            desc = '多张脸，无法确定谁在说话'
        elif faces == 0:
            desc = '暂未检出人脸'
        elif current:
            desc = '当前人脸定位不稳，方向未知，勿沿用之前方位'
        else:
            return
        fresh = [label for at,label in self.events if 0<=now-at<=8]
        self.events.clear()
        self.sent = now
        changes = '。画面有变化' if fresh and current else '。近期'+'、'.join(fresh) if fresh else ''
        return '镜头视角（左右按机器人自身）'+desc+changes+'。仅供回答相关问题，勿主动播报或据此动作。'


class Objects:
    """Single background job, two matching views, and short-lived results."""
    def __init__(self, classify):
        from concurrent.futures import ThreadPoolExecutor
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix='objects')
        self.classify = classify
        self.work = None
        self.next = self.last = float('-inf')
        self.epoch = self.errors = self.late = self.samples = 0
        self.prior = None
        self.hits = self.confirmed = self.weak = self.displaced = 0
        self.clear()

    def clear(self, keep_history=False):
        if not keep_history:
            self.prior = None
        elif self.label:
            self.prior = self.at, self.label
        self.epoch += 1
        self.label = self.candidate = None
        self.centered = False
        self.votes = deque(maxlen=4)
        self.at = float('-inf')

    def accept(self, label, now):
        label, centered = label if isinstance(label, tuple) else (label, False)
        weak = bool(label and label.startswith('~'))
        if weak:
            label = label[1:]
        # A blank detection is not evidence of a different object. It does
        # count against the vote window and never refreshes the last hit.
        if not label:
            self.votes.append((now, None, False, False))
            return
        self.hits += 1
        self.weak += int(weak)
        if label != self.candidate or now-self.at >= 1.6 or now < self.at:
            if self.label and self.label != label:
                self.prior = self.at, self.label
            self.label = None
            self.votes.clear()
        self.votes.append((now, label, weak, centered))
        matches = [(w,c) for at, name, w, c in self.votes if name == label and now-at <= 2.2]
        self.centered = centered and sum(c for _,c in matches) >= 2
        if len(matches) >= 3 or sum(not w for w,_ in matches) >= 2:
            self.confirmed += int(self.label is None)
            self.label = label
        self.candidate, self.at = label, now

    def report(self):
        print('Objects samples=%d hits=%d weak=%d confirmed=%d motion=%d late=%d errors=%d' %
              (self.samples, self.hits, self.weak, self.confirmed, self.displaced,
               self.late, self.errors), flush=True)

    def step(self, image, now, reset=False, moving=False):
        if now-self.last>1.2:
            self.clear()
        elif reset or moving:
            self.displaced += int(moving)
            self.clear(keep_history=True)
        self.last = now
        if self.work:
            future, start, epoch = self.work
            if not future.done():
                return
            self.work = None
            if epoch == self.epoch and now-start <= 1:
                try:
                    self.accept(future.result(), start)
                    self.samples += 1
                    if self.samples % 12 == 0:
                        self.report()
                except Exception:
                    self.errors += 1
                    self.clear()
            else:
                self.late += 1
        if not moving and now>=self.next and self.errors<3:
            self.next = now+.32
            self.work = self.worker.submit(self.classify,image), now, self.epoch

    def current(self, now):
        return self.label if 0<=now-self.at<1.6 else None

    def describe(self, now, *, live=False):
        label = self.current(now)
        if not label:
            return '没有可靠物品类别，勿沿用旧结果。'
        if live:
            where = '画面中央附近' if self.centered else '画面内（位置未确认）'
            return where+'检测到的物品可能是'+label+'。仅回答相关提问，颜色、文字和归属未知。'
        before = ''
        if self.prior and now-self.prior[0]<10 and self.prior[1]!=label:
            before = '此前可能有'+self.prior[1]+'，'
        return before+'当前灰度分类可能有'+label+'，不能确认颜色、文字或归属。'

    def close(self):
        self.report()
        self.clear()
        self.work = None
        self.worker.shutdown(wait=False, cancel_futures=True)
