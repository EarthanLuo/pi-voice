import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import sherpa_onnx

from backend.asr import (
    HOTWORD_BYTE_BUDGET,
    MAX_NEW_TOKENS,
    MAX_SEGMENT_SECONDS,
    MAX_TOTAL_LEN,
    PAD_SECONDS,
    SAMPLE_RATE,
    Recognizer,
)

FRAME_SECONDS = 20 / 1000
FRAME_SAMPLES_TOLERANCE = int(SAMPLE_RATE * FRAME_SECONDS) * 4


class FakeResult:
    def __init__(self, text):
        self.text = text


class FakeStream:
    def __init__(self):
        self.sample_rate = None
        self.samples = None
        self.options = {}
        self.text = ""

    def accept_waveform(self, sample_rate, samples):
        self.sample_rate = sample_rate
        self.samples = np.array(samples, dtype=np.float32)

    def set_option(self, key, value):
        self.options[key] = value

    @property
    def result(self):
        return FakeResult(self.text)


class FakeEngine:
    def __init__(self, replies=None):
        self._replies = list(replies or [])
        self.streams = []

    def create_stream(self):
        stream = FakeStream()
        self.streams.append(stream)
        return stream

    def decode_stream(self, stream):
        if self._replies:
            stream.text = self._replies.pop(0)
        else:
            stream.text = f"第{len(self.streams)}句"


def make_recognizer(engine):
    with mock.patch("backend.asr._create_engine", return_value=engine):
        return Recognizer()


def tone(seconds, amplitude=0.2, frequency=220.0):
    count = int(round(SAMPLE_RATE * seconds))
    t = np.arange(count, dtype=np.float32) / SAMPLE_RATE
    return (amplitude * np.sin(2 * np.pi * frequency * t)).astype(np.float32)


def silence(seconds):
    return np.zeros(int(round(SAMPLE_RATE * seconds)), dtype=np.float32)


def rms(samples):
    return float(np.sqrt(np.mean(np.square(samples, dtype=np.float64))))


class TranscribeTests(unittest.TestCase):
    def test_silence_and_short_blips_are_not_decoded(self):
        engine = FakeEngine()
        recognizer = make_recognizer(engine)
        noise = (np.random.default_rng(0).standard_normal(SAMPLE_RATE * 3) * 0.001).astype(
            np.float32
        )
        self.assertEqual(recognizer.transcribe(silence(5), []), "")
        self.assertEqual(recognizer.transcribe(noise, ["热词"]), "")
        self.assertEqual(recognizer.transcribe(tone(0.15), []), "")
        self.assertEqual(recognizer.transcribe(np.zeros(0, dtype=np.float32), []), "")
        self.assertEqual(engine.streams, [])

    def test_isolated_click_after_speech_is_not_a_second_sentence(self):
        engine = FakeEngine(["不要提交"])
        audio = np.concatenate([tone(2.0), silence(2.0), tone(0.08)])
        self.assertEqual(make_recognizer(engine).transcribe(audio, []), "不要提交")

    def test_short_sentence_decoded_as_one_segment(self):
        engine = FakeEngine(["不要这样"])
        recognizer = make_recognizer(engine)
        audio = np.concatenate([silence(0.3), tone(2.0), silence(0.15), tone(1.0), silence(0.5)])
        self.assertEqual(recognizer.transcribe(audio, []), "不要这样")
        self.assertEqual(len(engine.streams), 1)
        stream = engine.streams[0]
        self.assertEqual(stream.sample_rate, SAMPLE_RATE)
        self.assertEqual(stream.options, {"language": "Chinese"})
        seconds = stream.samples.size / SAMPLE_RATE
        self.assertGreaterEqual(seconds, 3.0)
        self.assertLessEqual(seconds, 3.15 + 2 * PAD_SECONDS + 2 * FRAME_SECONDS)

    def test_brief_initial_syllable_is_kept_in_a_longer_phrase(self):
        engine = FakeEngine(["不提交"])
        audio = np.concatenate([tone(0.14), silence(0.45), tone(1.0)])
        make_recognizer(engine).transcribe(audio, [])
        self.assertGreater(rms(engine.streams[0].samples[:1600]), 0.02)

    def test_long_audio_is_split_without_overlap_or_dropped_audio(self):
        engine = FakeEngine()
        recognizer = make_recognizer(engine)
        audio = tone(30.0)
        text = recognizer.transcribe(audio, [])
        self.assertGreaterEqual(len(engine.streams), 3)
        durations = [stream.samples.size / SAMPLE_RATE for stream in engine.streams]
        for seconds in durations:
            self.assertLessEqual(seconds, MAX_SEGMENT_SECONDS + 2 * PAD_SECONDS + FRAME_SECONDS)
        total = sum(stream.samples.size for stream in engine.streams)
        self.assertLessEqual(total, audio.size)
        self.assertGreaterEqual(total, audio.size - FRAME_SAMPLES_TOLERANCE)
        for stream in engine.streams:
            self.assertGreater(rms(stream.samples), 0.02)
        expected = "".join(f"第{i}句" for i in range(1, len(engine.streams) + 1))
        self.assertEqual(text, expected)

    def test_long_bursts_split_at_low_energy_points(self):
        engine = FakeEngine()
        recognizer = make_recognizer(engine)
        pieces = [np.concatenate([tone(1.0), silence(0.4)]) for _ in range(15)]
        audio = np.concatenate(pieces)
        recognizer.transcribe(audio, [])
        self.assertGreaterEqual(len(engine.streams), 2)
        total = sum(stream.samples.size for stream in engine.streams)
        for stream in engine.streams:
            seconds = stream.samples.size / SAMPLE_RATE
            self.assertLessEqual(seconds, MAX_SEGMENT_SECONDS + 2 * PAD_SECONDS + FRAME_SECONDS)
            self.assertGreater(rms(stream.samples), 0.01)
        self.assertLessEqual(total, audio.size)

    def test_long_silence_splits_sentences(self):
        engine = FakeEngine(["不要这样", "明天再来"])
        recognizer = make_recognizer(engine)
        audio = np.concatenate([tone(2.0), silence(2.0), tone(2.0)])
        self.assertEqual(recognizer.transcribe(audio, []), "不要这样明天再来")
        self.assertEqual(len(engine.streams), 2)
        for stream in engine.streams:
            self.assertEqual(stream.options["language"], "Chinese")

    def test_ascii_segments_are_joined_with_space(self):
        engine = FakeEngine(["hello", "world"])
        recognizer = make_recognizer(engine)
        audio = np.concatenate([tone(2.0), silence(2.0), tone(2.0)])
        self.assertEqual(recognizer.transcribe(audio, []), "hello world")

    def test_punctuation_only_output_is_skipped(self):
        engine = FakeEngine([" 。", " 你好 "])
        recognizer = make_recognizer(engine)
        audio = np.concatenate([tone(2.0), silence(2.0), tone(2.0)])
        self.assertEqual(recognizer.transcribe(audio, []), "你好")

    def test_hotwords_and_language_set_on_every_segment(self):
        engine = FakeEngine(["甲", "乙"])
        recognizer = make_recognizer(engine)
        audio = np.concatenate([tone(2.0), silence(2.0), tone(2.0)])
        recognizer.transcribe(audio, ["退订", " 发票 ", "", "开发票"])
        self.assertEqual(len(engine.streams), 2)
        for stream in engine.streams:
            self.assertEqual(stream.options["language"], "Chinese")
            self.assertEqual(stream.options["hotwords"], "退订,发票,开发票")

    def test_empty_hotwords_does_not_set_option(self):
        engine = FakeEngine(["你好"])
        recognizer = make_recognizer(engine)
        recognizer.transcribe(tone(2.0), [])
        self.assertEqual(len(engine.streams), 1)
        self.assertNotIn("hotwords", engine.streams[0].options)

    def test_hotwords_are_capped_within_budget(self):
        engine = FakeEngine(["结果"])
        recognizer = make_recognizer(engine)
        words = [f"热词{i:02d}套餐" for i in range(20)]
        recognizer.transcribe(tone(2.0), words)
        joined = engine.streams[0].options["hotwords"]
        self.assertLessEqual(len(joined.encode()), HOTWORD_BYTE_BUDGET)
        self.assertTrue(joined.startswith(words[0]))
        self.assertLess(len(joined.split(",")), len(words))


class ConstructionTests(unittest.TestCase):
    def test_constructor_wires_absolute_paths_and_engine_options(self):
        fake_engine = object()
        with mock.patch.object(
            sherpa_onnx.OfflineRecognizer, "from_qwen3_asr", return_value=fake_engine
        ) as factory:
            Recognizer()
        factory.assert_called_once()
        kwargs = factory.call_args.kwargs
        for key in ("conv_frontend", "encoder", "decoder", "tokenizer"):
            path = Path(kwargs[key])
            self.assertTrue(path.is_absolute(), key)
        self.assertTrue(kwargs["conv_frontend"].endswith("conv_frontend.onnx"))
        self.assertTrue(kwargs["encoder"].endswith("encoder.int8.onnx"))
        self.assertTrue(kwargs["decoder"].endswith("decoder.int8.onnx"))
        self.assertTrue(kwargs["tokenizer"].endswith("tokenizer"))
        self.assertEqual(kwargs["num_threads"], 4)
        self.assertEqual(kwargs["provider"], "cpu")
        self.assertEqual(kwargs["max_total_len"], MAX_TOTAL_LEN)
        self.assertEqual(kwargs["max_new_tokens"], MAX_NEW_TOKENS)


if __name__ == "__main__":
    unittest.main()
