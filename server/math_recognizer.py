"""Offline Mandarin answers. The model never sees a question or its expected answer."""
from pathlib import Path
import re
import socket
import struct
import sys
import unicodedata

DIGITS = "零一二三四五六七八九"
VALUES = {s: i for i, s in enumerate(DIGITS)}
VALUES.update({str(i): i for i in range(10)})
VALUES.update(两=2, 〇=0)
MODEL = 'sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17'
MAX_ANSWER = 200  # 100 + 100. The control bytes remain outside the answer range.
READY = b'\xfe'
UNCLEAR = b'\xff'


def _quantity(text):
    text = text.strip('。.,!、')
    for prefix in ('我觉得是', '应该是', '答案是', '我算的是', '等于', '是'):
        if text.startswith(prefix):
            text = text[len(prefix):]
            break
    if text in VALUES:
        return VALUES[text]
    if re.fullmatch(r'[1-9][0-9]{1,2}', text):
        value = int(text)
        return value if value <= MAX_ANSWER else None
    if text in ('二百', '两百'):
        return 200
    if text == '一百':
        return 100
    if text.startswith('一百'):
        # Require the place marker so a clipped 一百一 is not guessed.
        hit = re.fullmatch(r'一百[零〇]([一二三四五六七八九])', text)
        if hit:
            return 100 + VALUES[hit[1]]
        hit = re.fullmatch(r'一百([一二三四五六七八九])十([一二三四五六七八九]?)', text)
        if hit:
            return 100 + 10 * VALUES[hit[1]] + VALUES.get(hit[2], 0)
        return None
    hit = re.fullmatch(r'([一二三四五六七八九]?)十([一二三四五六七八九]?)', text)
    if hit:
        return 10 * VALUES.get(hit[1], 1) + VALUES.get(hit[2], 0)
    return None


def number(text):
    """Accept one number or an explicit self-correction, never the last number of free speech."""
    text = unicodedata.normalize('NFKC', text)
    if re.search(r'[0-9]\s+[0-9]', text):
        return None
    text = ''.join(text.split()).strip('。.,!、')
    parts = re.split(r'我说错了|说错了|不对|改成|改为', text)
    if len(parts) == 2 and (not parts[0] or _quantity(parts[0]) is not None):
        return _quantity(parts[1])
    if text.startswith('不是'):
        left, sep, right = text[2:].partition('是')
        if sep and _quantity(left) is not None:
            return _quantity(right)
    return _quantity(text)


def encode_result(value):
    if value is None:
        return UNCLEAR
    if not 0 <= value <= MAX_ANSWER:
        raise ValueError('invalid answer')
    return bytes([value])


class Mandarin:
    def __init__(self, directory):
        import kaldi_native_fbank as knf
        import numpy as np
        import onnxruntime as ort

        self.knf = knf
        self.np = np
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        options.add_session_config_entry('session.intra_op.allow_spinning', '0')
        self.session = ort.InferenceSession(str(directory/'model.int8.onnx'), options,
                                            providers=['CPUExecutionProvider'])
        meta = self.session.get_modelmeta().custom_metadata_map
        self.mean = np.fromstring(meta['neg_mean'], sep=',', dtype=np.float32)
        self.scale = np.fromstring(meta['inv_stddev'], sep=',', dtype=np.float32)
        self.width = int(meta['lfr_window_size'])
        self.shift = int(meta['lfr_window_shift'])
        self.lang = np.array([meta['lang_zh']], dtype=np.int32)
        self.norm = np.array([meta['without_itn']], dtype=np.int32)
        self.opts = knf.FbankOptions()
        self.opts.frame_opts.dither = 0
        self.opts.frame_opts.window_type = 'hamming'
        self.opts.mel_opts.num_bins = 80
        self.tokens = {}
        for line in (directory/'tokens.txt').read_text().splitlines():
            token, index = line.rsplit(' ', 1)
            self.tokens[int(index)] = token
        self.indices = [i for i, t in self.tokens.items() if len(t) == 1 and t in DIGITS + "两十"]

    def logits(self, samples):
        np = self.np
        bank = self.knf.OnlineFbank(self.opts)
        bank.accept_waveform(16000, samples.astype(np.float32).tolist())
        features = np.stack([bank.get_frame(i) for i in range(bank.num_frames_ready)])
        indices = np.arange(0, len(features), self.shift)[:, None] + np.arange(self.width) - self.width//2
        x = features[indices.clip(0, len(features)-1)].reshape(1, len(indices), -1)
        x = (x + self.mean) * self.scale
        values = self.session.run(None, dict(x=x, x_length=np.array([x.shape[1]], np.int32),
                                             language=self.lang, text_norm=self.norm))[0][0]
        # SenseVoice places language, emotion, sound event and normalization before text.
        return values[4:]


    def decode(self, logits, retry=None):
        # CTC collapse, preserving a repeated digit separated by a blank. It is
        # ambiguous in this exercise and must never advance two questions.
        np = self.np
        best = logits.argmax(axis=1)
        peaks = [j for j, token in enumerate(best) if token and (not j or best[j-1] != token)]
        words = ''.join(self.tokens[best[j]] for j in peaks)
        value = number(words)
        if value is not None:
            return value
        # Only recover close single-digit homophones, never infer a missing tens syllable.
        if len(peaks) != 1 or words in ('十', '零零'):
            return None
        row = logits[peaks[0]]
        candidates = row[self.indices]
        first, second = np.argsort(candidates)[-2:][::-1]
        choice = self.tokens[self.indices[first]]
        if (words in ('是', '就', '酒', '衣', '灵', '林', '吧', '期') and
                choice in VALUES and row.max()-candidates[first] <= 2.5 and
                candidates[first]-candidates[second] >= 3.5):
            return VALUES[choice]
        # Require a literal digit on a second pass with different context.
        # Never map filler words such as 嗯 directly to a number.
        if (retry is not None and choice in VALUES and row.max()-candidates[first] <= 5
                and candidates[first]-candidates[second] >= 2):
            for samples in retry():
                other = self.logits(samples).argmax(axis=1)
                text = ''.join(self.tokens[v] for j, v in enumerate(other)
                               if v and (not j or v != other[j-1]))
                if number(text) == VALUES[choice]:
                    return VALUES[choice]
        return None

    def recognize(self, pcm):
        np = self.np
        data = np.frombuffer(pcm, dtype='<i2')
        if len(data) < 1600 or len(data) > 38400:
            return None
        frames = data[:len(data)//160*160].astype(np.float32).reshape(-1, 160)
        level = np.sqrt(np.mean(frames**2, axis=1))
        active = np.flatnonzero(level > max(100, level.max()*.045))
        if len(active) < 5:
            return None
        cut = data[max(0, (active[0]-9)*160):(active[-1]+6)*160]
        primary = np.pad(cut, (800, 1600))

        def retry():
            yield cut
            # A longer trailing pause helps some clipped vowels (notably 五).
            # Still require a literal match to the original acoustic candidate.
            yield np.pad(cut, (1600, 4800))
            yield np.interp(np.arange(0, len(primary), 1.12), np.arange(len(primary)), primary)
            yield np.interp(np.arange(0, len(primary), .91), np.arange(len(primary)), primary)

        return self.decode(self.logits(primary), retry)


def run(fd):
    with socket.socket(fileno=fd) as stream:
        stream.settimeout(150)
        with stream.makefile('rb') as source:
            model = Mandarin(Path(__file__).resolve().parent/'math17'/MODEL)
            # Warm inference before accepting the first utterance.
            model.logits(model.np.zeros(8000, dtype=model.np.int16))
            while True:
                try:
                    header = source.read(4)
                except TimeoutError:
                    break
                if not header:
                    break
                size, = struct.unpack('!I', header)
                if size > 76800:
                    break
                if size == 0:
                    stream.sendall(READY)
                    continue
                value = model.recognize(source.read(size))
                stream.sendall(encode_result(value))


if __name__ == '__main__':
    run(int(sys.argv[1]))
