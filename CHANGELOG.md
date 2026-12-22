# Changelog

All notable changes are documented here. This project follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and uses semantic versioning once releases are published.

## [Unreleased]

### Added

- Architecture, privacy, security, contribution, third-party notice, and changelog documentation.
- Windows CI workflow and repository issue and pull-request templates.
- Standalone Windows sample collection with per-sample confirmation and local aggregate recognition and cleanup metrics. Regular Pi dictation remains memory-only.
- Opt-in local stop-to-draft latency measurements, a Windows Pi replay driver and a cold/warm JSONL summary script. See [Latency](docs/LATENCY.md).
- Roadmap for speech post-processing, history-based vocabulary suggestions, latency measurements, and maintenance workflow.

## [0.3.0] - 2026-12-21

### Added

- Offline Mandarin dictation for the Pi terminal on Windows, toggled with F8, `/voice`, or `Esc` to cancel.
- Local CPU recognition through sherpa-onnx and Qwen3-ASR 0.6B INT8, with bounded 16 kHz audio capture, silence trimming, long-audio segmentation, and lazy model loading.
- Cursor insertion into the current Pi draft without replacing existing text, changing the clipboard, or sending automatically.
- `/voice-settings` for personal terms, project terms, direct and conditional correction rules, function-key normalization, recording time, idle release, and F1-F12 shortcut selection.
- `/voice-last` to compare raw recognition output, final text, and the exact post-processing changes, with explicit actions to add a rule, copy raw text, or clear the in-memory record.
- Built-in normalization for spoken function keys such as `F八` to `F8`, plus context-limited built-in corrections for Pi and GitHub terminology.
- Synthetic-audio verification and a real Pi terminal replay test that do not use the user's microphone.

### Changed

- Python dependencies moved to uv project mode with `pyproject.toml` and `uv.lock`; `requirements.txt` was removed.
- Public documentation and code docstrings are in English, with a Simplified Chinese README retained.

### Fixed

- A late worker result, cancellation, or stale worker exit cannot paste into a newer dictation or replace the current job.
- Repeated replacement rules no longer trigger cascading replacements on their own output.
- Function-key normalization handles `F八` through `F十二` without rewriting ordinary Chinese numerals.

### Security

- Example configuration, default hotwords, and tests use generic terms instead of project-specific vocabulary.
- Audio remains in memory only. The plugin stores configuration in `voice.json` and keeps the last successful transcript in memory only.
- Model downloads are verified with pinned SHA-256 checksums before use.
