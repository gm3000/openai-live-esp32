"""Send a fixed synthetic utterance to a local or SSH host and read PCM back."""
import argparse
import os
import subprocess
import sys
import time
from media import Audio, FRAME


def check(host, mode):
    if host:
        sock = os.environ.get('STACKCHAN_SSH_SOCKET')
        args = ['ssh','-T','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes']
        if sock:
            args.extend(['-S', sock])
        args.extend([host, 'cd ~/.local/share/stackchan-host/v050 && exec .venv/bin/python host.py pipe --seconds 50 --captions'])
    else:
        args = [sys.executable, 'host.py', 'pipe', '--seconds', '50', '--captions']
    io = Audio(mode)
    child = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
    start = time.monotonic()
    first = None
    pcm = bytearray()
    frame = 0
    try:
        os.set_blocking(child.stdout.fileno(), False)
        os.set_blocking(child.stdin.fileno(), False)
        while child.poll() is None:
            now = time.monotonic()
            if now-start > 65:
                raise RuntimeError('Timeout')
            chunk = child.stdout.read(32768)
            if chunk:
                pcm.extend(chunk)
                if first is None:
                    first = now
            if first is not None:
                elapsed = now-first
                while len(pcm) >= FRAME:
                    io.play(bytes(pcm[:FRAME]), elapsed)
                    del pcm[:FRAME]
                if elapsed >= frame*.02:
                    if io.done:
                        break
                    if child.stdin.write(io.read(elapsed)) != FRAME:
                        raise RuntimeError('Terminal input blocked')
                    frame += 1
            time.sleep(.001)
    finally:
        child.stdin.close()
        try:
            child.wait(timeout=8)
        except subprocess.TimeoutExpired:
            child.terminate()
            child.wait()
        child.stdout.close()
    print('terminal', dict(frames_sent=frame, voiced=io.voice_frames,
                           simulated_underflows=io.underflows, overflows=io.overflows))
    if child.returncode or not io.voice_frames:
        raise SystemExit('PCM roundtrip failed')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--host')
    parser.add_argument('--mode', choices=['count', 'probe', 'tool', 'interrupt'], default='probe')
    args = parser.parse_args()
    if args.host and args.host.startswith('-'):
        parser.error('Invalid SSH host')
    check(args.host, args.mode)
