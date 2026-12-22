import json
import os
import sys
import threading
from queue import Empty, Queue
from time import perf_counter, process_time
from typing import NamedTuple

import numpy as np

from backend.asr import ENERGY_FLOOR, SAMPLE_RATE, Recognizer
from backend.terms import Rule, apply_terms

BLOCK = SAMPLE_RATE // 10
LEVEL_EVERY = 2
MIN_SECONDS = 5
MAX_SECONDS = 120
MAX_RULES = 128
MAX_RULE_TEXT = 64
MAX_CONDITIONS = 8
MAX_CONDITION_LENGTH = 32
LEVEL_FULL_RMS = 0.2

_EOF = object()


class Start(NamedTuple):
    id: int
    hotwords: tuple[str, ...]
    rules: tuple[Rule, ...] = ()
    normalize_function_keys: bool = True
    max_seconds: int = MAX_SECONDS


class Stop(NamedTuple):
    id: int
    received: float | None = None


class Invalid(NamedTuple):
    id: int
    message: str


class RecordError(Exception):
    pass


def _valid_rule_text(value):
    return (
        isinstance(value, str)
        and value.strip() != ""
        and "\n" not in value
        and "\r" not in value
        and len(value) <= MAX_RULE_TEXT
    )


def _parse_rules(value):
    if not isinstance(value, list):
        return None, "规则列表格式错误，应为数组"
    if len(value) > MAX_RULES:
        return None, f"自定义规则最多 {MAX_RULES} 条"
    rules = []
    for index, item in enumerate(value, 1):
        if not isinstance(item, dict):
            return None, f"第 {index} 条规则格式错误，应为对象"
        source = item.get("from")
        target = item.get("to")
        when = item.get("when", [])
        if not _valid_rule_text(source) or not _valid_rule_text(target):
            return None, f"第 {index} 条规则的原文和替换文字须为单行非空字符串，每项最长 {MAX_RULE_TEXT} 个字符"
        if source == target:
            return None, f"第 {index} 条规则的原文和替换文字不能相同"
        if not isinstance(when, list) or len(when) > MAX_CONDITIONS:
            return None, f"第 {index} 条规则的条件关键词最多 {MAX_CONDITIONS} 个"
        for keyword in when:
            if (
                not isinstance(keyword, str)
                or keyword.strip() == ""
                or "\n" in keyword
                or "\r" in keyword
                or len(keyword) > MAX_CONDITION_LENGTH
            ):
                return None, f"第 {index} 条规则的条件关键词须为单行非空字符串，最长 {MAX_CONDITION_LENGTH} 个字符"
        rules.append(Rule(source, target, tuple(when)))
    return tuple(rules), None


def _parse_start(job_id, message):
    hotwords = message.get("hotwords", [])
    if not isinstance(hotwords, list) or not all(isinstance(word, str) for word in hotwords):
        return Invalid(job_id, "热词格式错误")
    rules, error = _parse_rules(message.get("rules", []))
    if error is not None:
        return Invalid(job_id, error)
    normalize_function_keys = message.get("normalizeFunctionKeys", True)
    if not isinstance(normalize_function_keys, bool):
        return Invalid(job_id, "功能键规范化开关 normalizeFunctionKeys 必须是 true 或 false")
    max_seconds = message.get("maxSeconds", MAX_SECONDS)
    if (
        not isinstance(max_seconds, int)
        or isinstance(max_seconds, bool)
        or not MIN_SECONDS <= max_seconds <= MAX_SECONDS
    ):
        return Invalid(job_id, f"最长录音时长 maxSeconds 必须是 {MIN_SECONDS} 到 {MAX_SECONDS} 之间的整数秒")
    return Start(job_id, tuple(hotwords), rules, normalize_function_keys, max_seconds)


def parse_command(line):
    try:
        message = json.loads(line)
    except ValueError:
        return None
    if not isinstance(message, dict):
        return None
    job_id = message.get("id")
    if not isinstance(job_id, int) or isinstance(job_id, bool):
        return None
    kind = message.get("type")
    if kind == "start":
        return _parse_start(job_id, message)
    if kind == "stop":
        return Stop(job_id, perf_counter() if message.get("timing") is True else None)
    if not isinstance(kind, str):
        return Invalid(job_id, "命令缺少类型")
    return Invalid(job_id, f"不支持的命令：{kind}")


def _rms(samples):
    if samples.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(samples, dtype=np.float64))))


def _level(chunk):
    return round(min(1.0, _rms(chunk) / LEVEL_FULL_RMS), 3)


def _has_sound(samples):
    return bool(np.max(np.abs(samples)) >= ENERGY_FLOOR)


def _close_stream(stream):
    try:
        stream.stop()
    except Exception:
        pass
    try:
        stream.close()
    except Exception:
        pass


class Worker:
    def __init__(self, commands, out, recognizer_factory, stream_factory, exit_process):
        self._commands = commands
        self._out = out
        self._recognizer_factory = recognizer_factory
        self._stream_factory = stream_factory
        self._exit_process = exit_process
        self._recognizer = None
        self._exiting = False

    def loop(self):
        while not self._exiting:
            command = self._commands.get()
            if command is _EOF:
                return
            if isinstance(command, Start):
                self._run_job(command)
            elif isinstance(command, Invalid):
                self._error(command.id, command.message)

    def _run_job(self, start):
        job_id = start.id
        try:
            stream = self._stream_factory()
        except Exception as exc:
            self._error(job_id, f"打开麦克风失败：{exc}")
            return
        try:
            samples, stop, polled = self._record(job_id, stream, SAMPLE_RATE * start.max_seconds)
        except RecordError as exc:
            self._error(job_id, str(exc))
            return
        if self._exiting:
            return
        if not _has_sound(samples):
            self._error(job_id, "没有录到声音，请检查麦克风权限或输入设备")
            return
        traced = stop is not None and stop.received is not None
        cold = self._recognizer is None
        self._emit({"type": "decoding", "id": job_id})
        cpu = process_time() if traced else 0
        marks = {"poll": polled, "closed": perf_counter()} if traced else None
        try:
            if cold:
                self._recognizer = self._recognizer_factory()
        except Exception as exc:
            self._error(job_id, f"加载识别模型失败：{exc}")
            return
        try:
            if marks is not None:
                marks["loaded"] = perf_counter() if cold else marks["closed"]
                raw = self._recognizer.transcribe(samples, list(start.hotwords), marks=marks)
                marks["decoded"] = perf_counter()
            else:
                raw = self._recognizer.transcribe(samples, list(start.hotwords))
            text, changes = apply_terms(
                raw, start.hotwords, start.rules, start.normalize_function_keys
            )
        except Exception as exc:
            self._error(job_id, f"识别失败：{exc}")
            return
        raw = raw.strip()
        text = text.strip()
        if not text:
            self._error(job_id, "没有识别到内容，请再说一次")
            return
        result = {"type": "result", "id": job_id, "text": text, "raw": raw, "changes": changes}
        if marks is not None:
            marks["corrected"] = perf_counter()
            result["timing"] = {
                "source": "mic" if self._stream_factory is _default_stream else "replay",
                "cold": cold, "audioMs": samples.size * 1000 / SAMPLE_RATE,
                "cpuMs": (process_time() - cpu) * 1000,
                **{name: (stamp - stop.received) * 1000 for name, stamp in marks.items()},
            }
        self._result(result, samples)

    def _result(self, result, samples):
        self._emit(result)

    def _record(self, job_id, stream, max_samples):
        chunks = []
        total = 0
        frames = 0
        stop = None
        polled = None
        try:
            try:
                stream.start()
            except Exception as exc:
                raise RecordError(f"无法启动麦克风：{exc}") from exc
            self._emit({"type": "recording", "id": job_id})
            while total < max_samples:
                try:
                    data, overflowed = stream.read(BLOCK)
                except Exception as exc:
                    raise RecordError(f"麦克风读取失败：{exc}") from exc
                if overflowed:
                    raise RecordError("音频输入溢出，请重新录音")
                chunk = np.asarray(data, dtype=np.float32).reshape(-1)
                if chunk.size == 0:
                    raise RecordError("麦克风没有返回音频数据")
                room = max_samples - total
                if chunk.size > room:
                    chunk = chunk[:room]
                chunks.append(chunk)
                total += chunk.size
                frames += 1
                if frames % LEVEL_EVERY == 0:
                    self._emit(
                        {
                            "type": "level",
                            "id": job_id,
                            "seconds": round(total / SAMPLE_RATE, 2),
                            "level": _level(chunk),
                        }
                    )
                stop = self._poll(job_id)
                if stop or self._exiting:
                    if stop and stop.received is not None:
                        polled = perf_counter()
                    break
        finally:
            _close_stream(stream)
        return np.concatenate(chunks), stop, polled

    def _poll(self, job_id):
        while True:
            try:
                command = self._commands.get_nowait()
            except Empty:
                return None
            if command is _EOF:
                self._exiting = True
                return None
            if isinstance(command, Stop):
                if command.id == job_id:
                    return command
            elif isinstance(command, Start):
                self._error(command.id, "正在录音，请先结束当前听写")
            else:
                self._error(command.id, command.message)

    def _emit(self, event):
        try:
            self._out.write(json.dumps(event, ensure_ascii=False) + "\n")
            self._out.flush()
        except (OSError, ValueError):
            self._exit_process(0)

    def _error(self, job_id, message):
        self._emit({"type": "error", "id": job_id, "message": message})


def _default_stream():
    import sounddevice

    return sounddevice.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=BLOCK)


def run(recognizer_factory=Recognizer, stream_factory=_default_stream, stdin=None, stdout=None, exit_process=os._exit):
    stdin = sys.stdin if stdin is None else stdin
    stdout = sys.stdout if stdout is None else stdout
    commands = Queue()

    def read_stdin():
        try:
            while True:
                line = stdin.readline()
                if not line:
                    break
                command = parse_command(line)
                if command is not None:
                    commands.put(command)
        except Exception:
            pass
        finally:
            commands.put(_EOF)
            exit_process(0)

    threading.Thread(target=read_stdin, name="stdin-reader", daemon=True).start()
    Worker(commands, stdout, recognizer_factory, stream_factory, exit_process).loop()


if __name__ == "__main__":
    run()
