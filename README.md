# pi-voice

Mandarin dictation for the Windows Pi terminal. The extension inserts recognized text at the current cursor position without replacing an existing draft, copying to the clipboard automatically, or sending the message for you.

[简体中文](README.zh-CN.md)

## Usage

1. After installing or updating the plugin in a running Pi session, run `/reload` once while Pi is idle. New sessions load the plugin automatically.
2. Press **F8**, wait for the recording indicator above the editor, and speak. The volume bar responds to your voice.
3. Press **F8** again to stop. The first transcription loads the local model. Press **Esc** to cancel recording or transcription.
4. Review negation words, numbers, and proper nouns in the draft. Send the message yourself.

Laptops may use **Fn + F8**. If the terminal intercepts function keys, type `/voice` in an empty editor to start and type `/voice` again to stop. Use the shortcut when there is existing draft text. Long recordings are segmented at pauses and low-volume points.

## Settings and corrections

Run `/voice-settings` in an empty editor. Use the arrow keys to move, **Enter** to open or toggle, and **Esc** to go back. Saved vocabulary, correction rules, and timing settings apply to the next dictation.

- Personal terms apply to every project. Project terms apply only when the working directory name matches the configured project name. Select an existing term to edit it, move it to the front, or confirm its removal.
- Choose **Custom correction rules** to enter a misheard phrase and the expected text. Direct replacement works for unambiguous mishearings. Conditional replacement asks for comma-separated keywords. For example, map `拍森` to `Python` with keywords `脚本，代码`; the replacement runs only when at least one keyword appears in the same original sentence. You review the rule before saving. Rules apply to every project.
- **Function-key normalization** enables built-in conversions such as `F八` to `F8`. It is enabled by default. Turning it off does not change `F8` that the model already outputs.
- Recording duration is 5 to 120 seconds. Idle release is 0 to 600 seconds; `0` exits the model process after every dictation. Both default to 120 seconds.
- The recording shortcut can be **F1** through **F12**. Only the shortcut requires `/reload` or a Pi restart. Choose another key if the terminal intercepts it or another extension uses it.

### Inspect the previous recognition

Run `/voice-last` or choose **Previous recognition** in settings. The raw text shows what the model recognized after applying term hints. The changes list shows only terms that post-processing actually modified. Use the arrow keys, **PageUp**, or **PageDown** to scroll and **Esc** to close.

- **A** adds a correction rule. You type the phrase to save; the whole transcript is never written to the configuration file.
- **C** explicitly copies the raw text to the system clipboard. OS clipboard history or sync settings may retain a copy.
- **X** confirms clearing the comparison. It does not delete the draft or any message already sent.

The plugin keeps only the latest successful transcription and its changes in memory. The next successful transcription replaces it; cancellations and failures leave it unchanged. Switching sessions, reloading, and exiting clear it. There is no recording archive setting.

### Configuration file

The settings panel writes `voice.json` in the Pi user configuration directory, by default `~/.pi/agent/voice.json`. Existing configuration files remain compatible and need not be replaced. You can also edit the file by hand, using `voice.example.json` as a reference.

- `rules` is an array of at most 128 rules. `from` and `to` are case-sensitive single-line strings of at most 64 characters each. An empty `when` array means direct replacement; otherwise provide up to 8 keywords of at most 32 characters each.
- Matching uses the original text only. Earlier matches win. At the same start position, custom rules win over built-in rules, longer source strings win over shorter ones, a matching conditional rule wins over an unconditional rule, and remaining ties follow list order. Replacements never trigger another pass.
- `hotwords` lists common terms. When present, it replaces the built-in list.
- `projects` matches the final component of Pi's current working directory, ignoring case.
- Recognition gives project terms priority, then up to 5 recent English identifiers near the end of the draft, then common terms. The model prompt has limited space, so place important terms first.
- Term hints improve recognition but do not force replacements. When the hints include `Pi` or `GitHub`, `backend/terms.py` also fixes a few common mishearings in explicit software-operation contexts such as `给派安装一个扩展`. No second language model rewrites the full transcript.

## Installation

Requirements are Windows x64, Pi, Node.js 22.19 or newer, uv, and the built-in PowerShell, curl, and tar tools. In the package directory, run:

```powershell
npm run setup
pi install .
```

Python dependencies use uv project mode. `pyproject.toml` declares direct dependencies, and `uv.lock` pins every package version. The setup script runs `uv sync --locked`, creates a standalone Python 3.12 environment, and downloads the [sherpa-onnx Qwen3-ASR 0.6B INT8 model](https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-qwen3-asr-0.6B-int8-2026-03-25.tar.bz2). It verifies SHA-256 checksums before extracting the model into `models/`. If a download is interrupted, rerun the setup script. The full archive and extracted files stay on this machine and are excluded from Git. If the local package is already configured, you do not need to run `pi install` again.

Dictation launches Python from `.venv` directly. It does not invoke uv, check dependencies, or access the network.

The network is used only to install dependencies and the model. The extension communicates with a local Python process over standard input and output, and opens the Windows default microphone only after dictation starts. Audio is processed in memory without reading conversation history or calling cloud models. After you send the draft, the text follows the settings of the current Pi session.

## Optional local review window

Ordinary Pi dictation never saves audio. Run `npm run collect` separately on Windows to measure recognition errors and spoken-language cleanup. After opting into this session, use F8 in the window to start and stop. Correct recognition errors in field ① without removing fillers. Remove only unwanted speech in ②. The second field follows the first until you edit it independently. Optionally list proper nouns once per occurrence, separated by commas. Include unchanged examples too.

Each save requires a separate confirmation. Esc discards the pending sample. The tool writes unencrypted audio and annotations under `%LOCALAPPDATA%\pi-voice\reviews` only after confirmation. It never reads Pi conversations or updates vocabulary. Run `npm run review` for aggregate results without printing transcripts. See [Privacy](docs/PRIVACY.md) for retention and cleanup.

## Checks

- `npm test` runs state-machine, vocabulary, fake audio-device, and segmentation tests without accessing the microphone. The GitHub Actions CI runs this test suite and checks the uv lockfile on Windows.
- `npm run verify` uses the Windows local Mandarin speech synthesizer and the real recognition model to check negation words and terms. Synthetic test audio is stored in `outputs/`.
- After the synthetic test passes, run `pi --offline --no-session -ne -e ./test/replay.ts`. Confirm that `REPLAY_READY` appears. Type `AB`, press the left arrow key to move the cursor between the letters, and press F8. Wait until the timer reaches `0:06`, then press F8 again. Press F9 to inspect the draft; the recognized text should appear between A and B. Press F8 again, then Esc, then F9. The draft should remain unchanged. This entry point uses synthetic audio instead of the microphone.

If `/voice` is missing, run `pi list` to check the local package and restart Pi. If recording fails, check the Windows default input device and allow desktop apps to access the microphone. If the model is missing, rerun `npm run setup` in the package directory.

## Limitations

- Windows x64 and the Windows default microphone are the supported target. Other platforms are not currently tested.
- Recognition is tuned for Mandarin and mixed Mandarin-English technical speech. Quality depends on the local model and microphone.
- Correction consists of hotword hints, a small set of context-limited built-in fixes, and literal user rules. It does not use a second language model to rewrite the transcript.
- The current interactive UI is in Chinese. Public documentation and code comments are in English, with a Simplified Chinese README.
- The extension does not archive audio. `/voice-last` uses only the latest successful transcript in memory. The standalone review window is separate.

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Privacy and data handling](docs/PRIVACY.md)
- [Contributing](CONTRIBUTING.md)
- [Security policy](SECURITY.md)
- [Third-party notices](THIRD_PARTY_NOTICES.md)
- [Roadmap](docs/ROADMAP.md)
- [Changelog](CHANGELOG.md)

## License

MIT. See [LICENSE](LICENSE).
