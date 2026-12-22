# Security policy

## Supported versions

The current `main` branch and the latest `0.3.x` release are the supported line. Security fixes will be applied to `main` first; older versions are not guaranteed to receive fixes.

## Reporting a vulnerability

Once the repository is published, use GitHub's **Security → Report a vulnerability** private advisory flow. Do not open a public issue with exploit details, secrets, real audio, or personal configuration.

Include if possible:

- Affected version and operating system
- A minimal reproduction using synthetic data or redacted text
- The impact and the files or boundary involved
- Whether the issue requires local access, a malicious configuration, or a malicious worker/input

Please do not include:

- Real voice recordings or WAV files from your microphone
- Full personal transcripts or Pi conversation history
- `voice.json`, API keys, tokens, cookies, or credentials
- Local usernames, machine paths, or screenshots containing private information

Use short synthetic examples instead. Replace paths and names before attaching logs.

This is a small open-source project maintained on a best-effort basis. There is no guaranteed response time or bounty program.

## Scope

Reports about the plugin's own code and boundary behavior are in scope. Examples include:

- A malicious or malformed job event pasting text into the wrong draft
- Escape-sequence injection into Pi's TUI from worker output
- Unsafe command execution or shell injection
- Path traversal or unsafe configuration writes
- Audio being written to disk or sent over a network connection unexpectedly
- A dependency or model integrity failure caused by the setup flow

The following are usually out of scope:

- Ordinary speech-recognition accuracy, wording preferences, or missing languages
- Vulnerabilities in Pi, Windows, the microphone driver, or another extension when the plugin is not involved
- Public upstream issue reports that do not affect this plugin

## Dependencies and the model

The setup script pins Python packages through `uv.lock` and checks the model archive and extracted files against `scripts/model.sha256`. The model is downloaded separately from the upstream release and is not part of this repository's MIT license. If an upstream dependency or model has a vulnerability or license change, open a private report if it creates a risk for this plugin.

When changing a dependency, model source, checksum, or download flow, update `THIRD_PARTY_NOTICES.md` and run the relevant checks before merging.

`npm run collect` is a separate opt-in tool. Approved samples and incomplete writes in `%LOCALAPPDATA%\pi-voice\reviews` contain unencrypted audio and text. Never attach them to issue reports or include them in Git. Only use this tool on a private Windows account with trusted local storage. See [retention and cleanup](docs/PRIVACY.md).

Latency traces are local plaintext metadata. Use an opaque `PI_VOICE_TRACE` name, keep `outputs/` private, and share aggregate statistics rather than the trace. The diagnostic is disabled by default. See [data handling](docs/PRIVACY.md).

## Safe local checks

Unit tests use fake audio streams and do not access the microphone. The real-model verification script uses Windows synthetic speech; review it before running it, and do not add personal recordings to the repository.
