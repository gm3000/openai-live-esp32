#!/usr/bin/env bash
set -euo pipefail
umask 077
export MOON_HOME="${MOON_HOME:-$HOME/.local/share/stackchan-alpha/moon13}"
export PATH="$MOON_HOME/bin:$PATH"
mkdir -p "${1:?supply an output directory}"
d=$(cd "$1" && pwd)
cd "$(dirname "$0")"
moon version --all
api="panel_ms:sc_panel_ms,seconds:sc_seconds,math:sc_math,compare:sc_compare,points:sc_points,second:sc_second,strength:sc_strength,state:sc_state,beat:sc_beat,cue:sc_cue"
for t in native js; do
  lib="$MOON_HOME/lib/core/_build/$t/release/bundle"
  src=(panel.mbt)
  options=(-exported_functions "$api" -js-format esm -o "$d/panel.mjs")
  if [[ $t == native ]]; then
    src+=(bridge.mbt)
    options=(-exported_functions "$api",probe:sc_probe -o "$d/panel.c")
  fi
  moonc build-package "${src[@]}" -std-path "$lib" -pkg sc -target "$t" -o "$d/$t.core"
  moonc link-core "$d/$t.core" -main sc -target "$t" "${options[@]}"
done
