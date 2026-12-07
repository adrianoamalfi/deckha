## What changes and why

Explain why, not only what, and link the issue. One change per pull request; dependency updates go in their own.

## Checks

- [ ] `pytest -q`, `ruff check .` and `mypy` pass; coverage stays above 95%
- [ ] Verification level stated: device / simulator / documentation only
- [ ] CHANGELOG updated if the change is visible to users
- [ ] No secrets, tokens or local addresses in files
- [ ] I can explain every change in my own words, including parts written with an AI assistant
