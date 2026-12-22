import dataclasses
import json
import pathlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from backend.review_store import Take, save_review

REPO = Path(__file__).resolve().parents[1]
OUTPUTS = REPO / 'outputs'


def read_review(directory: Path) -> dict:
    lines = (directory / 'review.jsonl').read_text(encoding='utf-8').splitlines()
    assert len(lines) == 1
    return json.loads(lines[0])


def published(root: Path) -> list[Path]:
    return [p for p in root.iterdir() if not p.name.startswith('.')]


class ReviewStoreTests(unittest.TestCase):
    def setUp(self):
        OUTPUTS.mkdir(parents=True, exist_ok=True)
        base = Path(tempfile.mkdtemp(prefix='test_review_store-', dir=OUTPUTS))
        self.root = base / 'reviews'
        self.root.mkdir()

    def take(self, samples=None):
        if samples is None:
            samples = np.linspace(-0.5, 0.5, 1600, dtype=np.float32)
        return Take(samples=samples, raw='原始文本 raw', final='最终文本 final')

    def test_roundtrip_is_exact(self):
        samples = np.array([0.0, -1.0, 0.25, 0.5, -0.125], dtype=np.float32)
        take = self.take(samples)
        targets = ['GitHub', '给特哈布']
        final_dir = save_review(self.root, take, verbatim='逐字 一', edited='编辑 二',
                                targets=targets)

        self.assertEqual(final_dir.parent, self.root)
        self.assertRegex(final_dir.name, r'^[0-9a-f]{32}$')
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), [final_dir.name])
        self.assertEqual(sorted(p.name for p in final_dir.iterdir()),
                         ['audio.npy', 'review.jsonl'])

        audio = np.load(final_dir / 'audio.npy', allow_pickle=False)
        self.assertEqual(audio.dtype, np.float32)
        self.assertTrue(np.array_equal(audio, samples))

        self.assertEqual(read_review(final_dir), {
            'v': 1, 'id': final_dir.name, 'audio': 'audio.npy', 'sampleRate': 16000,
            'raw': take.raw, 'final': take.final, 'verbatim': '逐字 一',
            'edited': '编辑 二', 'targets': targets,
        })

    def test_single_sample_and_max_length_are_accepted(self):
        small = np.ones(1, dtype=np.float32)
        large = np.zeros(120 * 16000, dtype=np.float32)
        for samples in (small, large):
            final_dir = save_review(self.root, self.take(samples), verbatim='v', edited='e',
                                    targets=[])
            self.assertTrue(np.array_equal(
                np.load(final_dir / 'audio.npy', allow_pickle=False), samples))
            self.assertEqual(read_review(final_dir)['targets'], [])

    def test_records_are_isolated(self):
        first = np.full(8, 0.5, dtype=np.float32)
        second = np.full(16, -0.25, dtype=np.float32)
        take_a = Take(samples=first, raw='a-raw', final='a-final')
        take_b = Take(samples=second, raw='b-raw', final='b-final')
        dir_a = save_review(self.root, take_a, verbatim='a-v', edited='a-e', targets=['A'])
        dir_b = save_review(self.root, take_b, verbatim='b-v', edited='b-e', targets=['B', 'C'])

        self.assertNotEqual(dir_a, dir_b)
        self.assertEqual(len(published(self.root)), 2)
        self.assertTrue(np.array_equal(np.load(dir_a / 'audio.npy', allow_pickle=False), first))
        self.assertTrue(np.array_equal(np.load(dir_b / 'audio.npy', allow_pickle=False), second))
        self.assertEqual(read_review(dir_a)['id'], dir_a.name)
        self.assertEqual(read_review(dir_b)['id'], dir_b.name)
        self.assertEqual(read_review(dir_a)['raw'], 'a-raw')
        self.assertEqual(read_review(dir_b)['targets'], ['B', 'C'])

    def test_invalid_values_are_rejected_without_writing(self):
        good = self.take()
        bad_samples = [
            np.zeros(4, dtype=np.float64),
            np.zeros(4, dtype=np.int16),
            np.zeros((2, 2), dtype=np.float32),
            np.zeros(0, dtype=np.float32),
            np.zeros(120 * 16000 + 1, dtype=np.float32),
            np.array([0.0, np.nan], dtype=np.float32),
            np.array([np.inf], dtype=np.float32),
            [0.0, 1.0],
        ]
        for samples in bad_samples:
            with self.assertRaises(ValueError):
                save_review(self.root, Take(samples=samples, raw='r', final='f'),
                            verbatim='v', edited='e', targets=[])
        for field in ('raw', 'final', 'verbatim', 'edited'):
            for bad in ('', '   ', None, 7):
                kwargs = dict(verbatim='v', edited='e', targets=[])
                if field in ('raw', 'final'):
                    take = dataclasses.replace(good, **{field: bad})
                else:
                    take = good
                    kwargs[field] = bad
                with self.assertRaises(ValueError):
                    save_review(self.root, take, **kwargs)
        for targets in (('a',), 'a', ['ok', ''], ['ok', 3], [None], None, {'a'}):
            with self.assertRaises(ValueError):
                save_review(self.root, good, verbatim='v', edited='e', targets=targets)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_partial_write_is_not_published(self):
        def broken_save(file, array, allow_pickle=True):
            file.write(b'partial')
            raise OSError('disk full')

        with mock.patch('backend.review_store.np.save', side_effect=broken_save):
            with self.assertRaises(OSError):
                save_review(self.root, self.take(), verbatim='v', edited='e', targets=[])

        self.assertEqual(published(self.root), [])
        partials = list(self.root.iterdir())
        self.assertEqual(len(partials), 1)
        self.assertRegex(partials[0].name, r'^\.[0-9a-f]{32}\.partial$')
        self.assertEqual([p.name for p in partials[0].iterdir()], ['audio.npy'])

    def test_failed_rename_leaves_nothing_published(self):
        with mock.patch.object(pathlib.Path, 'rename', side_effect=OSError('busy')):
            with self.assertRaises(OSError):
                save_review(self.root, self.take(), verbatim='v', edited='e', targets=[])

        self.assertEqual(published(self.root), [])
        partial = [p for p in self.root.iterdir() if p.name.endswith('.partial')]
        self.assertEqual(len(partial), 1)
        self.assertEqual(sorted(p.name for p in partial[0].iterdir()),
                         ['audio.npy', 'review.jsonl'])


if __name__ == '__main__':
    unittest.main()
