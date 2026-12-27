# Taking a new Firefox into Swiftlet

Mozilla releases a new Firefox every few weeks. Swiftlet does not get those updates, or their
security fixes, by itself: each new Firefox needs a new Swiftlet release. This page is the plan.
`UPDATE.md` has every command and rule in full; read it before you do the work.

## Why this is not a `git merge`

Swiftlet is **not a git fork of Firefox**, so there is no upstream branch to pull. The project holds:

- `patches/`: our changes, one folder each, put on in a fixed order (`patches/series.json`);
- `upstream/source`: only the Firefox files that our changes touch, as they were in the last
  Firefox we used;
- `upstream.json`: which Firefox that was, with a hash of every file.

Taking a new Firefox means: put our changes on the new Firefox, one at a time, and repair the
ones that no longer fit. Nothing is compiled (only the small AI helper is, and only when its own
code changes), so a build takes seconds, not hours.

```mermaid
flowchart LR
  A[New official Firefox] --> B[ff.py update: try our changes]
  B -->|everything fits| E[ff.py build]
  B -->|some do not fit| C[TASKS.md: one task per file]
  C --> D[ff.py refit: repair one change]
  D --> B
  E --> F[Tests a and b]
  F -->|a test fails| D
  F -->|all pass| G[ff.py update --accept]
  G --> H[tools/release.py]
```

## The steps

`NEW` is the folder of the new official Firefox. Get it from Mozilla only.

| # | Do | Command | Done when |
|---|---|---|---|
| 1 | Start clean, on a branch | `git switch -c firefox-<version>` | `git status` shows nothing |
| 2 | Try our changes on the new Firefox | `python -I -B tools/ff.py update --official NEW` | exit 0: all fit. Exit 3: read `work/update/<name>/TASKS.md` |
| 3 | Repair the first change listed | `python -I -B tools/ff.py refit CHANGE --upstream work/update/<name>/source`, edit, delete the `.rej` files, then `refit CHANGE --save` | step 2 no longer lists it |
| 4 | Repeat 2 and 3 | | step 2 ends with exit 0 |
| 5 | Build | `python -I -B tools/ff.py build --official NEW --upstream work/update/<name>/source` | the packing checks pass |
| 6 | Test | `... tools/ff.py test a --firefox work/build/firefox`, then `test b --rounds 3` | all (a) pass, all (b) within limits |
| 7 | Tests with a window | `... tools/ff.py test a --window --only a.memory.rules,a.ai.visible --firefox work/build/firefox` | pass (keep your hands off the PC) |
| 8 | Accept | `python -I -B tools/ff.py update --accept <name>`, then point `config.json` at the new Firefox and build again (`UPDATE.md`, step 7) | `upstream.json` names the new Firefox and the build says BYTE-IDENTICAL |
| 9 | Linux | the same build and tests with `--platform linux` (`CONTRIBUTING.md`) | pass |
| 10 | Release | `RELEASING.md` | GitHub made the tag |

Also change the Firefox version in: `README.md`, `CHANGELOG.md`, `THIRD-PARTY.md`,
`config.example.json`, and the `linux` part of `upstream.json` (file name, address, hashes).

## Where it will break

Most of our code is in new files, and new files never clash. What clashes is the few lines we put
into Mozilla's files. In order of risk:

1. **Tab sleeping** (`04-memory`, `08-polish`): tab unloading, new-tab preloading.
2. **Removed background jobs** (`02-lean`, `07-partner`): the start-up lists. Mozilla adds new
   jobs here. A new one does not clash, it just runs; tests (b) catch it as extra requests,
   memory or modules. Then decide whether it belongs in the lean or partner change.
3. **AI control** (`00-base`): the toolbar button, and the hook that puts AI tabs in their own
   container.
4. **Name and icon** (`16-brand`): text files. Never edit this patch by hand; the brand tool
   makes it from `brand/brand.json`.
5. **The lighter look** (`18-light`): one style file with colour names from Mozilla's design. If
   Mozilla renames one, nothing clashes, but the colour gradient comes back on Windows; `a.light.look`
   catches it.

## How to decide

- **Mozilla changed the same line:** keep Mozilla's new form and put our change into it.
- **Mozilla now does what our change does:** propose dropping the change, with the test result on
  the official Firefox as proof. The owner decides.
- **Mozilla removed what we changed:** find out what replaced it before you touch anything.
- **`a.notrace.screens` fails:** the new Firefox has a new text, link or picture with Mozilla's name.
  Reword or remove it in the change `notrace`; do not add it to the allowed list to get past it.
- **A test fails after a repair:** the repair is wrong until shown otherwise. Never raise a limit
  or weaken a test to get past it.
- **Mozilla added a service that contacts a server:** it goes off only if it is a partner, advert
  or reporting service. Security lists stay on.

## Has this been tried?

Yes, with a **simulated** Firefox 163 (25 Dec 2026): two places that our changes touch were edited
in a copy of the official files (`tests/update/simulate.py`). `update` found exactly the changes
that no longer fitted, and after the repair the build and tests passed. It has **not** yet been
done with a real new Firefox. The first real one will show how much really clashes.

## Going back

Nothing is replaced until step 8. To give up, delete the branch and `work/update/<name>`. After step
8, see "Going back to the previous version" in `UPDATE.md`.
