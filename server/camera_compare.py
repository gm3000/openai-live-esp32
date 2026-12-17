"""Local inference subprocess. Only the parent receives the local Qwen answer."""
import json
from pathlib import Path
import sys
import time


def worker():
    from visual_prompts import DEFAULTS
    from vlm_bench import infer, runner
    with runner('2b-instruct', 96, quiet=True):
        def predict(name, raw, prompts=DEFAULTS):
            t = time.monotonic()
            answer = infer('qwen3-vl:2b-instruct', raw, 96, prompts[name], max_tokens=48)['response']
            ms = round((time.monotonic() - t)*1000)
            return {'answer': answer.strip(), 'ms': ms}

        warmup = (Path('samples') / json.loads(Path('samples/cases.json').read_text())[0]['file']).read_bytes()
        predict('Qwen', warmup)
        print('ready', flush=True)
        while True:
            line = sys.stdin.buffer.readline(16384)
            if not line:
                break
            prompts = json.loads(line)
            size = int.from_bytes(sys.stdin.buffer.read(2), 'big')
            if not 0 < size < 19200:
                break
            raw = sys.stdin.buffer.read(size)
            if len(raw) != size:
                break
            print(json.dumps({'Qwen': predict('Qwen', raw, prompts)}), flush=True)
            del raw, prompts, line


if __name__ == '__main__':
    worker()
