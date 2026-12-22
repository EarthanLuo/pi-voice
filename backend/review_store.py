import json
import os
import uuid
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from backend.asr import SAMPLE_RATE
from backend.worker import MAX_SECONDS

MAX_SAMPLES = MAX_SECONDS * SAMPLE_RATE


def review_root() -> Path:
    local = Path(os.environ['LOCALAPPDATA'])
    directory = (local / 'pi-voice' / 'reviews').resolve()
    if (not local.is_absolute() or directory.drive.startswith('\\\\')
            or directory.is_relative_to(Path(__file__).resolve().parents[1])):
        raise ValueError('评测目录必须位于仓库之外的本机用户目录。')
    return directory


@dataclass(frozen=True)
class Take:
    samples: np.ndarray
    raw: str
    final: str


def _text(value: object, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{name} must be non-empty text')


def _validate(take: Take, verbatim: str, edited: str, targets: list[str]) -> None:
    samples = take.samples
    if (not isinstance(samples, np.ndarray) or samples.ndim != 1 or samples.dtype != np.float32
            or not 1 <= samples.size <= MAX_SAMPLES or not np.isfinite(samples).all()):
        raise ValueError('samples must be a mono 1-D float32 array of 1..120*16000 finite values')
    if not isinstance(targets, list) or any(not isinstance(t, str) or not t.strip() for t in targets):
        raise ValueError('targets must be a list of non-empty strings')
    _text(take.raw, 'raw')
    _text(take.final, 'final')
    _text(verbatim, 'verbatim')
    _text(edited, 'edited')


def save_review(root: Path, take: Take, *, verbatim: str, edited: str, targets: list[str]) -> Path:
    _validate(take, verbatim, edited, targets)
    root = Path(root)
    review_id = uuid.uuid4().hex
    partial = root / f'.{review_id}.partial'
    partial.mkdir(parents=True)
    record = {
        'v': 1, 'id': review_id, 'audio': 'audio.npy', 'sampleRate': SAMPLE_RATE,
        'raw': take.raw, 'final': take.final, 'verbatim': verbatim, 'edited': edited,
        'targets': list(targets),
    }
    with open(partial / 'audio.npy', 'wb') as audio:
        np.save(audio, take.samples, allow_pickle=False)
    with open(partial / 'review.jsonl', 'w', encoding='utf-8', newline='\n') as log:
        log.write(json.dumps(record, ensure_ascii=False) + '\n')
    final = root / review_id
    partial.rename(final)
    return final
