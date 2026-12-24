"""One lazy, idle-expiring Mandarin recognizer behind the paired mobile origin."""
import atexit
from pathlib import Path
import socket
import struct
import subprocess
import threading

from math_recognizer import MAX_ANSWER, READY, UNCLEAR

ROOT = Path(__file__).resolve().parent
MAX_BYTES = 76800  # 2.4 seconds of 16 kHz mono int16
LOCK = threading.Lock()
_worker = None
_link = None


def close():
    global _worker, _link
    if _link:
        _link.close()
        _link = None
    if _worker:
        if _worker.poll() is None:
            _worker.terminate()
        try:
            _worker.wait(timeout=1)
        except subprocess.TimeoutExpired:
            _worker.kill()
            _worker.wait()
        _worker = None


atexit.register(close)


def start():
    global _worker, _link
    close()
    parent, child = socket.socketpair()
    try:
        with child:
            _worker = subprocess.Popen(
                [ROOT/'math17/.venv/bin/python', '-I', ROOT/'math_recognizer.py', str(child.fileno())],
                pass_fds=(child.fileno(),), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, env={'PATH': '/usr/bin:/bin', 'HOME': str(Path.home())})
        _link = parent
    except Exception:
        parent.close()
        raise


def process(pcm):
    if len(pcm) % 2 or len(pcm) > MAX_BYTES or (pcm and len(pcm) < 3200):
        raise ValueError('invalid PCM length')
    if not LOCK.acquire(timeout=.15):
        raise TimeoutError('busy')
    try:
        if _worker is None or _worker.poll() is not None:
            start()
        _link.settimeout(2.0 if pcm else 7.0)
        _link.sendall(struct.pack('!I', len(pcm)) + pcm)
        result = _link.recv(1)
        if not pcm and result == READY:
            return {'ready': True}
        if pcm and result == UNCLEAR:
            return {'digit': None}
        if pcm and result and result[0] <= MAX_ANSWER:
            return {'digit': result[0]}
        raise OSError('worker ended')
    except OSError:
        close()
        raise
    finally:
        LOCK.release()
