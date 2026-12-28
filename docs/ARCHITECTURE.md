# How Swiftlet is put together

Swiftlet is Mozilla's official Firefox with our changes packed into it on the user's own PC. Pages
are drawn by Mozilla's unchanged engine.

```mermaid
flowchart TB
  subgraph Project
    P[patches: our changes] --> K[Release file]
    H[helper: small Rust program] --> K
  end
  subgraph User's PC
    K --> I[install.ps1 or install.sh]
    M[Official Firefox already there] --> I
    L[Public ad lists] --> I
    I --> S[Swiftlet folder]
    S --- PR[Its own profile]
    AI[Claude, Codex, other AI app] --> HA[swiftlet-agent] --> S
  end
```

## The parts

| Part | Where | What it is |
|---|---|---|
| Changes | `patches/` | 32 ordered changes in JavaScript, CSS, HTML, text and settings. Each has a purpose and tests. List: `patches/README.md` |
| AI helper | `helper/` | `swiftlet-agent`, a small Rust relay. An AI app starts it; it talks to the browser on this PC only. The safety decisions are made in the browser |
| Builder | `tools/ff.py`, `tools/pack/` | Copies the official Firefox, puts the changes in, checks that every other file is still byte for byte Mozilla's |
| Installers | `tools/pack/` | Windows and Linux: install, update, uninstall |
| Tests | `tests/` | (a) pass or fail, (b) limits for memory, requests and processor time, (c) information. List: `tests/README.md` |
| Release | `tools/release.py`, `.github/workflows/release.yml` | Test first, tag last. See `RELEASING.md` |

## Rules that hold the design together

- Mozilla's program files are never changed, so they keep Mozilla's signature. On Windows Swiftlet runs as
  `swiftlet.exe`, a copy of `firefox.exe` made at install with only its name, version texts and pictures
  replaced (`tools/pack/ownexe.py`). `firefox.exe` stays: the DRM part looks for it by name, and it is
  used where Windows does not let the copy run.
- Windows opens links through `tools/pack/open.py`: it adds Swiftlet's profile, and passes on one plain
  address or file and nothing else.
- One purpose per change, and a test that fails without it.
- Remove before adding: speed comes mostly from taking jobs out.
- AI control is off until the person turns it on. Each app is approved once
  (the click on Connect is that approval), the AI works only in
  its own tabs, and it asks before it pays or sends.
- Files are stored exactly as they are (`.gitattributes` is `* -text`). Some of Mozilla's files
  use Windows line ends, and the changes must match them byte for byte. Do not "tidy" line ends.

## Read next

`CONTRIBUTING.md` (set up, build, test), `docs/MERGE-FROM-FIREFOX.md` (new Firefox version),
`docs/HEADLESS.md` (without a window), `RELEASING.md` (publish).
