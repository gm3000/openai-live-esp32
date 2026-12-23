#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
target=${STACKCHAN_SSH_TARGET:?Set STACKCHAN_SSH_TARGET}
[[ $target != -* ]] || exit 2
work=$(mktemp -d)
(cd mobile_turn && CGO_ENABLED=0 GOOS=darwin GOARCH=arm64 go build -trimpath -o "$work/stackchan-turn.new" .)
cp mobile_relay.py mobile_turn/install.py "$work/"
cd "$work"
shasum -a 256 mobile_relay.py install.py stackchan-turn.new > hashes
COPYFILE_DISABLE=1 tar -cf - mobile_relay.py install.py stackchan-turn.new hashes | ssh -o BatchMode=yes -o StrictHostKeyChecking=yes "$target" '
set -eu; umask 077; export LC_ALL=C;cd ~/.local/share/stackchan-mobile
mkdir -p turn-update; cd turn-update;tar -xf -;shasum -a 256 -c hashes
mv mobile_relay.py ../mobile_relay.py
mv install.py ../install_turn.py
mv stackchan-turn.new ../stackchan-turn.new
cd ..; .venv/bin/python install_turn.py'
