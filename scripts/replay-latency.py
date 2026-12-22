"""Drive the existing Pi replay extension on Windows. Requires pywinpty and npm run verify."""
import json
import os
import queue
import re
import sys
import threading
import time
from pathlib import Path

from winpty import PtyProcess

ROOT = Path(__file__).resolve().parents[1]
F8, F9 = '\x1b[19~', '\x1b[20~'
EXPECTED = '先不要提交代码，请检查这个插件的语音输入功能。'


def pair():
    p = PtyProcess.spawn(['cmd.exe', '/d', '/c', 'pi.cmd', '--offline', '--no-session',
                          '-ne', '-ns', '-nc', '-np', '--no-approve', '-e', './test/replay.ts'],
                         dimensions=(36, 125))
    output = queue.Queue()

    def read():
        try:
            while chunk := p.read(4096):
                output.put(chunk)
        except (EOFError, OSError):
            pass
        finally:
            output.put(None)

    def wait(text, timeout=40):
        end = time.monotonic() + timeout
        buf = ''
        while time.monotonic() < end:
            try:
                chunk = output.get(timeout=1)
            except queue.Empty:
                continue
            if not chunk:
                break
            buf += chunk
            if text in buf or text in re.sub(r'\x1b\[[\d;:?<>]*[ -/]*[@-~]', '', buf):
                return
        raise RuntimeError(f'Pi did not display {text!r}')

    threading.Thread(target=read, daemon=True).start()
    try:
        wait('REPLAY_READY')
        for i in (1, 2):
            p.write(F8)
            wait('0:06')
            p.write(F8)
            wait(EXPECTED)
            p.write(F9)
            wait(f'DRAFT{i}[{EXPECTED}]')
            if i == 1:
                p.write('\x03')  # clear the draft, keep the worker
                wait('\x1b[2K')
    finally:
        if p.isalive():
            p.write('\x03\x03')
            p.close(force=True)


if __name__ == '__main__':
    os.chdir(ROOT)
    run = os.environ.get('PI_VOICE_TRACE', '')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,48}', run):
        sys.exit('Set PI_VOICE_TRACE to a fresh run name.')
    path = ROOT / 'outputs' / f'voice-{run}.jsonl'
    if path.exists():
        sys.exit('Choose a fresh run name, not an existing file.')
    for n in range(int(sys.argv[1]) if len(sys.argv) > 1 else 20):
        pair()
        rows = [json.loads(line) for line in path.read_text('utf8').splitlines()]
        if len(rows) != 2 * (n + 1) or any(
            row['status'] != 'ok' or row['source'] != 'replay' or row['cold'] != cold
            for row, cold in zip(rows[-2:], [True, False])
        ):
            sys.exit('Expected exactly one cold and one warm replay per pair.')
        print(f'{n + 1} pairs verified', flush=True)
