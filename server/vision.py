"""Session-local grayscale frame assembly and asynchronous Apple Vision detection."""
import ctypes as C
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import struct

PIXELS = 160 * 120
CHUNK = 954
LIB = C.CDLL(str(Path(__file__).resolve().parent/'build/libstackchan_vision.dylib'))
LIB.sc_detect.argtypes = [C.c_char_p, C.c_size_t, C.POINTER(C.c_int)]
LIB.sc_detect.restype = C.c_int


def detect(image):
    point = (C.c_int * 2)()
    count = LIB.sc_detect(image, len(image), point)
    return count, point[0], point[1]


class Tracker:
    def __init__(self, detector=detect):
        self.detector = detector
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='vision')
        self.work = None
        self.reset()
        self.frames = self.hits = self.errors = self.expired = 0

    def reset(self):
        self.key = None
        self.image = bytearray()
        self.started = 0

    def feed(self, packet, now):
        if len(packet) != 960 or packet[:1] != b'V':
            return
        key, part = packet[1:5], packet[5]
        if not part:
            self.reset()
            self.key, self.started = key, now
        if (key != self.key or len(self.image) != part*CHUNK or
                now-self.started > .45):
            self.reset()
            return
        self.image.extend(packet[6:6+min(CHUNK, PIXELS-len(self.image))])
        if len(self.image) == PIXELS:
            if self.work is None:
                self.work = (key, self.started, self.pool.submit(self.detector, bytes(self.image)))
                self.frames += 1
            self.reset()

    def poll(self, now):
        if self.key is not None and now-self.started > .45:
            self.reset()
        if not self.work or not self.work[2].done():
            return None
        key, began, future = self.work
        self.work = None
        if now-began > .45:
            self.expired += 1
            return None
        try:
            count, x, y = future.result()
        except Exception:
            count, x, y = -1, 0, 0
        if count not in (0, 1, 2) or not (0 <= x < 320 and 0 <= y < 240):
            count, x, y = 255, 0, 0
            self.errors += 1
        if count == 1:
            self.hits += 1
        else:
            x = y = 0
        if self.frames == 1 or self.frames % 40 == 0:
            print('Vision frames=%d single=%d errors=%d expired=%d ms=%d' %
                  (self.frames, self.hits, self.errors, self.expired, (now-began)*1000), flush=True)
        return struct.pack('!c4sBHH', b'G', key, count, x, y).ljust(960, b'\0')

    def close(self):
        self.reset()
        self.work = None
        self.pool.shutdown(wait=False, cancel_futures=True)
        if self.frames:
            print('Vision closed frames=%d single=%d errors=%d expired=%d' %
                  (self.frames, self.hits, self.errors, self.expired), flush=True)
