#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
target=${STACKCHAN_SSH_TARGET:?Set STACKCHAN_SSH_TARGET to user@mini.local}
[[ "$target" != -* ]] || exit 2
remote='set -e; umask 077; export LC_ALL=C PYTHONUTF8=1; cd ~/.local/share/stackchan-host;'
ssh_opts=(-o BatchMode=yes -o StrictHostKeyChecking=yes)
bash build.sh
ssh "${ssh_opts[@]}" "$target" "$remote
  if plutil -extract WorkingDirectory raw ~/Library/LaunchAgents/local.stackchan.voice.plist | grep -q /v100a6; then
    echo 'Already serving v100a6, use a new staging directory for upgrades'; exit 1
  fi
  mkdir -p v100a6/build
  cd v100a6
  cp ../v0141/*.py .
  cp ../v0141/build/libstackchan.dylib ../v0141/build/libstackchan_vision.dylib build/
  test -e .venv || ln -s ../v0141/.venv .venv
  test -e build/YOLOv3FP16.mlmodel || ln -s ../../v0141/build/YOLOv3FP16.mlmodel build/
  test -x ../v0150/fast/venv/bin/python"
files=(alpha_motion.json alpha_vision.json alpha_face.json tool_receipts.py home_tools.py visual_context.py broker.py sideband.py visual_prompts.py lan.py camera_dashboard.py camera_compare.py camera_dashboard.html metrics.py vision.py
       build/libstackchan_lan.dylib vlm_bench.py fastvlm_bench.py activate_console.py)
COPYFILE_DISABLE=1 tar -cf - "${files[@]}" | ssh "${ssh_opts[@]}" "$target" "$remote cd v100a6; tar -xf -"
shasum -a 256 "${files[@]}" | ssh "${ssh_opts[@]}" "$target" "$remote cd v100a6; shasum -a 256 -c -; .venv/bin/python -c 'import lan, broker, sideband, camera_dashboard, vision'"
if [[ ${1:-} == --serial-idle ]]; then
  ssh "${ssh_opts[@]}" "$target" "$remote cd v100a6; .venv/bin/python activate_console.py --serial-idle"
fi
