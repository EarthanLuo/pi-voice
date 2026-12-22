import io
import json
import unittest
from contextlib import redirect_stdout

from scripts.latency import stages, summarize


class LatencyTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(v=1, status='ok', source='mic', cold=True, startup=200, audioMs=5000,
                        cpuMs=300, poll=1, closed=3, loaded=6, split=10, decoded=15,
                        corrected=21, received=28, pasted=36)

    def test_disjoint_intervals_exclude_startup_and_audio(self):
        sample = stages(self.row)
        self.assertEqual(sample, dict(poll=1, close=2, load=3, segment=4, asr=5, terms=6,
                                      transport=7, draft=8, total=36, startup=200, audio=5000, cpu=300))

    def test_nearest_rank_is_per_source_and_model_state(self):
        rows = [dict(self.row, pasted=i) for i in range(31, 51)]
        rows += [dict(self.row, cold=False), dict(self.row, source='replay'), dict(v=1, status='failed')]
        output = io.StringIO()
        with redirect_stdout(output):
            summarize(map(json.dumps, rows))
        text = output.getvalue()
        self.assertIn('mic cold n=20', text)
        self.assertIn('mic warm n=1', text)
        self.assertIn('replay cold n=1', text)
        self.assertIn("'failed': 1", text)
        self.assertRegex(text, r'total\s+40\.000\s+49\.000')

    def test_bad_data_does_not_silently_improve_percentiles(self):
        for change in [dict(received=20), dict(v=2), dict(split=float('nan')), dict(cold='false')]:
            with self.assertRaisesRegex(ValueError, 'line 2'):
                summarize(map(json.dumps, [self.row, dict(self.row, **change)]))
