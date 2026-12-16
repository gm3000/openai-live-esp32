#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
root="$HOME/.local/share/stackchan-v01"
export IDF_TOOLS_PATH="$root/tools"
export PATH="$root/tools/python_env/idf5.5_py3.12_env/bin:$PATH"
export LIVE_PEER_DEPS_DIR="$root/vendor/peer"
export STACKCHAN_HOST="${STACKCHAN_HOST:-192.168.0.120}"
export LIVE_VOICE_PRIVATE_DIR="$root/terminal/private"
export STACKCHAN_ZH_FONT="$root/font/stackchan_zh.c"

port=${PORT:-/dev/cu.usbmodem22201}
set +u
source "$root/release/esp-idf-v5.5.6/export.sh" >/dev/null
set -u
idf=(idf.py -C examples/stackchan_hybrid -B "$root/hybrid/build")
case ${1:-build} in
  build)
    mkdir -p "$root/font"
    python tools/stackchan_font.py "$root/font"
    python tools/terminal_config.py
    "${idf[@]}" build ;;
  flash)
    (cd "$root" && shasum -a 256 -c factory.sha256)
    cd "$root/hybrid/build"
    cmp "$root/build/partition_table/partition-table.bin" partition_table/partition-table.bin
    python - <<'CHECK'
import pathlib, shlex
args = shlex.split(pathlib.Path("flash_args").read_text())
if len(args) != 12 or args[:6:2] != ["--flash_mode", "--flash_freq", "--flash_size"]:
    raise SystemExit("Unexpected flash arguments")
files = dict(zip(args[6::2], args[7::2]))
limits = {0: 0x8000, 0x8000: 0x9000, 0x10000: 0x810000}
if {int(offset, 0) for offset in files} != limits.keys() or files.get("0x10000") != "stackchan_hybrid.bin":
    raise SystemExit("Unexpected flash offsets, refusing to flash")
for offset, filename in files.items():
    start = int(offset, 0)
    size = pathlib.Path(filename).stat().st_size
    if not size or start + size > limits[start]:
        raise SystemExit(f"Unexpected size at {offset}")
    print(offset, filename, size)
CHECK
    read -r -p "Flash StackChan on $port? Type FLASH to confirm: " confirm
    [[ $confirm == FLASH ]] || exit 1
    python -m esptool --chip esp32s3 -p "$port" -b 460800 write_flash 0x10000 stackchan_hybrid.bin ;;
  monitor) "${idf[@]}" -p "$port" monitor ;;
  *) echo "Usage: $0 build|flash|monitor" >&2; exit 2 ;;
esac
