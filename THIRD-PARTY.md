# Parts of Swiftlet made by others

Swiftlet's own code is under the Mozilla Public License 2.0 (`LICENSE`). This page lists every
part that others made, where it is in this project, and its licence. It was made from the files
themselves (the licence fields and files on disk), not from memory.

## 1. In this project (and in the release files)

| Part | Where | Made by | Licence |
|---|---|---|---|
| Firefox source files we change: the Firefox 162.0.2 release versions of the files our changes touch (JavaScript, CSS, Fluent text, build lists) | `upstream/source/` (the start of each change); in the release `package/source/head/` | Mozilla and Firefox contributors | MPL 2.0 (header in each file) |
| Our changes to those files | `patches/*/change.patch`; in the release `package/source/work/` and `package/patches/` | Swiftlet | MPL 2.0, the same as the files they change (MPL 2.0 section 3.1) |
| mozpack and parts of mozbuild (Python code that reads and writes Firefox's `omni.ja` archives) | `upstream/source/python/mozbuild/`; in the release `package/source/work/python/` | Mozilla | MPL 2.0 (header in each file) |
| `r-efi` stand-in crate: an empty stand-in copied from the Firefox tree, so the build never fetches the real crate | `helper/vendor/r-efi/` | Mozilla | MPL 2.0 (`Cargo.toml` says so) |
| Rust crates compiled into the helper `swiftlet-agent` (list in section 3) | not copied here: the helper is built from the copies in the Firefox source tree (`third_party/rust`); their licence notices are in `licenses/rust-crates.txt` | their authors | MIT, Apache 2.0, Unlicense, Unicode (all allow this use, see section 3) |
| The helper program `swiftlet-agent` (built from `helper/` and the crates above) | in the release only: `package/source/swiftlet-agent.exe` (Windows) or `package/source/swiftlet-agent` (Linux) | Swiftlet, plus the crates | MPL 2.0 for our code; the crates keep their licences |
| `adlist/adfilter.extra.txt`: 105 exception rules. One (weather.com) was found in our own breakage check. 104 are web addresses taken from Firefox's SmartBlock list (`browser/extensions/webcompat/data/shims.js`) | `adlist/` | Swiftlet; the 104 addresses come from Mozilla's file | MPL 2.0 (the 104 addresses are facts taken from an MPL 2.0 file) |
| axe-core 4.10.3 (accessibility checks of "Check this site"), the published file `axe.min.js`, unchanged | `patches/21-sitecheck/files/`; notices in `licenses/axe-core.txt` | Deque Systems | MPL 2.0; the small parts inside it are MIT |
| Mozilla's picture-in-picture test video `test-video-long.mp4` | NOT in this project. The memory test reads it from the Firefox source tree (`toolkit/components/pictureinpicture/tests/`). | Mozilla | the folder states no licence |
| Mozilla image fingerprints `tools/mozilla-fingerprints.json` | `tools/` | Swiftlet | hashes only, no Mozilla content |

Name and pictures: the name Swiftlet and the bird icon are our own work. The brand tool drew the
icon from a few curves. Every replacement picture in `patches/16-brand/files/` and
`patches/17-linux/files/` is ours. Mozilla's logos and mascot pictures are not in this project or
in the release; only the names of the archive entries they replace are listed. The wordmark SVGs
use the system fonts by name (`Segoe UI Variable Display, Segoe UI, sans-serif`). No font file
is in this project.

## 2. Not in this project: added on the user's PC at install time

| Part | Where it comes from | Licence |
|---|---|---|
| Mozilla Firefox for Windows or Linux, the official release (every program file, library and `omni.ja`) | the user's own copy from mozilla.org; Swiftlet is built from it on the user's PC and nothing of it is in this download | MPL 2.0 and others: see `about:license` in the browser. "Firefox" and the Firefox logos are Mozilla's trademarks; Swiftlet does not use the logos and is not made or endorsed by Mozilla |
| EasyList (and the Admiral part of EasyPrivacy) | downloaded from https://easylist.to by `adlist.py` at install and update | GPL 3.0 or later, or CC BY-SA 3.0 (https://easylist.to/pages/licence.html) |
| uBlock filters, uBlock filters - Unbreak, uBlock filters - Quick fixes | downloaded from https://ublockorigin.github.io/uAssets by `adlist.py` | GPL 3.0 (uAssets) |
| Python 3.12 or newer | the user's own installation; on Windows the installer copies it into the Swiftlet folder (without packages) to run the build and updates | Python Software Foundation License |

The ad lists are made into one list on the user's PC. Neither the project nor the release holds
or passes on any ad list. That is why their GPL and CC BY-SA terms do not apply to what we
publish.

## 3. Rust crates of the helper (from `helper/Cargo.lock`)

Versions and licences are as the Firefox 162.0.2 source tree's vendored copies state them
(`third_party/rust/<crate>/Cargo.toml`).

| Crate | Version | Licence |
|---|---|---|
| bitflags | 2.10.0 | MIT OR Apache-2.0 |
| block-buffer | 0.10.3 | MIT OR Apache-2.0 |
| cfg-if | 1.0.0 | MIT/Apache-2.0 |
| cpufeatures | 0.2.8 | MIT OR Apache-2.0 |
| crypto-common | 0.1.6 | MIT OR Apache-2.0 |
| digest | 0.10.7 | MIT OR Apache-2.0 |
| generic-array | 0.14.6 | MIT |
| getrandom | 0.3.3 | MIT OR Apache-2.0 |
| itoa | 1.0.15 | MIT OR Apache-2.0 |
| libc | 0.2.186 | MIT OR Apache-2.0 |
| memchr | 2.7.4 | Unlicense OR MIT |
| proc-macro2 | 1.0.101 | MIT OR Apache-2.0 (build time only) |
| quote | 1.0.40 | MIT OR Apache-2.0 (build time only) |
| r-efi | 5.999.999 | MPL-2.0 (Firefox's empty stand-in, `helper/vendor`) |
| serde | 1.0.228 | MIT OR Apache-2.0 |
| serde_core | 1.0.228 | MIT OR Apache-2.0 |
| serde_derive | 1.0.228 | MIT OR Apache-2.0 (build time only) |
| serde_json | 1.0.149 | MIT OR Apache-2.0 |
| sha2 | 0.10.8 | MIT OR Apache-2.0 |
| syn | 2.0.106 | MIT OR Apache-2.0 (build time only) |
| typenum | 1.16.0 | MIT OR Apache-2.0 |
| unicode-ident | 1.0.12 | (MIT OR Apache-2.0) AND Unicode-DFS-2016 (build time only) |
| version_check | 0.9.4 | MIT/Apache-2.0 (build time only) |
| wasi | 0.14.2+wasi-0.2.4 | Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT (WebAssembly only, not in the Windows or Linux program) |
| windows-link | 0.2.1 | MIT OR Apache-2.0 |
| windows-sys | 0.61.2 | MIT OR Apache-2.0 (Windows only) |
| wit-bindgen-rt | 0.39.0 | Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT (WebAssembly only; its vendored copy has no licence file) |
| zmij | 1.0.20 | MIT |

All of these licences allow the helper to be shipped under MPL 2.0, with the crates' notices
kept (`licenses/rust-crates.txt`). Our reading is that none of them conflicts with MPL 2.0.
The MIT licence and Apache 2.0 (section 4) ask that the notices go with every
copy of the program, so the release carries `licenses/rust-crates.txt`.
