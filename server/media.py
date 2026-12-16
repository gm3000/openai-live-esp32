import array
import os
import subprocess
import sys
import tempfile
import wave
from collections import deque
from pathlib import Path

FRAME = 960
SILENCE = bytes(FRAME)
PROMPTS = {
    'probe': '你好，请用中文告诉我二加三等于几？只说答案。',
    'tool': '请调用主机状态工具，查一下当前主机的服务版本号。只说版本。',
    'count': '请从一连续数到三十，不使用任何工具，语速适中。',
    'interrupt': '请慢慢地从一数到三十，每个数字之间停一下。',
}


def synth(text):
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / 'voice.wav'
        subprocess.run(['say', '-v', 'Tingting', '-o', str(path), '--file-format=WAVE',
                        '--data-format=LEI16@24000', text], check=True)
        with wave.open(str(path)) as wav:
            if (wav.getframerate(), wav.getsampwidth(), wav.getnchannels()) != (24000, 2, 1):
                raise RuntimeError('Expected mono 24kHz PCM16')
            audio = wav.readframes(wav.getnframes())
    if not audio or max(array.array('h', audio)) < 200:
        raise RuntimeError('Missing Chinese speech synthesis voice')
    return deque(audio[i:i+FRAME].ljust(FRAME, b'\0') for i in range(0, len(audio), FRAME))


class Audio:
    def __init__(self, mode, captions=False):
        self.mode, self.captions = mode, captions
        self.done = False
        self.capture = deque(maxlen=8)
        self.output = bytearray()
        self.input = bytearray()
        self.stream = None
        self.voice_frames = self.underflows = self.overflows = 0
        self.last_voice = self.barge = self.first = None
        self.prompt_end = None
        self.reply_frames = 0
        self.concealed = 0
        self.arrival = self.previous_interval = None
        self.jitter_ms = 0.0
        self.max_jitter_ms = 0.0
        self.last_tick = None
        self.ready = False
        self.transcripts = {'input': '', 'output': ''}
        self.speech = synth(PROMPTS[mode]) if mode in PROMPTS else deque()
        self.second = synth('停一下，不要数了。请只说蓝色。') if mode == 'interrupt' else None

    def __enter__(self):
        return self

    def start(self):
        if self.mode == 'mic':
            import sounddevice as sd
            self.stream = sd.RawStream(samplerate=24000, blocksize=480, channels=1,
                                       dtype='int16', callback=self.callback)
            self.stream.start()
        if self.mode == 'pipe':
            os.set_blocking(0, False)
            os.set_blocking(1, False)

    def __exit__(self, *_):
        if self.stream:
            self.stream.close()

    def callback(self, data, out, frames, timing, status):
        self.capture.append(bytes(data))
        out[:] = self.consume()

    def consume(self):
        if not self.ready and len(self.output) >= 12*FRAME:
            self.ready = True
        if not self.ready:
            return SILENCE
        if len(self.output) < FRAME:
            self.underflows += 1
            self.ready = False
            return SILENCE
        result = bytes(self.output[:FRAME])
        del self.output[:FRAME]
        return result

    def enqueue(self, data):
        self.output.extend(data)
        if len(self.output) > 50*FRAME:
            del self.output[:(len(self.output)//FRAME-12)*FRAME]
            self.overflows += 1

    def play(self, data, elapsed, concealed=False):
        self.concealed += int(concealed)
        if not concealed:
            if self.arrival is not None:
                deviation = abs((elapsed-self.arrival)*1000 - self.previous_interval)
                self.jitter_ms += (deviation-self.jitter_ms)/16
                self.max_jitter_ms = max(self.max_jitter_ms, self.jitter_ms)
            self.arrival = elapsed
            self.previous_interval = len(data) / 48
        if self.mode in PROMPTS:
            if self.last_tick is None:
                self.last_tick = elapsed
            while elapsed - self.last_tick >= .02:
                self.consume()
                self.last_tick += .02
            self.enqueue(data)
        voiced = not concealed and max(map(abs, array.array('h', data)), default=0) > 250
        if voiced:
            self.last_voice = elapsed
            self.voice_frames += 1
            if self.prompt_end is not None:
                self.reply_frames += 1
            if self.first is None:
                self.first = elapsed
        if self.mode in ('mic', 'pipe'):
            self.enqueue(data)
            if self.mode == 'pipe':
                try:
                    del self.output[:os.write(1, self.output)]
                except BlockingIOError:
                    pass
        return voiced

    def read(self, elapsed):
        if self.mode == 'mic':
            return self.capture.popleft() if self.capture else SILENCE
        if self.mode == 'pipe':
            try:
                data = os.read(0, FRAME*8)
                self.done = not data
                self.input.extend(data)
                if len(self.input) > 8*FRAME:
                    del self.input[:(len(self.input)//FRAME - 4)*FRAME]
            except BlockingIOError:
                pass
            if len(self.input) < FRAME:
                return SILENCE
            result = bytes(self.input[:FRAME])
            del self.input[:FRAME]
            return result
        if elapsed < .6:
            return SILENCE
        if self.second and self.first is not None and elapsed-self.first >= 2:
            self.speech, self.second = self.second, None
            self.barge = elapsed
            self.prompt_end = None
            self.reply_frames = 0
        if self.speech:
            return self.speech.popleft()
        if self.prompt_end is None:
            self.prompt_end = elapsed
        if self.reply_frames and elapsed-self.last_voice > 3 and not self.second:
            self.done = True
        return SILENCE

    def transcript(self, name, delta, elapsed):
        role = name.split('.')[1].split('_')[0]
        self.transcripts[role] = (self.transcripts[role]+delta)[-4096:]
        if self.captions:
            print(round(elapsed, 2), role, repr(delta), file=sys.stderr, flush=True)

    def metrics(self):
        return dict(max_decode_jitter_ms=round(self.max_jitter_ms, 1),
                    reply_frames=self.reply_frames, concealed=self.concealed, voice_frames=self.voice_frames, input_chars=len(self.transcripts['input']),
                    output_chars=len(self.transcripts['output']), barge_s=self.barge,
                    underflows=self.underflows, overflows=self.overflows)
