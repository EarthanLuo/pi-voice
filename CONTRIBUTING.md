# Contributing

Thanks for helping improve `pi-voice`. The project is intentionally small and keeps the Pi interaction layer separate from the local speech pipeline. Changes should preserve that separation and the privacy guarantees in [docs/PRIVACY.md](docs/PRIVACY.md).

## Development environment

The primary target is Windows x64 with:

- Pi 1.10.x (tested with Pi 1.10.0)
- Node.js 22.19 or newer (tested with Node.js 22.24.0)
- uv (tested with uv 0.13.15)
- Python 3.12, installed through uv from `pyproject.toml`
- PowerShell, `curl`, and `tar` for `scripts/setup.ps1`

Python dependencies are managed by uv project mode. Do not add `requirements.txt`; add direct dependencies to `pyproject.toml`, update `uv.lock` with `uv lock`, and document license changes in `THIRD_PARTY_NOTICES.md`.

## Setup and checks

From the package directory:

```powershell
npm run setup
npm test
```

`npm test` runs Node state-machine tests and Python unit tests. It does not open the microphone or download/load the full model. For recognition or model changes, also run the real local-model check:

```powershell
npm run verify
```

This uses Windows System.Speech to generate synthetic audio and checks the real local model. It writes only synthetic files under ignored `outputs/`. For an interactive Pi replay with the same synthetic audio path:

```powershell
pi --offline --no-session -ne -e ./test/replay.ts
```

Confirm `REPLAY_READY`, type `AB`, move the cursor left, press F8, wait until the timer reaches about `0:06`, press F8 again, and press F9 to inspect the draft. Then test F8 followed by Esc and F9 again: the draft must not change.

Before a pull request, run:

```powershell
git diff --check
uv lock --check
uv sync --locked --offline --check
npm test
```

If the change touches dependencies, model files, correction rules, or the worker protocol, include the relevant real-model or replay evidence in the pull request.

## Where to change what

| Area | Main files | Important tests |
|---|---|---|
| Pi command and shortcut wiring | `index.ts` | `test/controller.test.ts`, Pi TUI replay |
| Recording/decoding state and timeouts | `src/controller.ts` | `test/controller.test.ts` |
| Worker launch and JSONL framing | `src/worker.ts`, `backend/worker.py` | `test/test_worker.py`, controller tests |
| Audio capture and settings | `backend/worker.py`, `backend/asr.py` | `test/test_worker.py`, `test/test_asr.py` |
| Recognition model and segmentation | `backend/asr.py`, `scripts/setup.ps1`, `scripts/model.sha256` | `test/test_asr.py`, `npm run verify` |
| Vocabulary, built-in and user corrections | `src/vocabulary.ts`, `backend/terms.py` | `test/vocabulary.test.ts`, `test/test_terms.py` |
| Configuration validation and persistence | `src/config.ts`, `src/settings.ts` | `test/config.test.ts`, `test/settings.test.ts` |
| Dialogs and last-result comparison | `src/settings.ts`, `src/last.ts` | `test/settings.test.ts`, Pi TUI replay |
| Docs and notices | `README.md`, `README.zh-CN.md`, `docs/`, `CHANGELOG.md` | Privacy scan and link checks |

## Change rules

### Keep old configuration compatible

New options must have defaults in `src/config.ts`. Preserve unknown top-level keys when saving, and do not require users to rewrite an existing `voice.json`. Validate every external field at the config boundary rather than relying on TypeScript casts.

### Treat replacement rules as literal text

User rules are literal strings, not regular expressions. All replacements are decided against the original recognized text and applied once. Do not introduce cascading replacements or global substitutions such as replacing every `派` with `Pi`.

For a correction change, add both a positive case and a nearby false-positive case. For example, a rule that fixes `F八` must not alter `八次` or `F八号`; a context rule for `派` must not alter unrelated phrases.

### Keep the worker boundary explicit

Commands and events cross a process boundary as JSONL. Update both sides and the controller parser when adding a field or event. Keep job IDs and worker-pipe identity checks so a cancelled or replaced job cannot paste stale text. Keep the worker launch argument-based, without a shell.

### Preserve local-only audio handling

Do not add audio files, recording archives, transcript history databases, telemetry, or network calls to the runtime path without an explicit design and privacy review. Tests must use fake streams or synthetic audio, never a developer's microphone. The only clipboard action is the explicit copy action in `/voice-last`.

If a change adds persistent data, network access, a new model source, or a new subprocess, update `docs/PRIVACY.md`, `SECURITY.md`, and `THIRD_PARTY_NOTICES.md` in the same change.

### Keep dependencies locked and verifiable

- Add Python dependencies to `pyproject.toml`, run `uv lock`, and commit `uv.lock`.
- Update `scripts/model.sha256` whenever model files or their source archive change; verify the archive checksum in `scripts/setup.ps1` before extraction.
- Do not commit `models/`, `.venv/`, `outputs/`, `voice.json`, real WAV files, or machine-specific paths.
- Use generic terms in examples and tests. Do not use personal project names, workplace domains, usernames, or real transcripts in fixtures.

### UI language

The current runtime UI is Chinese for Mandarin dictation users; the public documentation and code comments/docstrings are English. If you change an interface string, check the corresponding test and update the Chinese README or English README when the behavior is user-visible.

## Pull request expectations

A pull request should:

- Explain what changed and why
- Name the boundary or module affected
- List the checks run and any check not run
- Note privacy, model, license, compatibility, or migration impact
- Keep unrelated cleanup out of the same change

Use the pull request template and issue templates. Report security problems privately as described in [SECURITY.md](SECURITY.md), not in a public issue.
