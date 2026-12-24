"""Benchmark only public, labeled 16 kHz mono s16le clips. No recording or API."""
import argparse
from collections import Counter
import math
from pathlib import Path
import time
import wave
import zipfile

from math_recognizer import Mandarin, MODEL


def prepare(folder, corpus):
    """Pack public dataset/ch files only. Use numeric clip IDs in the benchmark."""
    import numpy as np
    from scipy.signal import resample_poly

    speakers = sorted({p.stem.split('_')[1] for p in folder.glob('0_*_0.wav')})
    if len(speakers) != 3:
        raise ValueError('Expected three source speakers in the public digit corpus')
    with zipfile.ZipFile(corpus, 'x', compression=zipfile.ZIP_DEFLATED) as archive:
        for repeat in range(50):
            for speaker, name in enumerate(speakers):
                for digit in range(10):
                    with wave.open(str(folder / f'{digit}_{name}_{repeat}.wav'), 'rb') as wav:
                        if wav.getsampwidth() != 2:
                            raise ValueError('Expected PCM16')
                        samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype='<i2')
                        mono = samples.reshape(-1, wav.getnchannels()).mean(axis=1)
                        rate = wav.getframerate()
                        base = math.gcd(rate, 16000)
                        pcm = resample_poly(mono, 16000//base, rate//base)
                        key = repeat * 30 + speaker * 10 + digit
                        archive.writestr(f'{key}.pcm', np.clip(pcm, -32767, 32767).astype('<i2').tobytes())


def benchmark(root, corpus, start, stop):
    import numpy as np
    before = time.monotonic()
    recognizer = Mandarin(root/MODEL)
    print('load_ms', round((time.monotonic()-before)*1000))
    stats = Counter()
    misses = Counter()
    latency = []
    with zipfile.ZipFile(corpus) as archive:
        for i in range(start, stop):
            pcm = archive.read(f'{i}.pcm')
            before = time.monotonic()
            guess = recognizer.recognize(pcm)
            latency.append((time.monotonic()-before)*1000)
            expected = i % 10
            if guess == expected:
                stats['correct'] += 1
            else:
                stats['uncertain' if guess is None else 'wrong'] += 1
                misses[expected, guess] += 1
    print(dict(stats), 'ms p50/p95', np.percentile(latency, [50, 95]), 'misses', dict(misses))


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('corpus', type=Path)
    p.add_argument('--prepare', type=Path, metavar='PUBLIC_CH_FOLDER')
    p.add_argument('--root', type=Path, default=Path('math17'))
    p.add_argument('--start', type=int, default=120)
    p.add_argument('--stop', type=int, default=1500)
    args = p.parse_args()
    if args.prepare:
        prepare(args.prepare, args.corpus)
    else:
        benchmark(args.root, args.corpus, args.start, args.stop)
