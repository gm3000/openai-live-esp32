#!/usr/bin/env bash
# Compile from local OFL fonts only. Keep generated C in the private build.
set -euo pipefail
fonts="$(cd "$(dirname "$0")/../../server/mobile/public/fonts" && pwd)"
conv="$HOME/.local/share/stackchan-v01/font/node_modules/.bin/lv_font_conv"
mkdir -p "$1"
cd "$1"
common=(--format lvgl --no-compress --no-prefilter --no-kerning --lv-include lvgl.h)
"$conv" "${common[@]}" --font "$fonts/happy.ttf" --size 27 --bpp 2 --lv-fallback stackchan_zh \
    -r 0x20-0x7e,0x2000-0x206f,0x3000-0x303f,0x4e00-0x9fff,0xff00-0xffef -o sc_happy.c
"$conv" "${common[@]}" --font "$fonts/happy.ttf" --size 23 --bpp 4 --lv-fallback stackchan_zh \
    -r 0x20-0x7e --symbols '应用返回动作开关开始挂断跟随眼神追踪不可用未接通已静音重试计时秒表倒购物待办口算喝水更多停止暂停继续取消再来刷新上一项下完成撤销关闭分选择本次用时第题答对了得分正在已再接再厉' -o sc_label.c
"$conv" "${common[@]}" --font "$fonts/digits.ttf" --size 44 --bpp 4 --symbols '0123456789:.' -o sc_digits.c
