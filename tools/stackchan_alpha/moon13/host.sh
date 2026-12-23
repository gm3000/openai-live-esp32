#!/usr/bin/env bash
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
cd "$here/../../.."
export MOON_HOME="${MOON_HOME:-$HOME/.local/share/stackchan-alpha/moon13}"
d=$(mktemp -d "${TMPDIR:-/tmp}/moon13.XXXXXXXX")
echo "Output: $d"
bash "$here/generate.sh" "$d"
json="${CJSON_DIR:-$HOME/.local/share/stackchan-v01/release/esp-idf-v5.5.6/components/json/cJSON}"
cmp "$d/panel.mjs" server/mobile/interaction.mjs
clang -Os -I "$MOON_HOME/include" -c "$d/panel.c" -o "$d/panel.o"
clang -Os -Wno-deprecated-declarations -c "$json/cJSON.c" -o "$d/json.o"
common=(-std=c++17 -Os -Wl,-dead_strip -I"$json" -Iexamples/stackchan/main -Itools/stackchan_alpha
  -Icomponents/live/include -Icomponents/live_esp32 -DSTACKCHAN_FACE=1 -DSTACKCHAN_HYBRID=1
  -DSTACKCHAN_ALPHA=1 -DLIVE_MAX_FUNCTION_TOOLS=11 "$d/json.o" "$d/panel.o" "$here/bridge.cpp")
clang++ "${common[@]}" "$here/bench.cpp" -o "$d/bench"
"$d/bench" >"$d/vectors"
clang++ "${common[@]}" -DSTACKCHAN_MOON13=1 -include "$here/api.hpp" tests/test_stackchan_alpha.cpp -o "$d/alpha"
"$d/alpha"
node "$here/browser.cjs" "$d"
