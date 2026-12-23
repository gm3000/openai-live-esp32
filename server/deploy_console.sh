#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
target=${STACKCHAN_SSH_TARGET:?Set STACKCHAN_SSH_TARGET to user@mini.local}
[[ "$target" != -* ]] || exit 2
remote='set -e; umask 077; export LC_ALL=C PYTHONUTF8=1; cd ~/.local/share/stackchan-host;'
ssh_opts=(-o BatchMode=yes -o StrictHostKeyChecking=yes)
bash build.sh
ssh "${ssh_opts[@]}" "$target" "$remote
  if plutil -extract WorkingDirectory raw ~/Library/LaunchAgents/local.stackchan.voice.plist | grep -q /v100a1200; then
    echo 'Already serving v100a1200, use a new staging directory for upgrades'; exit 1
  fi
  mkdir -p v100a1200/build
  cd v100a1200
  cp ../v0141/*.py .
  cp ../v0141/build/libstackchan.dylib ../v0141/build/libstackchan_vision.dylib build/
  test -e .venv || ln -s ../v0141/.venv .venv
  test -e build/YOLOv3FP16.mlmodel || ln -s ../../v0141/build/YOLOv3FP16.mlmodel build/
  test -x ../v0150/fast/venv/bin/python"
files=(apps16 ui_apps.py apps.html mobile/public/fonts stage.py mic_compare.py semantic_listener.py community/LICENSE community/motion.json behaviors.py behavior.html alpha_agent.json alpha_motion.json alpha_vision.json alpha_face.json tool_receipts.py home_tools.py visual_context.py broker.py sideband.py keyframes.py visual_prompts.py lan.py camera_dashboard.py camera_compare.py camera_dashboard.html metrics.py vision.py audio_timing.py
       build/libstackchan_lan.dylib vlm_bench.py fastvlm_bench.py activate_console.py)
COPYFILE_DISABLE=1 tar --exclude=__pycache__ -cf - "${files[@]}" | ssh "${ssh_opts[@]}" "$target" "$remote cd v100a1200; tar -xf -"
shasum -a 256 "${files[@]}" | ssh "${ssh_opts[@]}" "$target" "$remote cd v100a1200; shasum -a 256 -c -; .venv/bin/python -c 'import lan, broker, sideband, camera_dashboard, vision'"
if [[ ${1:-} == --serial-idle || ${1:-} == --idle-heartbeat ]]; then
  ssh "${ssh_opts[@]}" "$target" "$remote cd v100a1200; .venv/bin/python activate_console.py $1"
fi
