from pathlib import Path
from time import perf_counter

import numpy as np

SAMPLE_RATE = 16000
MODEL_DIR = (
    Path(__file__).resolve().parent.parent
    / "models"
    / "sherpa-onnx-qwen3-asr-0.6B-int8-2026-03-25"
)

MAX_TOTAL_LEN = 512
MAX_NEW_TOKENS = 224
MAX_SEGMENT_SECONDS = 14.0
SEARCH_BACK_SECONDS = 3.0
MERGE_GAP_SECONDS = 0.3
SPLIT_GAP_SECONDS = 0.8
MIN_SPEECH_SECONDS = 0.2
PAD_SECONDS = 0.15
ENERGY_FLOOR = 0.005
HOTWORD_BYTE_BUDGET = 72

FRAME_SAMPLES = 320
FRAME_SECONDS = FRAME_SAMPLES / SAMPLE_RATE
MAX_SEGMENT_FRAMES = int(round(MAX_SEGMENT_SECONDS / FRAME_SECONDS))
SEARCH_BACK_FRAMES = int(round(SEARCH_BACK_SECONDS / FRAME_SECONDS))
MERGE_GAP_FRAMES = int(round(MERGE_GAP_SECONDS / FRAME_SECONDS))
SPLIT_GAP_FRAMES = int(round(SPLIT_GAP_SECONDS / FRAME_SECONDS))
MIN_SPEECH_FRAMES = int(round(MIN_SPEECH_SECONDS / FRAME_SECONDS))
PAD_FRAMES = int(round(PAD_SECONDS / FRAME_SECONDS))


def _create_engine():
    import sherpa_onnx

    return sherpa_onnx.OfflineRecognizer.from_qwen3_asr(
        conv_frontend=str(MODEL_DIR / "conv_frontend.onnx"),
        encoder=str(MODEL_DIR / "encoder.int8.onnx"),
        decoder=str(MODEL_DIR / "decoder.int8.onnx"),
        tokenizer=str(MODEL_DIR / "tokenizer"),
        num_threads=4,
        provider="cpu",
        max_total_len=MAX_TOTAL_LEN,
        max_new_tokens=MAX_NEW_TOKENS,
    )


def _speech_intervals(samples):
    n_frames = samples.size // FRAME_SAMPLES
    if n_frames == 0:
        return [], np.zeros(0)
    frames = samples[: n_frames * FRAME_SAMPLES].reshape(n_frames, FRAME_SAMPLES)
    rms = np.sqrt(np.mean(frames * frames, axis=1, dtype=np.float64))
    peak = float(rms.max())
    if peak < ENERGY_FLOOR:
        return [], rms
    noise = float(np.percentile(rms, 5))
    threshold = max(ENERGY_FLOOR, min(noise * 3.0, peak * 0.15))
    active = rms > threshold

    runs = []
    start = None
    for index, flag in enumerate(active):
        if flag and start is None:
            start = index
        elif not flag and start is not None:
            runs.append((start, index))
            start = None
    if start is not None:
        runs.append((start, n_frames))

    merged = []
    for start, end in runs:
        if merged and start - merged[-1][1] <= MERGE_GAP_FRAMES:
            merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))

    if int(active.sum()) < MIN_SPEECH_FRAMES:
        return [], rms
    return merged, rms


def _cut_long_intervals(intervals, rms):
    pieces = []
    for start, end in intervals:
        while end - start > MAX_SEGMENT_FRAMES:
            hi = start + MAX_SEGMENT_FRAMES
            lo = hi - SEARCH_BACK_FRAMES
            hi = min(hi, end - MIN_SPEECH_FRAMES)
            cut = lo + int(np.argmin(rms[lo:hi]))
            pieces.append((start, cut))
            start = cut
        pieces.append((start, end))
    return pieces


def _group_pieces(pieces):
    groups = []
    for start, end in pieces:
        if groups:
            prev_start, prev_end = groups[-1]
            if (
                start - prev_end < SPLIT_GAP_FRAMES
                and end - prev_start <= MAX_SEGMENT_FRAMES
            ):
                groups[-1] = (prev_start, end)
                continue
        groups.append((start, end))
    return groups


def _split_samples(samples):
    intervals, rms = _speech_intervals(samples)
    if not intervals:
        return []
    groups = _group_pieces(_cut_long_intervals(intervals, rms))
    total_frames = samples.size // FRAME_SAMPLES
    bounds = []
    for index, (start, end) in enumerate(groups):
        if end - start < MIN_SPEECH_FRAMES:
            continue
        left_limit = 0 if index == 0 else (groups[index - 1][1] + start) // 2
        right_limit = (
            total_frames
            if index == len(groups) - 1
            else (end + groups[index + 1][0]) // 2
        )
        pad_start = max(0, left_limit, start - PAD_FRAMES)
        pad_end = min(total_frames, right_limit, end + PAD_FRAMES)
        if pad_end > pad_start:
            bounds.append((pad_start * FRAME_SAMPLES, pad_end * FRAME_SAMPLES))
    return bounds


def _hotword_text(hotwords):
    kept = []
    used = 0
    for word in hotwords:
        word = word.strip()
        if not word:
            continue
        cost = len(word.encode('utf-8')) + (1 if kept else 0)
        if used + cost > HOTWORD_BYTE_BUDGET:
            continue
        kept.append(word)
        used += cost
    return ",".join(kept)


def _join_text(parts):
    text = ""
    for part in parts:
        if not text:
            text = part
            continue
        if (
            text[-1].isascii()
            and text[-1].isalnum()
            and part[0].isascii()
            and part[0].isalnum()
        ):
            text += " "
        text += part
    return text


class Recognizer:
    """Offline CPU Mandarin recognizer. `transcribe` decodes in-memory audio without I/O."""

    def __init__(self):
        self._engine = _create_engine()

    def transcribe(self, samples, hotwords, *, marks=None):
        audio = np.asarray(samples, dtype=np.float32).reshape(-1)
        bounds = _split_samples(audio)
        if marks is not None:
            marks["split"] = perf_counter()
        if not bounds:
            return ""
        hotword_text = _hotword_text(hotwords)
        parts = []
        for start, end in bounds:
            segment = np.ascontiguousarray(audio[start:end], dtype=np.float32)
            text = self._decode(segment, hotword_text).strip()
            if text and any(char.isalnum() for char in text):
                parts.append(text)
        return _join_text(parts)

    def _decode(self, segment, hotword_text):
        stream = self._engine.create_stream()
        stream.accept_waveform(SAMPLE_RATE, segment)
        stream.set_option("language", "Chinese")
        if hotword_text:
            stream.set_option("hotwords", hotword_text)
        self._engine.decode_stream(stream)
        return stream.result.text
