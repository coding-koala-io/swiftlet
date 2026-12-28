# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Whole pages kept with a bookmark (change "keptpage"), in a new temporary profile, headless,
pages from a local server only.

  python -B test_keptpages.py FIREFOX_EXE [PICTURE_DIR]

Star, tick "Keep page", save: the kept page is on disk with a picture of the whole length
(the bottom of the page is in it, also a picture that waits for scrolling) and the text with
links. about:bookmarks shows it with the server switched off, finds it by a word of its text,
keeps a page that was only bookmarked, and removes a kept page. Cancel leaves no kept page;
removing the bookmark removes the kept page. Page titles and text with markup stay text. A web
page cannot open about:bookmarks. Nothing of it is loaded after a start.
Change pagetidy: one name "kept page" in the panel and on the page, Open page the main button,
Picture | Text one switch, the size once, the shared page look (tests/lib/pagecheck.js), only the
message when there are no bookmarks, nothing appears and disappears while loading and no button
jumps, no empty gap in a narrow window, one date style.
"""
import base64
import os
import pathlib
import re
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests/lib/harness"))
import ffbench_browser as fb  # noqa: E402

exe = pathlib.Path(sys.argv[1]).resolve()
pictures = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else None
bad = 0
asked = []


def check(name, ok, detail=""):
    global bad
    bad += not ok
    print(f"{'PASS' if ok else 'FAIL'} {name}{f' ({detail})' if detail != '' else ''}", flush=True)


SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="300" height="200"><rect width="300" height="200" fill="#ff0000"/></svg>'
LONG = """<!doctype html><html lang=en><title>Tea &lt;img src=x onerror=alert(1)&gt; guide</title>
<style>body{margin:0;background:#fff;font:18px sans-serif}p{margin:20px}</style>
<h1>Green tea</h1><p>Water at eighty degrees, <a href="/more_(tea)">read more</a>. <input type=radio name=r aria-label=Small> &lt;b&gt;not bold&lt;/b&gt;</p><div style="height:4500px"></div>
<img loading=lazy src="/late.svg" width=300 height=200><p>The very last line about oolong.</p><div style="height:100px;background:#0000ff"></div>"""
PAGES = {"/tea": LONG, "/plain": "<!doctype html><title>Plain page</title><h1>Plain</h1><p>Words about bicycles.</p>",
         "/web": "<!doctype html><title>Web</title><a id=a href='about:bookmarks'>x</a>"}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        asked.append(self.path)
        body = SVG if self.path == "/late.svg" else PAGES.get(self.path, "").encode()
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", "image/svg+xml" if self.path.endswith("svg") else "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


server = ThreadingHTTPServer(("127.0.0.1", 0), H)
server.daemon_threads = True
threading.Thread(target=server.serve_forever, daemon=True).start()
L = f"http://127.0.0.1:{server.server_port}"
HELP = (ROOT / "tests/lib/pagecheck.js").read_text(encoding="utf-8") + """const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const until=async(t,ms=15000)=>{const end=Date.now()+ms;for(;;){let v;try{v=await t()}catch(e){} if(v||Date.now()>end)return v;await sleep(100)}};
const kept=()=>ChromeUtils.importESModule("moz-src:///browser/components/keptpages/KeptPages.sys.mjs").KeptPages;
const go=async url=>{gBrowser.selectedBrowser.fixupAndLoadURIString(url,{triggeringPrincipal:Services.scriptSecurityManager.getSystemPrincipal()});
 await until(()=>gBrowser.currentURI.spec==url&&!gBrowser.selectedBrowser.webProgress.isLoadingDocument);await sleep(400)};
const star=async()=>{await until(()=>StarUI.panel.state=="closed");document.getElementById("star-button-box").click();await until(()=>StarUI.panel.state=="open");return document.getElementById("editBookmarkPanel_keepPage")};
const press=async id=>{document.getElementById(id).click();await until(()=>StarUI.panel.state=="closed");await sleep(300)};
const tick=async box=>{box.click();await until(()=>!box.disabled&&!/Keeping/.test(box.label));return box.label};
const page=()=>gBrowser.selectedBrowser.contentDocument;
"""


def js(f, source, timeout=40):
    return f.chrome("const done=arguments[0];(async()=>{" + HELP + source + "})().then(done,e=>done('ERR '+e+' '+e.stack));",
                    asynchronous=True, timeout=timeout)


def shot(f, name):
    if pictures:
        f.protocol.call("Marionette:SetContext", {"value": "chrome"})
        r = f.protocol.call("WebDriver:TakeScreenshot", {"full": False})
        f.protocol.call("Marionette:SetContext", {"value": "content"})
        (pictures / f"{name}.png").write_bytes(base64.b64decode(r["value"]))


temp = tempfile.TemporaryDirectory(prefix="kept-", dir=os.environ.get("FFP_TESTWORK"), ignore_cleanup_errors=True)
profile = pathlib.Path(temp.name) / "p"
profile.mkdir()
if pictures:
    os.environ["MOZ_HEADLESS_WIDTH"], os.environ["MOZ_HEADLESS_HEIGHT"] = "1280", "800"
f = fb.Firefox(exe, profile, {"termsofuse.bypassNotification": True, "browser.keptPages.testing": True,
                              "ui.systemUsesDarkTheme": int(os.environ.get("DARK", "0"))}, True)
try:
    f.start()
    f.wait_for_idle_startup()
    loaded = f.chrome('return ["KeptPages","KeepPageChild"].filter(n=>Cu.isESModuleLoaded(`moz-src:///browser/components/keptpages/${n}.sys.mjs`))')
    check("nothing of it is loaded after a start", loaded == [], loaded)

    r = js(f, """const w=await pageCheck.watch(()=>{gBrowser.selectedTab=gBrowser.addTab("about:bookmarks",{triggeringPrincipal:Services.scriptSecurityManager.getSystemPrincipal()})},page,2000);
      const d=page(); const shown=[...d.querySelectorAll("h1,p,input,ul,main,button")].filter(e=>e.checkVisibility()).map(e=>e.id||e.localName);
      const out={...w,shown,text:d.body.innerText.trim(),style:pageCheck.style(d)}; gBrowser.removeTab(gBrowser.selectedTab); return out""")
    ok = isinstance(r, dict)
    check("no bookmarks: only the message, nothing appears and disappears while loading",
          ok and r["shown"] == ["h1", "empty"] and r["text"].startswith("Bookmarks") and "No bookmarks yet" in r["text"]
          and r["flashes"] == [] and r["moves"] == [], r)
    check("no bookmarks: the shared page look", ok and r["style"] == [], ok and r["style"])

    r = js(f, f"""await go("{L}/tea"); const box=await star(); const before=[box.label,box.checked,box.hidden];
      const label=await tick(box); await press("editBookmarkPanelDoneButton"); await sleep(2000);
      const i=await kept().info("{L}/tea"); return {{before,label,i,text:await kept().text("{L}/tea"),mark:!!(await PlacesUtils.bookmarks.fetch({{url:"{L}/tea"}}))}}""")
    ok = isinstance(r, dict)
    check("the bookmark panel offers to keep the page", ok and r["before"] == ["Keep page", False, False], r if not ok else r["before"])
    check("ticked: the page is kept with the bookmark", ok and r["mark"] and r["i"] and r["label"] == "Kept page saved", r)
    check("the whole length is kept", ok and r["i"]["height"] > 4900 and r["i"]["parts"] == 3, ok and r["i"])
    panel = js(f, """const box=await star(); await sleep(300); const label=box.label; await press("editBookmarkPanelDoneButton"); return label""")
    check("the text has the last line and the link", ok and "last line about oolong" in r["text"] and "[read more](/more_(tea))" in r["text"], ok and r["text"][:300])

    r = js(f, f"""const i=await kept().info("{L}/tea"); const out=[]; for(const [n,want] of [[i.parts-1,"end"]]) {{
      const b=await createImageBitmap(new Blob([await kept().part("{L}/tea",n)],{{type:"image/webp"}})); const c=document.createElementNS("http://www.w3.org/1999/xhtml","canvas"); c.width=b.width;c.height=b.height;const x=c.getContext("2d");x.drawImage(b,0,0);
      const d=x.getImageData(0,0,c.width,c.height).data; let red=0,blue=0; for(let k=0;k<d.length;k+=4){{red+=d[k]>200&&d[k+1]<60&&d[k+2]<60;blue+=d[k+2]>200&&d[k]<60&&d[k+1]<60}} out.push([red,blue]);}} return out[0]""")
    check("the picture shows the bottom of the page and the picture that waits for scrolling", isinstance(r, list) and r[0] > 40000 and r[1] > 40000, r)

    r = js(f, f"""await go("{L}/plain"); await press2(); async function press2(){{const box=await star(); await tick(box); await press("editBookmarkPanelRemoveButton");}}
      await sleep(2500); return [!!(await kept().info("{L}/plain")),!!(await PlacesUtils.bookmarks.fetch({{url:"{L}/plain"}}))]""")
    check("Cancel leaves neither a bookmark nor a copy", r == [False, False], r)
    js(f, f"""await go("{L}/plain"); await star(); await press("editBookmarkPanelDoneButton");""")

    server_pages = dict(PAGES)
    PAGES.clear()
    r = js(f, f"""const w=await pageCheck.watch(()=>go("about:bookmarks"),page,1500);
      const d=page(); await until(()=>d.querySelectorAll("#list button").length==2);
      [...d.querySelectorAll("#list button")].find(b=>b.title.endsWith("/tea")).click(); await until(()=>d.querySelector("#picture img")?.naturalWidth);
      const pic=[d.querySelectorAll("#picture img").length,d.querySelector("#picture img").naturalWidth]; d.defaultView.scrollTo(0,0);
      const bar=[...d.querySelectorAll("#bar button")].filter(b=>b.checkVisibility()).map(b=>b.textContent+(b.classList.contains("primary")?"*":"")+(b.closest(".switch")?"|":""));
      const state=d.getElementById("state").textContent;
      return {{count:d.getElementById("count").textContent,title:d.getElementById("title").textContent,pic,markup:d.querySelectorAll("#title *, #list b, #list img[src=x]").length,
        w,bar,state,sizes:(d.body.innerText.match(/\\d+ KB/g)??[]).length,where:d.querySelector("#list button[title$='/tea'] .where").textContent,style:pageCheck.style(d,{{wide:true}})}}""")
    ok = isinstance(r, dict)
    check("the Bookmarks page shows the kept picture without the site", ok and r["pic"][0] == 3 and r["pic"][1] > 0, r)
    check("a title with markup stays text", ok and r["title"] == "Tea <img src=x onerror=alert(1)> guide" and r["markup"] == 0, r)
    check("it says how many are kept", ok and r["count"] == "2 bookmarks, 1 kept page", ok and r["count"])
    check("one name, kept page: list, state, buttons and the bookmark panel", ok and r["where"].startswith("Kept page · ")
          and r["state"].startswith("Kept page from ") and str(panel).startswith("Kept page from ")
          and r["bar"] == ["Open page*", "Keep again", "Remove kept page", "Picture|", "Text|"], r)
    check("Open page is the main button, Picture | Text one switch, the size once", ok and r["bar"][0] == "Open page*" and r["sizes"] == 1, r)
    year = str(time.localtime().tm_year)
    check("one date style: day, month and time without seconds, no year this year",
          ok and not re.search(r"\d:\d\d:\d\d", r["state"] + str(panel)) and year not in r["state"] + str(panel), ok and [r["state"], panel])
    check("Bookmarks page: the shared look (type, controls, search field, secondary text), the list beside the page",
          ok and r["style"] == [], ok and r["style"])
    check("Bookmarks page: nothing appears and disappears while loading, no button jumps",
          ok and r["w"]["flashes"] == [] and r["w"]["moves"] == [], ok and r["w"])
    shot(f, "bookmarks-picture")
    r = js(f, """const d=page(); d.getElementById("asText").click(); await until(()=>/oolong/.test(d.getElementById("text").textContent));
      return {text:d.getElementById("text").textContent,links:[...d.querySelectorAll("#text a")].map(a=>a.href),bold:d.querySelectorAll("#text b").length,hidden:d.getElementById("picture").hidden}""")
    ok = isinstance(r, dict)
    check("Text shows the words with their links, markup stays text", ok and r["links"] == [f"{L}/more_(tea)"] and "read more." in r["text"] and "radio" not in r["text"] and "<b>not bold</b>" in r["text"] and r["bold"] == 0 and r["hidden"], r)
    shot(f, "bookmarks-text")
    r = js(f, """const d=page(); const find=async w=>{const i=d.getElementById("find"); i.value=w; i.dispatchEvent(new d.defaultView.Event("input")); await sleep(500); return [...d.querySelectorAll("#list button")].map(b=>b.title.split("/").pop())};
      return [await find("oolong"),await find("plain"),await find("zzz"),await find("")]""")
    check("search finds a word inside a kept page", r == [["tea"], ["plain"], [], ["plain", "tea"]], r)

    PAGES.update(server_pages)
    r = js(f, f"""const d=page(); [...d.querySelectorAll("#list button")].find(b=>b.title.endsWith("/plain")).click(); const tabs=gBrowser.tabs.length;
      const said=d.getElementById("state").textContent; d.getElementById("keep").click(); await until(()=>/^Kept page from/.test(d.getElementById("state").textContent),25000);
      return {{said,state:d.getElementById("state").textContent,same:gBrowser.tabs.length==tabs,front:gBrowser.currentURI.spec,text:await kept().text("{L}/plain")}}""", 60)
    ok = isinstance(r, dict)
    check("an older bookmark can be kept from the Bookmarks page", ok and r["state"].startswith("Kept page from") and "bicycles" in r["text"], r)
    check("its tab is closed again and the Bookmarks page stays in front", ok and r["same"] and r["front"] == "about:bookmarks", r)
    r = js(f, f"""const d=page(); const label=d.getElementById("remove").textContent; d.getElementById("remove").click(); await until(()=>d.getElementById("remove").hidden); await sleep(300); return [label,!!(await kept().info("{L}/plain")),!!(await PlacesUtils.bookmarks.fetch({{url:"{L}/plain"}}))]""")
    check("Remove kept page removes the kept page and keeps the bookmark", r == ["Remove kept page", False, True], r)
    r = js(f, """window.resizeTo(520, 800); await sleep(800); const d=page(); const nav=d.querySelector("nav").getBoundingClientRect(), main=d.querySelector("main").getBoundingClientRect();
      const out={gap:Math.round(main.top-nav.bottom),navH:Math.round(nav.height),scrollW:d.documentElement.scrollWidth,clientW:d.documentElement.clientWidth}; window.resizeTo(1280, 800); await sleep(500); return out""")
    check("narrow window: the page follows the list without an empty gap, nothing wider than the window",
          isinstance(r, dict) and 0 <= r["gap"] <= 1 and r["scrollW"] <= r["clientW"], r)

    r = js(f, f"""const b=await PlacesUtils.bookmarks.fetch({{url:"{L}/tea"}}); await PlacesUtils.bookmarks.remove(b.guid); await until(async()=>!(await kept().info("{L}/tea")),5000);
      return (await IOUtils.getChildren(PathUtils.join(PathUtils.profileDir,"kept-pages"))).length""")
    check("removing the bookmark removes the copy from the disk", r == 0, r)

    f.navigate(f"{L}/web")
    f.script("document.getElementById('a').click(); try { window.open('about:bookmarks') } catch (e) {}")
    time.sleep(1.5)
    r = f.chrome("return gBrowser.tabs.map(t=>t.linkedBrowser.currentURI.spec)")
    check("a web page cannot open the Bookmarks page", not any("about:bookmarks" in u for u in r), r)
    r = js(f, """PanelUI.panel.state=="open"||await PanelUI.show(); await until(()=>PanelUI.panel.state=="open"); document.getElementById("appMenu-bookmarks-button").click();
      const item=await until(()=>document.getElementById("panelMenu_bookmarksPage")); await sleep(500); const label=item.getAttribute("label"); item.click(); await until(()=>gBrowser.currentURI.spec=="about:bookmarks"); return [label,gBrowser.currentURI.spec]""")
    check("the main menu opens it: Bookmarks, Bookmarks page", r == ["Bookmarks page", "about:bookmarks"], r)
    check("only the test server was asked for pages", all(p in ("/tea", "/plain", "/web", "/late.svg", "/favicon.ico") for p in asked), sorted(set(asked)))
finally:
    f.close()
    server.shutdown()
print("PASS" if not bad else f"{bad} failure(s)")
sys.exit(1 if bad else 0)
