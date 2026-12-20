#!/bin/bash
set -euo pipefail
schema_path="$(cd "$(dirname "$0")/../.." && pwd)/server/alpha_motion.json"
A=${STACKCHAN_ALPHA_HOME:-$HOME/.local/share/stackchan-alpha}
previous="$HOME/.local/share/stackchan-v01"
cd "$previous"
test "$(stat -f %z factory.bin)" = 16777216
shasum -a 256 -c factory.sha256
cd "$A/voice"
cmp build/partition_table/partition-table.bin "$previous/hybrid/build/partition_table/partition-table.bin"
grep -qx 'factory,app,factory,0x10000,0x800000' partitions.csv
grep -qx 'CONFIG_LIVE_ESP32_PLAYBACK_CORE_1=y' sdkconfig
grep -qx 'CONFIG_LWIP_UDP_RECVMBOX_SIZE=16' sdkconfig
grep -qx 'CONFIG_ESP_WIFI_STATIC_RX_BUFFER_NUM=6' sdkconfig
grep -qx 'CONFIG_ESP_WIFI_DYNAMIC_RX_BUFFER_NUM=12' sdkconfig
grep -qx 'CONFIG_ESP_WIFI_RX_BA_WIN=6' sdkconfig
grep -qx '# CONFIG_XIAOZHI_ENABLE_CAMERA_ENDIANNESS_SWAP is not set' sdkconfig
grep -qx '# CONFIG_XIAOZHI_ENABLE_ROTATE_CAMERA_IMAGE is not set' sdkconfig
grep -q ' T peer_connection_loop_burst$' build/alpha.symbols
grep -q 'alpha_tx_starvations' build/alpha.symbols
grep -qx '# CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE is not set' sdkconfig
if grep -E 'nvs_flash_erase\(|^[ ]+servo_init\(\);' main/hal/hal.cpp ||
   grep -F 'settings.SetInt(' main/hal/hal_servo.cpp ||
   grep -E 'startXiaozhi\(' main/main.cpp; then exit 1; fi
grep -q ' T gpt_live_run$' build/alpha.symbols
grep -q ' T psa_aead_encrypt$' build/alpha.symbols
grep -q ' T sc_channel$' build/alpha.symbols
for symbol in stackchan_zh esp_video_init esp_video_deinit jpeg_enc_process _binary_icon_ai_agent_bin_start _binary_icon_indicator_left_bin_start _binary_icon_indicator_right_bin_start; do
    grep -q " $symbol$" build/alpha.symbols
done
grep -q '_ZN9stackchan12execute_tool' build/alpha.symbols
grep -q '_ZN9stackchan8tracking4move' build/alpha.symbols
app=build/stack-chan.bin
python3 - "$app" "$schema_path" <<'PY_END'
import json, pathlib, sys
schema = json.loads(pathlib.Path(sys.argv[2]).read_text())
extra = json.loads(pathlib.Path(sys.argv[2]).with_name("alpha_agent.json").read_text())
del next(tool for tool in schema if tool['name']=='set_expression')['description']
sys.path.insert(0, str(pathlib.Path(sys.argv[2]).parent))
import behaviors
behaviors.declare(schema)
packed = json.dumps(schema + [extra['timer'], extra['view'],extra['volume']], separators=(',', ':')).encode()
app = pathlib.Path(sys.argv[1]).read_bytes()
if b'StackChan Alpha 8 behavior' not in app or b'StackChan Alpha 7 LAN home' in app or b'Alpha8.5.2' not in app:
    raise SystemExit('Expected Alpha 8.5.2 behavior profile')
if b'Volume ok=' not in app or b'Live speaker base=' not in app or b'Shake incomplete.' not in app:
    raise SystemExit('Missing Live speaker level or shake feedback check')
if packed not in app:
    raise SystemExit("Embedded motion tools differ from server allowlist")
PY_END
size=$(stat -f %z "$app")
((size > 0 && size <= 8388608))
echo "app bytes=$size remaining=$((8388608-size))"
shasum -a 256 "$app" "$previous/hybrid/build/stackchan_hybrid.bin"
