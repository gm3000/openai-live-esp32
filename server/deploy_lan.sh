#!/bin/bash
set -euo pipefail
export LC_ALL=C LANG=C
cd "$(dirname "$0")"
target=${1:?Usage: deploy_lan.sh user@mini}
[[ "$target" != -* ]] || exit 2
opts=(-o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=8)
if [[ -n "${STACKCHAN_SSH_SOCKET:-}" ]]; then
  opts+=(-S "$STACKCHAN_SSH_SOCKET")
fi
remote='.local/share/stackchan-host/v054'
if [[ "${2:-}" == hybrid ]]; then remote='.local/share/stackchan-host/v060'; fi
if [[ "${2:-}" == hybrid-vision ]]; then remote='.local/share/stackchan-host/v061'; fi
if [[ "${2:-}" == hybrid-tools ]]; then remote='.local/share/stackchan-host/v065'; fi
pair="$HOME/.local/share/stackchan-v01/terminal/private/pair.key"
test "$(wc -c <"$pair" |tr -d ' ')" = 32
files=(hybrid_check.py broker.py agent.py host.py media.py robot.py playout.py vision.py lan.py lan_check.py build/libstackchan.dylib build/libstackchan_lan.dylib build/libstackchan_vision.dylib)
remote_run() { ssh "${opts[@]}" "$target" "export LC_ALL=C PYTHONUTF8=1; umask 077; set -e; $1"; }
remote_run "test \"\$(uname -m)\" = arm64; test -s ~/.config/openai-live-esp32/api-key; mkdir -p $remote/build"
COPYFILE_DISABLE=1 tar -cf - "${files[@]}" | remote_run "cd $remote; tar -xf -"
shasum -a 256 "${files[@]}" | remote_run "cd $remote; shasum -a 256 -c -; test -x .venv/bin/python || python3 -m venv --without-pip .venv; .venv/bin/python -c 'import host, lan; host.native()'"
remote_run 'cd ~/.config/openai-live-esp32; test ! -L terminal.key; if test -e terminal.key; then cmp -s - terminal.key; else set -C; cat >terminal.key; fi; chmod 600 terminal.key' <"$pair"
remote_run "cd $remote; .venv/bin/python -c 'import lan; lan.key(); print(\"pair verified\")'"
