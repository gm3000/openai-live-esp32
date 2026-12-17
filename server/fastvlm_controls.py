"""Synthetic negative controls. No camera input and no saving generated images."""
import argparse
import io
import json
from pathlib import Path

import numpy as np
from PIL import Image

from fastvlm_bench import FastVLM, EN_PROMPT, PROMPT, verify


def controls():
    for gray in [0, 127, 255]:
        yield str(gray), Image.new('L', (320, 240), gray)
    gradient = np.tile(np.linspace(64, 192, 320, dtype=np.uint8), (240, 1))
    yield 'gradient', Image.fromarray(gradient)
    noise = np.random.default_rng(42).integers(96, 160, (240, 320), dtype=np.uint8)
    yield 'noise', Image.fromarray(noise)


def main(model):
    folder = Path('fast') / model
    verify(folder)
    runner = FastVLM(folder)
    rows = []
    for kind, image in controls():
        buf = io.BytesIO()
        image.save(buf, 'JPEG', quality=70)
        for lang, prompt in [('zh', PROMPT), ('en', EN_PROMPT),
                             ('guard', EN_PROMPT + ' If there is no clear object, answer unknown.')]:
            answer = runner.infer(buf.getvalue(), prompt)['answer']
            rows.append(dict(kind=kind, lang=lang, answer=answer))
            print(kind, lang, answer[:80], flush=True)
    Path(f'controls-{model}.json').write_text(json.dumps(rows, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('model', choices=['0.5B-fp16', '1.5B-int8', '7B-int4'])
    main(parser.parse_args().model)
