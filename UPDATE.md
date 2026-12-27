# UPDATE: taking a new official Firefox, with our changes on top

For an AI coding agent (Claude Code, Codex, ...) and for a person. Every command is run from
the project folder with Python 3 (`python -I -B tools/ff.py ...`). Paths outside the project
come only from `config.json` (copy of `config.example.json`).

The short version, with a diagram and where it usually breaks: `docs/MERGE-FROM-FIREFOX.md`.

## Words used here

- **official Firefox**: Mozilla's own build for Windows (a folder with `firefox.exe`) or Linux
  (the unpacked `firefox` folder of firefox-<version>.tar.xz). We never
  compile it; we only change the JavaScript, CSS, HTML and settings packed in its two archives
  (`omni.ja`, `browser/omni.ja`).
- **upstream**: the official Firefox our changes are made for (`upstream.json`: version, build
  id, revision, hash of every file) and the matching source files (`upstream/source`).
- **change**: one entry of `patches/series.json`, a folder `patches/NN-name/change.patch`. The
  **series** is all changes in order; `00-base` is the AI control.
- **task**: one file of one change that no longer fits the new Firefox (written by `update`).
- **tests (a)**: pass or fail. **tests (b)**: budgets, counts with a limit. **tests (c)**:
  information only, never decide. See `tests/README.md`.

## The procedure

1. **Get the new official Firefox onto this PC as a folder** (for example a copy of the
   installed one after Mozilla's update, or an unpacked official download that the user made).
   Do not download anything yourself without the user's yes.
2. **Try the series**:
   `python -I -B tools/ff.py update --official NEWDIR`
   It reads the new archives, finds every file our changes touch, takes upstream's new version
   of it, applies the changes one at a time and writes
   `work/update/<version>-<buildid>/TASKS.md` (and `tasks.json`, `upstream-changes.diff`,
   `source/` = the new upstream source). Exit 0 = everything fits, 3 = tasks to do.
3. **One task at a time.** Each task names: the change, its purpose, what it achieves, the
   file, upstream's change at that place, our parts that no longer fit, and the tests that
   prove the change. Work through the changes in series order (a later change can depend on
   an earlier one).
4. **Repair**:
   `python -I -B tools/ff.py refit CHANGE --upstream work/update/<name>/source`
   makes `work/refit/CHANGE`, a small git folder holding the state before CHANGE with every
   part of CHANGE that still fits applied, plus `.rej` files for the parts that do not.
   Redo those parts by hand so that the change still does what its purpose says, in the new
   code (do not paste old code over upstream's new code). Delete the `.rej` files. Then
   `python -I -B tools/ff.py refit CHANGE --save` writes the new `change.patch` and its hash.
   Run `update --official NEWDIR` again: the next tasks appear (or none).
   - `--upstream` is needed every time (without it the refit folder is built on the OLD
     upstream and the parts that do not fit the new one look fine).
   - `--save` writes the whole change in git's own format (index lines, function names in the
     part headers): a large diff of change.patch is normal; what counts is the diff in the
     refit folder (`git -C work/refit/CHANGE diff`).
   - When upstream changed the same line in its own way, keep upstream's form and put ours
     into it. Example (simulated 163.0, 25 Dec 2026): upstream added a second parameter
     `options = {}` to `getPreloadedBrowser(window)`, where polish had added `again = true`;
     the repair reads `options.again` and its one caller passes `{ again: false }`, instead of
     taking over upstream's parameter.
   - Two changes can fail in the same file (memory and polish in NewTabPagePreloading): repair
     the earlier one first, run `update` again, then the later one (its refit folder already
     has the repaired earlier change).
5. **Build** from the new upstream:
   `python -I -B tools/ff.py build --official NEWDIR --upstream work/update/<name>/source`
   All packing checks must pass (every official file and archive entry byte-identical except
   ours, headless start). The result replaces `work/build/firefox` (copy the old one first if
   you want to keep it). There is no comparison with config.json `reference` here: that is the
   build of the old version, so it differs by design.
6. **Test**: `python -I -B tools/ff.py test a --firefox work/build/firefox`, then
   `... test b --firefox work/build/firefox --rounds 3`. All of (a) pass, all of (b) within
   their limits. (c) may be run for information.
7. **Accept**: `python -I -B tools/ff.py update --accept <name>`. The old upstream goes to
   `upstream/previous/<version>`; `upstream.json` now describes the new Firefox. Set
   `config.json` `official` to the new folder, and `reference` to a kept copy of the build you
   just tested (outside `work/`, which the next build overwrites) with `referenceDifferences`
   removed, so that later builds are compared with it. Build once more without `--upstream`
   (`tools/ff.py build`): it must say BYTE-IDENTICAL. Commit `patches/`, `upstream/`,
   `upstream.json` (and `tests/` if a test was repaired) in this project's git (local only):
   `git add patches upstream upstream.json` and `git commit`.
8. **Package**: set `VERSION` to the next Swiftlet version (its own number, for example `0.2.0`;
   the Firefox version is not part of it), add a `CHANGELOG.md` entry with the heading
   `## <version>` that names the Firefox version it needs, then
   `python -I -B tools/ff.py package` (on Windows and on Linux) writes the release file into
   `dist/` and its line in `dist/SHA256SUMS`. Check it:
   `python -I -B tools/check-release.py --words FILE dist/<release file>`. Installing or publishing
   it only with the user's yes; publishing goes through GitHub (`RELEASING.md`).

## Never, without the user's yes in chat

- raise or remove a limit in `tests/b/limits.json`, mark a test skipped, delete or weaken a test,
  or change what a test counts;
- drop a change or a part of it, or a protection: the sandbox, site isolation, security
  checks, the AI control rules (off by default, only this PC, every client approved, visible
  sign, stop button, asking the person before paying or sending), the security-list updates;
- add an internet address that the browser contacts by default, or a partner or reporting
  service;
- change the pinned helper (`helper/helper.json`) or the ad-list exceptions;
- install, publish or push anything.

If a test fails after a repair, the repair is wrong or upstream changed what the test relies
on. Find which, with evidence (the test output, upstream's diff), and report it. A test may be
changed only when it is shown to test the same achievement as before, and that change is
reported.

## Going back to the previous version

- The browser: keep the previous `work/build/firefox` (or the installed copy; the installer
  keeps the old copy when a build fails). Nothing is switched until every check passed.
- The project: find the last commit of the old version (`git log`), then
  `git restore --source <commit> --staged --worktree -- patches upstream upstream.json`.
  This also removes files that only the new version has (for example
  `upstream/previous/<old version>`); `git checkout <commit> -- ...` would leave them.
  Point `config.json` `official` (and `reference`) back at the old folders, then `build`: it
  must say BYTE-IDENTICAL (or list exactly `referenceDifferences`), then `test`, then commit.
  Proven on 25 Dec 2026 with a simulated 163.0 (`tests/update/simulate.py`).

## Other commands

- `python -I -B tools/ff.py refresh-adlist [--force] [--from-dir DIR]`: make the ad list from
  the public lists (`tools/pack/adlist-sources.json`, the only command that uses the internet;
  `--from-dir` takes files already on disk); kept old when a list looks wrong. Result in
  `adlist/adfilter-list.txt` (not part of the project: the lists are not ours to publish); a
  build needs it. Then build and tests (a)+(b).
- `python -I -B tools/ff.py helper`: build the AI helper from `helper/` (Rust; offline, against
  the vendored crates of a Firefox source tree named in config). Its hash must stay the pinned one
  unless the user agreed to a new helper.
- Taking one group out (for a test that proves a loss, or because the user wants it out): copy
  `patches/series.json`, remove the entries, and build with that list (see tests/README.md,
  "loss proofs"). Never commit a series without a change the user did not agree to drop.
