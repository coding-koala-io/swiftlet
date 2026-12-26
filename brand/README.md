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
  re-signing); Task Manager and file Properties keep saying Firefox. A shortcut carries the icon.
