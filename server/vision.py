"""Session-local grayscale frame assembly and asynchronous Apple Vision detection."""
import ctypes as C
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import struct
import metrics

PIXELS = 160 * 120
CHUNK = 954
LIB = C.CDLL(str(Path(__file__).resolve().parent/'build/libstackchan_vision.dylib'))
LIB.sc_detect.argtypes = [C.c_char_p, C.c_size_t, C.POINTER(C.c_int)]
LIB.sc_detect.restype = C.c_int


def detect(image):
    point = (C.c_int * 2)()
    count = LIB.sc_detect(image, len(image), point)
    return count, point[0], point[1]


def detect_pose(image):
    point = (C.c_int * 2)()
    pose = (C.c_double * 2)(float('nan'), float('nan'))
    count = LIB.sc_detect_pose(image, len(image), point, pose)
    angles = tuple(pose) if count == 1 and all(abs(x) <= 90 for x in pose) else None
    return count, point[0], point[1], angles


def decode_jpeg(data):
    if not (4 <= len(data) < PIXELS and data[:2] == b'\xff\xd8' and data[-2:] == b'\xff\xd9'):
        raise ValueError("Invalid JPEG")
    out = C.create_string_buffer(320*240)
    decode = LIB.sc_decode_gray
    decode.argtypes = [C.c_char_p, C.c_size_t, C.c_void_p]
    decode.restype = C.c_int
    if not decode(data, len(data), out):
        raise ValueError("Invalid QVGA image")
    return out.raw


class Tracker:
    def __init__(self, detector=detect):
        if detector is detect_pose:
            LIB.sc_detect_pose.argtypes = LIB.sc_detect.argtypes + [C.POINTER(C.c_double)]
            LIB.sc_detect_pose.restype = C.c_int
        self.preview = None
        self.shared = False
        self.frame = None
        self.pose = None
        self.geometry = self.image_for_detail = None
        if detector is detect_scene:
            LIB.sc_detect_scene.argtypes = LIB.sc_detect.argtypes + [C.POINTER(C.c_double)]
            LIB.sc_detect_scene.restype = C.c_int
        self.poses = 0
        self.last_single = float('-inf')
        self.bridged = 0
        self.detector = detector
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='vision')
        self.work = None
        self.windowed = False
        self.pending = None
        self.reset()
        self.frames = self.hits = self.errors = self.expired = 0

    def reset(self):
        self.key = None
        self.image = bytearray()
        self.started = 0

    def revoke_shared(self):
        # Never let work queued before a VIEW-off boundary grant access again.
        self.reset()
        self.pending = None
        self.work_shared = self.shared = False
        self.frame = None

    def feed(self, packet, now):
        if len(packet) != 960 or packet[:1] not in (b'V', b'J', b'K'):
            self.reset()
            return
        jpeg = packet[:1] in (b'J',b'K')
        header = 8 if jpeg else 6
        total = int.from_bytes(packet[6:8], 'big') if jpeg else PIXELS
        key, part = packet[1:5], packet[5]
        if not part:
            self.reset()
            self.key, self.started, self.layout = key, now, (packet[:1], total)
        if (key != self.key or self.layout != (packet[:1], total) or
                not 4 <= total <= PIXELS or (jpeg and total == PIXELS) or
                len(self.image) != part*(960-header) or now-self.started > self.timeout):
            self.reset()
            return
        self.image.extend(packet[header:header+min(960-header, total-len(self.image))])
        if len(self.image) == total:
            if self.work is None or self.windowed:
                if self.pending:
                    self.expired += 1
                self.pending = key, self.started, packet[:1], bytes(self.image)
                self._start_pending(now)
            self.reset()

    @property
    def timeout(self):
        return 1.2 if self.windowed else .45

    def _start_pending(self, now):
        if self.work or not self.pending:
            return
        key, began, kind, data = self.pending
        self.pending = None
        if now-began > self.timeout:
            self.expired += 1
            return
        self.work_shared = kind == b'K'
        self.work = key, began, self.pool.submit(self.infer, kind != b'V', data, self.work_shared)
        self.frames += 1

    def infer(self, jpeg, data, shared=False):
        pixels = decode_jpeg(data) if jpeg else data
        if jpeg and self.preview:
            self.preview(data, pixels)
        result = self.detector(pixels)
        # Alpha runs the lightweight detector. Reuse its decoded luminance
        # only for a K frame, without running the full scene detector.
        if shared and self.detector is detect:
            return (*result, None, None, pixels)
        return result

    def poll(self, now):
        self.frame = None
        self.shared = False
        if self.key is not None and now-self.started > self.timeout:
            self.reset()
        if not self.work or not self.work[2].done():
            return None
        key, began, future = self.work
        shared = getattr(self,'work_shared',False)
        self.work = None
        self._start_pending(now)
        if now-began > self.timeout:
            self.expired += 1
            return None
        self.geometry = self.image_for_detail = None
        try:
            count, x, y, *extra = future.result()
            self.pose = extra[0] if extra else None
        except Exception:
            count, x, y = -1, 0, 0
        if count not in (0, 1, 2) or not (0 <= x < 320 and 0 <= y < 240):
            count, x, y = 255, 0, 0
            self.errors += 1
        if count != 255 and (self.detector is detect_scene or (shared and self.detector is detect)):
            self.frame = extra[2]
            self.frame_at = began
            self.shared = shared
        if self.detector is detect_scene:
            if count == 1 and self.pose:
                self.last_single = now
                self.geometry, self.image_for_detail = extra[1:]
            elif count in (0, 1) and now-self.last_single <= 2.4:
                # Secondary analysis only. Never synthesize a pose or gaze packet.
                self.image_for_detail = extra[2]
                self.bridged += 1
            else:
                self.last_single = float('-inf')
        if count == 1:
            self.hits += 1
            self.poses += int(self.pose is not None)
        else:
            self.pose = None
            x = y = 0
        if self.frames == 1 or self.frames % 40 == 0:
            if self.detector in (detect_pose, detect_scene):
                print('Vision poses=%d detail_only=%d' % (self.poses, self.bridged), flush=True)
            print('Vision frames=%d single=%d errors=%d expired=%d ms=%d' %
                  (self.frames, self.hits, self.errors, self.expired, (now-began)*1000), flush=True)
        return struct.pack('!c4sBHH', b'G', key, count, x, y).ljust(960, b'\0')

    def close(self):
        self.reset()
        self.pending = None
        self.work = None
        self.image_for_detail = None
        self.frame = None
        self.pool.shutdown(wait=False, cancel_futures=True)
        if self.frames:
            metrics.record(event='vision', frames=self.frames, single=self.hits,
                           errors=self.errors, expired=self.expired)
            print('Vision closed frames=%d single=%d errors=%d expired=%d' %
                  (self.frames, self.hits, self.errors, self.expired), flush=True)


def detect_scene(image):
    point = (C.c_int * 2)()
    data = (C.c_double * 4)(*[float('nan')]*4)
    count = LIB.sc_detect_scene(image, len(image), point, data)
    pose = tuple(data[:2]) if count == 1 and all(abs(x) <= 90 for x in data[:2]) else None
    return count, point[0], point[1], pose, tuple(data[2:]), image


def analyze(image, mode):
    from perception import eye_angle, features
    out = (C.c_double * 325)()
    n = LIB.sc_detail(image, len(image), int(mode == 'face'), out, len(out))
    if n < 0:
        raise RuntimeError('Vision detail unavailable')
    if mode == 'hands':
        return [[(out[j], out[j+1]) if out[j+2] >= (.22 if n == 2 else .35) else None
                 for j in range(i*48, (i+1)*48, 3)] for i in range(n)]
    if n:
        regions = []
        pos = 0
        for _ in range(5):
            count = int(out[pos])
            pos += 1
            regions.append([(out[pos+2*i],out[pos+2*i+1]) for i in range(count)])
            pos += 2*count
        return eye_angle(regions), features(regions)


class Details:
    """Independent one-slot worker. Never wait for secondary inference."""
    def __init__(self):
        LIB.sc_detail.argtypes = [C.c_char_p, C.c_size_t, C.c_int, C.POINTER(C.c_double), C.c_size_t]
        LIB.sc_detail.restype = C.c_int
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='detail')
        self.work = None
        self.serial = self.generation = self.errors = self.late = self.faces = self.hands = 0
        self.strong = self.partial = 0
        self.next = self.pairs = self.tilted = self.turned = self.candidates = 0

    def reset(self):
        self.generation += 1

    def step(self, now, image, frontal):
        detail = None
        if self.work:
            gen, at, mode, future = self.work
            if not future.done():
                return
            self.work = None
            if gen == self.generation and now-at <= .95 and (mode == 'hands' or frontal):
                try:
                    data = future.result()
                    if mode == 'face' and data:
                        detail = 'landmarks', at, data
                    else:
                        detail = mode, at, data
                    if mode == 'hands' and data:
                        from perception import hand_shape
                        shapes = [hand_shape(h) for h in data]
                        self.strong += int(any(s and s[0] == 'thumb' for s in shapes))
                        self.partial += int(any(s and s[0] == 'partial' for s in shapes))
                    if mode == 'hands' and len(data) == 2:
                        from perception import heart_candidate
                        self.pairs += 1
                        self.candidates += int(heart_candidate(*data))
                    self.hands += int(mode == 'hands' and bool(data))
                    self.faces += int(mode == 'face' and bool(data))
                except Exception:
                    self.errors += 1
                    self.next = now+2
            else:
                self.late += 1
        if now >= self.next:
            self.serial += 1
            mode = 'face' if frontal and self.serial % 3 == 0 else 'hands'
            self.work = self.generation, now, mode, self.pool.submit(analyze, image, mode)
            self.next = now+.14
            if self.serial % 30 == 0:
                self.report()
        return detail

    def report(self):
        print('Vision thumb frames strong=%d partial=%d' % (self.strong, self.partial), flush=True)
        print('Vision candidate frames two_hands=%d heart=%d roll=%d yaw=%d' %
              (self.pairs, self.candidates, self.tilted, self.turned), flush=True)
        print('Vision detail samples=%d hands=%d landmarks=%d errors=%d discarded=%d' %
              (self.serial, self.hands, self.faces, self.errors, self.late), flush=True)

    def close(self):
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.work = None
        self.report()


def load_objects():
    path = Path(__file__).resolve().parent/'build/YOLOv3FP16.mlmodel'
    if not path.exists():
        return False
    load = LIB.sc_load_objects
    load.argtypes = [C.c_char_p]
    load.restype = C.c_int
    if not load(bytes(path)):
        raise RuntimeError('Local object detector unavailable')
    return True


def detect_object(image):
    classify = LIB.sc_object
    classify.argtypes = [C.c_char_p, C.c_size_t, C.c_void_p, C.c_size_t]
    classify.restype = C.c_int
    name = C.create_string_buffer(64)
    n = classify(image, len(image), name, len(name))
    if n < 0:
        raise RuntimeError('Object classification unavailable')
    return (name.value.decode(), n == 2) if n else None


def classify_object(image):
    result = detect_object(image)
    return result[0] if result else None
