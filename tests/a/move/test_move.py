# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Copying Firefox profiles into Swiftlet (tools/pack/move.py), with made-up profiles, headless.

  python -B test_move.py SWIFTLET_EXE OFFICIAL_FOLDER

The official Firefox makes a profile with a primary password (Windows), 50 saved passwords, bookmarks,
history, a cookie, a site permission, page storage, a container, a form entry, an add-on (Mozilla's own
signed test add-on, amosigned.xpi), a search engine choice, open tabs and own settings. It is copied,
the original is moved away, and Swiftlet opens the copy. The original must stay byte for byte.
"""
import hashlib
import http.server
import json
import os
import pathlib
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests/lib/harness"))
import ffbench_browser as fb  # noqa: E402

exe = pathlib.Path(sys.argv[1]).resolve()
official = pathlib.Path(sys.argv[2]).resolve() / ("firefox.exe" if os.name == "nt" else "firefox")
MOVE = ROOT / "tools/pack/move.py"
VERSION = json.loads((ROOT / "upstream.json").read_text(encoding="utf-8"))["official"]["version"]
# On Linux both browsers ask for the primary password in a window at start, which stops a test
# without a screen; there the passwords are checked without one (seen by hand, 27 Dec 2026).
PW = "made-up primary" if os.name == "nt" else ""
bad = 0


def check(name, ok, detail=""):
    global bad
    bad += not ok
    print(f"{'PASS' if ok else 'FAIL'} {name}{f' ({detail})' if detail != '' else ''}", flush=True)


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = (b"<!doctype html><title>-</title>made-up page<script>if(location.pathname=='/one')localStorage.cart='3 books';"
                b"document.title=localStorage.cart||'empty'</script>")
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
threading.Thread(target=server.serve_forever, daemon=True).start()
SITE = f"http://127.0.0.1:{server.server_port}"
NET = {"network.proxy.type": 1, "network.proxy.http": "127.0.0.1", "network.proxy.http_port": 9,
       "network.proxy.ssl": "127.0.0.1", "network.proxy.ssl_port": 9, "network.proxy.failover_direct": False,
       "browser.shell.checkDefaultBrowser": False, "termsofuse.bypassNotification": True, "browser.aboutwelcome.enabled": False}
WRAP = ("const done=arguments[arguments.length-1];const PW=%s,SITE=%s,XPI=%s;(async()=>{"
        "const {PlacesUtils}=ChromeUtils.importESModule('resource://gre/modules/PlacesUtils.sys.mjs');"
        "const {FormHistory}=ChromeUtils.importESModule('resource://gre/modules/FormHistory.sys.mjs');"
        "const {ContextualIdentityService:C}=ChromeUtils.importESModule('moz-src:///toolkit/components/contextualidentity/ContextualIdentityService.sys.mjs');"
        "const {AddonManager}=ChromeUtils.importESModule('resource://gre/modules/AddonManager.sys.mjs');"
        "const {SearchService:S}=await (async()=>{try{return ChromeUtils.importESModule('moz-src:///toolkit/components/search/SearchService.sys.mjs')}catch(e){return {}}})();"
        "const search=S&&S.getEngines?S:Services.search;const sleep=t=>new Promise(r=>setTimeout(r,t));"
        "const until=async f=>{for(let i=0;i<100;i++){const v=await f();if(v)return v;await sleep(100)}return null};"
        "const tok=Cc['@mozilla.org/security/internalkeytoken;1'].createInstance(Ci.nsIPKCS11Token);"
        "const site=u=>Services.scriptSecurityManager.createContentPrincipalFromOrigin(u);%s"
        "})().then(done,e=>done({error:String(e)+' '+e.stack}));")
MAKE = """
if(PW)await tok.changePassword("",PW);
for(let i=0;i<50;i++){const l=Cc["@mozilla.org/login-manager/loginInfo;1"].createInstance(Ci.nsILoginInfo);l.init(`https://site${i}.example`,`https://site${i}.example`,null,"user"+i,"made-up-"+i,"","");await Services.logins.addLoginAsync(l);}
const f=await PlacesUtils.bookmarks.insert({parentGuid:PlacesUtils.bookmarks.toolbarGuid,type:2,title:"Work"});
for(let i=0;i<20;i++)await PlacesUtils.bookmarks.insert({parentGuid:f.guid,url:`https://b${i}.example/`,title:"B"+i});
for(let i=0;i<30;i++)await PlacesUtils.history.insert({url:`https://h${i}.example/`,visits:[{date:new Date()}]});
Services.cookies.add(".site1.example","/","signedin","yes",true,true,false,Date.now()+864e6,{},Ci.nsICookie.SAMESITE_LAX,Ci.nsICookie.SCHEME_HTTPS);
Services.perms.addFromPrincipal(site("https://site1.example"),"desktop-notification",1);
await FormHistory.update({op:"add",fieldname:"email",value:"ada@example.com"});
C.create("Client A","briefcase","blue");
const inst=await AddonManager.getInstallForFile(await IOUtils.getFile(XPI));await inst.install();
const e=(await search.getEngines()).find(e=>/duckduckgo/i.test(e.name));await search.setDefault(e,Ci.nsISearchService?.CHANGE_REASON_USER??1);
const P=Services.prefs;P.setIntPref("browser.startup.page",3);P.setStringPref("intl.accept_languages","fa, en");
P.setIntPref("browser.uidensity",2);P.setBoolPref("privacy.globalprivacycontrol.enabled",true);P.setBoolPref("privacy.trackingprotection.enabled",true);
P.setStringPref("toolkit.telemetry.cachedClientID","11111111-2222-4333-8444-555555555555");P.setBoolPref("datareporting.healthreport.uploadEnabled",true);
P.setBoolPref("browser.tabs.sleep.enabled",false);P.setStringPref("services.sync.client.GUID","made-up-guid");
for(const p of ["/one","/two"]){const t=gBrowser.addTab(SITE+p,{triggeringPrincipal:Services.scriptSecurityManager.getSystemPrincipal()});await until(()=>t.linkedBrowser.currentURI.spec==SITE+p&&!t.linkedBrowser.webProgress?.isLoadingDocument);}
await sleep(1500);P.savePrefFile(null);return {addon:inst.state,engine:(await search.getDefault()).name};"""
LOOK = """const r={hasPw:tok.hasPassword};
let wrong=false;if(PW){try{await tok.changePassword("wrong","wrong2");wrong=true}catch(e){}r.wrong=wrong;await tok.changePassword(PW,"new made-up");}
r.tabs=await until(()=>{const u=gBrowser.tabs.map(t=>t.linkedBrowser.currentURI.spec=="about:blank"?JSON.parse(SessionStoreState(t)).entries.at(-1)?.url:t.linkedBrowser.currentURI.spec);return u.includes(SITE+"/two")&&u.includes(SITE+"/one")?u.length:0;});
function SessionStoreState(t){return ChromeUtils.importESModule("moz-src:///browser/components/sessionstore/SessionStore.sys.mjs").SessionStore.getTabState(t);}
const L=(await Services.logins.getAllLogins()).filter(l=>l.origin.startsWith("https://site"));r.logins=L.filter(l=>l.password=="made-up-"+l.username.slice(4)).length;
let n=0;for(let i=0;i<20;i++)n+=!!(await PlacesUtils.bookmarks.fetch({url:`https://b${i}.example/`}));r.bookmarks=n;n=0;for(let i=0;i<30;i++)n+=await PlacesUtils.history.hasVisits(`https://h${i}.example/`);r.history=n;
r.cookie=Services.cookies.getCookiesFromHost("site1.example",{}).map(c=>c.name+"="+c.value).join();
r.permission=Services.perms.testExactPermissionFromPrincipal(site("https://site1.example"),"desktop-notification");
r.form=await FormHistory.count({fieldname:"email",value:"ada@example.com"});r.container=C.getPublicIdentities().some(i=>i.name=="Client A");
const t3=gBrowser.addTab(SITE+"/three",{triggeringPrincipal:Services.scriptSecurityManager.getSystemPrincipal()});await until(()=>/books|empty/.test(t3.linkedBrowser.contentTitle));r.storage=t3.linkedBrowser.contentTitle;
const ad=(await AddonManager.getAddonsByTypes(["extension"])).filter(a=>a.id==XPI_ID);r.addon=ad.map(a=>[a.isActive,a.signedState]).join();
r.engine=(await search.getDefault()).name;const P=Services.prefs;
r.kept=[P.getStringPref("intl.accept_languages"),P.getIntPref("browser.uidensity"),P.getBoolPref("privacy.globalprivacycontrol.enabled"),P.getBoolPref("privacy.trackingprotection.enabled")].join("|");
r.dropped=["toolkit.telemetry.cachedClientID","datareporting.healthreport.uploadEnabled","browser.tabs.sleep.enabled","services.sync.client.GUID"].filter(p=>P.prefHasUserValue(p)&&P.getPrefType(p)&&(P.getPrefType(p)!=32||P.getStringPref(p).startsWith("11111111")||P.getStringPref(p)=="made-up-guid")).join();
r.reports=P.getBoolPref("datareporting.healthreport.uploadEnabled");r.sleep=P.getBoolPref("browser.tabs.sleep.enabled");r.id=XPI_ID;return r;"""


def run(browser, prof, js, xpi):
    f = fb.Firefox(browser, prof, NET, True)
    try:
        f.start()
        f.wait_for_idle_startup()
        r = f.chrome(WRAP % (json.dumps(PW), json.dumps(SITE), json.dumps(str(xpi)), js), asynchronous=True, timeout=90)
    finally:
        f.close()
        (prof / "user.js").unlink(missing_ok=True)
    if "error" in r:
        print(r["error"])
    return r


def move(what, *args, ok=True):
    r = subprocess.run([sys.executable, "-I", "-B", str(MOVE), what, "--store", str(store), *map(str, args)],
                       capture_output=True, text=True, timeout=120, input="")
    if ok and r.returncode:
        print(r.stdout[-800:], r.stderr[-800:])
    return json.loads(r.stdout.splitlines()[-1])


def copy(src, version=VERSION):
    return move("copy", "--from", src, "--patches", flat, "--version", version, ok=False)


def digest(d):
    return {p.relative_to(d).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in d.rglob("*") if p.is_file()}


tmp = pathlib.Path(tempfile.mkdtemp(prefix="move-")).resolve()
try:
    ff, store, flat = tmp / "Firefox", tmp / "Swiftlet profile from Firefox", tmp / "patches"
    store.mkdir()
    flat.mkdir()
    for p in (ROOT / "patches").glob("*/change.patch"):
        shutil.copyfile(p, flat / f"{p.parent.name}.patch")     # as in the installed package
    leaf = "ab12cd34.R&D \u06a9\u0627\u0631"
    old = ff / "Profiles" / leaf
    old.mkdir(parents=True)
    xpi = tmp / "amosigned.xpi"
    shutil.copyfile(pathlib.Path(__file__).with_name("amosigned.xpi"), xpi)
    js = 'const XPI_ID="amosigned-xpi@tests.mozilla.org";'
    made = run(official, old, js + MAKE, xpi)
    check("made-up profile made with the official Firefox", "error" not in made and "uck" in made.get("engine", ""), made.get("engine", ""))

    # a second profile, made in Firefox's own profile menu (its name is in a database), and one never used
    second = ff / "Profiles" / "ef56.menu"
    second.mkdir()
    (second / "prefs.js").write_text('user_pref("a.b", 1);\n')
    (second / "compatibility.ini").write_text("[Compatibility]\nLastVersion=999.0_20990101/20990101\n")
    (ff / "Profiles" / "gh78.never").mkdir()
    (ff / "Profile Groups").mkdir()
    with sqlite3.connect(ff / "Profile Groups" / "x1.sqlite") as c:
        c.execute("CREATE TABLE Profiles (id INTEGER, path TEXT, name TEXT)")
        c.execute("INSERT INTO Profiles VALUES (1, 'Profiles/ef56.menu', 'From the menu')")
    c.close()
    (ff / "profiles.ini").write_text(f"[Profile0]\nName=R&D \u06a9\u0627\u0631\nIsRelative=1\nPath=Profiles/{leaf}\n\n"
                                     "[Profile1]\nName=never\nIsRelative=1\nPath=Profiles/gh78.never\n", encoding="utf-8")
    aside = old / "storage/archives/0/2026-01-01/https+++site1.example/ls/data.sqlite"     # Firefox never reads these again
    aside.parent.mkdir(parents=True)
    aside.write_bytes(b"old")
    for i in range(3000):           # a used profile has very many small files: the list does not go through them
        (old / "storage/default" / f"https+++many{i % 300}.example" / "idb").mkdir(parents=True, exist_ok=True)
        (old / "storage/default" / f"https+++many{i % 300}.example" / "idb" / str(i)).write_bytes(b"x" * (i % 7))
    before = digest(ff)
    got = move("list", "--firefox-dir", ff)
    check("lists the profiles by name, not the one never used", sorted(p["name"] for p in got) == ["From the menu", "R&D \u06a9\u0627\u0631"]
          and all(p["state"] == "ready" and p["used"] and p["path"] for p in got))
    spy = subprocess.run([sys.executable, "-I", "-B", "-c", "import os, runpy, sys\nseen = []\n"
                          "sys.addaudithook(lambda e, a: e in ('os.scandir', 'os.listdir') and seen.append(str(a[0])))\n"
                          "sys.argv = sys.argv[1:]\n"
                          "try: runpy.run_path(sys.argv[0], run_name='__main__')\n"
                          "except SystemExit: pass\n"
                          "print(sum('storage' in s for s in seen))", str(MOVE), "list", "--store", str(store), "--firefox-dir", str(ff)],
                         capture_output=True, text=True, timeout=60)
    check("the list is made without going through the website data", spy.stdout.split()[-1:] == ["0"], spy.stdout[-80:] + spy.stderr[-300:])
    check("a profile of a newer Firefox is refused", "newer than this Swiftlet" in copy(second).get("why", ""))

    f = fb.Firefox(official, tmp / "open", NET, True)
    (tmp / "open").mkdir()
    try:
        f.start()
        check("a profile in use is refused", "Firefox is using it" in copy(tmp / "open").get("why", ""))
    finally:
        f.close()

    r = copy(old)
    new = store / leaf
    check("copied, under the same folder name", r["ok"] and pathlib.Path(r["to"]) == new and new.is_dir(), r.get("why", ""))
    check("a second copy is refused", "copied before" in copy(old).get("why", ""))
    check("listed as copied", any(p["state"] == "copied" for p in move("list", "--firefox-dir", ff)))
    check("only the finished copy is in the store", [p.name for p in store.iterdir()] == [leaf])
    left = [n for n in ("datareporting", "startupCache", "cache2", "compatibility.ini", "parent.lock", "crashes", "signedInUser.json",
                        "saved-telemetry-pings") if (new / n).exists()]
    check("reports, caches and locks stay behind", not left, left or "")
    check("website data that Firefox put aside stays behind", not (new / "storage/archives").exists())
    many = {k: v for k, v in digest(new).items() if "+++many" in k}
    check("all of 3000 small website files arrive, byte for byte", len(many) == 3000
          and all(before.get(f"Profiles/{leaf}/{k}") == v for k, v in many.items()), len(many))
    check("the original is unchanged, byte for byte", digest(ff) == before)

    ff.rename(tmp / "away")         # the copy must not need the original
    got = run(exe, new, js + LOOK, xpi)
    want = {"hasPw": bool(PW), "wrong": False if PW else None, "logins": 50, "bookmarks": 20, "history": 30, "cookie": "signedin=yes", "permission": 1,
            "form": 1, "container": True, "storage": "3 books", "engine": made.get("engine", "none"), "kept": "fa, en|2|true|true",
            "dropped": "", "reports": False, "sleep": True}
    for k, v in want.items():
        check(f"in Swiftlet: {k}", got.get(k) == v, got.get(k))
    check("in Swiftlet: add-on works and its signature is accepted", got.get("addon", "").startswith("true,") and int(got["addon"][5:]) > 0, got.get("addon"))
    check("in Swiftlet: open tabs are back", (got.get("tabs") or 0) >= 2, got.get("tabs"))
    check("the original is unchanged after a new primary password in the copy", digest(tmp / "away") == before)
finally:
    server.shutdown()
    shutil.rmtree(tmp, ignore_errors=True)
print(f"{bad} failed")
sys.exit(1 if bad else 0)
