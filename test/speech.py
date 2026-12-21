import wave
from pathlib import Path
from time import sleep

import numpy as np


def sample(name='speech.wav'):
    with wave.open(str(Path(__file__).parents[1] / 'outputs' / name)) as audio:
        assert (audio.getframerate(), audio.getnchannels(), audio.getsampwidth()) == (16000, 1, 2)
        return np.frombuffer(audio.readframes(audio.getnframes()), dtype='<i2').astype('float32') / 32768


class Replay:
    def start(self):
        self.audio = sample()
        self.pos = 0

    def read(self, frames):
        sleep(0.02)
        data = self.audio[self.pos:self.pos + frames]
        self.pos += frames
        return np.pad(data, (0, frames - data.size)).reshape(-1, 1), False

    def stop(self):
        pass

    def close(self):
        pass


if __name__ == '__main__':
    from backend.asr import Recognizer
    from backend.terms import correct_terms

    engine = Recognizer()
    for hotwords in ([], ['Pi', '插件', '语音输入']):
        result = engine.transcribe(sample(), hotwords)
        print(hotwords, result)
        for term in ('不要提交代码', '插件', '语音输入'):
            if term not in result:
                raise SystemExit(f'缺少 {term}')

    words = ['Pi', 'Subagent', 'GitHub', 'TypeScript', 'Python']
    raw = engine.transcribe(sample('terms.wav'), words)
    corrected = correct_terms(raw, words)
    print(f'{raw} => {corrected}')
    if not all(term in corrected for term in ('Pi', '扩展', '不要改配置')):
        raise SystemExit('术语或否定词不符合预期')
