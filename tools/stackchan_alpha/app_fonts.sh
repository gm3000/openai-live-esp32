#!/usr/bin/env bash
# Compile from local OFL fonts only. Keep generated C in the private build.
set -euo pipefail
fonts="$(cd "$(dirname "$0")/../../server/mobile/public/fonts" && pwd)"
conv="$HOME/.local/share/stackchan-v01/font/node_modules/.bin/lv_font_conv"
mkdir -p "$1"
cd "$1"
common=(--format lvgl --no-compress --no-prefilter --no-kerning --lv-include lvgl.h)
# The application catalog is dynamic. Both text sizes need the same repertoire.
ranges=0x20-0x7e,0x2000-0x206f,0x3000-0x303f,0x4e00-0x9fff,0xff00-0xffef
"$conv" "${common[@]}" --font "$fonts/happy.ttf" --size 27 --bpp 2 --lv-fallback stackchan_zh \
    -r "$ranges" -o sc_happy.c
"$conv" "${common[@]}" --font "$fonts/happy.ttf" --size 23 --bpp 4 --lv-fallback stackchan_zh \
    -r "$ranges" -o sc_label.c
"$conv" "${common[@]}" --font "$fonts/digits.ttf" --size 44 --bpp 4 --symbols '0123456789:.' -o sc_digits.c
