# Roadmap

This document records planned directions for `pi-voice`. It is a working plan rather than a release commitment: priorities, designs, and wording may change after measurements and user testing.

## 1. Speech post-processing

The current post-processing layer is deterministic: built-in context-limited fixes plus literal user rules. The next work is to make the inserted text cleaner without changing what the user meant.

### Disfluency removal

Remove spoken-language noise such as filler words, repetitions, false starts, and self-repairs.

- Treat filler tokens and sentence-final modal particles as different categories. Words such as `呃` or repeated `那个` may be removable; `吗`, `呢`, and `吧` can carry the user's question or tone and must not be removed blindly.
- Keep the original recognized text and an itemized diff so a user can inspect and undo the change.
- Make the feature switchable and evaluate it separately from recognition accuracy.

### Spoken-to-written conversion

Evaluate whether an optional, constrained rewrite pass should normalize spoken syntax into readable text.

- Rewriting must preserve negation, numbers, names, commands, and the user's intent.
- Do not enable full transcript rewriting by default. First measure whether deterministic removal is enough.
- Track over-correction and semantic preservation as first-class acceptance criteria.

### Evaluation guardrails

- Maintain a small local benchmark set using synthetic or consented audio.
- Measure character error rate, proper-noun error rate, edit distance, over-correction count, and unchanged-text rate.
- Add negative and false-positive cases for every new rule or rewrite behavior.
- Consider a second local language model only after latency, memory, and hallucination costs are measured against the deterministic baseline.

## 2. Personal vocabulary from local history

Add a command that can suggest personal terms from the user's own local history. The aim is to improve future recognition through better hotwords, not to rewrite current utterances.

### Candidate extraction

- Work only from user messages, never from assistant responses or tool output.
- Extract candidate terms and phrases with frequency, recency, and project evidence.
- Filter common stopwords, paths, identifiers, secrets, and one-off recognition mistakes.
- Keep the command local and explicit. It must not send history to a remote service.

### Review and activation

- Show candidates and evidence before writing anything to `voice.json`.
- Require confirmation for each addition or bulk update; never silently modify personal terms.
- Keep personal terms separate from project-scoped terms and avoid duplicates.
- Decide whether the source is Pi session history or a separate opt-in dictation record. The plugin currently does not persist transcripts or audio.
- Document retention, deletion, and privacy behavior in [PRIVACY.md](PRIVACY.md) before persisting any history-derived data.
- Measure the effect with contextual-biasing A/B checks rather than assuming more hotwords always help.

## 3. Performance and engineering workflow

### Measure the user-visible path

Track latency from the stop-recording request to insertion into the draft.

- Report p50 and p95 end-to-end latency, separated from model RTF.
- Measure cold start, warm worker, model loading, segmentation, recognition, and post-processing separately.
- Record CPU, memory, and input duration with each benchmark so results stay comparable.

### Keep changes reproducible

- Add regression fixtures for corrections, vocabulary extraction, and latency before optimizing.
- Keep CI focused on deterministic unit tests and lockfile checks; keep microphone and real-model checks manual and explicit.
- Update `CHANGELOG.md`, `docs/ARCHITECTURE.md`, `docs/PRIVACY.md`, and `THIRD_PARTY_NOTICES.md` whenever a change affects behavior, data handling, dependencies, or the model.
- Preserve backward compatibility for existing `voice.json` files and keep configuration changes previewable.

## Open decision gates

1. Should history-based vocabulary suggestions read existing Pi sessions, an opt-in transcript record, or both?
2. Which disfluency operations are safe enough for rules, and which require a model?
3. What latency and over-correction thresholds make a rewrite pass acceptable?
4. Which vocabulary evidence threshold is high enough to reduce repeated mistakes without filling the hotword budget?
