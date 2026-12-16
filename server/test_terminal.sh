#!/bin/bash
# One foreground session, scoped to the paired terminal and a 15 minute test.
set -eu
target=${1:?Usage: test_terminal.sh user@mini}
[[ "$target" != -* ]] || exit 2
opts=(-T -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=8)
if [[ -n "${STACKCHAN_SSH_SOCKET:-}" ]]; then
  opts+=(-S "$STACKCHAN_SSH_SOCKET")
fi
ssh "${opts[@]}" "$target" 'cd ~/.local/share/stackchan-host/v054 && PYTHONUTF8=1 exec .venv/bin/python -c "import signal,runpy; signal.signal(signal.SIGALRM,signal.default_int_handler); signal.alarm(900); runpy.run_path(\"lan.py\",run_name=\"__main__\")" --bind 192.168.0.120 --port 45151 --device 192.168.0.231 --once'
