"""Offline Core ML + MLX FastVLM probe for Apple Silicon. Run from the benchmark directory."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import resource
import statistics
import time

import coremltools as ct
import mlx.core as mx
import mlx.nn as nn
import numpy as np
from PIL import Image, ImageOps
from tokenizers import Tokenizer

from vlm_bench import ROOT, PROMPT, TARGETS, summarize, validate_cases


def elapsed(start):
    return round(1000 * (time.monotonic() - start))


def verify(folder):
    meta = json.loads(Path(str(folder) + '.json').read_text())
    for file in meta['siblings']:
        name = file['rfilename']
        if 'lfs' in file and name.endswith(('.safetensors', '.bin', '.mlmodel', '.json')):
            with (folder / name).open('rb') as src:
                if hashlib.file_digest(src, 'sha256').hexdigest() != file['lfs']['sha256']:
                    raise ValueError('Bad checksum for ' + name)
    return meta['sha']


class FastVLM:
    def __init__(self, folder):
        self.config = json.loads((folder / 'config.json').read_text())
        self.quant = self.config.get('quantization')
        self.tokenizer = Tokenizer.from_file(str(folder / 'tokenizer.json'))
        self.vision = ct.models.MLModel(str(folder / 'fastvithd.mlpackage'))
        self.weights = mx.load(str(folder / 'model.safetensors'))
        mx.eval(self.weights)

    def linear(self, x, key):
        w = self.weights
        if key + '.scales' in w:
            y = mx.quantized_matmul(x, w[key + '.weight'], w[key + '.scales'],
                                    w[key + '.biases'], transpose=True, **self.quant)
        else:
            y = x @ w[key + '.weight'].T
        return y + w[key + '.bias'] if key + '.bias' in w else y

    def embed(self, tokens):
        key = 'language_model.model.embed_tokens.'
        indices = mx.array(tokens)
        rows = self.weights[key + 'weight'][indices]
        if self.quant:
            rows = mx.dequantize(rows, self.weights[key + 'scales'][indices],
                                 self.weights[key + 'biases'][indices], **self.quant)
        return rows[None]

    def decode(self, x, cache):
        cfg = self.config
        dim = cfg['hidden_size'] // cfg['num_attention_heads']
        offset = cache[0][0].shape[2] if cache else 0

        def norm(value, key):
            return mx.fast.rms_norm(value, self.weights[key + '.weight'], cfg['rms_norm_eps'])

        def heads(value, rope=True):
            value = value.reshape(1, value.shape[1], -1, dim).transpose(0, 2, 1, 3)
            if not rope:
                return value
            return mx.fast.rope(value, dim, traditional=False, base=float(cfg['rope_theta']),
                                scale=1., offset=offset)

        for i in range(cfg['num_hidden_layers']):
            layer = f'language_model.model.layers.{i}.'
            attention = layer + 'self_attn.'
            h = norm(x, layer + 'input_layernorm')
            q = heads(self.linear(h, attention + 'q_proj'))
            k = heads(self.linear(h, attention + 'k_proj'))
            v = heads(self.linear(h, attention + 'v_proj'), False)
            if offset:
                k = mx.concatenate([cache[i][0], k], axis=2)
                v = mx.concatenate([cache[i][1], v], axis=2)
                cache[i] = k, v
            else:
                cache.append((k, v))
            a = mx.fast.scaled_dot_product_attention(q, k, v, scale=dim ** -.5,
                                                      mask=None if offset else 'causal')
            x = x + self.linear(a.transpose(0, 2, 1, 3).reshape(x.shape), attention + 'o_proj')
            h = norm(x, layer + 'post_attention_layernorm')
            mlp = layer + 'mlp.'
            gated = nn.silu(self.linear(h, mlp + 'gate_proj')) * self.linear(h, mlp + 'up_proj')
            x = x + self.linear(gated, mlp + 'down_proj')
        h = norm(x[:, -1:], 'language_model.model.norm')
        return mx.argmax(self.linear(h, 'language_model.lm_head')).item()

    def infer(self, raw, prompt, max_tokens=24):
        start = time.monotonic()
        image = ImageOps.fit(Image.open(io.BytesIO(raw)).convert('RGB'), (1024, 1024),
                             method=Image.Resampling.BICUBIC)
        pixels = np.asarray(image, dtype=np.float32).transpose(2, 0, 1)[None] / 255.
        features = self.vision.predict({'images': np.ascontiguousarray(pixels)})['image_features']
        vision_ms = elapsed(start)
        before = '<|im_start|>system\nYou are a helpful assistant.<|im_end|>\n<|im_start|>user\n' + prompt
        after = '<|im_end|>\n<|im_start|>assistant\n'
        prefix = self.embed(self.tokenizer.encode(before).ids)
        suffix = self.embed(self.tokenizer.encode(after).ids)
        h = self.linear(mx.array(features).astype(prefix.dtype), 'multi_modal_projector.linear_0')
        visual = self.linear(nn.gelu(h), 'multi_modal_projector.linear_2')
        x = mx.concatenate([prefix, visual, suffix], axis=1)
        tokens, cache = [], []
        for _ in range(max_tokens):
            token = self.decode(x, cache)
            if not tokens:
                first_ms = elapsed(start)
            if token in (151643, 151645):
                break
            tokens.append(token)
            x = self.embed([token])
        answer = self.tokenizer.decode(tokens).strip()
        return dict(answer=answer, vision_ms=vision_ms, first_ms=first_ms, wall_ms=elapsed(start))


EN_PROMPT = "What is the main object in the center? Answer with a short noun phrase only."
EN_LABELS = {
    47: {'cup', 'mug', 'coffee cup', 'coffee mug', 'tea cup', 'teacup', 'plastic cup', 'paper cup'},
    77: {'phone', 'smartphone', 'cellphone', 'cell phone', 'mobile phone', 'iphone', 'smart phone'},
    44: {'bottle', 'water bottle', 'wine bottle', 'beer bottle', 'plastic bottle', 'glass bottle'},
    46: {'wine glass', 'wineglass', 'goblet', 'champagne flute'},
    52: {'banana', 'bananas', 'bunch of bananas'},
    75: {'remote', 'remote control', 'tv remote', 'tv remote control', 'wii remote'},
}


def english_hit(text, category):
    label = text.lower().strip(' .!').removeprefix('a ').removeprefix('the ')
    return label in EN_LABELS[category]


def main(model, english):
    prompt = EN_PROMPT if english else PROMPT
    suffix = '-en' if english else ''
    cases = json.loads((ROOT / 'cases.json').read_text())
    validate_cases(cases)
    folder = Path('fast') / model
    revision = verify(folder)
    start = time.monotonic()
    runner = FastVLM(folder)
    rows = []
    for index, case in enumerate([cases[-1]] + cases):
        raw = (ROOT / case['file']).read_bytes()
        if hashlib.sha256(raw).hexdigest() != case['sha256']:
            raise ValueError('Changed input')
        if not index:
            buf = io.BytesIO()
            ImageOps.mirror(Image.open(io.BytesIO(raw))).save(buf, 'JPEG', quality=70)
            raw = buf.getvalue()
        result = runner.infer(raw, prompt)
        print(index, case['category'], result, flush=True)
        if not index:
            cold_ms = elapsed(start)
            continue
        category = case['category']
        text = result['answer']
        hit = any(w in text for w in TARGETS[category])
        if category == 47 and ('高脚' in text or '酒杯' in text):
            hit = False
        if english:
            hit = english_hit(text, category)
        rows.append(dict(**case, **result, hit=hit))
    summary = summarize(rows)
    for k in ('vision_ms', 'first_ms'):
        summary[k] = statistics.median(r[k] for r in rows)
    summary.update(cold_ms=cold_ms, mlx_peak_mib=round(mx.get_peak_memory()/2**20),
                   rss_peak_mib=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/2**20))
    print(summary, flush=True)
    report = dict(model=model, revision=revision, prompt=prompt, rows=rows, summary=summary)
    Path(f'results-fast-{model}{suffix}.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('model', choices=['0.5B-fp16', '1.5B-int8', '7B-int4'])
    parser.add_argument('--english', action='store_true')
    main(**vars(parser.parse_args()))
