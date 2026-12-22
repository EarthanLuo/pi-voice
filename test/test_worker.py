import json
import queue
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend import worker
from backend.terms import Rule


class FakeStdin:
    def __init__(self):
        self._lines = queue.Queue()
        self._eof = False

    def feed(self, *commands):
        for command in commands:
            line = command if isinstance(command, str) else json.dumps(command, ensure_ascii=False)
            self._lines.put(line if line.endswith("\n") else line + "\n")

    def eof(self):
        if not self._eof:
            self._eof = True
            self._lines.put("")

    def readline(self):
        return self._lines.get()


class FakeOut:
    def __init__(self, log=None):
        self._cond = threading.Condition()
        self._log = log
        self.events = []
        self.raw_lines = []

    def write(self, text):
        with self._cond:
            for line in text.splitlines():
                if not line.strip():
                    continue
                self.raw_lines.append(line)
                event = json.loads(line)
                self.events.append(event)
                if self._log is not None:
                    self._log.append(("event", event["type"]))
            self._cond.notify_all()

    def flush(self):
        pass

    def snapshot(self):
        with self._cond:
            return list(self.events)

    def wait_for(self, predicate, timeout=5.0):
        deadline = time.monotonic() + timeout
        with self._cond:
            while True:
                found = predicate(list(self.events))
                if found:
                    return found
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise AssertionError(f"等待事件超时：{self.events}")
                self._cond.wait(remaining)

    def wait_event(self, kind, job_id=None, timeout=5.0):
        def match(events):
            for event in events:
                if event["type"] == kind and (job_id is None or event["id"] == job_id):
                    return event
            return None

        return self.wait_for(match, timeout)


class FakeStream:
    def __init__(self, log, level=0.1, delay=0.002, overflow_at=None, read_error_at=None):
        self.log = log
        self.level = level
        self.delay = delay
        self.overflow_at = overflow_at
        self.read_error_at = read_error_at
        self.reads = 0
        self.closed = False

    def start(self):
        self.log.append(("stream", "start"))

    def read(self, frames):
        if self.delay:
            time.sleep(self.delay)
        self.reads += 1
        if self.read_error_at is not None and self.reads >= self.read_error_at:
            raise RuntimeError("麦克风已断开")
        overflowed = self.overflow_at is not None and self.reads >= self.overflow_at
        return np.full((frames, 1), self.level, dtype=np.float32), overflowed

    def stop(self):
        self.log.append(("stream", "stop"))

    def close(self):
        self.closed = True
        self.log.append(("stream", "close"))


class FakeRecognizer:
    def __init__(self, log, text="你好，世界", error=None):
        self.log = log
        self.text = text
        self.error = error
        self.calls = []

    def transcribe(self, samples, hotwords, *, marks=None):
        if marks is not None:
            marks['split'] = time.perf_counter()
        self.log.append(("recognizer", "transcribe"))
        self.calls.append((samples, hotwords))
        if self.error is not None:
            raise self.error
        return self.text


class WorkerTestCase(unittest.TestCase):
    def start_worker(self, stream_factory, recognizer_factory, out_log=None):
        self.stdin = FakeStdin()
        self.out = FakeOut(out_log)
        self.exits = []
        self.worker_thread = threading.Thread(
            target=worker.run,
            kwargs={
                "recognizer_factory": recognizer_factory,
                "stream_factory": stream_factory,
                "stdin": self.stdin,
                "stdout": self.out,
                "exit_process": self.exits.append,
            },
            daemon=True,
        )
        self.worker_thread.start()
        self.addCleanup(self._shutdown)
        return self.stdin

    def _shutdown(self):
        self.stdin.eof()
        self.worker_thread.join(timeout=5)

    def stop_worker(self):
        self.stdin.eof()
        self.worker_thread.join(timeout=5)
        self.assertFalse(self.worker_thread.is_alive(), "worker 未在 stdin EOF 后退出")
        self.assertEqual(self.exits, [0])

    def test_start_stop_closes_device_then_decodes_and_emits_result(self):
        log = []
        stream = FakeStream(log, level=0.1)
        recognizer = FakeRecognizer(log, text="你好世界")
        stdin = self.start_worker(lambda: stream, lambda: recognizer, log)

        stdin.feed({"type": "start", "id": 7, "hotwords": ["派", "Pi"]})
        self.out.wait_event("level", 7)
        stdin.feed({"type": "stop", "id": 7})
        self.out.wait_event("result", 7)

        events = self.out.snapshot()
        kinds = [event["type"] for event in events]
        self.assertEqual(kinds[0], "recording")
        self.assertEqual(kinds[-2:], ["decoding", "result"])
        self.assertEqual({event["id"] for event in events}, {7})
        self.assertEqual(events[-1]["text"], "你好世界")
        self.assertNotIn('timing', events[-1])
        self.assertIn("你好世界", "".join(self.out.raw_lines))

        levels = [event for event in events if event["type"] == "level"]
        self.assertTrue(levels)
        for level in levels:
            self.assertGreaterEqual(level["level"], 0.0)
            self.assertLessEqual(level["level"], 1.0)
        seconds = [event["seconds"] for event in levels]
        self.assertEqual(seconds, sorted(seconds))
        self.assertGreater(seconds[0], 0.0)

        self.assertEqual(log[0], ("stream", "start"))
        self.assertEqual(log[1], ("event", "recording"))
        self.assertLess(log.index(("stream", "close")), log.index(("event", "decoding")))
        self.assertLess(log.index(("stream", "close")), log.index(("recognizer", "transcribe")))
        self.assertTrue(stream.closed)

        ((samples, hotwords),) = recognizer.calls
        self.assertEqual(samples.dtype, np.float32)
        self.assertEqual(samples.ndim, 1)
        self.assertTrue(np.allclose(samples, 0.1))
        self.assertEqual(hotwords, ["派", "Pi"])

        self.stop_worker()

    def test_timed_stops_distinguish_model_load_from_reuse(self):
        stdin = self.start_worker(lambda: FakeStream([]), lambda: FakeRecognizer([]))
        for job in (1, 2):
            stdin.feed({'type': 'start', 'id': job})
            self.out.wait_event('level', job)
            stdin.feed({'type': 'stop', 'id': job, 'timing': True})
            timing = self.out.wait_event('result', job)['timing']
            self.assertEqual(timing['source'], 'replay')
            self.assertEqual(timing['cold'], job == 1)
            self.assertGreater(timing['audioMs'], 0)
            points = [timing[k] for k in ('poll', 'closed', 'loaded', 'split', 'decoded', 'corrected')]
            self.assertEqual(points, sorted(points))
            if job == 2:
                self.assertEqual(timing['closed'], timing['loaded'])

    def test_loud_input_clamps_level_to_one(self):
        log = []
        stream = FakeStream(log, level=0.9)
        stdin = self.start_worker(lambda: stream, lambda: FakeRecognizer(log), log)
        stdin.feed({"type": "start", "id": 8, "hotwords": []})
        self.out.wait_event("level", 8)
        stdin.feed({"type": "stop", "id": 8})
        self.out.wait_event("result", 8)
        levels = [event for event in self.out.snapshot() if event["type"] == "level"]
        self.assertEqual(levels[0]["level"], 1.0)
        self.stop_worker()

    def test_recording_auto_stops_at_120_seconds(self):
        log = []
        stream = FakeStream(log, level=0.1, delay=0.0)
        recognizer = FakeRecognizer(log, text="自动停止")
        stdin = self.start_worker(lambda: stream, lambda: recognizer, log)

        stdin.feed({"type": "start", "id": 3, "hotwords": []})
        self.out.wait_event("result", 3, timeout=15)

        events = self.out.snapshot()
        levels = [event for event in events if event["type"] == "level"]
        self.assertGreaterEqual(len(levels), 480)
        self.assertLessEqual(len(levels), 720)
        self.assertGreaterEqual(levels[-1]["seconds"], 119.5)
        self.assertEqual(events[-1]["type"], "result")
        self.assertTrue(stream.closed)
        samples, _ = recognizer.calls[0]
        self.assertEqual(samples.size, 120 * 16000)
        self.stop_worker()

    def test_silent_recording_is_rejected(self):
        log = []
        stream = FakeStream(log, level=0.0)
        recognizer = FakeRecognizer(log)
        stdin = self.start_worker(lambda: stream, lambda: recognizer, log)

        stdin.feed({"type": "start", "id": 4, "hotwords": []})
        self.out.wait_event("level", 4)
        stdin.feed({"type": "stop", "id": 4})
        error = self.out.wait_event("error", 4)

        self.assertIn("声音", error["message"])
        self.assertNotIn("decoding", [event["type"] for event in self.out.snapshot()])
        self.assertEqual(recognizer.calls, [])
        self.assertTrue(stream.closed)
        self.stop_worker()

    def test_input_overflow_is_rejected(self):
        log = []
        stream = FakeStream(log, level=0.1, delay=0.0, overflow_at=3)
        recognizer = FakeRecognizer(log)
        stdin = self.start_worker(lambda: stream, lambda: recognizer, log)

        stdin.feed({"type": "start", "id": 5, "hotwords": []})
        error = self.out.wait_event("error", 5)

        self.assertEqual([event["type"] for event in self.out.snapshot()], ["recording", "level", "error"])
        self.assertIn("溢出", error["message"])
        self.assertEqual(recognizer.calls, [])
        self.assertTrue(stream.closed)
        self.stop_worker()

    def test_microphone_open_failure_reports_error(self):
        created = []

        def make_recognizer():
            created.append(True)
            return FakeRecognizer([])

        def fail_stream():
            raise RuntimeError("没有可用的输入设备")

        stdin = self.start_worker(fail_stream, make_recognizer)
        stdin.feed({"type": "start", "id": 6, "hotwords": []})
        error = self.out.wait_event("error", 6)

        self.assertEqual([event["type"] for event in self.out.snapshot()], ["error"])
        self.assertIn("没有可用的输入设备", error["message"])
        self.assertEqual(created, [])
        self.stop_worker()

    def test_microphone_read_failure_reports_error_and_releases_device(self):
        log = []
        stream = FakeStream(log, level=0.1, delay=0.0, read_error_at=2)
        stdin = self.start_worker(lambda: stream, lambda: FakeRecognizer(log), log)

        stdin.feed({"type": "start", "id": 61, "hotwords": []})
        error = self.out.wait_event("error", 61)

        self.assertEqual([event["type"] for event in self.out.snapshot()], ["recording", "error"])
        self.assertIn("麦克风", error["message"])
        self.assertTrue(stream.closed)
        self.stop_worker()

    def test_recognizer_load_failure_reports_error_after_decoding(self):
        log = []
        stream = FakeStream(log, level=0.1)

        def fail_recognizer():
            raise RuntimeError("模型文件缺失")

        stdin = self.start_worker(lambda: stream, fail_recognizer, log)
        stdin.feed({"type": "start", "id": 20, "hotwords": []})
        self.out.wait_event("level", 20)
        stdin.feed({"type": "stop", "id": 20})
        error = self.out.wait_event("error", 20)

        kinds = [event["type"] for event in self.out.snapshot()]
        self.assertEqual(kinds[-2:], ["decoding", "error"])
        self.assertIn("模型", error["message"])
        self.assertTrue(stream.closed)
        self.stop_worker()

    def test_transcribe_failure_reports_error(self):
        log = []
        stream = FakeStream(log, level=0.1)
        recognizer = FakeRecognizer(log, error=RuntimeError("推理失败"))
        stdin = self.start_worker(lambda: stream, lambda: recognizer, log)

        stdin.feed({"type": "start", "id": 21, "hotwords": []})
        self.out.wait_event("level", 21)
        stdin.feed({"type": "stop", "id": 21})
        error = self.out.wait_event("error", 21)

        kinds = [event["type"] for event in self.out.snapshot()]
        self.assertEqual(kinds[-2:], ["decoding", "error"])
        self.assertIn("推理失败", error["message"])
        self.assertNotIn("result", kinds)
        self.stop_worker()

    def test_blank_transcript_reports_error(self):
        log = []
        stream = FakeStream(log, level=0.1)
        recognizer = FakeRecognizer(log, text="   ")
        stdin = self.start_worker(lambda: stream, lambda: recognizer, log)

        stdin.feed({"type": "start", "id": 22, "hotwords": []})
        self.out.wait_event("level", 22)
        stdin.feed({"type": "stop", "id": 22})
        error = self.out.wait_event("error", 22)

        kinds = [event["type"] for event in self.out.snapshot()]
        self.assertEqual(kinds[-2:], ["decoding", "error"])
        self.assertIn("没有识别到内容", error["message"])
        self.stop_worker()

    def test_recognizer_loads_lazily_and_is_reused(self):
        log = []
        streams = []

        def make_stream():
            stream = FakeStream(log, level=0.1)
            streams.append(stream)
            return stream

        created = []

        def make_recognizer():
            recognizer = FakeRecognizer(log, text="复用")
            created.append(recognizer)
            return recognizer

        stdin = self.start_worker(make_stream, make_recognizer, log)

        stdin.feed({"type": "start", "id": 30, "hotwords": []})
        self.out.wait_event("recording", 30)
        self.assertEqual(created, [])

        stdin.feed({"type": "stop", "id": 30})
        self.out.wait_event("result", 30)
        self.assertEqual(len(created), 1)

        stdin.feed({"type": "start", "id": 31, "hotwords": []})
        self.out.wait_event("recording", 31)
        stdin.feed({"type": "stop", "id": 31})
        self.out.wait_event("result", 31)

        self.assertEqual(len(created), 1)
        self.assertEqual(len(created[0].calls), 2)
        self.assertEqual(len(streams), 2)
        self.assertTrue(all(stream.closed for stream in streams))
        self.assertNotIn("sounddevice", sys.modules)
        self.stop_worker()

    def test_stop_must_match_job_and_late_stop_is_ignored(self):
        log = []
        recognizer = FakeRecognizer(log, text="匹配")
        stdin = self.start_worker(lambda: FakeStream(log, level=0.1), lambda: recognizer, log)

        stdin.feed({"type": "start", "id": 40, "hotwords": []})
        self.out.wait_for(lambda events: sum(event["type"] == "level" for event in events) >= 1)
        stdin.feed({"type": "stop", "id": 999})
        self.out.wait_for(lambda events: sum(event["type"] == "level" for event in events) >= 3)
        self.assertEqual([event for event in self.out.snapshot() if event["type"] == "result"], [])
        self.assertEqual([event for event in self.out.snapshot() if event["type"] == "error"], [])

        stdin.feed({"type": "stop", "id": 40})
        self.out.wait_event("result", 40)
        stdin.feed({"type": "stop", "id": 40})
        stdin.feed({"type": "start", "id": 41, "hotwords": []})
        self.out.wait_event("recording", 41)
        stdin.feed({"type": "stop", "id": 41})
        self.out.wait_event("result", 41)

        results = [event for event in self.out.snapshot() if event["type"] == "result"]
        self.assertEqual([event["id"] for event in results], [40, 41])
        self.stop_worker()

    def test_start_while_recording_is_rejected(self):
        log = []
        stream = FakeStream(log, level=0.1)
        recognizer = FakeRecognizer(log, text="第一个")
        stdin = self.start_worker(lambda: stream, lambda: recognizer, log)

        stdin.feed({"type": "start", "id": 50, "hotwords": []})
        self.out.wait_event("level", 50)
        stdin.feed({"type": "start", "id": 51, "hotwords": []})
        error = self.out.wait_event("error", 51)
        self.assertIn("正在录音", error["message"])

        stdin.feed({"type": "stop", "id": 50})
        self.out.wait_event("result", 50)
        self.assertEqual(len(recognizer.calls), 1)
        self.stop_worker()

    def test_malformed_commands_are_ignored_and_reported(self):
        log = []
        recognizer = FakeRecognizer(log, text="正常")
        stdin = self.start_worker(lambda: FakeStream(log, level=0.1), lambda: recognizer, log)

        stdin.feed(
            "not json at all",
            "[1, 2, 3]",
            {"type": "start", "id": "abc", "hotwords": []},
            {"type": "start", "id": True, "hotwords": []},
            {"type": "nope", "id": 60},
            {"type": "start", "id": 61, "hotwords": "派"},
            {"type": "start", "id": 62, "hotwords": ["派"]},
        )
        self.out.wait_event("level", 62)
        stdin.feed({"type": "stop", "id": 62})
        self.out.wait_event("result", 62)

        events = self.out.snapshot()
        errors = [event for event in events if event["type"] == "error"]
        self.assertEqual([event["id"] for event in errors], [60, 61])
        self.assertTrue(all(event["message"] for event in errors))
        self.assertEqual(events[-1]["text"], "正常")
        self.assertEqual({event["id"] for event in events}, {60, 61, 62})
        self.stop_worker()

    def test_stdin_eof_exits_and_stops_recording(self):
        log = []
        stream = FakeStream(log, level=0.1)
        stdin = self.start_worker(lambda: stream, lambda: FakeRecognizer(log), log)

        stdin.feed({"type": "start", "id": 70, "hotwords": []})
        self.out.wait_event("level", 70)
        stdin.eof()
        self.worker_thread.join(timeout=5)

        self.assertFalse(self.worker_thread.is_alive())
        self.assertEqual(self.exits, [0])
        self.assertTrue(stream.closed)
        self.assertNotIn("decoding", [event["type"] for event in self.out.snapshot()])

    def test_result_reports_raw_text_and_changes(self):
        log = []
        recognizer = FakeRecognizer(log, text='把分支推送到给特哈布，按F八结束。')
        stdin = self.start_worker(lambda: FakeStream(log, level=0.1), lambda: recognizer, log)

        stdin.feed({"type": "start", "id": 80, "hotwords": ["GitHub"]})
        self.out.wait_event("level", 80)
        stdin.feed({"type": "stop", "id": 80})
        result = self.out.wait_event("result", 80)

        self.assertEqual(result["raw"], '把分支推送到给特哈布，按F八结束。')
        self.assertEqual(result["text"], '把分支推送到 GitHub，按F8结束。')
        self.assertEqual(result["changes"], [
            {"from": "给特哈布", "to": "GitHub", "kind": "term"},
            {"from": "F八", "to": "F8", "kind": "function"},
        ])
        self.stop_worker()

    def test_start_applies_custom_rules_and_function_key_switch(self):
        log = []
        recognizer = FakeRecognizer(log, text='打开库德，按F八结束。')
        stdin = self.start_worker(lambda: FakeStream(log, level=0.1), lambda: recognizer, log)

        stdin.feed({
            "type": "start",
            "id": 81,
            "hotwords": [],
            "rules": [{"from": "库德", "to": "Cursor", "when": []}],
            "normalizeFunctionKeys": False,
        })
        self.out.wait_event("level", 81)
        stdin.feed({"type": "stop", "id": 81})
        result = self.out.wait_event("result", 81)

        self.assertEqual(result["raw"], '打开库德，按F八结束。')
        self.assertEqual(result["text"], '打开Cursor，按F八结束。')
        self.assertEqual(result["changes"], [{"from": "库德", "to": "Cursor", "kind": "direct"}])
        self.stop_worker()

    def test_rules_apply_per_job_without_carrying_over(self):
        log = []
        recognizer = FakeRecognizer(log, text='给派发消息。给派安装扩展。')
        stdin = self.start_worker(lambda: FakeStream(log, level=0.1), lambda: recognizer, log)

        stdin.feed({
            "type": "start",
            "id": 82,
            "hotwords": [],
            "rules": [{"from": "派", "to": "Pi", "when": ["安装"]}],
        })
        self.out.wait_event("level", 82)
        stdin.feed({"type": "stop", "id": 82})
        first = self.out.wait_event("result", 82)
        self.assertEqual(first["text"], '给派发消息。给Pi安装扩展。')
        self.assertEqual(first["raw"], '给派发消息。给派安装扩展。')
        self.assertEqual(first["changes"], [{"from": "派", "to": "Pi", "kind": "context"}])

        stdin.feed({"type": "start", "id": 83, "hotwords": []})
        self.out.wait_event("level", 83)
        stdin.feed({"type": "stop", "id": 83})
        second = self.out.wait_event("result", 83)
        self.assertEqual(second["text"], '给派发消息。给派安装扩展。')
        self.assertEqual(second["raw"], '给派发消息。给派安装扩展。')
        self.assertEqual(second["changes"], [])
        self.stop_worker()

    def test_recording_honors_max_seconds(self):
        log = []
        stream = FakeStream(log, level=0.1, delay=0.0)
        recognizer = FakeRecognizer(log, text='五秒')
        stdin = self.start_worker(lambda: stream, lambda: recognizer, log)

        stdin.feed({"type": "start", "id": 84, "hotwords": [], "maxSeconds": 5})
        self.out.wait_event("result", 84, timeout=15)

        samples, _ = recognizer.calls[0]
        self.assertEqual(samples.size, 5 * 16000)
        levels = [event for event in self.out.snapshot() if event["type"] == "level"]
        self.assertGreaterEqual(levels[-1]["seconds"], 4.5)
        self.assertLessEqual(levels[-1]["seconds"], 5.0)
        self.assertTrue(stream.closed)
        self.stop_worker()

    def test_invalid_start_options_report_errors_and_worker_stays_alive(self):
        log = []
        recognizer = FakeRecognizer(log, text='正常')
        stdin = self.start_worker(lambda: FakeStream(log, level=0.1), lambda: recognizer, log)

        stdin.feed(
            {"type": "start", "id": 90, "hotwords": [],
             "rules": [{"from": "派", "to": "派", "when": []}]},
            {"type": "start", "id": 91, "hotwords": [], "maxSeconds": 4},
            {"type": "start", "id": 92, "hotwords": [], "normalizeFunctionKeys": "yes"},
        )
        for job_id in (90, 91, 92):
            error = self.out.wait_event("error", job_id)
            self.assertTrue(error["message"])
        self.assertEqual(recognizer.calls, [])

        stdin.feed({"type": "start", "id": 93, "hotwords": []})
        self.out.wait_event("level", 93)
        stdin.feed({"type": "stop", "id": 93})
        result = self.out.wait_event("result", 93)
        self.assertEqual(result["text"], '正常')
        self.assertEqual(result["raw"], '正常')
        self.assertEqual(result["changes"], [])
        self.stop_worker()


class ProtocolTest(unittest.TestCase):
    def start(self, **extra):
        return worker.parse_command(json.dumps({"type": "start", "id": 1, "hotwords": [], **extra}))

    def test_legacy_start_uses_defaults(self):
        command = worker.parse_command('{"type": "start", "id": 1, "hotwords": ["Pi"]}')
        self.assertEqual(command, worker.Start(1, ("Pi",), (), True, 120))

    def test_accepts_options_and_boundary_values(self):
        command = self.start(
            hotwords=["Pi"],
            rules=[{"from": "库德", "to": "Cursor", "when": ["打开", "使用"]}],
            normalizeFunctionKeys=False,
            maxSeconds=5,
        )
        self.assertIsInstance(command, worker.Start)
        self.assertEqual(command.rules, (Rule("库德", "Cursor", ("打开", "使用")),))
        self.assertFalse(command.normalize_function_keys)
        self.assertEqual(command.max_seconds, 5)

        max_rule = {"from": "a" * 64, "to": "b" * 64, "when": ["c" * 32] * 8}
        command = self.start(rules=[max_rule])
        self.assertIsInstance(command, worker.Start)
        self.assertEqual(len(command.rules), 1)

        command = self.start(rules=[{"from": f"a{i}", "to": "b", "when": []} for i in range(128)])
        self.assertIsInstance(command, worker.Start)
        self.assertEqual(len(command.rules), 128)

        self.assertIsInstance(self.start(maxSeconds=120), worker.Start)

    def test_rejects_invalid_options_with_friendly_errors(self):
        too_many_rules = [{"from": f"a{i}", "to": "b", "when": []} for i in range(129)]
        long_text = "a" * 65
        cases = [
            {"rules": "派"},
            {"rules": [1]},
            {"rules": [{"from": "", "to": "x", "when": []}]},
            {"rules": [{"from": "x", "to": "", "when": []}]},
            {"rules": [{"from": "a\nb", "to": "x", "when": []}]},
            {"rules": [{"from": "x", "to": "y\nz", "when": []}]},
            {"rules": [{"from": long_text, "to": "x", "when": []}]},
            {"rules": [{"from": "x", "to": long_text, "when": []}]},
            {"rules": [{"from": "x", "to": "x", "when": []}]},
            {"rules": [{"from": "x", "to": "y", "when": "a"}]},
            {"rules": [{"from": "x", "to": "y", "when": ["a"] * 9}]},
            {"rules": [{"from": "x", "to": "y", "when": [1]}]},
            {"rules": [{"from": "x", "to": "y", "when": ["a" * 33]}]},
            {"rules": [{"from": "x", "to": "y", "when": [""]}]},
            {"rules": too_many_rules},
            {"normalizeFunctionKeys": "true"},
            {"normalizeFunctionKeys": 0},
            {"maxSeconds": 4},
            {"maxSeconds": 121},
            {"maxSeconds": 30.5},
            {"maxSeconds": "30"},
            {"maxSeconds": True},
        ]
        for extra in cases:
            with self.subTest(extra=extra):
                command = self.start(**extra)
                self.assertIsInstance(command, worker.Invalid)
                self.assertTrue(command.message)

class EntrypointTest(unittest.TestCase):
    def test_process_exits_zero_on_stdin_eof_without_touching_mic(self):
        result = subprocess.run(
            [sys.executable, "-X", "utf8", "-u", "-m", "backend.worker"],
            cwd=ROOT,
            input='{"type": "stop", "id": 1}\n',
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
