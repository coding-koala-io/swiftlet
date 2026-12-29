# Contributing

Thank you for helping. Swiftlet is a set of changes on top of the official Firefox. Every change
must keep a test that proves what it achieves.

## What you need

- Python 3.12 or newer, with `psutil` (for the tests); Node.js; Git; on Windows also Windows
  PowerShell (built in).
- Mozilla's official Firefox of the version in `upstream.json` (Windows: the installed one;
  Linux: `firefox-<version>.tar.xz` unpacked).
- For the AI helper only: Rust, and a Firefox source tree of the same version (the helper is
  built offline against the crates in its `third_party/rust`). The memory test also reads one
  test video from that tree.

## Set up

1. Copy `config.example.json` to `config.json` and fill in the paths that `tools/ff.py` cannot
   find by itself (at least `firefox_source`; on Linux the `linux` part).
2. Make the ad list once (it is not part of the project; this downloads the public lists):
   `python -I -B tools/ff.py refresh-adlist`
3. Build the helper: `python -I -B tools/ff.py helper` (its hash must match `helper/helper.json`).

## The helper's hash

`helper/helper.json` pins the helper builds of this project (Windows and Linux): a local build
(`tools/ff.py helper`, offline, the same Rust and the same crates) must give exactly these bytes,
and the build, the package, `check-release.py` and the test `a.build.files` refuse any other
helper. On GitHub's machines the helper may come out with other bytes (another linker, another
build of Rust), so the release run (`.github/workflows/release.yml`) does not use the pin: it
builds the helper from source with a fixed Rust and `--locked`, writes a pin file for it
(`tools/ff.py helper-pin run-pin.json`) and names that file in the environment variable
`SWIFTLET_HELPER_PIN` for the package, the checks and the tests of that run. The package
records the hash of the helper it holds (`package/source/manifest.json`), and the release text
lists both hashes. The pin in `helper/helper.json` stays for local builds; change it only on
purpose, with a new local build.

## Build and test

    python -I -B tools/ff.py build                 # work/build/firefox, with every packing check
    python -I -B tools/ff.py test a                # pass or fail
    python -I -B tools/ff.py test b --rounds 3     # budgets (tests/b/limits.json)

On Linux: `python3 -I -B tools/ff.py build --platform linux`, then
`python3 -I -B tests/linux/run_a.py --firefox work/build/firefox --tree work/tree` for the
tests (a).
Checks without a browser (also run by CI): `python -I -B tests/check_series.py`.
Making a release: `RELEASING.md`.

`tests/README.md` lists every test and what it proves. Tests run headless; every browser start
goes through the slot program (`tools/slot.py`), and each test profile is set so that no test
writes into your real Start menu.

## Making a change

- One purpose per change: a folder `patches/NN-name/` with `change.patch`, and its entry in
  `patches/series.json` (purpose, what it achieves, the tests that prove it).
- Our code is JavaScript, CSS, HTML, Fluent and prefs only (plus the helper in `helper/`).
  Mozilla's program files are never changed (`swiftlet.exe` is a copy, made at install).
- Never, to make a test pass: raise a limit, weaken or delete a test, drop a protection (the
  sandbox, site isolation, the security-list updates, the AI control's rules).
- No new address the browser contacts by default, no partner or reporting service.
- New files of ours start with the MPL 2.0 header.
- Pictures are whole files of our own (`patches/16-brand/files/`); no Mozilla logo or mascot.
- Something a person should notice? Add one step to `STEPS` in
  `browser/components/tour/Tour.sys.mjs` (change 42, tour), with the version it comes in.
- Before you send anything: `python -I -B tools/check-release.py --words <your private words
  file> .` must pass in a clean clone of your branch (`git clone . ../check`; a working folder
  also holds builds, whose programs it refuses). It also runs without a words file, then it
  checks only programs, Mozilla files and ad lists.

## A new Firefox version

See `UPDATE.md`.

## Licence

By sending a change you agree that it is published under the Mozilla Public License 2.0.
