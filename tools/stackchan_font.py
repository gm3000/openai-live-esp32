"""Generate a 20px LVGL caption font in the private build cache."""
import hashlib
import subprocess
import sys
from pathlib import Path

root = Path(sys.argv[1])
modules = root / "node_modules"
font = modules / "@expo-google-fonts/noto-sans-sc/400Regular/NotoSansSC_400Regular.ttf"
output = root / "stackchan_zh.c"
if output.exists() and output.stat().st_mtime > Path(__file__).stat().st_mtime:
    sys.exit(0)
if not font.exists():
    subprocess.run(["npm", "install", "--ignore-scripts", "--no-fund", "--no-audit",
                    "lv_font_conv@1.5.3", "@expo-google-fonts/noto-sans-sc@0.4.4"],
                   cwd=root, check=True)
if hashlib.sha256(font.read_bytes()).hexdigest() != "d45f67f0a7c0ca3f256950777ce6a61cc7ce5f9696d02900cbbaac25f8aa7d16":
    sys.exit("Unexpected Noto Sans SC font")
chars = "".join(bytes([a, b]).decode("gb2312", errors="ignore")
                for a in range(0xb0, 0xf8) for b in range(0xa1, 0xff))
chars += "，。！？、；：（）【】《》“”‘’—…·％～￥：〇"
tmp = root / "pending.c"
subprocess.run([modules / ".bin/lv_font_conv", "--no-compress", "--no-prefilter",
                "--no-kerning", "--bpp", "2", "--size", "20", "--font", font,
                "-r", "0x20-0x7e", "--symbols", "".join(sorted(set(chars))),
                "--format", "lvgl", "--lv-include", "lvgl.h",
                "--lv-font-name", "stackchan_zh", "-o", tmp], check=True)
tmp.replace(output)
