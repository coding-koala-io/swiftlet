# tests/a/brand: what the brand change (Swiftlet) must prove

The change itself is patches/16-brand (text) and its pictures (series "files"), made by the
brand tool from brand/brand.json. `index-entry.json` holds the test entry as it was added to
tests/index.json by `tools/ff.py add-change`.

`check_brand.py FIREFOX_DIR` (no browser start, reads the archives):

| check | why |
|---|---|
| brand.ftl: -brand-shorter/short/shortcut/full/product-name = the name of brand/brand.json | window title, menus, settings, messages |
| brand.ftl: -vendor-short-name stays "Mozilla"; trademark line names the name and still credits Mozilla's Firefox | honest origin, Mozilla services keep their name |
| brand.properties: brandShorterName, brandShortName, brandFullName = the name | older code paths |
| about dialog text says "based on Mozilla Firefox" | honest origin line |
| every binary archive entry of the change is packed byte for byte and differs from official | about logos, icons, private-window logo |
| exactly one loose icon browser/chrome/icons/default/*.ico, byte-equal; browser.xhtml's root has icon="<its name>" | window and title-bar icon without touching firefox.exe |
| AI control tool title "<name> AI control" | what AI apps show |
| firefox.exe, every .dll, application.ini, platform.ini byte-identical to official | Mozilla's signature, app name and ID, DRM .sig stay valid |

Trial (25 Dec 2026, a scratch copy of the project, not committed): the brand agent's
unfinished brand.patch at that time, minus its MCPServer part (which did not fit after aishop),
plus its 11 pictures, built with `add-change` + `build --no-start`: every packing check passed
(10 archive entries replaced as binary files, 1 loose file added, every other entry and file
byte-identical to official); check_brand 36 of 37 pass (only the AI title, removed for the
trial). On our current build without the change: 23 of 37 fail.

Not covered here (needs a browser start; to add with the change): the window really shows the
icon and the title "<name>" (headless Marionette: document.title of the main window and the
root's icon attribute at run time); private windows get the icon too (brand REPORT: "to be
proven"). Task Manager name and file Properties: `swiftlet.exe` (29 Dec 2026), checked by check_brand.py
and `a.windows.install`.

## Added to the series (25 Dec 2026, change 16, last)

`check_brand.py` now runs as `a.brand.files`: 136 checks (65 pictures and the window icon), all pass on
the Swiftlet build; 77 fail on the 14-change build. The AI title part fits: the brand agent's
make_brand.py reads every file as it is after the earlier changes, and `git apply --check` of
brand.patch on the project's assembled 15-change tree exits 0.

`test_shortcuts.py` (`a.brand.shortcuts`, 5 checks, headless) proves without touching the real
Start menu that a first start writes no shortcut there:
- default `browser.bypassAutoTriggerActions` true, and Firefox's own targeting code evaluates the
  gate of the automatic pin request (PIN_FIREFOX_TASKBAR_WIN_OS_PROMPT, which first writes
  "Firefox.lnk") and of the automatic set-default request to false;
- default `browser.privateWindowSeparation.enabled` false, and the shipped source of
  `StartupOSIntegration.ensurePrivateBrowsingShortcutExists`, run in a sandbox with recording fake
  shell and taskbar services, calls nothing.
On the 15-change build all 5 fail (the fake recorded `createShortcut ... Private Browsing.lnk`).
The test profile itself sets the three guard prefs, so the browser never decides for real.
