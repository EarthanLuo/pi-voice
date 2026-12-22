# Architecture

This document explains how `pi-voice` turns microphone input into text in the Pi editor. The goal is to keep the Pi interaction layer independent from the local speech pipeline so recognition models, segmentation, and text correction can evolve without rewriting the UI integration.

## Components

```text
Pi TUI
  │
  ├── index.ts                         extension entry points and lifecycle
  ├── src/controller.ts                dictation state machine and timeouts
  ├── src/settings.ts, src/last.ts     settings and last-result dialogs
  ├── src/config.ts                    voice.json validation and atomic saves
  └── src/vocabulary.ts                per-dictation hotword selection
          │
          │ JSONL over stdin/stdout (no shell)
          ▼
  src/worker.ts ── Python subprocess ── backend/worker.py
                                             │
                       ┌─────────────────────┴───────────────────┐
                       ▼                                         ▼
          sounddevice microphone                     backend/asr.py
          (default input device)              Qwen3-ASR through sherpa-onnx
                                                         │
                                                         ▼
                                                backend/terms.py
                                             built-in and custom corrections
```

The extension runs inside the Pi process. The Python worker is started only when dictation is first requested and exits after the configured idle period.

## Dictation lifecycle

The controller owns one active job at a time. Each job has a monotonically increasing integer ID and one worker pipe identity. A worker callback is accepted only while it belongs to the current pipe and its event ID matches the active job.

```text
idle
  │ toggle or F8
  ▼
starting ──recording event──▶ recording ──second toggle──▶ stopping ──┐
  │                              │                                    │
  │                              └──maxSeconds reached───────────────┤
  │                              │                                    ▼
  └──startup timeout─────────────┼──────────────────────────────▶ decoding
                                 │                                    │
                                 │                 result or error ◀──┘
                                 ▼
                                idle
```

- `starting` to `recording` happens after the worker opens the microphone.
- F8 during `starting` sends `stop` for the same job. The worker may report `recording` and `decoding` in either order; the controller handles both.
- The worker stops itself after `maxSeconds` (5 to 120 seconds). The controller also has a watchdog at `maxSeconds + 5` seconds and a 180-second decoding timeout.
- Startup has a 30-second timeout.
- A successful `result` or an `error` returns the controller to `idle`. The worker stays warm until `idleSeconds`; `0` closes it immediately.
- `Esc`, interactive input, and session teardown close the worker. A disconnected or replaced worker cannot deliver a late result because both the pipe identity and job ID are checked.

## Worker protocol

Commands are one JSON object per line written to the Python process's standard input.

```json
{"type":"start","id":1,"hotwords":["Pi"],"rules":[{"from":"拍森","to":"Python","when":["脚本"]}],"normalizeFunctionKeys":true,"maxSeconds":120}
{"type":"stop","id":1}
```

The worker emits one JSON object per line on standard output.

```json
{"type":"recording","id":1}
{"type":"level","id":1,"seconds":1.2,"level":0.42}
{"type":"decoding","id":1}
{"type":"result","id":1,"text":"final text","raw":"model output","changes":[{"from":"拍森","to":"Python","kind":"context"}]}
{"type":"error","id":1,"message":"reason"}
```

The worker validates incoming fields, rejects unsupported or malformed start options, and stays alive after a rejected job. Unknown or malformed input lines are ignored when they cannot be associated with a job. The protocol is internal, but changes to it must update `src/controller.ts`, `src/worker.ts`, `backend/worker.py`, and their tests together.

With [latency tracing](LATENCY.md) enabled, `src/worker.ts` adds `timing: true` to the manual stop. The worker attaches a `timing` object to the matching successful result. The controller owns the timer for that job. `src/trace.ts` writes only allowlisted metrics after the paste returns, never the result object. Normal jobs retain the original protocol.

## Recognition and correction

`backend/asr.py` provides one `Recognizer` instance per worker:

- The model is loaded lazily and reused for later jobs in the same worker.
- It runs on CPU with four threads by default. The current export uses a 512-token cache and is configured for bounded segments of up to 14 seconds.
- Audio is assembled in memory as 16 kHz mono `float32` samples. Silence and very short blips are rejected before decoding.
- Long audio is split at pauses or low-energy points without overlap. Each segment is decoded through sherpa-onnx and the resulting text is joined.
- Hotwords are passed to Qwen3-ASR as recognition hints. They improve the chance of recognition; they are not forced replacements. The prompt budget is bounded.

`backend/terms.py` runs after recognition on the original text:

1. Built-in function-key normalization (`F八` to `F8` and equivalents).
2. Built-in context-limited corrections for `Pi` and `GitHub` when the relevant term is present in the hotword set.
3. User rules from `voice.json`, matched as literals, never as regular expressions.

All candidates are computed against the original text. The selected non-overlapping replacements are applied once; output is not matched again. Custom rules take priority over built-in rules at the same position, longer source strings win, matching conditional rules beat unconditional rules, and list order breaks remaining ties. Every actual change is returned in `changes` so `/voice-last` can show what post-processing did.

## Configuration and dialogs

`src/config.ts` is the single validator and persistence layer for `voice.json`:

- Defaults are applied to older files, so adding a new option does not require users to rewrite existing configuration.
- `parseConfig` rejects invalid types, oversized values, control characters, duplicate keys, and unknown shortcuts.
- `loadConfig` returns the original source text. `saveConfig` refuses to overwrite a file changed by another process and writes through a unique temporary file followed by a rename.
- Unknown top-level keys are preserved for forward compatibility.

`src/settings.ts` implements `/voice-settings` and `/voice-last` actions using Pi dialogs. `src/last.ts` reads the controller's in-memory `last` transcript; it never reads audio or persisted transcripts. `src/vocabulary.ts` builds the per-job hotword order: project terms, recent English identifiers in the draft, then personal terms, within the model prompt budget.

## Runtime and privacy boundaries

- The worker is started with a fixed Python executable under `.venv` and an argument list, without a shell. `-E` and `-s` isolate it from Python environment and user-site injection.
- Audio is held in memory only and is discarded after each job. No audio file is written by the extension.
- The extension uses standard input/output to communicate with the local Python process. Runtime recognition does not call a network service.
- The last successful transcript and its change list remain in controller memory. They are replaced by a newer successful result, cleared by the last-result clear action, and discarded on session switch, reload, and shutdown.
- Clipboard access happens only when the user explicitly selects the copy action in `/voice-last`.

## Standalone review tool

`npm run collect` runs `scripts/collect.ts` outside Pi. It builds one empty-draft start command with the same configuration and vocabulary code and passes it over stdin to `backend.collect`. The Tk window runs a `ReviewWorker` in a background thread. The normal worker emits text only. The review subclass sends one in-memory `Take` to the window instead. Only the per-sample confirmation handler calls `save_review`. The writer stages an independent directory and renames it after both files close. The window reuses its model during the session and does not measure Pi editor latency.

`npm run review` reads completed samples only. `backend.review` compares raw and corrected text against the verbatim reference, then compares that reference with the user's edited version separately. The character error rate uses summed Levenshtein distance divided by summed reference length, after NFKC normalization, case folding and keeping alphanumeric characters. A drop in filler frequency is an observation, not a classification of intent. No code path uses session history for vocabulary.

## Extension points

| Change | Files to update | Required checks |
|---|---|---|
| New setting or validation rule | `src/config.ts`, `src/settings.ts`, `voice.example.json` | Config and settings tests; ensure old files still load |
| New correction syntax or priority rule | `backend/terms.py`, worker protocol, `src/controller.ts` | Python term tests with positive and false-positive cases |
| New recognition model or backend | `backend/asr.py`, model setup and checksums, notices | Synthetic real-model check and no-microphone unit tests |
| New worker event | `backend/worker.py`, `src/worker.ts`, `src/controller.ts` | Controller transition, stale-event, and timeout tests |
| UI text or interaction change | `index.ts`, `src/settings.ts`, `src/last.ts`, `src/controller.ts` | Pi TUI replay and any affected assertions |

Keep recognition, correction, persistence, and Pi UI code separated. If an upgrade introduces network access, persisted transcripts, telemetry, exported files, or a new model download source, update `docs/PRIVACY.md`, `SECURITY.md`, and `THIRD_PARTY_NOTICES.md` in the same change.
