# brand: name and icons

The name is **Swiftlet** and the icon is a bird of our own (drawn from a few curves by the
brand tool, not taken from anywhere). `brand.json` is the one value the brand change and the
brand test (`tests/a/brand/check_brand.py`) read.

How it enters the browser:
- text parts: `patches/16-brand/change.patch` (brand.ftl, brand.properties, about dialog, window
  icon attribute, AI tool title), applied last;
- pictures: series entry `"files"` (whole archive entries of omni.ja / browser/omni.ja that replace
  the official ones, among them Mozilla's logo and mascot pictures, which are NOT in this project:
  only our replacements and the names of the entries they replace), and one loose file
  `browser/chrome/icons/default/brand-window.ico` (Windows) or `brand-window*.png` (Linux);
- the program file firefox.exe and every .dll stay Mozilla's signed files (no compiling, no
  re-signing). Windows takes the name in Task Manager, the taskbar and file Properties from the program
  file, so `tools/pack/ownexe.py` makes `swiftlet.exe` beside it on the user's PC: the same code with
  Swiftlet's name, version texts and pictures, unsigned;
- the About window's text: the brand tool still writes "Based on Mozilla Firefox { $version }" and a
  trademark line into change 16; change 36 (`patches/36-names`) replaces them, after every other
  change: "Version { $version }" with Swiftlet's own version (pref `swiftlet.version`, the project's
  VERSION written in by `tools/ff.py` at build time), no trademark line, no Mozilla links. The brand
  tool itself is not in this project; when it is next run, its About lines (trademarkInfo,
  aboutDialog-version, aboutdialog-version-arch, community-2) should be made the same way, and
  change 36 then has less to do.
