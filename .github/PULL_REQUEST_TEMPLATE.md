## What changed

Describe the user-visible or internal change and why it is needed.

## Verification

- [ ] `npm test`
- [ ] `uv lock --check` when dependencies changed
- [ ] `npm run verify` when the model, recognition, or correction rules changed
- [ ] Pi TUI replay when the shortcut, dialog, or draft behavior changed
- [ ] Not run (explain why):

## Privacy and compatibility

- [ ] No real recordings, personal transcripts, `voice.json`, credentials, or machine paths are included.
- [ ] Existing `voice.json` files remain compatible, or the migration is documented.
- [ ] Persistent data, network, model, dependency, or license changes are reflected in `docs/PRIVACY.md`, `SECURITY.md`, and `THIRD_PARTY_NOTICES.md` as applicable.
