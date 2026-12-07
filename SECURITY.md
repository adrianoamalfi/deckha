# Security policy

DeckHA runs next to Home Assistant and holds its access token, and its web editor listens on your
network. Please treat a security problem as more serious than an ordinary bug.

## Report a vulnerability

Do **not** open a public issue, pull request or discussion about it. Report it privately with a
[GitHub security advisory](https://github.com/adrianoamalfi/deckha/security/advisories/new).

Please include the version (`deckha --version`), how you installed it, the steps to reproduce, and
what an attacker could do. Remove tokens and addresses of your home from anything you attach.

DeckHA is an alpha, maintained by one person: expect an answer within about a week, and a fix
in the next release when the report is confirmed.

## Supported versions

Only the latest release receives fixes.

## What DeckHA does to protect you

- The Home Assistant token never enters the diagnostic report, and backups redact it.
- A browser must be paired with a short-lived code shown on the deck before it can use the web
  editor, and repeated wrong codes make it wait.
- Dependencies are checked every week for known vulnerabilities.
