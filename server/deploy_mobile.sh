#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
target=${STACKCHAN_SSH_TARGET:?Set STACKCHAN_SSH_TARGET}
[[ $target != -* ]] || exit 2
remote() { ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=7 "$target" "set -eu; umask 077; mkdir -p ~/.local/share/stackchan-mobile; cd ~/.local/share/stackchan-mobile; $1"; }
cert="$HOME/Downloads/StackChan-Home.cer"
test -s mobile/dist/index.html
if [[ $(remote 'if test -s leaf.pem; then echo present; else echo new; fi') = new ]]; then
  test ! -e "$cert"
  remote 'if ! test -s leaf.key; then openssl genrsa -out leaf.key 2048; fi; openssl req -new -sha256 -key leaf.key -subj /CN=192.168.0.120' |
    python3 mobile_cert.py "$cert" | remote 'cat >leaf.new; openssl x509 -in leaf.new -noout -subject -enddate; mv leaf.new leaf.pem'
fi
files=(apps16 ui_apps.py math_progress.py math_voice.py math_recognizer.py mobile_relay.py mobile_server.py mobile_install.py broker.py stage.py metrics.py tool_receipts.py robot.py host.py home_tools.py alpha_agent.json mobile/dist)
COPYFILE_DISABLE=1 tar --exclude=__pycache__ -cf - "${files[@]}" | remote 'tar -xf -; test -e .venv || ln -s ../stackchan-host/v100a1200/.venv .venv; .venv/bin/python mobile_install.py'
openssl x509 -in "$cert" -inform DER -noout -fingerprint -sha256
