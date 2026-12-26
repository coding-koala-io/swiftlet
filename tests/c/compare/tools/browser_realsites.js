// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at http://mozilla.org/MPL/2.0/.
/* Second review: which real public pages does tab sleep put to sleep, and
 * which rule keeps the others awake. Fresh profile, nobody signed in, no
 * cookie banner answered, nothing typed. Pass A: tabs opened in the
 * background and never looked at. Pass B: each tab looked at for 6 s. */

"use strict";

const SITES = [
  ["news", "https://www.bbc.com/news"],
  ["news", "https://www.theguardian.com/international"],
  ["news", "https://www.reuters.com/"],
  ["news", "https://edition.cnn.com/"],
  ["news", "https://www.nytimes.com/"],
  ["encyclopedia", "https://en.wikipedia.org/wiki/Moon"],
  ["encyclopedia", "https://www.britannica.com/place/Moon"],
  ["shop", "https://www.amazon.com/"],
  ["shop", "https://www.ebay.com/"],
  ["shop", "https://www.ikea.com/us/en/"],
  ["shop", "https://www.etsy.com/"],
  ["video", "https://www.youtube.com/"],
  ["video", "https://vimeo.com/"],
  ["video", "https://www.twitch.tv/"],
  ["video", "https://www.dailymotion.com/"],
  ["forum", "https://www.reddit.com/r/firefox/"],
  ["forum", "https://news.ycombinator.com/"],
  ["forum", "https://stackoverflow.com/questions"],
  ["code", "https://github.com/mozilla/pdf.js"],
  ["code", "https://gitlab.com/gitlab-org/gitlab"],
  ["maps", "https://www.openstreetmap.org/"],
  ["maps", "https://www.google.com/maps"],
  ["weather", "https://weather.com/"],
  ["weather", "https://www.bbc.com/weather"],
  ["docs", "https://developer.mozilla.org/en-US/docs/Web/JavaScript"],
  ["docs", "https://docs.python.org/3/"],
];

const ONLY = Services.env.get("REAL_ONLY");
if (ONLY) {
  SITES.splice(0, SITES.length, ...SITES.filter(([, u]) => ONLY.split(",").some(h => u.includes(h))));
}

const PROBE = `(${function () {
  const out = { media: [], workers: [], written: false };
  try {
    const win = content;
    const doc = win.document;
    for (const m of doc.querySelectorAll("video, audio")) {
      if (!m.ended && (!m.paused || (m.currentTime > 0 && Number.isFinite(m.duration)))) {
        out.media.push(`${m.localName} ${m.paused ? "paused" : "playing"}${m.muted ? " muted" : ""}${m.loop ? " loop" : ""}`);
      }
    }
    const wid = win.windowGlobalChild.innerWindowId;
    const mgr = Cc["@mozilla.org/dom/workers/workerdebuggermanager;1"].getService(Ci.nsIWorkerDebuggerManager);
    for (const d of mgr.getWorkerDebuggerEnumerator()) {
      if (d.isClosed || d.isChrome) {
        continue;
      }
      const ids = d.windowIDs;
      if ((d.type == Ci.nsIWorkerDebugger.TYPE_DEDICATED && ids.includes(wid)) ||
          (d.type == Ci.nsIWorkerDebugger.TYPE_SHARED && ids.length == 1 && ids[0] == wid)) {
        let host = "";
        try { host = new URL(d.url).host || d.url.slice(0, 20); } catch (e) { host = d.url.slice(0, 20); }
        out.workers.push(`${d.type == Ci.nsIWorkerDebugger.TYPE_DEDICATED ? "dedicated" : "shared"} ${host}`);
      }
    }
    const nav = win.performance.getEntriesByType("navigation")[0];
    out.written = !/^(https?|file):/.test(nav?.name ?? "");
  } catch (e) {
    out.error = String(e);
  }
  sendAsyncMessage("review:probe", out);
}})();`;

function probeTop(tab) {
  const mm = tab.linkedBrowser.messageManager;
  return new Promise(resolve => {
    const t = setTimeout(() => resolve({ error: "no frame script answer" }), 3000);
    const l = msg => {
      clearTimeout(t);
      mm.removeMessageListener("review:probe", l);
      resolve(msg.data);
    };
    mm.addMessageListener("review:probe", l);
    try {
      mm.loadFrameScript(`data:,${encodeURIComponent(PROBE)}`, false);
    } catch (e) {
      clearTimeout(t);
      resolve({ error: String(e) });
    }
  });
}

/** Parent-side rules, in TabSleep's order, with names. */
function parentRules(tab) {
  const b = tab.linkedBrowser;
  const bc = b.browsingContext;
  const r = [];
  if (!tab.linkedPanel) return ["already asleep"];
  if (tab.hasAttribute("busy") || b.webProgress?.isLoadingDocument) r.push("still loading");
  if (tab.soundPlaying) r.push("sound playing");
  if (tab.pictureinpicture) r.push("picture-in-picture");
  if (bc.currentWindowGlobal?.hasActivePeerConnections()) r.push("peer connection");
  if (b.hasBeforeUnload) r.push("beforeunload handler");
  if (bc.opener) r.push("opener link");
  const p = b.contentPrincipal;
  for (const t of ["desktop-notification", "midi", "midi-sysex", "serial"]) {
    if (p?.isContentPrincipal && Services.perms.testPermissionFromPrincipal(p, t) == Services.perms.ALLOW_ACTION) r.push(`permission ${t}`);
  }
  const h = bc.sessionHistory;
  if (h && h.index >= 0 && h.getEntryAtIndex(h.index)?.postData) r.push("POST");
  const u = b.currentURI;
  if (u.schemeIs("blob") || u.schemeIs("data") || u.spec == "about:blank") r.push("not reloadable address");
  return r;
}

async function frameAnswers(tab) {
  const top = tab.linkedBrowser.browsingContext;
  const out = [];
  for (const c of top.getAllBrowsingContextsInSubtree()) {
    const g = c.currentWindowGlobal;
    if (!g || (c != top && g.isInitialDocument)) continue;
    let a;
    try {
      a = await Promise.race([
        g.getActor("TabSleep").sendQuery("TabSleep:Check", { leftAt: tab.lastAccessed, top: c == top }),
        new Promise(res => setTimeout(() => res("late"), 2000)),
      ]);
    } catch (e) {
      a = { error: String(e).slice(0, 60) };
    }
    if (a === "late" || a?.keep || a?.error) {
      let host = "?";
      try { host = g.documentPrincipal.host || g.documentPrincipal.origin; } catch (e) {}
      out.push(`${c == top ? "top" : "frame"} ${host}: ${a === "late" ? "no answer in 2 s" : a.error || "keep"}`);
    }
  }
  return out;
}

async function memory() {
  const info = await ChromeUtils.requestProcInfo();
  const byPid = new Map([[info.pid, info.memory]]);
  let total = info.memory;
  for (const c of info.children) {
    byPid.set(c.pid, c.memory);
    total += c.memory;
  }
  return { total, byPid, count: info.children.length + 1 };
}
const MiB = n => Math.round(n / 2 ** 20);

async function judge(tabs, label) {
  const { TabSleep } = ChromeUtils.importESModule("moz-src:///browser/components/tabsleep/TabSleep.sys.mjs");
  const before = await memory();
  const rows = [];
  for (const [i, tab] of tabs.entries()) {
    const pid = tab.linkedBrowser.browsingContext?.currentWindowGlobal?.osPid;
    const shared = tabs.filter(t => t != tab && t.linkedBrowser.browsingContext?.currentWindowGlobal?.osPid == pid).length;
    const rules = parentRules(tab);
    const page = tab.linkedPanel ? await probeTop(tab) : {};
    const frames = tab.linkedPanel ? await frameAnswers(tab) : [];
    rows.push({ i, kind: SITES[i][0], host: new URL(SITES[i][1]).host, rules, page, frames, pidMiB: MiB(before.byPid.get(pid) ?? 0), sharedPid: shared });
  }
  Services.prefs.setIntPref("browser.tabs.sleep.afterSeconds", 2);
  Services.prefs.setIntPref("browser.tabs.sleep.unseenAfterSeconds", 2);
  const checks = [];
  for (let k = 0; k < 4; k++) {
    await wait(3000);
    await TabSleep.check();
    checks.push(TabSleep.lastCheck);
  }
  await wait(10000);
  Cu.forceGC();
  const after = await memory();
  for (const row of rows) {
    const tab = tabs[row.i];
    row.slept = !tab.linkedPanel;
    if (!row.slept) {
      const { TabStateCache } = ChromeUtils.importESModule("moz-src:///browser/components/sessionstore/TabStateCache.sys.mjs");
      const fd = TabStateCache.get(tab.linkedBrowser.permanentKey)?.formdata;
      row.formdata = fd ? JSON.stringify(fd).slice(0, 400) : "none";
    }
    info(`REAL ${label} ${row.kind} ${row.host}: ${row.slept ? "SLEPT" : "awake"}; parent rules=${JSON.stringify(row.rules)} page=${JSON.stringify(row.page)} frames-keep=${JSON.stringify(row.frames)} formdata=${row.formdata ?? ""} topProcess=${row.pidMiB} MiB shared=${row.sharedPid}`);
  }
  const slept = rows.filter(r => r.slept).length;
  info(`REAL ${label} summary: ${slept}/${rows.length} slept; memory all processes ${MiB(before.total)} MiB in ${before.count} -> ${MiB(after.total)} MiB in ${after.count}; checks ${JSON.stringify(checks)}`);
  Services.prefs.setIntPref("browser.tabs.sleep.afterSeconds", 100000);
  Services.prefs.setIntPref("browser.tabs.sleep.unseenAfterSeconds", 100000);
  return slept;
}

add_task(async function real_sites() {
  const tabs = SITES.map(([, spec]) =>
    gBrowser.addTrustedTab(spec, { inBackground: true })
  );
  await wait(ONLY ? 30000 : 75000);
  const a = await judge(tabs, "A-unseen");
  Assert.ok(true, `pass A: ${a} slept`);
  // Pass B: the user looks at each tab once (asleep ones load again).
  for (const tab of tabs) {
    gBrowser.selectedTab = tab;
    await wait(6000);
  }
  gBrowser.selectedTab = gBrowser.tabs[0];
  await wait(30000);
  const b = await judge(tabs, "B-seen");
  Assert.ok(true, `pass B: ${b} slept`);
  for (const tab of tabs) {
    gBrowser.removeTab(tab, { skipPermitUnload: true });
  }
});
