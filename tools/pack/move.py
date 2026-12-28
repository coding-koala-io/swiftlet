# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Copy Firefox profiles (passwords, bookmarks, history, sign-ins, add-ons, open tabs) for Swiftlet.

  move.py list [--json] --store DIR [--firefox-dir DIR ...]
  move.py copy --from PROFILE --store DIR --patches DIR --version V [--launcher F --desktop F]
  move.py main --store DIR [--set NAME | --undo]
  move.py shortcut --plan BASE64      (Windows: move.ps1 has its shortcuts made here)
  move.py menu ...      (Linux: asks which ones, copies, adds a start command and a menu entry)
  --install DIR         (Linux) instead of --store, --patches, --version, --launcher, --desktop:
                        the installed Swiftlet in DIR (its install.json)

Started by "Swiftlet move from Firefox.cmd" (Windows, move.ps1), move-from-firefox.sh (Linux)
and the browser's own import page (Settings > Import data > Firefox: everything).
Firefox's own profile is only read. A closed one is held closed while it is copied; one that is open
in Firefox is copied as it is at that moment: each database with its newest entries, read again when
Firefox wrote to it meanwhile, and checked; any other file again only when its size or time changed
while it was copied. A copy goes to
STORE/<the same folder name>: Firefox signs the search engine choice with that name, so
another name would reset it. A copy is made as <name>.copying and renamed at the end; a copy
that exists is never written over. Nothing is sent anywhere, and no value of a profile is
printed: only its name and date of last use.

The names: STORE/names.json holds {folder name: {"name", "picture", "back", "front", "other"}} of
every copy, for Swiftlet's Profiles menu, which reads only this file (written whole or not at all;
every `list` brings it up to date). Name, picture and its two colours are those of Firefox's own
profile menu. "other": Firefox does not show this profile in that menu, so Swiftlet lists it apart:
Firefox's default profile belongs to a group of profiles and this one is not in it (an old profile,
or one kept by another program).

The main copy: STORE/main.txt holds the folder name of the copy that the start command opens
instead of Swiftlet's first profile (`main --set NAME`; `main --undo` removes the file and the
first profile is used again). Both profiles stay as they are. Only plain folder names (letters,
digits, space, dot, dash, underscore) can be the main one: the Windows start file reads it.

Left out of a copy: caches, locks, old website data that Firefox put aside and never reads again
(storage/archives), crash and usage reports and their ids, experiments, the Sync
sign-in (two browsers must not be the same Sync device; sign in again), and the settings that
Swiftlet itself sets for speed and against reports. Privacy settings and the bar height the
user chose are kept.
"""
import argparse, base64, concurrent.futures, configparser, contextlib, json, os, pathlib, re, shlex, shutil, sqlite3, sys, tempfile, time

WIN = sys.platform == "win32"
SKIP = {"parent.lock", ".parentlock", "lock", "compatibility.ini", "cache2", "startupcache", "shader-cache",
        "thumbnails", "offlinecache", "jumplistcache", "datareporting", "saved-telemetry-pings", "crashes",
        "minidumps", "experimentstoredata.json", "invalidprefs.js", "signedinuser.json", "weave"}
DROP = ("toolkit.telemetry.", "datareporting.", "app.normandy.", "app.shield.", "nimbus.", "telemetry.",
        "browser.newtabpage.activity-stream.impressionid", "browser.newtabpage.activity-stream.telemetry",
        "browser.contextual-services.", "toolkit.profiles.", "browser.profiles.", "browser.backup.",
        "services.sync.", "identity.fxaccounts.account.", "identity.fxaccounts.lastsignedinuserhash", "browser.startup.homepage_override.", "toolkit.startup.")
KEEP = ("privacy.", "browser.uidensity", "browser.compactmode.show", "extensions.unifiedExtensions.button.")
USER_PREF = re.compile(r'^\s*(?:user_pref|sticky_pref|pref)\(\s*"([^"]+)"')
MAIN = "main.txt"
NAMES = "names.json"
LOOK = {"name": "name", "picture": "avatar", "back": "themeBg", "front": "themeFg"}     # ours: Firefox's column
PLAIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,199}")
INI_LINE = re.compile(r"^\s*(\[[^\]\r\n]+\]|[^=\[\r\n]+=.*)\s*$")


class Stop(Exception):
    pass


def long(p):
    """A path Windows opens also when it is longer than 260 characters."""
    p = os.path.abspath(p)
    if not WIN or p.startswith("\\\\?\\"):
        return p
    return "\\\\?\\UNC" + p[1:] if p.startswith("\\\\") else "\\\\?\\" + p


def firefox_dirs():
    if WIN:
        yield pathlib.Path(os.environ["APPDATA"], "Mozilla/Firefox")
        packages = pathlib.Path(os.environ["LOCALAPPDATA"], "Packages")   # Firefox from the Microsoft Store
        yield from (p / "LocalCache/Roaming/Mozilla/Firefox" for p in packages.glob("Mozilla.Firefox*"))
        return
    home = pathlib.Path.home()
    yield home / ".mozilla/firefox"
    yield pathlib.Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config", "mozilla/firefox")
    yield home / "snap/firefox/common/.mozilla/firefox"
    yield home / ".var/app/org.mozilla.firefox/.mozilla/firefox"


@contextlib.contextmanager
def held(profile):
    """Yields True when no browser uses the profile, and keeps it that way inside the block."""
    lock = os.path.join(profile, "parent.lock" if WIN else ".parentlock")
    if not os.path.isfile(lock):
        yield True
    elif WIN:
        import ctypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateFileW.restype = ctypes.c_void_p
        h = k.CreateFileW(ctypes.c_wchar_p(long(lock)), 0x80000000, 0, None, 3, 0x80, None)   # shared with nobody
        free = h != ctypes.c_void_p(-1).value
        try:
            yield free
        finally:
            if free:
                k.CloseHandle(ctypes.c_void_p(h))
    else:
        import fcntl
        with open(lock, "r+b") as f:
            try:
                fcntl.lockf(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                free = True
            except OSError:
                free = False
            yield free


def files_of(profile):
    """(relative path, size, time) of every file that is copied. A used profile can have 250,000 files,
    so this asks the folders, not each file."""
    todo = [("", long(profile))]
    while todo:
        rel, d = todo.pop()
        with contextlib.suppress(PermissionError), os.scandir(d) as entries:
            for e in entries:
                name = e.name.lower()
                if (not rel and name in SKIP) or (rel.lower() == "storage" and name == "archives"):
                    continue
                if e.is_dir(follow_symlinks=False):
                    if not e.is_junction():
                        todo.append((os.path.join(rel, e.name), e.path))
                elif e.is_file():       # not a socket or a broken link
                    st = e.stat()
                    yield os.path.join(rel, e.name), st.st_size, st.st_mtime_ns


def copy_file(a, b, f):
    """Copies one file of a closed profile; its name if it did not arrive complete."""
    rel, size = f[0], f[1]
    to = os.path.join(b, rel)
    shutil.copy2(os.path.join(a, rel), to)
    return rel if os.path.getsize(to) != size else None


DATABASE_ENDS = (".sqlite", ".sqlite3", ".db")


def is_database(f):
    with open(f, "rb") as h:
        return h.read(16) == b"SQLite format 3\0"


def same_bytes(source, copied, may_grow):
    """Whether source is still what was copied (or, may_grow, begins with it)."""
    with open(source, "rb") as f, open(copied, "rb") as g:
        while part := g.read(1 << 20):
            if f.read(len(part)) != part:
                return False
        return may_grow or not f.read(1)


def gone(path):
    """Whether a file is really gone: Firefox replaces some files by writing a new one and renaming
    it over the old one, and for that moment the name is missing."""
    for _ in range(10):
        if os.path.exists(path):
            return False
        time.sleep(0.05)
    return True


def copy_open(a, b, f, databases):
    """Copies one file of a profile Firefox is using; its name if that did not work.
    Any other file than a database: copied, then done when its size and time are still those of the
    list (a file Firefox wrote meanwhile is copied again); no second reading.
    A database and its newest entries (-wal, -journal) belong together: after the copy the database
    file must still be the same, byte for byte, and the -wal file, to which Firefox only adds until it
    starts it again from the beginning, must still begin with what was copied; then the copy, opened
    here, takes in the newest entries and must pass SQLite's check."""
    rel, size, mtime = f
    source, to = os.path.join(a, rel), os.path.join(b, rel)
    for tries in range(60):
        time.sleep(0.2 * bool(tries))
        try:
            if rel not in databases or not is_database(source):
                shutil.copy2(source, to)
                st = os.stat(source)
                if (st.st_size, st.st_mtime_ns) == (size, mtime):
                    return None
                size, mtime = st.st_size, st.st_mtime_ns      # written meanwhile: once more
                continue
            for x in ("-wal", "-journal", "-shm"):
                with contextlib.suppress(FileNotFoundError):
                    os.remove(to + x)
            parts = [x for x in ("", "-wal", "-journal") if x == "" or os.path.isfile(source + x)]
            for x in parts:
                shutil.copy2(source + x, to + x)
            if not all(same_bytes(source + x, to + x, x == "-wal") for x in parts):
                continue
            with contextlib.closing(sqlite3.connect(to)) as c:      # takes the newest entries into the copy
                if c.execute("PRAGMA quick_check(1)").fetchone()[0] != "ok":
                    continue
            return None
        except FileNotFoundError:
            if gone(source):        # a passing file: Firefox removed it
                for x in ("", "-wal", "-journal", "-shm"):
                    with contextlib.suppress(FileNotFoundError):
                        os.remove(to + x)
                return None
        except (sqlite3.Error, OSError):
            continue
    return rel


def groups(base):
    """The profiles of Firefox's own profile menu: [{folder: {name, picture, back, front}}], one for each group."""
    found = []
    for db in (base / "Profile Groups").glob("*.sqlite"):
        try:                            # read from a copy: SQLite may write beside the file it opens
            with tempfile.TemporaryDirectory() as t:
                for f in db.parent.glob(db.name + "*"):
                    shutil.copyfile(f, os.path.join(t, f.name))
                with contextlib.closing(sqlite3.connect(os.path.join(t, db.name))) as c:
                    c.row_factory = sqlite3.Row
                    rows = [dict(r) for r in c.execute("SELECT * FROM Profiles")]
        except (sqlite3.Error, OSError):
            continue
        found.append({os.path.normcase(os.path.abspath(base / r["path"])):
                      {k: r[c] for k, c in LOOK.items() if isinstance(r.get(c), str) and r[c]}
                      for r in rows if r.get("path")})
    return found


def main_copy(store):
    """Folder name of the copy chosen as the main one, or None."""
    with contextlib.suppress(OSError, UnicodeError):
        name = (store / MAIN).read_text(encoding="ascii").strip()
        if PLAIN.fullmatch(name) and (store / name / "prefs.js").is_file():
            return name
    return None


def set_main(store, name):
    """Makes the copy NAME the main one (None: the first profile again)."""
    if name is None:
        with contextlib.suppress(FileNotFoundError):
            (store / MAIN).unlink()
        return None
    if not PLAIN.fullmatch(name) or name.endswith((" ", ".")):
        raise Stop("its folder name has letters the start file cannot read; start it with its own shortcut")
    if not (store / name / "prefs.js").is_file():
        raise Stop("it is not copied")
    part = store / (MAIN + ".new")
    part.write_text(name, encoding="ascii")
    os.replace(part, store / MAIN)
    return name


def names_of(store):
    """What names.json says of the copies; {} when it is missing or broken."""
    with contextlib.suppress(OSError, ValueError):
        j = json.loads((store / NAMES).read_text(encoding="utf-8"))
        if isinstance(j, dict):
            j = {k: {"name": v} if isinstance(v, str) else v for k, v in j.items()}    # an earlier Swiftlet: names only
            return {k: v for k, v in j.items() if isinstance(v, dict) and isinstance(v.get("name"), str)}
    return {}


def remember_names(store, new):
    """Adds {folder name: {name, ...}} to names.json, written whole (a new file renamed over the
    old one) and only when something changes. Never makes the folder of the copies."""
    if not store.is_dir():
        return
    # a copy whose Firefox profile is gone and that has no name yet: its folder name without Firefox's 8 letters
    lost = {d.name: {"name": re.sub(r"(?i)^[a-z0-9]{8}\.(?=.)", "", d.name)} for d in store.iterdir()
            if (d / "prefs.js").is_file() and d.suffix != ".copying"}
    text = json.dumps(dict(sorted({**lost, **names_of(store), **new}.items())), ensure_ascii=True, indent=1)
    with contextlib.suppress(OSError, UnicodeError):
        if (store / NAMES).read_text(encoding="utf-8") == text:
            return
    part = store / (NAMES + ".new")
    part.write_text(text, encoding="utf-8")
    os.replace(part, store / NAMES)


def look_of(p):
    return {k: p[k] for k in (*LOOK, "other") if p.get(k)}


def in_firefox(base):
    """{folder: {name, picture, back, front, other}} of the profiles one Firefox folder knows."""
    ini = configparser.RawConfigParser(strict=False, interpolation=None)
    ini.optionxform = str
    with contextlib.suppress(OSError, configparser.Error, UnicodeError):
        # only the lines a profile list can have: a broken line does not hide the others
        text = (base / "profiles.ini").read_text(encoding="utf-8-sig")
        ini.read_string("".join(l for l in text.splitlines(keepends=True) if INI_LINE.match(l)))
    known, default = {}, set()
    for s in ini.sections():
        if s.startswith("Profile") and ini.has_option(s, "Path"):
            p = ini.get(s, "Path")
            p = base / p if ini.get(s, "IsRelative", fallback="1") == "1" else pathlib.Path(p)
            known[os.path.normcase(os.path.abspath(p))] = {"name": ini.get(s, "Name", fallback=p.name)}
        elif s.startswith("Install") and ini.has_option(s, "Default"):
            default.add(os.path.normcase(os.path.abspath(base / ini.get(s, "Default"))))
    menu = groups(base)
    for g in menu:
        for path, look in g.items():
            known[path] = {**known.get(path, {"name": os.path.basename(path)}), **look}
    # what Firefox's own menu shows: the group of the profile it starts with, when that is a real choice
    shown = {path for g in menu if len(g) > 1 and default & set(g) for path in g}
    for path, look in known.items():
        look["other"] = bool(shown) and path not in shown
    return known


def profiles(dirs, store):
    found, seen = [], set()
    main = main_copy(store)
    for base in dirs:
        for path, look in in_firefox(base).items():
            prefs = os.path.join(path, "prefs.js")
            if path in seen or not os.path.isfile(prefs):   # never used
                continue
            seen.add(path)
            real = str(pathlib.Path(path).resolve())        # the folder name as it is written on disk
            used = max(os.path.getmtime(f) for f in (prefs, os.path.join(path, "places.sqlite"),
                                                     os.path.join(path, "cookies.sqlite")) if os.path.isfile(f))
            with held(path) as free:
                state = "ready" if free else "open"
            leaf = os.path.basename(real)
            if (store / leaf).exists():
                state = "copied"
            found.append({**look, "path": real, "at": used,
                          "used": time.strftime("%Y-%m-%d", time.localtime(used)), "state": state,
                          "copy": str(store / leaf), "main": leaf == main, "plain": bool(PLAIN.fullmatch(leaf))})
    with contextlib.suppress(OSError):
        remember_names(store, {os.path.basename(p["copy"]): look_of(p) for p in found if p["state"] == "copied"})
    found.sort(key=lambda p: (p["other"], -p.pop("at")))       # the one used last first; those Firefox hides last
    return found


def swiftlet_prefs(patches):
    names = set()
    for f in pathlib.Path(patches).glob("*.patch"):
        names.update(re.findall(r'^\+pref\("([^"]+)"', f.read_text(encoding="utf-8", errors="replace"), re.M))
    if not names:
        raise Stop(f"the list of Swiftlet's own settings is missing in {patches}")
    return {n for n in names if not n.startswith(KEEP)}


def clean_prefs(text, ours):
    keep = []
    for line in text.splitlines(keepends=True):
        m = USER_PREF.match(line)
        if not (m and (m[1] in ours or m[1].lower().startswith(DROP))):
            keep.append(line)
    return "".join(keep)


def number(v):
    return [int(n) for n in re.findall(r"\d+", v.split("_")[0])[:3]]


def copy(source, store, patches, version, look=None):
    source = pathlib.Path(source).resolve()
    dest, part = store / source.name, store / (source.name + ".copying")
    if not (source / "prefs.js").is_file():
        raise Stop(f"{source} is not a Firefox profile that was used")
    if dest.exists():
        raise Stop(f"it was copied before ({dest}); remove that folder first to copy it again")
    ours = swiftlet_prefs(patches)
    m = None
    with contextlib.suppress(OSError):
        m = re.search(r"^LastVersion=(\S+)", (source / "compatibility.ini").read_text(encoding="utf-8", errors="replace"), re.M)
    if m and number(m[1]) > number(version):
        raise Stop(f"it was last used by Firefox {m[1].split('_')[0]}, newer than this Swiftlet ({version}); update Swiftlet first")
    with held(source) as free:
        todo = list(files_of(source))
        names0 = {f[0] for f in todo}
        if not free:        # these belong to a database and are copied with it
            todo = [f for f in todo if not f[0].endswith(("-wal", "-shm", "-journal"))]
        if free:
            one = copy_file
        else:
            # databases: by their name, or by the newest-entries file beside them; checked by their first bytes
            databases = {f[0] for f in todo if f[0].lower().endswith(DATABASE_ENDS)
                         or f[0] + "-wal" in names0 or f[0] + "-journal" in names0}
            one = lambda a, b, f: copy_open(a, b, f, databases)      # noqa: E731
        need = sum(f[1] for f in todo)
        if shutil.disk_usage(store).free < need + (200 << 20):
            raise Stop(f"not enough free space in {store}: {need >> 20} MB are needed")
        if part.exists():
            shutil.rmtree(long(part))       # left by a copy that was interrupted
        try:
            part.mkdir()
            a, b = long(source), long(part)
            for d in sorted({os.path.dirname(f[0]) for f in todo} - {""}):     # each folder once, not for each file
                os.makedirs(os.path.join(b, d), exist_ok=True)
            with concurrent.futures.ThreadPoolExecutor(8) as pool:      # many small files: 8 at a time
                wrong = [r for r in pool.map(lambda f: one(a, b, f), todo) if r]
            if wrong:
                raise Stop(f"{len(wrong)} files did not arrive complete")
            if not (part / "prefs.js").is_file():
                raise Stop("its settings file did not arrive")
            for n in ("prefs.js", "user.js"):
                f = part / n
                if f.is_file():
                    text = f.read_bytes().decode("utf-8", "surrogateescape")
                    f.write_bytes(clean_prefs(text, ours).encode("utf-8", "surrogateescape"))
            part.rename(dest)
        except BaseException:
            shutil.rmtree(long(part), ignore_errors=True)
            raise
    if look:
        with contextlib.suppress(OSError):
            remember_names(store, {dest.name: look})
    return dest, len(todo), need


# ------------------------------------------------------------------- Windows
def shortcut(files, target, folder, dir, icon, text, id):
    """Shortcut files that start TARGET with the profile FOLDER, through the shell's own interface
    (WScript.Shell loses letters outside the PC's code page). Nothing is compiled: Windows does not
    let PowerShell's Add-Type start its compiler in every session."""
    import ctypes
    from ctypes import byref, c_void_p, c_wchar_p
    ole = ctypes.OleDLL("ole32")

    def guid(s):
        g = (ctypes.c_byte * 16)()
        ole.CLSIDFromString(c_wchar_p(s), byref(g))
        return g

    def call(o, slot, *args):       # a method by its place in the interface; an error raises OSError
        table = ctypes.cast(o, ctypes.POINTER(ctypes.POINTER(c_void_p)))[0]
        return ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p, *(type(a) for a in args))(table[slot])(o, *args)

    def other(o, iid):
        r = c_void_p()
        call(o, 0, ctypes.pointer(guid(iid)), ctypes.pointer(r))
        return r

    def release(o):
        table = ctypes.cast(o, ctypes.POINTER(ctypes.POINTER(c_void_p)))[0]
        ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)(table[2])(o)

    class Key(ctypes.Structure):
        _fields_ = [("f", ctypes.c_byte * 16), ("pid", ctypes.c_uint32)]

    class Var(ctypes.Structure):
        _fields_ = [("vt", ctypes.c_uint16), ("r", ctypes.c_uint16 * 3), ("p", c_wchar_p), ("p2", c_void_p)]

    ole.CoInitializeEx(None, 2)
    link = c_void_p()
    ole.CoCreateInstance(byref(guid("{00021401-0000-0000-C000-000000000046}")), None, 1,
                         byref(guid("{000214F9-0000-0000-C000-000000000046}")), byref(link))    # IShellLinkW
    props = other(link, "{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}")       # IPropertyStore
    file = other(link, "{0000010B-0000-0000-C000-000000000046}")        # IPersistFile
    try:
        call(link, 20, c_wchar_p(target))                               # SetPath
        call(link, 11, c_wchar_p(f'-profile "{folder}"'))               # SetArguments
        call(link, 9, c_wchar_p(dir))                                   # SetWorkingDirectory
        call(link, 17, c_wchar_p(icon), ctypes.c_int(0))                # SetIconLocation
        call(link, 7, c_wchar_p(text))                                  # SetDescription
        call(link, 15, ctypes.c_int(7))                                 # SetShowCmd: minimized
        key = Key(guid("{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}"), 5)    # System.AppUserModel.ID
        call(props, 6, ctypes.pointer(key), ctypes.pointer(Var(vt=31, p=id)))   # SetValue (VT_LPWSTR)
        call(props, 7)                                                  # Commit
        for f in files:
            call(file, 6, c_wchar_p(f), ctypes.c_int(1))                # Save
    finally:
        for o in (file, props, link):
            release(o)


# ------------------------------------------------------------------- Linux
def add_entry(name, dest, launcher, desktop):
    """~/.local/bin/swiftlet-<name> and a menu entry "Swiftlet <name>", from the installed ones."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower())[:60].strip("-") or "profile"
    base, n = slug, 2
    while launcher.with_name(f"swiftlet-{slug}").exists():
        slug, n = f"{base}-{n}", n + 1
    text = re.sub(r"(?ms)^# main copy: begin$.*?^# main copy: end\n", "", launcher.read_text(encoding="utf-8"))
    text, hits = re.subn(r'--profile "[^"]*"', lambda _: "--profile " + shlex.quote(str(dest)), text)
    if hits != 1:
        raise Stop(f"{launcher} is not the start command install.sh wrote")
    start = launcher.with_name(f"swiftlet-{slug}")
    start.write_text(text, encoding="utf-8")
    start.chmod(0o755)
    shown = " ".join(re.sub(r"[\\\x00-\x1f\u200e\u200f\u202a-\u202e\u2066-\u2069]", " ", name).split())[:60]
    entry = desktop.read_text(encoding="utf-8").replace(f'"{launcher}"', f'"{start}"')
    entry = re.sub(r"^Name=Swiftlet$", lambda _: f"Name=Swiftlet {shown}", entry, count=1, flags=re.M)
    entry = re.sub(r"^MimeType=.*\n", "", entry, flags=re.M)    # links keep opening in the first Swiftlet
    desktop.with_name(f"swiftlet-{slug}.desktop").write_text(entry, encoding="utf-8")
    return start


def menu(a, dirs, store):
    found = profiles(dirs, store)
    if not found:
        print("No Firefox profile was found.")
        return 1
    note = {"ready": "", "open": "  (open in Firefox now)", "copied": "  (copied before)"}
    print("Your Firefox profiles:")
    for i, p in enumerate(found, 1):
        print(f"  {i}. {p['name']}  last used {p['used']}{note[p['state']]}{'  (hidden in Firefox)' * p['other']}")
    answer = a.choose or input("Which ones? (for example 1 3, or all; Enter stops) ")
    if answer.strip().lower() == "all":
        chosen = [p for p in found if p["state"] != "copied" and not p["other"]]
    else:
        chosen = [found[int(n) - 1] for n in re.findall(r"\d+", answer) if 0 < int(n) <= len(found)]
    if not chosen:
        print("Nothing was copied.")
        return 0
    bad = 0
    store.mkdir(mode=0o700, parents=True, exist_ok=True)
    store.chmod(0o700)
    for p in chosen:
        try:
            print(f"Copying {p['name']}...", flush=True)
            dest, _, _ = copy(p["path"], store, a.patches, a.version, look_of(p))
            print(f"  done. Start it from the menu (Swiftlet {p['name']}) or with: "
                  f"{add_entry(p['name'], dest, pathlib.Path(a.launcher), pathlib.Path(a.desktop))}")
        except (Stop, OSError) as e:
            bad = 1
            print(f"  NOT copied: {e}")
    print("Firefox keeps everything it had. If you use Sync, sign in to it once in each copy.")
    return bad


def installed(a):
    """--install DIR (Linux): the values install.sh wrote into DIR/install.json."""
    d = pathlib.Path(a.install).resolve()
    j = json.loads((d / "install.json").read_text(encoding="utf-8"))
    if j.get("madeBy") != "Swiftlet install.sh":
        raise Stop(f"{d} was not made by install.sh")
    ini = (d / "firefox/application.ini").read_text(encoding="utf-8", errors="replace")
    a.store = j["profile"] + " from Firefox"
    a.patches = str(d / "package/patches")
    a.version = re.search(r"^Version=(\S+)", ini, re.M)[1]
    a.launcher, a.desktop = j["launcher"], j["desktop"]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("what", choices=("list", "copy", "main", "shortcut", "menu"))
    ap.add_argument("--store")
    ap.add_argument("--install")
    ap.add_argument("--firefox-dir", action="append", help="tests: look here instead of the usual places")
    ap.add_argument("--from", dest="source")
    ap.add_argument("--set")
    ap.add_argument("--undo", action="store_true")
    for n in ("patches", "version", "launcher", "desktop", "choose", "name", "plan"):
        ap.add_argument("--" + n)
    a = ap.parse_args()
    try:
        if a.install:
            installed(a)
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(json.dumps({"ok": False, "why": f"no installed Swiftlet in {a.install} ({e})"}))
        return 1
    except Stop as e:
        print(json.dumps({"ok": False, "why": str(e)}))
        return 1
    if not a.store:
        ap.error("--store or --install is needed")
    store = pathlib.Path(a.store).resolve()
    if a.what in ("list", "menu", "copy"):        # only these look at Firefox's folders
        dirs = [pathlib.Path(d).resolve() for d in a.firefox_dir or firefox_dirs()]
    try:
        if a.what == "list":
            print(json.dumps(profiles(dirs, store)))      # plain ASCII, whatever the console's code page is
            return 0
        if a.what == "menu":
            return menu(a, dirs, store)
        if a.what == "main":
            if a.set is not None or a.undo:
                set_main(store, None if a.undo else a.set)
            print(json.dumps({"ok": True, "main": main_copy(store)}))
            return 0
        if a.what == "shortcut":
            shortcut(**json.loads(base64.b64decode(a.plan)))
            print(json.dumps({"ok": True}))
            return 0
        if a.install:
            store.mkdir(mode=0o700, parents=True, exist_ok=True)
        source = str(pathlib.Path(a.source).resolve())
        look = next((look_of(p) for p in profiles(dirs, store) if p["path"] == source), {})
        look = {**look, "name": a.name} if a.name else look
        dest, n, size = copy(a.source, store, a.patches, a.version, look)
        r = {"ok": True, "to": str(dest), "files": n, "bytes": size}
        if a.launcher and a.desktop:
            r["start"] = str(add_entry(a.name or dest.name, dest, pathlib.Path(a.launcher), pathlib.Path(a.desktop)))
        print(json.dumps(r))
        return 0
    except (Stop, OSError) as e:
        print(json.dumps({"ok": False, "why": str(e)}) if a.what in ("copy", "main", "shortcut") else f"STOPPED: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
