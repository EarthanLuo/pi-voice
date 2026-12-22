# Privacy and data handling

`pi-voice` is designed for local Mandarin dictation inside the Pi terminal. This page describes what the plugin stores, where data goes, and what remains outside the plugin's control.

## Short version

- User audio is processed in memory and is not saved as a recording file.
- Speech recognition happens locally. The plugin does not upload audio or call a cloud API.
- The plugin writes configuration to `voice.json` and keeps the latest successful transcript in memory only.
- The final text enters the Pi draft only after the user requests dictation. Sending the draft is still a normal Pi action and is governed by Pi's current provider and settings.
- The system clipboard is changed only when the user explicitly selects the copy action in `/voice-last`.

## Data flow

```text
Windows default microphone
        │
        ▼
RAM buffer in the Python worker
        │  (no file write)
        ▼
local Qwen3-ASR model through sherpa-onnx
        │
        ▼
in-memory post-processing rules in backend/terms.py
        │
        ▼
Pi editor draft
        │
        └── user reviews and sends the message
```

The worker receives bounded audio through `sounddevice`. It keeps 16 kHz mono samples in memory for the current job and releases them after recognition. It does not write the samples to disk. The worker exits when dictation is cancelled, Pi shuts down, or the configured idle period expires.

## Stored data

| Location | Contents | Retention |
|---|---|---|
| Pi agent directory `voice.json` | Shortcut, timing settings, hotwords, project terms, correction rules | Until the user edits or deletes the file |
| Pi process memory | Latest successful `raw`, `text`, and `changes` values | Until the next successful dictation, clear action, reload, session switch, or exit |
| Package `models/` | Downloaded model files and archive, created by setup | Local developer/user files; excluded from Git |
| Package `.venv/` | Python packages managed by uv | Local environment; excluded from Git |
| Package `outputs/` | Synthetic test audio, test logs and [optional local latency traces](LATENCY.md) | Local artifacts; excluded from Git until you remove them |
| Your real dictation | Audio buffer only | Discarded after the job; no recording archive |

`voice.json` is plain text. It should not contain secrets, personal recordings, or sensitive transcripts. It is written with a unique temporary file and renamed into place; on platforms that honor file modes, the temporary file is requested with mode `0600`.

The latency diagnostic is off by default. Starting Pi with a valid `PI_VOICE_TRACE` name appends status and timing metadata to `outputs/voice-<name>.jsonl`. This reveals usage, duration, CPU time, model reuse and input source. It does not include wall-clock timestamps, paths, message text, rules, audio or transcripts. The file is not encrypted or automatically rotated. Use an opaque name and a trusted local directory. Closing Pi stops that process from logging. Unset the variable before starting another session. Remove the file yourself when finished.

## What is not persisted

The plugin does not create a recording history, transcript database, audio archive, telemetry stream, or upload queue. `/voice-last` reads the controller's in-memory record, not a file. Pressing `X` clears that record after confirmation. Cancelling or failing a job does not replace the previous successful record.

The extension drains the worker process's standard error without writing a plugin log file. Error messages from the worker can be shown as Pi notifications; they are local UI text.

## Pi, clipboard, and network boundaries

Pi itself is the host application. Once the user sends a draft, the resulting message follows Pi's configured model, provider, and session storage rules. This is outside the plugin's local-only audio pipeline. Do not describe the plugin as preventing Pi from sending user-approved messages.

`/voice-last` offers a copy action. That action calls Pi's clipboard helper only after the user presses `C`; the operating system clipboard, clipboard history, or sync tools may retain a copy.

The setup script uses the network to fetch uv packages and the model archive. The runtime worker uses standard input/output only. The extension does not open an HTTP connection. A future feature that adds network access, analytics, crash uploads, remote models, or file export must update this document before release.

## Deleting local data

- Clear the last transcript with `X` in `/voice-last`, or end/reload the Pi session.
- Remove or edit saved settings in `voice.json`.
- Remove local model files and the archive under `models/` if you no longer want the local model; rerun setup when needed.
- Remove `outputs/` test artifacts when they are no longer needed.

The plugin has no user audio files to delete because it does not create them.

## Trust assumptions and limits

- The extension runs with the same permissions as the Pi process. Install it only from a source you trust.
- The model is downloaded from a pinned URL and checked against `scripts/model.sha256` during setup. The runtime worker trusts the already-installed local files.
- The plugin uses the Windows default input device. Access is controlled by Windows microphone permissions.
- This is not a sandbox or a hardened secrets manager. Treat local configuration and the host machine as trusted, and do not put secrets into hotwords or correction rules.
