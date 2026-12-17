"""Summarize StackChan USB logs without printing credentials or transcripts."""
import argparse
import re
from pathlib import Path


def sessions(lines):
    sample = {}
    current = {}
    for line in lines:
        if "LiveVoice: audio tx=" in line:
            sample = {}
        elif "LiveVoice: portable rx_rejected=" not in line and (
            "LiveVoice: playout target_ms=" not in line
            and "LiveVoice: audio detail tx_drop=" not in line
        ):
            if "LiveVoice: session finished" in line:
                if current:
                    yield current
                current = {}
                sample = {}
            continue
        sample.update({k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", line)})
        if "rebuffers" in sample and sample.get("rx") and "seq_gaps" in sample:
            current = sample.copy()
    if current:
        yield current


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", nargs="+", type=Path)
    args = parser.parse_args()
    for path in args.logs:
        with path.open(errors="replace") as lines:
            for index, s in enumerate(sessions(lines), 1):
                gaps = s["seq_gaps"]
                ratio = gaps / (s["rx"] + gaps)
                # Sequence gaps can be repaired by reordering before playout.
                lost = s.get("playout_lost")
                loss = "n/a" if lost is None else f"{lost / (s['rx'] + lost):.1%}"
                print(f"{path.name} #{index} rx={s['rx']} gaps={gaps} "
                      f"gap_share={ratio:.1%} reordered={s['reordered']} "
                      f"playout_lost={s.get('playout_lost', 'n/a')} loss_share={loss} "
                      f"late_drop={s.get('late_drop', 'n/a')} "
                      f"max_gap_ms={s['rx_gap_ms']} rx_drop={s['rx_drop']} "
                      f"rebuffers={s['rebuffers']}")


if __name__ == "__main__":
    main()
