#!/bin/bash
# Install the arm64 prototype without copying private configuration or logs.
set -euo pipefail
export LC_ALL=C LANG=C
cd "$(dirname "$0")"
target=${1:?Usage: deploy.sh user@mini}
[[ "$target" != -* ]] || exit 2
opts=(-o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=8)
if [[ -n "${STACKCHAN_SSH_SOCKET:-}" ]]; then
  opts+=(-S "$STACKCHAN_SSH_SOCKET")
fi
remote='.local/share/stackchan-host/v050'
ssh "${opts[@]}" "$target" 'set -e; test "$(uname -m)" = arm64; python3 -c "import sys; assert sys.version_info >= (3,9)"; umask 077; mkdir -p ~/.local/share/stackchan-host/v050/build'
COPYFILE_DISABLE=1 tar -cf - host.py media.py robot.py build/libstackchan.dylib | ssh "${opts[@]}" "$target" "export LC_ALL=C; umask 077; cd $remote && tar -xf -"
shasum -a 256 host.py media.py robot.py build/libstackchan.dylib | ssh "${opts[@]}" "$target" "export LC_ALL=C; set -e; cd $remote; shasum -a 256 -c -; umask 077; test -x .venv/bin/python || python3 -m venv --without-pip .venv; .venv/bin/python -c 'import host; host.native(); print(\"native ready\")'"
