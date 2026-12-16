"""Synthetic end-to-end audio probe. No input from the microphone."""
import argparse
import secrets
import socket
import time
from lan import JOIN, PCM, READY, STOP, Stream, Channel, key, sign, valid
from media import Audio


def probe(address, secret, mode):
    io = Audio(mode)
    with socket.create_connection(address, timeout=5) as sock:
        stream = Stream(sock)
        nonce = secrets.token_bytes(16)
        stream.send(sign(secret, b'H'+nonce))
        answer = stream.recv(5)
        if not answer or not valid(secret, answer, b'A'+nonce, 65):
            raise RuntimeError('Unauthenticated host')
        ch = Channel(secret, answer[1:33], False)
        ready = None
        start = time.monotonic()
        due = start
        sent = received = 0
        try:
            while time.monotonic()-start < 65:
                now = time.monotonic()
                if now >= due:
                    if ready is None:
                        stream.send(ch.pack(JOIN))
                        due = now+.25
                    else:
                        stream.send(ch.pack(PCM, io.read(now-ready)))
                        sent += 1
                        due += .02
                        if io.done:
                            break
                packet = stream.recv(.004)
                msg = ch.unpack(packet) if packet else None
                if not msg:
                    continue
                kind, pcm = msg
                if kind == READY and ready is None:
                    ready = due = time.monotonic()
                    print('Ready seconds', round(ready-start, 3), flush=True)
                elif kind == PCM and ready is not None:
                    io.play(pcm, time.monotonic()-ready)
                    received += 1
                elif kind == STOP:
                    raise RuntimeError('Server closed the session')
        finally:
            stream.send(ch.pack(STOP))
            ch.close()
        print('tx', sent, 'rx', received, io.metrics())
        if not io.done or not io.reply_frames:
            raise RuntimeError('No complete voice response')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('address')
    parser.add_argument('--port', type=int, default=45152)
    parser.add_argument('--mode', choices=['probe', 'count', 'interrupt'], default='probe')
    args = parser.parse_args()
    probe((args.address, args.port), key(), args.mode)
