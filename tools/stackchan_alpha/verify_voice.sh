#!/bin/bash
set -euo pipefail
schema_path="$(cd "$(dirname "$0")/../.." && pwd)/server/alpha_motion.json"
A=${STACKCHAN_ALPHA_HOME:-$HOME/.local/share/stackchan-alpha}
previous="$HOME/.local/share/stackchan-v01"
cd "$previous"
test "$(stat -f %z factory.bin)" = 16777216
shasum -a 256 -c factory.sha256
case ${1:-voice} in
  voice) cd "$A/voice"; version=16.9.1-cpp; symbols=build/alpha.symbols ;;
  moon13-voice|moon13-voice.*)
    [[ "$1" =~ ^moon13-voice(\.[a-zA-Z0-9]+)?$ ]] || exit 1
    cd "$A/$1"; version=16.9.1; symbols=build/probe.symbols
    for fn in math compare points seconds second strength state beat cue panel_ms probe host_check; do
        grep -q " T sc_${fn}$" "$symbols"
    done ;;
  *) exit 2 ;;
esac
cmp build/partition_table/partition-table.bin "$previous/hybrid/build/partition_table/partition-table.bin"
grep -qx 'factory,app,factory,0x10000,0x800000' partitions.csv
grep -qx 'CONFIG_LIVE_ESP32_PLAYBACK_CORE_1=y' sdkconfig
grep -qx 'CONFIG_LWIP_UDP_RECVMBOX_SIZE=16' sdkconfig
grep -qx 'CONFIG_ESP_WIFI_STATIC_RX_BUFFER_NUM=6' sdkconfig
grep -qx 'CONFIG_ESP_WIFI_DYNAMIC_RX_BUFFER_NUM=12' sdkconfig
grep -qx 'CONFIG_ESP_WIFI_RX_BA_WIN=6' sdkconfig
grep -qx '# CONFIG_XIAOZHI_ENABLE_CAMERA_ENDIANNESS_SWAP is not set' sdkconfig
grep -qx '# CONFIG_XIAOZHI_ENABLE_ROTATE_CAMERA_IMAGE is not set' sdkconfig
grep -q ' T peer_connection_loop_burst$' "$symbols"
grep -q 'alpha_tx_starvations' "$symbols"
grep -qx '# CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE is not set' sdkconfig
if grep -E 'nvs_flash_erase\(|^[ ]+servo_init\(\);' main/hal/hal.cpp ||
   grep -F 'settings.SetInt(' main/hal/hal_servo.cpp ||
   grep -E 'startXiaozhi\(' main/main.cpp; then exit 1; fi
grep -q ' T gpt_live_run$' "$symbols"
grep -q ' T psa_aead_encrypt$' "$symbols"
grep -q ' T sc_channel$' "$symbols"
for symbol in stackchan_zh sc_label sc_digits sc_happy esp_video_init esp_video_deinit jpeg_enc_process _binary_icon_ai_agent_bin_start _binary_icon_indicator_left_bin_start _binary_icon_indicator_right_bin_start; do
    grep -q " $symbol$" "$symbols"
done
grep -q '_ZN9stackchan12execute_tool' "$symbols"
grep -q '_ZN9stackchan8tracking4move' "$symbols"
# Full 4 bpp label bitmaps require more than 20 bits of address space.
grep -qx 'CONFIG_LV_FONT_FMT_TXT_LARGE=y' sdkconfig
app=build/stack-chan.bin
python3 - "$app" "$schema_path" "$version" <<'PY_END'
import json, pathlib, re, sys
def glyphs(name):
    font = (pathlib.Path("build/esp-idf/main/apps") / (name + ".c")).read_text()
    return {chr(int(code, 16)) for code in re.findall(r"/\* U\+([0-9A-Fa-f]+)", font)}
labels = glyphs("sc_label")
if len(labels) < 6000 or labels != glyphs("sc_happy"):
    raise SystemExit("Label and body font repertoires must match")
if set("番茄钟打卡休息提醒学习积分近七天练一题知道了") - labels:
    raise SystemExit("Missing application label glyphs")
print("matching cartoon glyphs per size:", len(labels))
schema = json.loads(pathlib.Path(sys.argv[2]).read_text())
extra = json.loads(pathlib.Path(sys.argv[2]).with_name("alpha_agent.json").read_text())
del next(tool for tool in schema if tool['name']=='set_expression')['description']
sys.path.insert(0, str(pathlib.Path(sys.argv[2]).parent))
import behaviors
behaviors.declare(schema)
import stage
schema += [extra['timer'], extra['view'],extra['volume']]
stage.declare(schema)
packed = json.dumps(schema, separators=(',', ':')).encode()
app = pathlib.Path(sys.argv[1]).read_bytes()
if b'StackChan Alpha 15 ui' not in app or b'StackChan Alpha 7 LAN home' in app or ('Alpha'+sys.argv[3]).encode() not in app:
    raise SystemExit('Unexpected Alpha behavior profile')
if b'Volume ok=' not in app or b'Live speaker base=' not in app or b'Shake incomplete.' not in app:
    raise SystemExit('Missing Live speaker level or shake feedback check')
if b'DualMic begin rate=24000 slots=0,1,2,3' not in app or b'DualMic end' not in app:
    raise SystemExit('Missing local dual mic test')
if b'bias=%d kept=%u' not in app or b'SoundFocus PHAT bias=' not in app or b'DualMic PHAT calibrated=' not in app:
    raise SystemExit('Missing GCC-PHAT or calibration')
if b'SoundFocus dual=' not in app or b'SoundFocus seek=' not in app:
    raise SystemExit('Missing dual microphone or follow path')
if b'SoundFocus suppressed_frames=' not in app:
    raise SystemExit('Missing sound direction stability diagnostics')
if b'SoundFocus stable_frames=' not in app or b'SoundFocus wait empty=' not in app:
    raise SystemExit('Missing sustained sound follow checks')
if b'DualMic MacMini sent=' not in app or b'Send audio to Mac mini' not in app:
    raise SystemExit('Missing explicit paired mic experiment')
if packed not in app:
    raise SystemExit("Embedded motion tools differ from server allowlist")
PY_END
size=$(stat -f %z "$app")
((size > 0 && size <= 8388608))
echo "app bytes=$size remaining=$((8388608-size))"
shasum -a 256 "$app" "$previous/hybrid/build/stackchan_hybrid.bin"
