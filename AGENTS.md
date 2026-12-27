# Project: custom Firefox on top of official Firefox (instructions for coding agents)

Official Mozilla Firefox for Windows and Linux (Mozilla's own builds, never compiled here) plus our changes to
the JavaScript, CSS, HTML and settings packed in its two archives.

- How it fits together: `docs/ARCHITECTURE.md`. New Firefox, the plan: `docs/MERGE-FROM-FIREFOX.md`.
- Start here: `UPDATE.md` (taking a new Firefox version, repairing changes, what is never allowed).
- The changes: `patches/README.md` and `patches/series.json` (order matters, one folder each).
- Upstream (the official Firefox the changes are made for): `upstream.json`, `upstream/source`.
- One program for everything: `python -I -B tools/ff.py` (build, test, update, refit,
  refresh-adlist, package). Paths outside the project only in `config.json`.
- Tests: `tests/README.md`. (a) must pass, (b) must stay within `tests/b/limits.json`,
  (c) is information only.
- What changed in each release: `CHANGELOG.md`. Parts made by others: `THIRD-PARTY.md`.

Rules that always hold: never raise a limit, delete or weaken a test, drop a change or a
protection (sandbox, site isolation, AI control safety rules, security-list updates) to make a
test pass without the user's yes. Every browser start through the shared slot program. Ports
only those of config.json "ports" (default 8840-8849). No downloads, installs, publishing or pushing without the user's yes.
Product code is JavaScript, CSS, HTML, Fluent and prefs only (plus the helper in `helper/`).
Before anything is published: `python -I -B tools/check-release.py --words FILE PATH` must pass.
