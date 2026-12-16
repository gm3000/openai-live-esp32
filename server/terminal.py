"""Use this Mac's microphone and speakers for a remote host over SSH."""
import argparse
import os
import subprocess
import sys
import time
from media import Audio


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("host", help="SSH user@host")
    parser.add_argument("--seconds", type=int, default=180)
    parser.add_argument("--captions", action="store_true")
    args = parser.parse_args()
    if args.host.startswith('-') or not 5 <= args.seconds <= 3600:
        parser.error("Invalid SSH target or duration")
    command = ('cd ~/.local/share/stackchan-host/v050 && '
               f'exec .venv/bin/python host.py pipe --seconds {args.seconds}')
    if args.captions:
        command += ' --captions'
    with Audio('mic') as io:
        io.start()
        socket = os.environ.get('STACKCHAN_SSH_SOCKET')
        opts = ['-S', socket] if socket else []
        proc = subprocess.Popen(['ssh', '-T', *opts, '-o', 'BatchMode=yes', '-o',
                                 'StrictHostKeyChecking=yes', args.host, command],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
        try:
            os.set_blocking(proc.stdout.fileno(), False)
            os.set_blocking(proc.stdin.fileno(), False)
            pending = b''
            received = False
            while proc.poll() is None:
                chunk = proc.stdout.read(16384)
                if chunk:
                    received = True
                    io.enqueue(chunk)
                if not received:
                    io.capture.clear()
                elif not pending and io.capture:
                    pending = io.capture.popleft()
                if pending:
                    n = proc.stdin.write(pending)
                    if n:
                        pending = pending[n:]
                time.sleep(.002)
        except (KeyboardInterrupt, BrokenPipeError):
            pass
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=6)
            except subprocess.TimeoutExpired:
                proc.terminate()
                proc.wait()
            proc.stdout.close()
            print(io.metrics(), file=sys.stderr)
    return proc.returncode


if __name__ == '__main__':
    sys.exit(main())
