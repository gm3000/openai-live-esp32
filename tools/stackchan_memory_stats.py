"""Summarize StackChan session memory in bytes without emitting chat content."""
import argparse
import re
from pathlib import Path


def sessions(lines):
    current = None
    for line in lines:
        if "LiveVoice: resources phase=before " in line:
            if current:
                yield current
            current = {"samples": 0}
        if current is None:
            continue
        if "LiveVoice: resources phase=" in line:
            data = dict(re.findall(r"(\w+)=(\d+)", line))
            for phase in ("before", "after"):
                if f"phase={phase} " in line:
                    for key in ("internal", "largest"):
                        if key in data:
                            current[f"{phase}_{key}"] = int(data[key])
            if "phase=after " in line:
                yield current
                current = None
        elif "StackMemory: internal=" in line:
            data = dict(re.findall(r"(\w+)=(\d+)", line))
            if all(k in data for k in ("internal", "largest", "dma_largest", "psram", "min")):
                current["samples"] += 1
                for key in ("internal", "largest", "dma_largest", "psram"):
                    field = f"low_{key}"
                    value = int(data[key])
                    current[field] = min(value, current.get(field, value))
                current["boot_min"] = int(data["min"])
        elif "LiveVoice: playout target_ms=" in line:
            match = re.search(r"rebuffers=(\d+)", line)
            if match:
                current["last_rebuffers"] = int(match[1])
    if current:
        yield current


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    with parser.parse_args().log.open(errors="replace") as lines:
        for index, stats in enumerate(sessions(lines), 1):
            print(f"#{index}", *(f"{k}={v}" for k, v in stats.items()))
