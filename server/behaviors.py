"""Alpha 8. Fixed vocabulary and local per-call motion scores. No device commands."""

import json
import os
from pathlib import Path
import tempfile
import threading

FILE = Path.home() / ".config/openai-live-esp32/behaviors.json"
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


def declare(tools):
    tool = next(t for t in tools if t.get("name") == "set_expression")
    tool["parameters"]["properties"]["gesture"]["enum"].extend(SCORES)


def defaults():
    return {k: [100, v[1]] for k, v in SCORES.items()}


def validate(settings):
    if type(settings) is not dict or settings.keys() != SCORES.keys():
        raise ValueError("Unknown behavior")
    for key, values in settings.items():
        if (
            type(values) is not list
            or len(values) != 2
            or any(type(i) is not int for i in values)
            or not 60 <= values[0] <= 100
            or not 0 <= values[1] <= 200
        ):
            raise ValueError("Invalid amplitude or delay")
        if (len(SCORES[key][2]) + 1) * (400 + values[1]) + sum(
            f[2] for f in SCORES[key][2]
        ) > 3500:
            raise ValueError("Too long")
    return settings


def read():
    try:
        return validate(json.loads(FILE.read_text()))
    except FileNotFoundError:
        return defaults()


def snapshot():
    return dict(settings=read(), scores=SCORES)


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


def attach(answer):
    # Only this authenticated LAN reply contains the numeric scores.
    doc = json.loads(answer)
    try:
        settings = read()
    except (OSError, ValueError, RecursionError):
        return answer  # fail closed for scores while keeping voice usable
    doc["beats"] = {k: [*settings[k], *v[2]] for k, v in SCORES.items()}
    return json.dumps(doc, separators=(",", ":")).encode()
