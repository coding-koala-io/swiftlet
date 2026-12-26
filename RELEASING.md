# Making a release

A release is made by GitHub from a tag (`.github/workflows/release.yml`). It builds the AI
helper from source, builds both release files, checks them, installs each one from the built
file on a fresh Windows and Linux machine with Mozilla's official Firefox, runs the headless
tests, uninstalls, and only then publishes the release. 0.x releases are marked pre-release.

1. **A new Firefox version?** First move the project to it as `UPDATE.md` says (update, build,
   tests (a) and (b), accept). Otherwise go on.
2. **Version and changes.** Write the new version into `VERSION` (for example `0.2.0`) and add
   a `## 0.2.0` section at the top of `CHANGELOG.md`: what changed, and the Firefox version it
   needs.
3. **Check on your PC.** Build and run tests (a) (`CONTRIBUTING.md`), commit, then in a clean
   clone (`git clone . ../check`):
   `python -I -B tools/check-release.py --words <your private words file> ../check`
   (GitHub cannot run this check: the words are not published).
4. **Dry run on GitHub.** Push, then start the "release" workflow by hand (Actions, release,
   Run workflow) or push to the branch `release-test`. It does everything except publish. Fix what fails.
5. **Tag.** `git tag v0.2.0` and `git push origin v0.2.0`. The tag must be `v` + `VERSION`,
   or the run stops at its first step.
6. **Check the release page.** Two files, `SHA256SUMS` and the CHANGELOG text. Download one
   file and check it against `SHA256SUMS` as `README.md` says.
