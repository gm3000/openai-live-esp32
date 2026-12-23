"""Local dual-mic benchmark. Keep only bounded spectra and numeric summaries."""
import cmath
import math
import statistics
import struct
import time

RATE = 24000
SIZE = 480
N = 512
BINS = range(7, 129)
TAPER = tuple(.5-.5*math.cos(math.tau*i/(SIZE-1)) for i in range(SIZE))
ROOTS = tuple(cmath.exp(-1j*math.tau*k/N) for k in range(N))
ORDER = tuple(int(f'{i:09b}'[::-1], 2) for i in range(N))
# Evaluate only physical delays, at 1/16 of a sample resolution.
LAGS = tuple(i/16 for i in range(-40, 41))
PHASE = tuple(tuple(cmath.exp(-1j*math.tau*k*d/N) for k in BINS) for d in LAGS)


def spectrum(left, right):
    """Packed real FFT. Sign convention matches the device: positive is user left."""
    a = struct.unpack('<480h', left)
    b = struct.unpack('<480h', right)
    means = sum(a)/SIZE, sum(b)/SIZE
    rms = [math.sqrt(max(0., sum(x*x for x in row)/SIZE-m*m))
           for row, m in zip((a, b), means)]
    if (min(rms)<120 or max(rms)>2*min(rms) or a==b or
            any(abs(x)>=32700 for row in (a,b) for x in row)):
        return None
    z = [0j]*N
    for i,w in enumerate(TAPER):
        z[ORDER[i]] = complex(a[i]-means[0], b[i]-means[1])*w
    n = 1
    while n < N:
        step = N//(2*n)
        for p in range(0,N,2*n):
            for k in range(n):
                i = p+k
                x,y = z[i],z[i+n]*ROOTS[k*step]
                z[i],z[i+n] = x+y,x-y
        n *= 2
    out = []
    for k in BINS:
        x = z[k]+z[-k].conjugate()
        y = (z[k]-z[-k].conjugate())*(-1j)
        out.append((x*y.conjugate(),abs(x)**2,abs(y)**2))
    return out


def pooled(rows):
    """Weight phase by cross-channel coherence over a half-second of speech."""
    if len(rows)<6:
        return None
    bins = [(sum(c),sum(x),sum(y)) for c,x,y in (zip(*b) for b in zip(*rows))]
    floor = .02*sum(abs(c) for c,_,_ in bins)/len(bins)
    weights = []
    for c,x,y in bins:
        mag = abs(c)
        if mag<=floor or x*y<=0:
            weights.append(0j)
        else:
            weights.append(c/mag*min(1.,mag*mag/(x*y)))
    total = sum(map(abs,weights))
    if total<10 or sum(bool(w) for w in weights)<12:
        return None
    scores = [sum((w*p).real for w,p in zip(weights,phase))/total for phase in PHASE]
    peak = max(range(len(scores)),key=scores.__getitem__)
    if peak in (0,len(scores)-1) or scores[peak]<.45:
        return None
    return LAGS[peak]


def side(lag):
    if lag is None:
        return 'unknown'
    if abs(lag)<.18:
        return 'center'
    return 'left' if lag>0 else 'right'


STAGES = ('quiet','center','left','right')
STARTS = (0,3000,9000,16000)


class Compare:
    def __init__(self):
        self.windows = []
        self.bucket = None
        self.rows = []
        self.device = []
        self.count = 0
        self.compute_ns = 0

    def add(self, ms, lag, row):
        phase = sum(ms>=x for x in STARTS[1:])
        if ms-STARTS[phase]<1500:
            return
        bucket = (phase,ms//500)
        if self.bucket!=bucket:
            self.flush()
            self.bucket = bucket
        self.count += 1
        if lag is not None:
            self.device.append(lag)
        if row is not None:
            self.rows.append(row)

    def flush(self):
        if self.count>=20:
            start = time.perf_counter_ns()
            local = statistics.median(self.device) if len(self.device)>=6 else None
            mini = pooled(self.rows)
            self.compute_ns += time.perf_counter_ns()-start
            self.windows.append((STAGES[self.bucket[0]],local,mini))
        self.count = 0
        self.rows.clear()
        self.device.clear()

    def report(self):
        self.flush()
        result = {}
        for name, index in [('esp',1),('mini',2)]:
            result[name] = {}
            for phase in STAGES:
                values = [w[index] for w in self.windows if w[0]==phase]
                valid = [v for v in values if v is not None]
                result[name][phase] = dict(
                    n=len(values), median=round(statistics.median(valid),3) if valid else None,
                    **{label:sum(side(v)==label for v in values)
                       for label in ('left','right','center','unknown')})
        return result


START = b'M105START'.ljust(960,b'\0')
READY = b'M105READY'.ljust(960,b'\0')
DONE = b'M105DONE'.ljust(960,b'\0')
ACK = b'M105ACK'.ljust(960,b'\0')
HEADER = struct.Struct('<4sHHhH')


def receive(stream, channel, event):
    """One paired, bounded measurement. Never route microphone data to Live."""
    deadline = time.monotonic()+28
    def record():
        remaining = deadline-time.monotonic()
        packet = stream.recv(min(1., remaining)) if remaining>0 else None
        msg = channel.unpack(packet) if packet else None
        if not msg or msg[0]!=event or len(msg[1])!=960:
            raise ConnectionError('Incomplete dual microphone experiment')
        return msg[1]

    comp = Compare()
    count = elapsed_us = worst_gap = 0
    previous = -1
    stream.send(channel.pack(event,READY))
    started = last = time.monotonic()
    while True:
        header = record()
        if header==DONE:
            break
        magic,seq,ms,lag,us = HEADER.unpack_from(header)
        if (magic!=b'M105' or seq!=count or count>=1150 or ms>=23000 or ms<previous or
                (lag!=32767 and abs(lag)>2500)):
            raise ValueError('Invalid probe header')
        left,right = record(),record()
        now = time.monotonic()
        if count:
            worst_gap = max(worst_gap,now-last)
        last = now
        begin = time.perf_counter_ns()
        row = spectrum(left,right)
        del left,right
        comp.compute_ns += time.perf_counter_ns()-begin
        comp.add(ms,None if lag==32767 else lag/1000,row)
        elapsed_us += us
        previous = ms
        count += 1
    if previous<22500 or count<1100:
        raise ValueError('Short experiment')
    result = comp.report()
    result.update(frames=count, elapsed_ms=round((last-started)*1000),
                  max_gap_ms=round(worst_gap*1000), esp_us=round(elapsed_us/count),
                  mini_us=round(comp.compute_ns/count/1000))
    stream.send(channel.pack(event,ACK))
    return result
