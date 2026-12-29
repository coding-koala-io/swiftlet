# Making a release

One command. The tests come first, the tag comes last:

    python -I -B tools/release.py 0.2.0 --words <your private words file>

It checks the project on your PC, pushes the commit to GitHub, and waits. GitHub
(`.github/workflows/release.yml`) builds the AI helper from source and both release files,
installs each one on a fresh Windows and Linux machine with Mozilla's official Firefox, runs the
headless tests and uninstalls. **Only when every test passed** does GitHub make the tag `v0.2.0`
and the release: the Windows and Linux files, `SHA256SUMS` and the CHANGELOG text. Then the
command downloads the files and checks them. A failed test means no tag and no release.

## Steps

1. **A new Firefox version?** First move the project to it as `UPDATE.md` says (update, build,
   tests (a) and (b), accept). Otherwise go on.
2. **Changes.** Add a `## 0.2.0` section at the top of `CHANGELOG.md`: what changed, and the
   Firefox version it needs. Something new for people gets one step in the What's new tour
   (`STEPS` in `browser/components/tour/Tour.sys.mjs`, `since` the new version). Commit. (The
   command writes `VERSION` itself.)
3. **Tests on your PC.** Build and run tests (a) (`CONTRIBUTING.md`). GitHub cannot run the tests
   that need a window, nor the private words check: those words are not published.
4. **Release.** Run the command above. Add `--rehearse` to do everything except tag and publish.
5. **A test failed?** Fix it, commit, run the same command again. If GitHub itself had a hiccup:
   Actions, the run, Re-run failed jobs.

## Rules

- **Versions** are `MAJOR.MINOR.PATCH` ([semantic versioning](https://semver.org)): PATCH for
  fixes, MINOR for new things or a new Firefox version. 0.x releases are marked pre-release.
- **A tag never moves** and a published release is never changed. A mistake in 0.2.0 is fixed in
  0.2.1.
- **Do not make tags by hand.** A tag you push yourself starts nothing.
- Without the command: Actions, release, Run workflow on `main`, tick the publish box.
