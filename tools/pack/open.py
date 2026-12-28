# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Windows: opens a link or file that another program hands over (Swiftlet is the default browser).

  pythonw.exe -I -S -B package\\open.py ["ADDRESS OR FILE"]

install.ps1 names this command in the registry. It starts Swiftlet with the profile that its
shortcut would use (profile-folder.txt, or the copy named in main.txt); a running Swiftlet opens
the link itself. Why not the browser directly: a badly written program can hand over a link that
carries more options for the browser. Firefox refuses those (-osint), but only when no profile is
named, and Swiftlet always names its own. So here: exactly one address or existing file, or nothing.
"""
import os, re, subprocess, sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def line(*parts):
    try:
        with open(os.path.join(*parts), encoding="mbcs") as f:
            return f.readline().strip()
    except OSError:
        return ""


def command(args, here=HERE):
    """The browser's command line, or None when it is not one plain address or file."""
    if len(args) > 1:
        return None
    if args and not re.match(r"https?://", args[0], re.I) and not (
            re.match(r'(?:[a-z]:\\|\\\\[^\\?.])', args[0], re.I) and os.path.isfile(args[0])):
        return None
    profile = line(here, "profile-folder.txt") or os.path.join(here, "profile")
    copies = profile + " from Firefox"
    main = line(copies, "main.txt")
    if main and os.path.isfile(os.path.join(copies, main, "prefs.js")):
        profile = os.path.join(copies, main)
    exe = os.path.join(here, "firefox", "firefox.exe")
    return [exe, "-profile", profile] + (["-url", args[0]] if args else [])


def main():
    cmd = command(sys.argv[1:])
    if not cmd:
        return 2
    env = dict(os.environ, MOZ_CRASHREPORTER_DISABLE="1")
    try:      # the program with Swiftlet's name; Mozilla's own file when Windows does not let it run
        subprocess.Popen([os.path.join(os.path.dirname(cmd[0]), "swiftlet.exe")] + cmd[1:], env=env)
    except OSError:
        subprocess.Popen(cmd, env=env)
    return 0


if __name__ == "__main__":
    sys.exit(main())
