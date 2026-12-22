"""Manual Windows UI smoke test. Uses only the synthetic speech fixture and the local model."""
import json
import tempfile
import time
import tkinter as tk
from pathlib import Path
from unittest.mock import patch

import numpy as np

from backend.collect import Collector
from backend.review import records, summarize
from backend.worker import Start
from test.speech import Replay, sample


def run():
    directory = Path(tempfile.mkdtemp(dir='outputs', prefix='review-ui-')) / 'reviews'
    root = tk.Tk()
    app = Collector(root, directory, Start(1, ()), stream_factory=Replay)

    def wait(predicate, seconds=30):
        deadline = time.monotonic() + seconds
        while not predicate():
            root.update()
            if time.monotonic() > deadline:
                raise TimeoutError(app.status.cget('text'))
            time.sleep(0.01)

    def key(name):
        root.event_generate(f'<{name}>')
        root.update()

    def dictate():
        key('F8')
        wait(lambda: '6.' in app.status.cget('text'))
        key('F8')
        wait(lambda: app.save_button.instate(['!disabled']))
        assert '不要提交代码' in app.raw.get('1.0', 'end-1c')

    root.update()
    root.focus_force()
    root.update()
    with patch('backend.collect.messagebox.askyesno', side_effect=[False, True]) as confirm:
        key('F8')
        wait(lambda: '录音中' in app.status.cget('text'))
        key('Escape')
        wait(lambda: app.record.instate(['!disabled']))
        dictate()
        app.save_button.invoke()
        assert not directory.exists()
        key('Escape')
        assert not directory.exists()
        assert all(not box.get('1.0', 'end-1c') for box in app.boxes)
        dictate()
        app.spoken.insert('1.0', '嗯，')
        root.update()
        assert app.edited.get('1.0', 'end-1c').startswith('嗯，')
        app.edited.delete('1.0', '1.2')
        root.update()
        app.save_button.invoke()
        app.save_button.invoke()
        assert confirm.call_count == 2
        rows = list(records(directory))
        assert len(rows) == 1
        row = rows[0]
        assert row['verbatim'] == '嗯，' + row['final'] and row['edited'] == row['final']
        data = np.load(directory / row['id'] / row['audio'], allow_pickle=False)
        speech = sample()
        assert np.array_equal(data[:len(speech)], speech)
        assert summarize(rows)['嗯'] == 1
        dictate()
        app.close()
        assert len(list(records(directory))) == 1
    print('PASS F8, cancel, decline, skip, edit, save, double click, audio round trip, close:', directory)


if __name__ == '__main__':
    run()
