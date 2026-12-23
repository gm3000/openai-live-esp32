#!/usr/bin/env bash
# Build only. Keep both images and the generated project outside the checkout.
set -eo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
export LIVE_SDK_ROOT=$(cd "$here/../../.." && pwd)
A="${STACKCHAN_ALPHA_HOME:-$HOME/.local/share/stackchan-alpha}"
export MOON_HOME="${MOON_HOME:-$A/moon13}"
export IDF_TOOLS_PATH="$A/tools" IDF_COMPONENT_CACHE_PATH="$A/cache" LIVE_PEER_DEPS_DIR="$A/peer"
export ALPHA_PRIVATE_DIR="$HOME/.local/share/stackchan-v01/terminal/private"
export PATH="$A/tools/python_env/idf6.1_py3.12_env/bin:$A/boot/bin:$PATH" IDF_COMPONENT_CHECK_NEW_VERSION=0
cd "$A"
source "$A/idf/export.sh" >/dev/null
set -u
case ${1:-all} in
  all)
    test -s voice/build/stack-chan.bin
    work=$(mktemp -d "$A/moon13-voice.XXXXXXXX")
    echo "Private build: $work"
    rsync -a --exclude=/build/ voice/ "$work/"
    cd "$work"
    idf.py build
    cp build/stack-chan.bin baseline.bin
    cp build/stack-chan.elf baseline.elf
    ;;
  resume)
    [[ $2 == moon13-voice || $2 =~ ^moon13-voice\.[a-zA-Z0-9]+$ ]]
    cd "$2"
    test -s baseline.elf && test -s baseline.bin || exit 1
    ;;
  *) exit 2 ;;
esac
bash "$here/generate.sh" "$PWD/moon-generated"
if ! grep -q 'moon13/probe.cmake' main/CMakeLists.txt; then
    printf '\ninclude("$ENV{LIVE_SDK_ROOT}/tools/stackchan_alpha/moon13/probe.cmake")\n' >>main/CMakeLists.txt
fi
idf.py build
xtensa-esp-elf-nm build/stack-chan.elf >build/probe.symbols
for sym in sc_panel_ms sc_probe sc_host_check; do
    grep -E " T $sym$" build/probe.symbols
done
if grep -E ' [TDBtbd] moonbit_' build/probe.symbols; then
    echo 'Unexpected runtime symbols, inspect before proceeding' >&2
    exit 1
fi
xtensa-esp-elf-size baseline.elf build/stack-chan.elf
wc -c baseline.bin build/stack-chan.bin
for file in baseline.elf build/stack-chan.elf; do
    xtensa-esp-elf-size -A "$file" > "$file.sections"
done
awk '/^\.(iram0.text|dram0.data|dram0.bss|flash.text|flash.rodata) / {
    if (NR==FNR) before[$1]=$2
    else printf "%s %d -> %d (%+d)\n",$1,before[$1],$2,$2-before[$1]
}' baseline.elf.sections build/stack-chan.elf.sections
bash "$here/../verify_voice.sh" "${PWD##*/}"
