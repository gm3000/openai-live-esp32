#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
root="$HOME/.local/share/stackchan-v01"
cfg="$HOME/.config/openai-live-esp32"
export IDF_TOOLS_PATH="$root/tools"
export PATH="$root/tools/python_env/idf5.5_py3.12_env/bin:$PATH"
export LIVE_PEER_DEPS_DIR="$root/vendor/peer"
export LIVE_VOICE_PRIVATE_DIR="$root/private"
export STACKCHAN_ZH_FONT="$root/font/stackchan_zh.c"
export LIVE_MODEL=gpt-live-1.1
port=${PORT:-/dev/cu.usbmodem22201}
set +u
source "$root/release/esp-idf-v5.5.6/export.sh" >/dev/null
set -u
idf=(idf.py -C examples/stackchan -B "$root/build")
case ${1:-build} in
  build)
    mkdir -p "$root/font"
    python tools/stackchan_font.py "$root/font"
    python tools/prepare_stackchan.py --cache "$root" --key-file "$cfg/api-key" --wifi-file "$cfg/wifi.json"
    python - "$cfg/wifi.json" <<'PY'
import ipaddress, json, os, pathlib, sys
data = json.loads(pathlib.Path(sys.argv[1]).read_text())
if "ipv4" in data:
    if len(data["networks"]) != 1:
        sys.exit("Static IPv4 requires one network")
    v = data["ipv4"]
    addr, mask, gw, dns = [ipaddress.IPv4Address(v[k]) for k in ("ip","mask","gateway","dns")]
    net = ipaddress.IPv4Network(f"{addr}/{mask}", strict=False)
    if addr == gw or any(x not in net or x in (net.network_address, net.broadcast_address) for x in (addr, gw)):
        sys.exit("Invalid host or gateway")
    with (pathlib.Path(os.environ["LIVE_VOICE_PRIVATE_DIR"]) / "live_voice_secrets.h").open("a") as f:
        for name, value in zip(("IPV4","MASK","GATEWAY","DNS"), (addr,mask,gw,dns)):
            print(f'#define LIVE_STATIC_{name} "{value}"', file=f)
PY
    "${idf[@]}" build ;;
  flash)
    (cd "$root" && shasum -a 256 -c factory.sha256)
    cd "$root/build"
    python - <<'CHECK'
import pathlib, shlex
args = shlex.split(pathlib.Path("flash_args").read_text())
if len(args) != 12 or args[:6:2] != ["--flash_mode", "--flash_freq", "--flash_size"]:
    raise SystemExit("Unexpected flash arguments")
files = dict(zip(args[6::2], args[7::2]))
limits = {0: 0x8000, 0x8000: 0x9000, 0x10000: 0x810000}
if {int(offset, 0) for offset in files} != limits.keys():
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
    python -m esptool --chip esp32s3 -p "$port" -b 460800 write_flash @flash_args ;;
  monitor) "${idf[@]}" -p "$port" monitor ;;
  *) echo "Usage: $0 build|flash|monitor" >&2; exit 2 ;;
esac
