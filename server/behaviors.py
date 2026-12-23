"""Alpha 9. Fixed vocabulary and local per-call motion scores. No device commands."""

import json
import os
from pathlib import Path
import tempfile
import threading

FILE = Path.home() / ".config/openai-live-esp32/behaviors-v9.json"
LOCK = threading.Lock()
# Relative encoder counts (3.2/degree), hold milliseconds. Device adds return.
SCORES = {
    "bounce": ("开心 · 连点两次", 0, [[0, -14, 0], [0, 6, 0], [0, -11, 0], [0, 6, 0]]),
    "cheer": ("兴奋 · 抬头轻摆", 0, [[0, 20, 40], [24, 12, 0], [-20, 8, 0]]),
    "puzzle": ("疑惑 · 侧转回看", 90, [[30, 5, 220], [13, 12, 70]]),
    "muse": ("思考 · 斜上方", 110, [[-26, 20, 320]]),
    "shy": ("害羞 · 转头低下", 100, [[-17, 0, 0], [-24, -13, 240]]),
    "droop": ("失落 · 缓慢低头", 180, [[0, -15, 400]]),
    "wow": ("惊讶 · 抬头定格", 0, [[0, 25, 180]]),
    "peek_l": ("俏皮 · 向左探看", 10, [[34, 4, 40], [10, 14, 0]]),
    "peek_r": ("俏皮 · 向右探看", 10, [[-34, 4, 40], [-10, 14, 0]]),
    "sway": ("开心 · 左右轻摆", 50, [[22, 9, 0], [-22, 9, 0]]),
}


LEGACY = tuple(SCORES)


def community():
    """Convert selected MIT Stackchan_dance positions, never speed/turn commands."""
    motions = json.loads((Path(__file__).parent / "community/motion.json").read_text())["Motion"]
    # key, label, source, slice, horizontal scale, pitch origin, pitch scale
    specs = [
        ("arc_l", "左侧 · 环弧", "infinite_loop", 1, 4, .56, 65, .52),
        ("arc_r", "右侧 · 环弧", "reverse_infinite_loop", 1, 4, .56, 65, .52),
        ("vee", "轻快 · 双挑", "v", 1, 4, .48, 80, .6),
        ("inv_v", "律动 · 倒 V", "reverse_v", 1, 4, .48, 65, .6),
        ("soft_no", "委婉 · 轻摇", "shakehead_20", 1, 4, .85, 80, .6),
        ("firm_no", "坚定 · 摇头", "shakehead_30", 1, 4, .95, 75, .6),
        ("nod_l", "左顾 · 点头", "left_nod", 0, 3, .52, 53, .72),
        ("nod_r", "右顾 · 点头", "right_nod", 0, 3, .52, 53, .72),
        ("salute", "开场 · 致意", "intro_short", 0, 2, .5, 65, .65),
    ]
    return {
        key: (label, 50, [[round(p["x"] * sx), round((center - p["y"]) * sy), 0]
                          for p in motions[src][a:b]])
        for key, label, src, a, b, sx, center, sy in specs
    }


IMPORTED = community()
SCORES.update(IMPORTED)
SCORES.update({
    "hello": ("见面 · 招呼", 40, [[-15, 9, 60], [12, 14, 40], [0, -9, 0]]),
    "giggle": ("偷笑 · 轻颤", 0, [[-12, -8, 0], [8, 6, 0], [-6, -7, 0]]),
    "agree": ("赞同 · 慢点", 120, [[0, -13, 120], [0, 5, 60]]),
    "listen": ("关切 · 侧听", 140, [[18, 4, 340]]),
    "wonder": ("好奇 · 探望", 60, [[-16, 5, 0], [-25, 19, 210]]),
    "relief": ("释然 · 轻叹", 130, [[6, 14, 170], [-4, -9, 150]]),
    "scan": ("张望 · 环顾", 60, [[20, 8, 80], [0, 14, 0], [-20, 8, 80]]),
})


def declare(tools, *, modern=True):
    if modern:
        next(t for t in tools if t.get("name") == "look_at").pop("description", None)
    tool = next(t for t in tools if t.get("name") == "set_expression")
    tool["parameters"]["properties"]["gesture"]["enum"].extend(SCORES if modern else LEGACY)


def defaults():
    return {k: [100, v[1]] for k, v in SCORES.items()}


def frames(key, values):
    return values[2:] or SCORES[key][2]


def duration(points, delay):
    x = y = total = 0
    for a, b, hold in [*points, [0, 0, 0]]:
        d = max(abs(a-x), abs(b-y))
        # Upper bound after rounding scaled positions to integer servo counts.
        d += int(d > 0)
        total += max(400, (d * 175 + 11) // 12) + delay + hold
        x, y = a, b
    return total


def validate(settings):
    if type(settings) is not dict or settings.keys() != SCORES.keys():
        raise ValueError("Unknown behavior")
    for key, v in settings.items():
        if (type(v) is not list or not 2 <= len(v) <= 6 or
                any(type(i) is not int for i in v[:2]) or
                not 60 <= v[0] <= 100 or not 0 <= v[1] <= 200):
            raise ValueError("Invalid amplitude or delay")
        points = frames(key, v)
        for p in points:
            if (type(p) is not list or len(p) != 3 or any(type(i) is not int for i in p)
                    or not -36 <= p[0] <= 36 or not -16 <= p[1] <= 26
                    or not 0 <= p[2] <= 400 or not any(p[:2])):
                raise ValueError("Invalid keyframe")
        if duration(points, v[1]) > 3500:
            raise ValueError("Too long")
    return settings


def read():
    try:
        source = FILE if FILE.exists() else FILE.with_name("behaviors.json")
        data = json.loads(source.read_text())
        if type(data) is dict and set(data) == set(LEGACY):
            data = {**defaults(), **data}
        return validate(data)
    except FileNotFoundError:
        return defaults()


def snapshot():
    return dict(settings=read(), scores=SCORES, imported=list(IMPORTED))


def save(request):
    if type(request) is not dict or set(request) != {"before", "settings"}:
        raise ValueError("Invalid request")
    data = validate(request["settings"])
    with LOCK:
        if validate(request["before"]) != read():
            return None
        FILE.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
        with tempfile.NamedTemporaryFile("w", dir=FILE.parent, delete=False) as f:
            json.dump(data, f)
        os.replace(f.name, FILE)
        return snapshot()


def attach(answer, *, modern=True):
    # Only this authenticated LAN reply contains the numeric scores.
    doc = json.loads(answer)
    try:
        settings = read()
    except (OSError, ValueError, RecursionError):
        return answer  # fail closed for scores while keeping voice usable
    doc["beats"] = {k: [*settings[k][:2], *frames(k, settings[k])]
                    for k in (SCORES if modern else LEGACY)}
    return json.dumps(doc, separators=(",", ":")).encode()
