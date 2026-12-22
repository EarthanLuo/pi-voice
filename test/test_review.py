import unittest
from unittest.mock import patch
from io import StringIO

from backend.review import main, summarize


class ReviewTests(unittest.TestCase):
    def test_recognition_and_cleanup_have_separate_references(self):
        rows = [dict(raw='那个派。', final='那个 Pi。', verbatim='那个 Pi。', edited='Pi', targets=['Pi']),
                dict(raw='嗯，别删。', final='嗯，别删。', verbatim='嗯，别删。', edited='嗯，别删。', targets=[]),
                dict(raw='然后看', final='然后看', verbatim='然后看看', edited='看看', targets=[])]
        stats = summarize(rows)
        self.assertEqual((stats['samples'], stats['misheard'], stats['remaining']), (3, 2, 1))
        self.assertEqual((stats['edited'], stats['both'], stats['edits']), (2, 1, 4))
        self.assertEqual((stats['targets'], stats['miss']), (1, 1))
        self.assertEqual((stats['那个'], stats['嗯'], stats['然后']), (1, 0, 1))
        with patch('backend.review.review_root'), patch('backend.review.records', return_value=rows), \
                patch('sys.stdout', new_callable=StringIO) as out:
            main()
        self.assertIn('2/3', out.getvalue())
        self.assertNotIn('别删', out.getvalue())
        self.assertNotIn('Pi', out.getvalue())

    def test_no_samples_is_not_a_zero_error_rate(self):
        with patch('backend.review.review_root'), patch('backend.review.records', return_value=[]), \
                patch('sys.stdout', new_callable=StringIO) as out:
            main()
        self.assertIn('还没有', out.getvalue())
        self.assertNotIn('CER', out.getvalue())
