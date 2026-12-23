"""Read only numeric Alpha 10 DualMic diagnostics. No PCM input."""
import re
import statistics as stats
import sys
from pathlib import Path

LINE = re.compile(r"DualMic ms=(\d+) phase=(\d+) rms=(\d+),(\d+) clip=(\d+),(\d+) "
                  r"same=(\d+) valid=(\d+) corr=(-?\d+) lag=(-?\d+) us=(\d+),(\d+)")
NAMES = ("quiet", "center", "user_left", "user_right")
START = (0, 3000, 9000, 16000)


def summarize(text):
    run = text.rpartition("DualMic begin")[2]
    if "DualMic begin" not in text or "DualMic end" not in run:
        return "No complete test yet"
    body, _, end = run.partition("DualMic end")
    result = [end.splitlines()[0].strip()]
    pairs = {}
    for line in body.splitlines():
        m = LINE.search(line)
        if m:
            code = re.search(r"pair=(0[123])", line)
            pairs.setdefault(code[1] if code else "01", []).append(tuple(map(int, m.groups())))
    for key, rows in sorted(pairs.items()):
        result.append("pair=" + key)
        result.extend(pair_stats(rows))
    phat = [tuple(map(int, m)) for m in re.findall(
        r"DualMic PHAT ms=(\d+) phase=(\d+) valid=(\d+) lag=(-?\d+) us=(\d+),(\d+)", body)]
    if phat:
        result.append("GCC-PHAT mean_us=%.0f max_us=%d" %
                      (stats.mean(r[4] for r in phat), max(r[5] for r in phat)))
        for phase, name in enumerate(NAMES):
            delays = [r[3]/1000 for r in phat
                      if r[1] == phase and r[0] >= START[phase]+1500 and r[2] >= 6]
            if delays:
                med = stats.median(delays)
                mad = stats.median(abs(x-med) for x in delays)
                result.append(f"{name} lag={med:.3f} MAD={mad:.3f} n={len(delays)}")
            else:
                result.append(name+" insufficient data")
        status = re.search(r"calibrated=[01] windows=\d+ bias=-?\d+(?: kept=\d+)?", body)
        if status:
            result.append(status[0])
    return "\n".join(result)


def pair_stats(rows):
    result = []
    result.append("windows=%d mean_us=%.0f max_us=%d" %
                  (len(rows), stats.mean(r[10] for r in rows), max(r[11] for r in rows)))
    for phase, name in enumerate(NAMES):
        # Discard the first 1.5 s of each stage (movement, gain settling).
        group = [r for r in rows if r[1] == phase and r[0] >= START[phase] + 1500]
        if not group:
            result.append(name + " insufficient data")
            continue
        lags = [r[9]/1000 for r in group if r[7] >= 6]
        line = ("%s rms=%.1f/%.1f clip=%d/%d equal=%.1f%% valid=%d/%d" %
                (name, *(stats.median(r[i] for r in group) for i in (2, 3)),
                 *(sum(r[i] for r in group) for i in (4, 5)),
                 stats.mean(r[6] for r in group)/120, sum(r[7] for r in group), 25*len(group)))
        if lags:
            med = stats.median(lags)
            mad = stats.median(abs(x-med) for x in lags)
            line += " lag=%.3f samples MAD=%.3f n=%d" % (med, mad, len(lags))
        result.append(line)
    return result


if __name__ == "__main__":
    print(summarize(Path(sys.argv[1]).read_text(errors="replace")))
