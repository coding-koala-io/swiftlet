# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Firefox launch, Marionette transport and process accounting."""

import configparser
import contextlib
import ctypes
import json
import os
from pathlib import Path
import socket
import subprocess
import threading
import sys
import time
import uuid

import psutil


class BenchmarkError(Exception):
    pass


START_MENU_GUARD = {"browser.bypassAutoTriggerActions": True,
                    "browser.privacySegmentation.createdShortcut": True,
                    "browser.shell.customIcon.perUserStartMenuShortcutCreated": True}

def until(check, timeout, description, interval=0.1):
    deadline = time.monotonic() + timeout
    wake = threading.Event()
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise BenchmarkError(f"Timed out waiting for {description} ({timeout:g}s)")
        result = check(remaining)
        if result is not None and result is not False:
            return result
        wake.wait(min(interval, max(0, deadline - time.monotonic())))


class Marionette:
    MAX_FRAME = 32 * 1024 * 1024

    def __init__(self, connection):
        self.socket = connection
        self.buffer = bytearray()
        self.sequence = 0

    def receive(self, deadline):
        def read():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Marionette frame timed out")
            self.socket.settimeout(remaining)
            chunk = self.socket.recv(65536)
            if not chunk:
                raise BenchmarkError("Marionette closed its connection")
            self.buffer.extend(chunk)

        while b":" not in self.buffer:
            if len(self.buffer) > 10:
                raise BenchmarkError("Invalid Marionette length prefix")
            read()
        prefix, _, _ = self.buffer.partition(b":")
        if not prefix.isdigit() or len(prefix) > 10:
            raise BenchmarkError("Invalid Marionette length prefix")
        length = int(prefix)
        if length < 1 or length > self.MAX_FRAME:
            raise BenchmarkError(f"Invalid Marionette frame size {length}")
        offset = len(prefix) + 1
        end = offset + length
        while len(self.buffer) < end:
            read()
        payload = self.buffer[offset:end]
        del self.buffer[:end]
        try:
            return json.loads(payload)
        except (ValueError, UnicodeError) as exc:
            raise BenchmarkError("Invalid JSON from Marionette") from exc

    def hello(self, timeout):
        greeting = self.receive(time.monotonic() + timeout)
        if not isinstance(greeting, dict) or (
            greeting.get("applicationType"), greeting.get("marionetteProtocol")
        ) != ("gecko", 3):
            raise BenchmarkError(f"Unsupported Marionette greeting: {greeting!r}")

    def call(self, name, params=None, timeout=30):
        self.sequence += 1
        payload = json.dumps([0, self.sequence, name, params or {}],
                             ensure_ascii=False).encode("utf-8")
        deadline = time.monotonic() + timeout
        self.socket.settimeout(timeout)
        self.socket.sendall(str(len(payload)).encode("ascii") + b":" + payload)
        reply = self.receive(deadline)
        if not isinstance(reply, list) or len(reply) != 4 or reply[:2] != [1, self.sequence]:
            raise BenchmarkError(f"Unexpected response to {name}")
        error, result = reply[2:]
        if error is not None:
            if isinstance(error, dict):
                error = f"{error.get('error', 'unknown error')}: {error.get('message', '')}"
            raise BenchmarkError(f"{name} failed: {error}")
        return result


def parent_map():
    """Return {pid: parent pid} from one system snapshot."""
    snapshot = getattr(psutil, "_ppid_map", None)
    if snapshot is not None:
        return dict(snapshot())
    return {process.pid: process.info["ppid"]
            for process in psutil.process_iter(["ppid"]) if process.info["ppid"] is not None}


def creation_time(pid):
    """Creation time of a PID; raises NoSuchProcess or AccessDenied."""
    return psutil.Process(pid).create_time()


def launch_marker(pid):
    """The launch token in a process environment, "" if absent, None if unreadable."""
    try:
        return psutil.Process(pid).environ().get(LAUNCH_VARIABLE, "")
    except psutil.AccessDenied:
        return None
    except psutil.NoSuchProcess:
        return ""


LAUNCH_VARIABLE = "FFBENCH_LAUNCH"


class Member:
    def __init__(self, pid, created, seen):
        self.pid = pid
        self.created = created
        self.last_alive = seen
        self.alive = True
        self.process = None

    @property
    def identity(self):
        return self.pid, self.created


class ProcessTree:
    """Processes owned by one launch.

    A process joins only as a direct child of a member, when the child was
    created after the member and while the member was still known to hold its
    PID (it is alive in the same snapshot, or the child predates the last
    snapshot in which the member was seen alive). This is applied level by level.
    On Linux the tool is a child subreaper, so a detached descendant can instead
    appear as the tool's own child; it joins only if it was created after the
    launch and carries this launch's token in its environment.
    A process whose parent is a member that exited, and that was created after that
    member but too late to be confirmed, is listed as uncertain so the trial fails.
    Anything whose ownership cannot be confirmed is never touched.
    """

    def __init__(self, root, token=None, adopter=None, parents=parent_map,
                 created_at=creation_time, marker=None, clock=time.time):
        self.parents = parents
        self.created_at = created_at
        self.marker = marker or launch_marker
        self.clock = clock
        self.token = token
        self.adopter = adopter
        now = clock()
        self.root = Member(root.pid, created_at(root.pid), now)
        self.root.process = root if isinstance(root, psutil.Process) else None
        self.members = {self.root.identity: self.root}
        self.uncertain = {}
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.worker = threading.Thread(target=self.track, daemon=True)

    def owner_of(self, ppid, created):
        for member in self.members.values():
            if member.pid == ppid and created >= member.created and (
                    member.alive or created <= member.last_alive):
                return member
        return None

    def scan(self):
        seen = self.clock()
        table = self.parents()
        times = {}

        def created(pid):
            if pid not in times:
                try:
                    times[pid] = self.created_at(pid)
                except psutil.NoSuchProcess:
                    times[pid] = False
                except psutil.AccessDenied:
                    times[pid] = None
            return times[pid]

        for member in self.members.values():
            member.alive = member.pid in table and created(member.pid) == member.created
            if member.alive:
                member.last_alive = seen
        self.uncertain = {pid: reason for pid, reason in self.uncertain.items() if pid in table}
        changed = True
        while changed:
            changed = False
            member_pids = {member.pid for member in self.members.values()}
            for pid, ppid in table.items():
                if pid == ppid or (ppid not in member_pids and ppid != self.adopter):
                    continue
                when = created(pid)
                if when is False or (pid, when) in self.members:
                    continue
                if when is None:
                    self.uncertain[pid] = "its creation time cannot be read"
                    continue
                if ppid in member_pids:
                    if self.owner_of(ppid, when) is None:
                        # A member may have started this process and exited between
                        # two scans; it cannot be confirmed, so it is reported, never touched.
                        if any(member.pid == ppid and not member.alive
                               and when >= member.created for member in self.members.values()):
                            self.uncertain[pid] = (f"its parent {ppid} exited before the "
                                                   "process could be checked")
                        continue
                elif when < self.root.created:
                    continue
                else:
                    marker = self.marker(pid)
                    if marker is None:
                        if self.has_ended(pid):   # only its entry in the process list is left
                            self.uncertain.pop(pid, None)
                            continue
                        self.uncertain[pid] = "its launch token cannot be read"
                        continue
                    if marker != self.token:
                        continue
                member = Member(pid, when, seen)
                self.members[member.identity] = member
                self.uncertain.pop(pid, None)
                changed = True

    def collect(self):
        """Live members; members that exited are remembered as parents."""
        with self.lock:
            self.scan()
            live = []
            for member in self.members.values():
                if not member.alive:
                    continue
                if member.process is None:
                    try:
                        process = psutil.Process(member.pid)
                        if process.create_time() != member.created:
                            member.alive = False
                            continue
                        member.process = process
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        member.alive = False
                        continue
                if self.is_live(member.process):
                    live.append(member.process)
                else:
                    member.alive = False
            return live

    def owned(self):
        """Every (pid, creation time) that joined this launch's tree."""
        with self.lock:
            return sorted([member.pid, member.created] for member in self.members.values())

    def left_over(self):
        rows = [f"{member.pid} (owned, still running)"
                for member in self.members.values() if member.alive]
        rows += [f"{pid} (ownership uncertain: {reason})" for pid, reason in self.uncertain.items()]
        return rows

    def has_ended(self, pid):
        try:
            return not self.is_live(psutil.Process(pid))
        except psutil.NoSuchProcess:
            return True
        except psutil.AccessDenied:
            return False

    @staticmethod
    def is_live(process):
        try:
            return process.is_running() and process.status() != psutil.STATUS_ZOMBIE
        except (psutil.NoSuchProcess, psutil.ZombieProcess):
            return False
        except psutil.AccessDenied:
            return True

    def track(self):
        while not self.stop.is_set():
            self.collect()
            self.stop.wait(0.1)

    def listener_hosts(self, port):
        hosts = set()
        for process in self.collect():
            try:
                get_connections = getattr(process, "net_connections", None)
                if get_connections is None:
                    get_connections = process.connections
                connections = get_connections(kind="tcp")
                if process.is_running():
                    hosts.update(
                        conn.laddr.ip for conn in connections
                        if conn.status == psutil.CONN_LISTEN and conn.laddr.port == port
                        and conn.laddr.ip in {"127.0.0.1", "::1"}
                    )
            except (psutil.NoSuchProcess, psutil.ZombieProcess, psutil.AccessDenied):
                # One unreadable process must not end the wait for the listener.
                continue
        return sorted(hosts)

    def signal(self, member, operation):
        """Recheck identity immediately before acting; never act on a mismatch."""
        try:
            current = psutil.Process(member.pid)
            if current.create_time() != member.created:
                member.alive = False
                return
            getattr(current, operation)()
        except (psutil.NoSuchProcess, psutil.ZombieProcess):
            member.alive = False
        except psutil.AccessDenied:
            pass

    def reap(self):
        """Collect exit status of adopted descendants so no zombie is left."""
        if self.adopter is None or not hasattr(os, "waitpid"):
            return
        table = self.parents()
        for member in self.members.values():
            if member is self.root or table.get(member.pid) != self.adopter:
                continue
            try:
                if self.created_at(member.pid) == member.created:
                    os.waitpid(member.pid, os.WNOHANG)
            except (psutil.Error, ChildProcessError, OSError):
                continue

    def terminate(self):
        self.stop.set()
        if self.worker.ident is not None:
            self.worker.join(timeout=2)
        for operation, timeout in (("terminate", 5), ("kill", 5)):
            processes = self.collect()
            if not processes:
                break
            with self.lock:
                targets = [member for member in self.members.values() if member.alive]
                for member in targets:
                    self.signal(member, operation)
            psutil.wait_procs([member.process for member in targets
                               if member.process is not None], timeout=timeout)
            self.reap()
        self.collect()
        self.reap()
        left = self.left_over()
        if left:
            raise BenchmarkError("Processes left over after cleanup: " + ", ".join(left))


def enable_subreaper():
    """Linux: adopt orphaned descendants (such as the detached crash helper)."""
    if not sys.platform.startswith("linux"):
        return None
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(36, 1, 0, 0, 0) != 0:  # PR_SET_CHILD_SUBREAPER
        raise BenchmarkError(f"prctl(PR_SET_CHILD_SUBREAPER) failed: errno {ctypes.get_errno()}")
    return os.getpid()


def free_port():
    """A free port; inside this project only from FFP_MARIONETTE_PORTS (e.g. "8845-8849", from config.json "ports"),
    so every listener of a test stays in the project's own port range."""
    rng = os.environ.get("FFP_MARIONETTE_PORTS")
    if not rng:
        with socket.socket() as server:
            server.bind(("127.0.0.1", 0))
            return server.getsockname()[1]
    lo, hi = (int(x) for x in rng.split("-"))
    for port in range(lo, hi + 1):
        with socket.socket() as server:
            if os.name != "nt":
                # Linux refuses bind() while an old connection of the port is in TIME_WAIT (60 s);
                # Firefox's own listener may take such a port, so only a real listener counts as taken
                server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                server.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise BenchmarkError(f"no free port in {rng}")


BUILD_IDENTITY = """
const {AppConstants} = ChromeUtils.importESModule("resource://gre/modules/AppConstants.sys.mjs");
return {update_channel: AppConstants.MOZ_UPDATE_CHANNEL, official_build: AppConstants.MOZILLA_OFFICIAL,
        official_branding: AppConstants.MOZ_OFFICIAL_BRANDING,
        crash_reporter: AppConstants.MOZ_CRASHREPORTER, debug: AppConstants.DEBUG};
"""

# BrowserGlue resolves this promise right after it notifies
# "browser-startup-idle-tasks-finished" (browser/components/BrowserGlue.sys.mjs).
IDLE_TASKS = """
const done = arguments[arguments.length - 1];
let glue;
for (const url of ["moz-src:///browser/components/BrowserGlue.sys.mjs",
                   "resource:///modules/BrowserGlue.sys.mjs"]) {
    try { glue = ChromeUtils.importESModule(url); break; } catch (error) {}
}
if (!glue?.BrowserInitState?.startupIdleTaskPromise) {
    done("BrowserGlue's startup idle-task promise is not available");
} else {
    glue.BrowserInitState.startupIdleTaskPromise.then(() => done(true), (error) => done(String(error)));
}
"""

TAB_STATES = """
const win = Services.wm.getMostRecentWindow("navigator:browser");
return win.gBrowser.tabs.map((tab) => ({
    url: tab.linkedBrowser.currentURI.spec,
    loaded: Boolean(tab.linkedPanel) && !tab.hasAttribute("pending")
        && Boolean(tab.linkedBrowser.frameLoader) && !tab.hasAttribute("busy"),
    crashed: tab.hasAttribute("crashed"),
}));
"""

CLOCK_TOLERANCE_MS = 50


class Firefox:
    def __init__(self, binary, profile, preferences, headless, startup_url=None,
                 profile_files=None):
        self.binary = binary
        # Extra files written into the new profile before launch, {name: text}
        # (the HTTP/2 test's one-site certificate exception, cert_override.txt).
        self.profile_files = dict(profile_files or {})
        self.profile = profile
        self.preferences = preferences
        self.headless = headless
        self.startup_url = startup_url
        self.process = None
        self.tree = None
        self.connection = None
        self.protocol = None
        self.clock = {}

    def start(self):
        port = free_port()
        # Never let a test profile write shortcuts into the real Start menu (first-start pin
        # request, "<name> Private Browsing.lnk", custom-icon shortcut), 25 Dec 2026.
        prefs = {**START_MENU_GUARD, **self.preferences, "marionette.port": port}
        (self.profile / "user.js").write_text(
            "".join(f"user_pref({json.dumps(key)}, {json.dumps(value)});\n"
                    for key, value in sorted(prefs.items())),
            encoding="utf-8",
        )
        for name, text in self.profile_files.items():
            if Path(name).name != name:
                raise BenchmarkError(f"Profile file name {name!r} must not contain a folder")
            (self.profile / name).write_text(text, encoding="utf-8")
        command = [str(self.binary), "-no-remote", "-profile", str(self.profile), "-marionette"]
        if os.name == "nt":
            command.append("--wait-for-browser")
        if self.headless:
            command.append("--headless")
        if self.startup_url:
            command.extend(("-url", self.startup_url))
        env = os.environ.copy()
        for name in ("MOZ_MARIONETTE", "MOZ_MARIONETTE_PREF_STATE_ACROSS_RESTARTS",
                     "MOZ_HEADLESS", "MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", LAUNCH_VARIABLE):
            env.pop(name, None)
        # Chrome scope is needed for first paint, build identity and the idle-tasks signal.
        env["MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"] = "1"
        metadata = configparser.ConfigParser(interpolation=None)
        metadata.read(self.binary.with_name("application.ini"), encoding="utf-8")
        version = metadata.get("App", "Version", fallback="").partition(".")[0]
        if version.isdecimal() and 138 <= int(version) < 154:
            command.append("--remote-allow-system-access")
        token = uuid.uuid4().hex
        env[LAUNCH_VARIABLE] = token
        adopter = enable_subreaper()
        self.clock = {"launch_wall_ns": time.time_ns(), "launch_monotonic_ns": time.monotonic_ns()}
        self.launch_epoch_ms = self.clock["launch_wall_ns"] / 1_000_000
        self.process = subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, env=env,
        )
        # The Popen handle (Windows) or the unreaped child (Linux) keeps this PID ours.
        self.tree = ProcessTree(psutil.Process(self.process.pid), token=token, adopter=adopter)
        self.tree.worker.start()

        def connect(remaining):
            if not self.tree.collect():
                raise BenchmarkError(f"Firefox exited before Marionette was ready "
                                     f"(exit code {self.process.poll()})")
            for host in self.tree.listener_hosts(port):
                try:
                    return socket.create_connection((host, port), min(remaining, 1))
                except (ConnectionRefusedError, TimeoutError):
                    continue
            return None

        self.connection = until(connect, 45, "Firefox's Marionette listener")
        self.protocol = Marionette(self.connection)
        self.protocol.hello(10)
        response = self.protocol.call("WebDriver:NewSession", {"capabilities": {}})
        capabilities = response["capabilities"]
        pid = capabilities.get("moz:processID")
        if pid not in {process.pid for process in self.tree.collect()}:
            raise BenchmarkError("Marionette reported a PID outside the launched process tree")
        reported_profile = capabilities.get("moz:profile")
        if reported_profile is None or Path(reported_profile) != self.profile:
            raise BenchmarkError("Marionette reported a profile other than the temporary profile")
        self.metadata = {
            "version": capabilities["browserVersion"],
            "build_id": capabilities["moz:buildID"],
            "binary": str(self.binary),
            "build": self.chrome(BUILD_IDENTITY),
        }
        self.protocol.call("WebDriver:SetTimeouts", {"pageLoad": 60_000, "script": 10_000})

    def check_clock(self):
        """Fail if the wall clock stepped while Firefox started."""
        wall = time.time_ns() - self.clock["launch_wall_ns"]
        monotonic = time.monotonic_ns() - self.clock["launch_monotonic_ns"]
        self.clock.update(wall_elapsed_ms=wall / 1e6, monotonic_elapsed_ms=monotonic / 1e6)
        if abs(wall - monotonic) / 1e6 > CLOCK_TOLERANCE_MS:
            raise BenchmarkError(
                f"The wall clock and monotonic clock disagree by {abs(wall - monotonic) / 1e6:.1f} ms "
                f"during startup (limit {CLOCK_TOLERANCE_MS} ms); the system clock was adjusted")
        return dict(self.clock)

    def close(self):
        try:
            if self.protocol is not None and hasattr(self, "metadata"):
                with contextlib.suppress(BenchmarkError, OSError):
                    self.protocol.call("Marionette:Quit", {"flags": ["eForceQuit"]}, timeout=5)
                    if self.tree is not None:
                        until(lambda _: not self.tree.collect(), 5, "Firefox to quit")
        finally:
            if self.connection is not None:
                self.connection.close()
            try:
                if self.tree is not None:
                    self.tree.terminate()
            finally:
                self.reap_root()

    def reap_root(self):
        if self.process is not None:
            if self.tree is None and self.process.poll() is None:
                self.process.terminate()
            self.process.wait(timeout=5)

    def script(self, source, args=(), timeout=12):
        return self.protocol.call("WebDriver:ExecuteScript", {
            "script": source, "args": list(args),
        }, timeout=timeout)["value"]

    def chrome(self, source, asynchronous=False, timeout=12):
        self.protocol.call("Marionette:SetContext", {"value": "chrome"})
        try:
            if not asynchronous:
                return self.script(source, timeout=timeout)
            self.protocol.call("WebDriver:SetTimeouts", {"script": int(timeout * 1000)})
            return self.protocol.call("WebDriver:ExecuteAsyncScript", {
                "script": source, "args": []}, timeout=timeout + 5)["value"]
        finally:
            self.protocol.call("Marionette:SetContext", {"value": "content"})

    def wait_for_idle_startup(self, timeout=60):
        """Wait for Firefox's signal that its idle startup tasks have finished."""
        try:
            outcome = self.chrome(IDLE_TASKS, asynchronous=True, timeout=timeout)
        except BenchmarkError as exc:
            raise BenchmarkError(f"Firefox did not finish its idle startup tasks "
                                 f"within {timeout} s ({exc})") from exc
        finally:
            self.protocol.call("WebDriver:SetTimeouts", {"script": 10_000})
        if outcome is not True:
            raise BenchmarkError(f"Firefox's idle startup tasks failed: {outcome}")

    def tab_states(self):
        return self.chrome(TAB_STATES)

    def first_paint(self):
        epoch_ms = until(
            lambda remaining: self.chrome(
                "const paint = Services.startup.getStartupInfo().firstPaint2;"
                "return paint ? paint.getTime() : null;", timeout=min(remaining, 12)
            ), 20, "Firefox's first window paint",
        )
        elapsed = epoch_ms - self.launch_epoch_ms
        if elapsed < 0:
            raise BenchmarkError("The first-paint timestamp predates Firefox launch")
        return elapsed

    def navigate(self, url):
        self.protocol.call("WebDriver:Navigate", {"url": url}, timeout=65)

    def page_timing(self, remaining):
        return self.script(
            "const n = performance.getEntriesByType('navigation')[0];"
            "return n && n.loadEventEnd > 0 ? "
            "{url: location.href, duration_ms: n.loadEventEnd, "
            "end_epoch_ms: performance.timeOrigin + n.loadEventEnd} : null;",
            timeout=min(remaining, 12),
        )

    def loaded_page(self, url):
        self.navigate(url)
        return self.completed_page(url)

    def completed_page(self, url):
        timing = until(self.page_timing, 15, f"the load event for {url}")
        if timing["url"] != url:
            raise BenchmarkError(f"Loaded {timing['url']}, expected {url}")
        return timing

    def new_tab(self):
        result = self.protocol.call("WebDriver:NewWindow", {"type": "tab"})
        self.protocol.call("WebDriver:SwitchToWindow", {"handle": result["handle"]})


def parse_smaps_rollup(text):
    fields = {}
    for line in text.splitlines():
        name, _, value = line.partition(":")
        if name in {"Pss", "Private_Clean", "Private_Dirty", "Private_Hugetlb"}:
            fields[name] = int(value.split()[0]) * 1024
    if "Pss" not in fields or "Private_Clean" not in fields or "Private_Dirty" not in fields:
        raise BenchmarkError("smaps_rollup lacks Pss or Private_* fields")
    return {"pss_bytes": fields["Pss"],
            "private_bytes": fields["Private_Clean"] + fields["Private_Dirty"]
            + fields.get("Private_Hugetlb", 0)}


def linux_memory(pid):
    return parse_smaps_rollup(Path(f"/proc/{pid}/smaps_rollup").read_text(encoding="ascii"))


class WindowsMemoryCounters(ctypes.Structure):
    _fields_ = [("cb", ctypes.c_uint32), ("PageFaultCount", ctypes.c_uint32)] + [
        (name, ctypes.c_size_t) for name in (
            "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
            "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage",
            "PagefileUsage", "PeakPagefileUsage", "PrivateUsage", "PrivateWorkingSetSize",
        )
    ] + [("SharedCommitUsage", ctypes.c_uint64)]


def windows_private_working_set(pid):
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    query = kernel.K32GetProcessMemoryInfo
    query.argtypes = (wintypes.HANDLE, ctypes.POINTER(WindowsMemoryCounters), wintypes.DWORD)
    query.restype = wintypes.BOOL
    handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        error = ctypes.get_last_error()
        if error == 5:  # ERROR_ACCESS_DENIED
            raise PermissionError(f"access denied opening process {pid}")
        raise ProcessLookupError(f"cannot open process {pid} (error {error})")
    try:
        counters = WindowsMemoryCounters()
        counters.cb = ctypes.sizeof(counters)
        if query(handle, ctypes.byref(counters), counters.cb):
            return counters.PrivateWorkingSetSize
        return None
    finally:
        kernel.CloseHandle(handle)


def process_memory(process):
    if os.name == "nt":
        return {
            "private_bytes": process.memory_info().private,
            "private_working_set_bytes": windows_private_working_set(process.pid),
        }
    return linux_memory(process.pid)


def tree_memory(tree):
    processes = tree.collect()
    if tree.uncertain:
        raise BenchmarkError("Cannot confirm ownership of process(es) "
                             + ", ".join(tree.left_over()) + "; the memory total would be incomplete")
    identities = {(process.pid, process.create_time()) for process in processes}
    if not processes:
        raise BenchmarkError("Firefox's process tree exited before the memory sample")
    try:
        rows = [process_memory(process) for process in processes]
    except (psutil.AccessDenied, PermissionError) as exc:
        raise BenchmarkError(f"Permission denied while reading Firefox process memory ({exc}); "
                             "the memory total cannot be measured") from exc
    except (ProcessLookupError, FileNotFoundError, psutil.NoSuchProcess):
        # An exiting process can vanish between enumeration and reading its counters.
        if {(process.pid, process.create_time()) for process in tree.collect()} != identities:
            return None
        raise
    if {(process.pid, process.create_time()) for process in tree.collect()} != identities:
        return None
    totals = {"process_count": len(rows)}
    for name in rows[0]:
        values = [row[name] for row in rows]
        totals[name] = None if any(value is None for value in values) else sum(values)
    return identities, totals
