# Measure stop-to-draft latency on Windows

Start in the package root after setup. Use a fresh, non-sensitive run name for each workload. `PI_VOICE_TRACE` accepts 1 to 48 ASCII letters, digits, underscores or hyphens. Unset or invalid names disable tracing. The file appends across Pi processes. Do not share a name across concurrent runs.

## Microphone

In a new PowerShell window, start an isolated interactive session:

```powershell
$env:PI_VOICE_TRACE = 'mic01'
pi --offline --no-session -ne -ns -nc -np -e ./index.ts
```

1. Start with an empty draft. Press F8, wait for the recording meter, speak for about six seconds, then press F8 again. Use your configured key if different.
2. Check the inserted text without sending it. Clear the draft. Repeat before the worker's idle timeout. The default is 120 seconds. A timeout of zero disables reuse.
3. Restart Pi for another pair. Keep speaking length and vocabulary comparable across groups. Record the CPU model, competing load, model version, memory and any failures separately. Do not mix different configurations in one file.
4. Exit Pi. Disable diagnostics in this shell and print the summary:

```powershell
$env:PI_VOICE_TRACE = $null
.venv\Scripts\python.exe scripts\latency.py outputs\voice-mic01.jsonl
```

Trace mode cannot collect recognition examples. It stores neither audio nor text. Do not press Enter on a draft. Pi's `--offline` is not a guarantee against sending an explicitly submitted message.

## Synthetic F8 control

The driver uses `test/replay.ts` and `outputs/speech.wav`, not the microphone. `npm run verify` generates the synthetic fixtures with Windows Mandarin speech. The driver needs `pi.cmd`, the default F8 shortcut, a worker that stays warm, and `pywinpty` in a separate test environment. Skip the setup commands if these artifacts already exist.

```powershell
npm run verify
uv venv --python 3.12 outputs/pty
uv pip install --python outputs/pty/Scripts/python.exe pywinpty==3.1.2
```

```powershell
$env:PI_VOICE_TRACE = 'replay01'
try {
  outputs\pty\Scripts\python.exe -X utf8 scripts\replay-latency.py 20
} finally {
  $env:PI_VOICE_TRACE = $null
}
.venv\Scripts\python.exe scripts\latency.py outputs\voice-replay01.jsonl
```

Each pair runs in a new Pi process. The driver presses F8 at meter time `0:06` and F9 to verify the entire draft on both attempts. It aborts on a mismatch. Discard incomplete runs from comparisons. Replay simulates a 100 ms block in about 20 ms, pads the input with silence and has no device shutdown cost. Its polling and closing times do not estimate microphone latency.

## JSONL version 1

One completed attempt per line. Only `ok` records enter percentiles. Example with illustrative millisecond offsets:

```json
{"v":1,"status":"ok","source":"mic","cold":false,"audioMs":6100,"cpuMs":3500,"poll":50,"closed":75,"loaded":75,"split":76,"decoded":976,"corrected":977,"startup":130,"received":979,"pasted":980}
```

- `source` is `mic` for the default stream, `replay` for a substitute. `cold` means this job loaded a recognizer, not that OS disk caches were cold.
- `startup` measures first toggle to recording notification. `audioMs` measures sample length, not wall time. Neither contributes to the total. `cpuMs` is worker process CPU time across all threads from just before model setup to the end of correction.
- Python uses `perf_counter()` relative to parsing the manual stop. In order, `poll`, `closed`, `loaded`, `split`, `decoded` and `corrected` mark stop consumption, stream shutdown plus audio preparation and decoding notification, model readiness, segmentation, completed recognition and completed post-processing. `loaded` equals `closed` on reuse.
- Node uses `performance.now()` relative to the controller's stop request. `received` marks the matching result callback. `pasted` marks return from inserting text into the draft, not the next screen refresh. Both F8 and `/voice` use this path.
- The summary differences adjacent worker offsets. `transport = received - corrected` is residual time on both sides of the worker interval, including scheduling, UI status, serialization and IPC. `draft = pasted - received` includes cleanup and insertion. The stage durations sum to `pasted` per row. Percentiles do not add. The script rejects missing, nonfinite or out-of-order values.
- Other statuses contain only `v` and `status`. `automatic` means no manual stop. `early` means stop before recording readiness. `failed`, `cancelled` and `incomplete` cover unsuccessful jobs and missing timing data. A killed process or failed file write can leave no record. Check attempted counts separately.

The summary groups by source and load state. It uses nearest rank, sorted observation `ceil(p × n)`, counting from one. Below 20 samples p95 equals the maximum. Even at 20, p95 is only the second largest observation. Report ranges and the number of failures. See [Privacy](PRIVACY.md) for storage and retention.
