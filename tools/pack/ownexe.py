# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Windows: the program file swiftlet.exe, made on the user's PC from Mozilla's firefox.exe.

Task Manager, the taskbar and file Properties take a program's name and picture from the
program file itself. So make.py puts a second file beside firefox.exe: the same program with
Swiftlet's name and picture in its resources and without Mozilla's signature (a changed file
must not carry it). The code in it is not changed. firefox.exe stays byte for byte Mozilla's
signed file; protected video looks for it by that name.

  make(source, target, ico, name, version)    writes target; raises OSError or ValueError
  python -I -B ownexe.py SOURCE TARGET ICO NAME VERSION     the same by hand
"""
import ctypes, pathlib, struct, sys
from ctypes import wintypes as w

RT_ICON, RT_GROUP, RT_VERSION = 3, 14, 16
KEEP_GROUPS = (3, 4)     # the plain "new window" and "new tab" signs of the taskbar's jump list
LANG = 0x0409


def _kernel():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.LoadLibraryExW.restype = w.HMODULE
    k.LoadLibraryExW.argtypes = [w.LPCWSTR, w.HANDLE, w.DWORD]
    k.FreeLibrary.argtypes = [w.HMODULE]
    for n, a in (("FindResourceExW", [w.HMODULE, ctypes.c_void_p, ctypes.c_void_p, w.WORD]),
                 ("LoadResource", [w.HMODULE, ctypes.c_void_p]), ("LockResource", [ctypes.c_void_p])):
        getattr(k, n).restype = ctypes.c_void_p
        getattr(k, n).argtypes = a
    k.SizeofResource.argtypes = [w.HMODULE, ctypes.c_void_p]
    k.EnumResourceNamesW.argtypes = [w.HMODULE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    k.BeginUpdateResourceW.restype = w.HANDLE
    k.BeginUpdateResourceW.argtypes = [w.LPCWSTR, w.BOOL]
    k.UpdateResourceW.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p, w.WORD, ctypes.c_char_p, w.DWORD]
    k.EndUpdateResourceW.argtypes = [w.HANDLE, w.BOOL]
    return k


def read(path, kinds=(RT_ICON, RT_GROUP, RT_VERSION)):
    """{(type, id): bytes} of the numbered resources of a program file."""
    k = _kernel()
    h = k.LoadLibraryExW(str(path), None, 2)          # LOAD_LIBRARY_AS_DATAFILE: nothing runs
    if not h:
        raise ctypes.WinError(ctypes.get_last_error())
    found = []

    @ctypes.WINFUNCTYPE(w.BOOL, w.HMODULE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
    def each(_m, t, n, _p):
        if n and n < 65536:
            found.append((t, n))
        return True
    try:
        for t in kinds:
            k.EnumResourceNamesW(h, t, each, None)
        out = {}
        for t, n in found:
            r = k.FindResourceExW(h, t, n, LANG)
            if r:
                out[t, n] = ctypes.string_at(k.LockResource(k.LoadResource(h, r)), k.SizeofResource(h, r))
        return out
    finally:
        k.FreeLibrary(h)


def unsigned(data):
    """The program without its signature block (which must be the end of the file)."""
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if data[:2] != b"MZ" or data[pe:pe + 4] != b"PE\0\0" or struct.unpack_from("<H", data, pe + 24)[0] != 0x20B:
        raise ValueError("not a 64-bit Windows program")
    entry = pe + 24 + 112 + 4 * 8                      # data directory 4: the certificate table
    at, size = struct.unpack_from("<II", data, entry)
    out = bytearray(data)
    if at:
        if at + size != len(data):
            raise ValueError("the signature is not at the end of the file")
        out = out[:at]
        struct.pack_into("<II", out, entry, 0, 0)
    struct.pack_into("<I", out, pe + 24 + 64, 0)       # checksum: not used for programs
    return bytes(out)


def sections(path):
    """{name: sha256} of the parts of a program, without its resources and what only says where they lie."""
    import hashlib
    d = pathlib.Path(path).read_bytes()
    pe = struct.unpack_from("<I", d, 0x3C)[0]
    count, extra = struct.unpack_from("<H", d, pe + 6)[0], struct.unpack_from("<H", d, pe + 20)[0]
    out = {}
    for i in range(count):
        at = pe + 24 + extra + 40 * i
        size, start = struct.unpack_from("<II", d, at + 16)
        name = d[at:at + 8].rstrip(b"\0").decode()
        if name != ".rsrc":
            out[name] = hashlib.sha256(d[start:start + size]).hexdigest()
    return out


def _block(key, value=b"", text=False, kids=()):
    """One block of a version resource; every part starts at a multiple of 4."""
    pad = lambda b: b + b"\0" * (-len(b) % 4)
    body = pad(b"\0" * 6 + key.encode("utf-16-le") + b"\0\0")[6:] + value
    for kid in kids:
        body = pad(b"\0" * 6 + body)[6:] + kid
    return struct.pack("<HHH", len(body) + 6, len(value) // 2 if text else len(value), int(text)) + body


def version_block(old, strings):
    at = old.find(struct.pack("<I", 0xFEEF04BD))
    if at < 0:
        raise ValueError("no version block")
    table = [_block(k, v.encode("utf-16-le") + b"\0\0", True) for k, v in strings.items()]
    return _block("VS_VERSION_INFO", old[at:at + 52], kids=(
        _block("StringFileInfo", text=True, kids=(_block("040904b0", text=True, kids=table),)),
        _block("VarFileInfo", text=True, kids=(_block("Translation", struct.pack("<HH", LANG, 1200)),))))


def make(source, target, ico, name, version):
    source, target = pathlib.Path(source), pathlib.Path(target)
    old = read(source)
    pictures = pathlib.Path(ico).read_bytes()
    n = struct.unpack_from("<H", pictures, 4)[0]
    keep = {struct.unpack_from("<H", old[RT_GROUP, g], 6 + 14 * i + 12)[0] for g in KEEP_GROUPS if (RT_GROUP, g) in old
            for i in range(struct.unpack_from("<H", old[RT_GROUP, g], 4)[0])}
    new = {}
    group = pictures[:6]
    ids = iter(i for i in range(1, 1000) if i not in keep)
    for i in range(n):
        head, size, at = struct.unpack_from("<8sII", pictures, 6 + 16 * i)
        id = next(ids)
        new[RT_ICON, id] = pictures[at:at + size]
        group += head + struct.pack("<IH", size, id)
    for t, id in old:
        if t == RT_ICON and id not in keep:
            new.setdefault((t, id), None)               # Mozilla's own pictures go
        elif t == RT_GROUP and id not in KEEP_GROUPS:
            new[t, id] = group
    new[RT_VERSION, 1] = version_block(old[RT_VERSION, 1], {
        "CompanyName": f"{name} project",
        "FileDescription": name,
        "FileVersion": version,
        "InternalName": name,
        "LegalCopyright": "Mozilla and Firefox contributors; Mozilla Public License 2.0",
        "OriginalFilename": target.name,
        "ProductName": name,
        "ProductVersion": version,
        "Comments": f"{name} is based on Mozilla Firefox. It is not made or supported by Mozilla.",
    })
    target.write_bytes(unsigned(source.read_bytes()))
    k = _kernel()
    h = k.BeginUpdateResourceW(str(target), False)
    ok = bool(h) and all(k.UpdateResourceW(h, t, id, LANG, data, len(data or b"")) for (t, id), data in new.items())
    if not (h and k.EndUpdateResourceW(h, not ok) and ok):
        e = ctypes.WinError(ctypes.get_last_error())
        target.unlink(missing_ok=True)
        raise e


if __name__ == "__main__":
    make(*sys.argv[1:6])
