"""Audit bilingual category mentions on the same public test set, without running models."""
import argparse
import hashlib
import json
from pathlib import Path
import re

from vlm_bench import summarize, validate_cases

# Count the object class only. Do not treat a drink, brand or its contents as a container.
PATTERNS = {
    47: r'杯|\b(?:cups?|mugs?|glass|glasses|teacups?)\b',
    77: r'手机|智能电话|移动电话|智能机|\b(?:cell\s*|smart\s*|mobile\s*|i)?phones?\b',
    44: r'瓶|\bbottles?\b',
    46: r'酒杯|高脚杯|香槟杯|\b(?:wine\s*glass|goblet|champagne flute|glass of (?:(?:red|white) wine|wine|champagne))\b',
    52: r'香蕉|\bbananas?\b',
    75: r'遥控|\bremotes?\b',
}


def category_of(text):
    if '、' in text:
        return None
    labels = {category for category, regex in PATTERNS.items() if re.search(regex, text, re.I)}
    if 46 in labels:
        labels.discard(47)
    return labels.pop() if len(labels) == 1 else None


def review(paths):
    reference = None
    for path in paths:
        rows = json.loads(path.read_text())['rows']
        validate_cases(rows)
        keys = [(r['category'], r['image_id'], r['sha256']) for r in rows]
        if reference is None:
            reference = keys
            print('Sample fingerprint', hashlib.sha256(json.dumps(keys).encode()).hexdigest())
        if keys != reference:
            raise ValueError(f'Mismatched inputs in {path}')
        for row in rows:
            row['hit'] = category_of(row['answer']) == row['category']
        print(path.name, summarize(rows))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('paths', type=Path, nargs='+')
    review(parser.parse_args().paths)
