import json
import os
import sys
import threading
from queue import Empty, Queue
from typing import NamedTuple

import numpy as np

from backend.asr import ENERGY_FLOOR, SAMPLE_RATE, Recognizer
from backend.terms import correct_terms

BLOCK = SAMPLE_RATE // 10
LEVEL_EVERY = 2
MAX_SAMPLES = SAMPLE_RATE * 120
LEVEL_FULL_RMS = 0.2

_EOF = object()


class Start(NamedTuple):
    id: int
    hotwords: tuple[str, ...]


class Stop(NamedTuple):
    id: int


class Invalid(NamedTuple):
    id: int
    message: str


class RecordError(Exception):
    pass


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
        hotwords = message.get("hotwords", [])
        if not isinstance(hotwords, list) or not all(isinstance(word, str) for word in hotwords):
            return Invalid(job_id, "热词格式错误")
        return Start(job_id, tuple(hotwords))
    if kind == "stop":
        return Stop(job_id)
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
            samples = self._record(job_id, stream)
        except RecordError as exc:
            self._error(job_id, str(exc))
            return
        if self._exiting:
            return
        if not _has_sound(samples):
            self._error(job_id, "没有录到声音，请检查麦克风权限或输入设备")
            return
        self._emit({"type": "decoding", "id": job_id})
        try:
            if self._recognizer is None:
                self._recognizer = self._recognizer_factory()
        except Exception as exc:
            self._error(job_id, f"加载识别模型失败：{exc}")
            return
        try:
            text = self._recognizer.transcribe(samples, list(start.hotwords))
            text = correct_terms(text, start.hotwords)
        except Exception as exc:
            self._error(job_id, f"识别失败：{exc}")
            return
        text = text.strip()
        if not text:
            self._error(job_id, "没有识别到内容，请再说一次")
            return
        self._emit({"type": "result", "id": job_id, "text": text})

    def _record(self, job_id, stream):
        chunks = []
        total = 0
        frames = 0
        try:
            try:
                stream.start()
            except Exception as exc:
                raise RecordError(f"无法启动麦克风：{exc}") from exc
            self._emit({"type": "recording", "id": job_id})
            while total < MAX_SAMPLES:
                try:
                    data, overflowed = stream.read(BLOCK)
                except Exception as exc:
                    raise RecordError(f"麦克风读取失败：{exc}") from exc
                if overflowed:
                    raise RecordError("音频输入溢出，请重新录音")
                chunk = np.asarray(data, dtype=np.float32).reshape(-1)
                if chunk.size == 0:
                    raise RecordError("麦克风没有返回音频数据")
                room = MAX_SAMPLES - total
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
                if self._poll(job_id):
                    break
        finally:
            _close_stream(stream)
        return np.concatenate(chunks)

    def _poll(self, job_id):
        while True:
            try:
                command = self._commands.get_nowait()
            except Empty:
                return False
            if command is _EOF:
                self._exiting = True
                return True
            if isinstance(command, Stop):
                if command.id == job_id:
                    return True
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
