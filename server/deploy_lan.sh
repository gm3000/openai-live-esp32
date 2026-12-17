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
files=(metrics.py hybrid_check.py broker.py agent.py host.py media.py robot.py playout.py vision.py lan.py lan_check.py build/libstackchan.dylib build/libstackchan_lan.dylib build/libstackchan_vision.dylib)
case "${2:-}" in
  hybrid-perception) remote='.local/share/stackchan-host/v070' ;;
  hybrid-social) remote='.local/share/stackchan-host/v071' ;;
  hybrid-quiet) remote='.local/share/stackchan-host/v072' ;;
  hybrid-context) remote='.local/share/stackchan-host/v073' ;;
  hybrid-gestures) remote='.local/share/stackchan-host/v074' ;;
  hybrid-fast) remote='.local/share/stackchan-host/v0741' ;;
  hybrid-view-limits) remote='.local/share/stackchan-host/v0141'
    bash fetch_objects.sh
    files+=(gestures.py perception.py scene_check.py listening_check.py build/YOLOv3FP16.mlmodel) ;;
  hybrid-visual-tool) remote='.local/share/stackchan-host/v0140'
    bash fetch_objects.sh
    files+=(gestures.py perception.py scene_check.py listening_check.py build/YOLOv3FP16.mlmodel) ;;
  hybrid-view-result) remote='.local/share/stackchan-host/v0136'
    bash fetch_objects.sh
    files+=(gestures.py perception.py scene_check.py listening_check.py build/YOLOv3FP16.mlmodel) ;;
  hybrid-view-ready) remote='.local/share/stackchan-host/v0135'
    bash fetch_objects.sh
    files+=(gestures.py perception.py scene_check.py listening_check.py build/YOLOv3FP16.mlmodel) ;;
  hybrid-followup) remote='.local/share/stackchan-host/v0134'
    bash fetch_objects.sh
    files+=(gestures.py perception.py scene_check.py listening_check.py build/YOLOv3FP16.mlmodel) ;;
  hybrid-responsive-view) remote='.local/share/stackchan-host/v0133'
    bash fetch_objects.sh
    files+=(gestures.py perception.py scene_check.py listening_check.py build/YOLOv3FP16.mlmodel) ;;
  hybrid-demand) remote='.local/share/stackchan-host/v0132'
    bash fetch_objects.sh
    files+=(gestures.py perception.py scene_check.py listening_check.py build/YOLOv3FP16.mlmodel) ;;
  hybrid-feedback) remote='.local/share/stackchan-host/v0131'
    bash fetch_objects.sh
    files+=(gestures.py perception.py scene_check.py listening_check.py build/YOLOv3FP16.mlmodel) ;;
  hybrid-proactive) remote='.local/share/stackchan-host/v0130'
    bash fetch_objects.sh
    files+=(gestures.py perception.py scene_check.py listening_check.py build/YOLOv3FP16.mlmodel) ;;
  hybrid-center) remote='.local/share/stackchan-host/v0126'
    bash fetch_objects.sh
    files+=(gestures.py perception.py scene_check.py listening_check.py build/YOLOv3FP16.mlmodel) ;;
  hybrid-hold) remote='.local/share/stackchan-host/v0125'
    bash fetch_objects.sh
    files+=(gestures.py perception.py scene_check.py listening_check.py build/YOLOv3FP16.mlmodel) ;;
  hybrid-boxes) remote='.local/share/stackchan-host/v0124'
    bash fetch_objects.sh
    files+=(gestures.py perception.py scene_check.py listening_check.py build/YOLOv3FP16.mlmodel) ;;
  hybrid-calibrate) remote='.local/share/stackchan-host/v0123'
    files+=(gestures.py perception.py scene_check.py listening_check.py) ;;
  hybrid-focus) remote='.local/share/stackchan-host/v0122'
    files+=(gestures.py perception.py scene_check.py listening_check.py) ;;
  hybrid-view) remote='.local/share/stackchan-host/v0121'
    files+=(gestures.py perception.py scene_check.py listening_check.py) ;;
  hybrid-natural) remote='.local/share/stackchan-host/v093'
    files+=(gestures.py perception.py scene_check.py listening_check.py) ;;
  hybrid-wireless) remote='.local/share/stackchan-host/v084'
    files+=(gestures.py perception.py scene_check.py) ;;
  hybrid-stable) remote='.local/share/stackchan-host/v0783'
    files+=(gestures.py perception.py scene_check.py) ;;
  hybrid-continuity) remote='.local/share/stackchan-host/v0782'
    files+=(gestures.py perception.py scene_check.py) ;;
  hybrid-tuned) remote='.local/share/stackchan-host/v0781'
    files+=(gestures.py perception.py scene_check.py) ;;
  hybrid-multimodal) remote='.local/share/stackchan-host/v078'
    files+=(gestures.py perception.py scene_check.py) ;;
  hybrid-responsive) remote='.local/share/stackchan-host/v0742' ;;
esac
if [[ "$remote" == */v07* || "$remote" == */v084 || "$remote" == */v093 || "$remote" == */v0121 || "$remote" == */v0122 || "$remote" == */v0123 || "$remote" == */v0124 || "$remote" == */v0125 || "$remote" == */v0126 || "$remote" == */v0130 || "$remote" == */v0131 || "$remote" == */v0132 || "$remote" == */v0133 || "$remote" == */v0134 || "$remote" == */v0135 || "$remote" == */v0136 || "$remote" == */v0140 || "$remote" == */v0141 ]]; then
  if [[ "$remote" == */v074* ]]; then files+=(gestures.py); fi
  wheel=build/sideband/websockets-15.0.1-py3-none-any.whl
  test -f "$wheel" || .venv/bin/python -m pip download --no-deps --only-binary=:all: --platform any -d build/sideband websockets==15.0.1
  echo "f7a866fbc1e97b5c617ee4116daaa09b722101d4a3c170c787450ba409f9736f  $wheel" | shasum -a 256 -c -
  files+=(conversation.py spatial.py keyframes.py sideband.py "$wheel")
fi
remote_run() { ssh "${opts[@]}" "$target" "export LC_ALL=C PYTHONUTF8=1; umask 077; set -e; $1"; }
remote_run "test \"\$(uname -m)\" = arm64; test -s ~/.config/openai-live-esp32/api-key; mkdir -p $remote/build"
COPYFILE_DISABLE=1 tar -cf - "${files[@]}" | remote_run "cd $remote; tar -xf -"
shasum -a 256 "${files[@]}" | remote_run "cd $remote; shasum -a 256 -c -; test -x .venv/bin/python || python3 -m venv --without-pip .venv; .venv/bin/python -c 'import host, lan; host.native()'"
remote_run 'cd ~/.config/openai-live-esp32; test ! -L terminal.key; if test -e terminal.key; then cmp -s - terminal.key; else set -C; cat >terminal.key; fi; chmod 600 terminal.key' <"$pair"
remote_run "cd $remote; .venv/bin/python -c 'import lan; lan.key(); print(\"pair verified\")'"
if [[ "$remote" == */v07* || "$remote" == */v084 || "$remote" == */v093 || "$remote" == */v0121 || "$remote" == */v0122 || "$remote" == */v0123 || "$remote" == */v0124 || "$remote" == */v0125 || "$remote" == */v0126 || "$remote" == */v0130 || "$remote" == */v0131 || "$remote" == */v0132 || "$remote" == */v0133 || "$remote" == */v0134 || "$remote" == */v0135 || "$remote" == */v0136 || "$remote" == */v0140 || "$remote" == */v0141 ]]; then
  remote_run "cd $remote; .venv/bin/python -c 'import zipfile, sysconfig; zipfile.ZipFile(\"$wheel\").extractall(sysconfig.get_path(\"purelib\"))'; .venv/bin/python -c 'import websockets.sync.client, sideband'"
fi
