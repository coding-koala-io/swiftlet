// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at http://mozilla.org/MPL/2.0/.
/* ai-page rig runner: loaded by aicontrol-rig.cfg (autoconfig) only when
 * AICONTROL_RIG_MODE is set. Not part of the product.
 * Mode "bench": add the client "bench" (always approved), start AI control,
 * add rig-only measuring tools, wait for <out>.stop, stop, quit. */
(function () {
  const env = name => Services.env.get(name);
  const mode = env("AICONTROL_RIG_MODE");
  const outPath = env("AICONTROL_RIG_OUT");
  const results = { mode, events: [] };
  let IOUtils, setTimeoutFn;

  async function bench(win) {
    const { AIControl } = ChromeUtils.importESModule("moz-src:///browser/components/aicontrol/AIControl.sys.mjs");
    const { getClientStore, APPROVAL_ALWAYS } = ChromeUtils.importESModule("moz-src:///browser/components/aicontrol/Clients.sys.mjs");
    const store = getClientStore();
    if (!(await store.list()).some(c => c.id == "bench")) {
      await store.add({ id: "bench", name: "Bench" });
    }
    await store.setApproval("bench", APPROVAL_ALWAYS);
    results.port = await AIControl.start();
    const { AgentSession } = ChromeUtils.importESModule("moz-src:///browser/components/aicontrol/tools/AgentSession.sys.mjs");
    AIControl.tools.register({
      name: "rig_mem",
      description: "Rig: memory of all browser processes (bytes).",
      inputSchema: { type: "object", additionalProperties: false },
      handler: async () => {
        Cu.forceGC();
        const info = await ChromeUtils.requestProcInfo();
        let total = info.memory, content = 0;
        for (const c of info.children) {
          total += c.memory;
          if (/web|webIsolated|withCoopCoep/.test(c.type)) content += c.memory;
        }
        // Memory of the processes that show AI tabs (one process per site).
        const pids = new Set();
        for (const e of AgentSession.get().listTabs()) {
          const pid = e.browser.browsingContext?.currentWindowGlobal?.osPid;
          if (pid) pids.add(pid);
        }
        let aiTabs = 0;
        for (const c of info.children) {
          if (pids.has(c.pid)) aiTabs += c.memory;
        }
        return JSON.stringify({ total, parent: info.memory, content, aiTabs, aiPids: pids.size, processes: info.children.length + 1 });
      },
    });
    AIControl.tools.register({
      name: "rig_text",
      description: "Rig: document.body.innerText of a tab (plain page text).",
      inputSchema: { type: "object", properties: { tab: { type: "string" } }, required: ["tab"], additionalProperties: false },
      handler: async ({ tab }) => {
        const session = AgentSession.get();
        const entry = session.resolveTab(tab);
        const r = await session.execute("script", "evaluate", {
          expression: "document.body ? document.body.innerText : ''",
          target: { context: session.contextIdFor(entry.browser) },
          awaitPromise: false,
        });
        return String(r?.result?.value ?? "");
      },
    });
    AIControl.tools.register({
      name: "rig_aiview",
      description: "Rig: open about:aiview for an AI tab in a normal tab, return its text, close it.",
      inputSchema: { type: "object", properties: { tab: { type: "string" } }, required: ["tab"], additionalProperties: false },
      handler: async ({ tab }) => {
        const t = win.gBrowser.addTab("about:aiview?tab=" + tab, { triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal() });
        let text = "";
        for (let i = 0; i < 40 && !/\S/.test(text); i++) {
          await new Promise(r => setTimeoutFn(r, 250));
          const doc = t.linkedBrowser.contentDocument;
          text = doc?.getElementById("view")?.textContent ?? "";
          if (doc?.getElementById("head")?.textContent?.startsWith("Could not")) text = doc.getElementById("head").textContent;
        }
        const head = t.linkedBrowser.contentDocument?.getElementById("head")?.textContent ?? "";
        win.gBrowser.removeTab(t);
        return head + "\n" + text;
      },
    });
    AIControl.tools.register({
      name: "rig_last",
      description: "Rig: numbers of the last read_pages call.",
      inputSchema: { type: "object", additionalProperties: false },
      handler: async () => JSON.stringify(ChromeUtils.importESModule("moz-src:///browser/components/aicontrol/tools/pageview.sys.mjs").lastReadStats),
    });
    AIControl.tools.register({
      name: "rig_viewstats",
      description: "Rig: numbers of the last page_view.",
      inputSchema: { type: "object", additionalProperties: false },
      handler: async () => JSON.stringify(ChromeUtils.importESModule("moz-src:///browser/components/aicontrol/tools/pageview.sys.mjs").lastViewStats ?? null),
    });
    AIControl.tools.register({
      name: "rig_state",
      description: "Rig: parent-side state of an AI tab's browser.",
      inputSchema: { type: "object", properties: { tab: { type: "string" } }, required: ["tab"], additionalProperties: false },
      handler: async ({ tab }) => {
        const e = AgentSession.get().resolveTab(tab);
        const b = e.browser, bc = b.browsingContext;
        return JSON.stringify({ selected: e.window.gBrowser.selectedTab == e.tab, docShellIsActive: b.docShellIsActive, bcActive: bc.isActive, renderLayers: b.renderLayers, hasLayers: b.hasLayers, winHidden: e.window.document.hidden, winState: e.window.windowState, nWin: [...Services.wm.getEnumerator("navigator:browser")].length, sameWin: e.window == win, userContextId: b.getAttribute("usercontextid"), priority: bc.priorityHint ?? null });
      },
    });
    AIControl.tools.register({
      name: "rig_discard",
      description: "Rig: put an AI tab to sleep (discard it).",
      inputSchema: { type: "object", properties: { tab: { type: "string" } }, required: ["tab"], additionalProperties: false },
      handler: async ({ tab }) => {
        const entry = AgentSession.get().resolveTab(tab);
        entry.window.gBrowser.discardBrowser(entry.tab, true);
        return JSON.stringify({ pending: entry.tab.hasAttribute("pending") });
      },
    });
    AIControl.tools.register({
      name: "rig_pending",
      description: "Rig: whether an AI tab is asleep.",
      inputSchema: { type: "object", properties: { tab: { type: "string" } }, required: ["tab"], additionalProperties: false },
      handler: async ({ tab }) => JSON.stringify({ pending: AgentSession.get().resolveTab(tab).tab.hasAttribute("pending") }),
    });
    AIControl.tools.register({
      name: "rig_button",
      description: "Rig: open a normal tab at url, click the text view button, return the view, click again, return the address.",
      inputSchema: { type: "object", properties: { url: { type: "string" }, shot: { type: "string" } }, required: ["url"], additionalProperties: false },
      handler: async ({ url, shot }) => {
        const wait = ms => new Promise(r => setTimeoutFn(r, ms));
        const button = win.document.getElementById("ai-view-button");
        if (!button) return JSON.stringify({ button: false });
        const t = win.gBrowser.addTab(url, { triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal() });
        win.gBrowser.selectedTab = t;
        const b = t.linkedBrowser;
        for (let i = 0; i < 40 && (b.webProgress.isLoadingDocument || b.currentURI.spec != url); i++) await wait(100);
        let png = "", shotError = "";
        if (shot) try {
          const r = win.document.getElementById("urlbar-container").getBoundingClientRect();
          const bmp = await win.browsingContext.currentWindowGlobal.drawSnapshot(new win.DOMRect(r.x, r.y, r.width, r.height), 2, "white");
          const c = win.document.createElementNS("http://www.w3.org/1999/xhtml", "canvas");
          c.width = bmp.width; c.height = bmp.height;
          c.getContext("2d").drawImage(bmp, 0, 0);
          png = c.toDataURL("image/png");
          await IOUtils.write(shot, Uint8Array.from(win.atob(png.split(",")[1]), ch => ch.charCodeAt(0)));
        } catch (e) { shotError = String(e); }
        button.dispatchEvent(new win.MouseEvent("click", { bubbles: true, button: 0 }));
        let text = "";
        for (let i = 0; i < 40 && !/\S/.test(text); i++) {
          await wait(150);
          text = b.currentURI.spec.startsWith("about:aiview") ? (b.contentDocument?.getElementById("view")?.textContent ?? "") : "";
        }
        let clickError = "";
        if (!b.currentURI.spec.startsWith("about:aiview")) {
          try {
            await ChromeUtils.importESModule("moz-src:///browser/components/aicontrol/tools/pageview.sys.mjs").togglePersonView(win);
            clickError = "click did nothing; direct call worked";
          } catch (e) { clickError = String(e) + " " + (e.stack || "").slice(0, 300); }
        }
        const head = b.contentDocument?.getElementById("head")?.textContent ?? "";
        const viewURL = b.currentURI.spec;
        button.dispatchEvent(new win.MouseEvent("click", { bubbles: true, button: 0 }));
        for (let i = 0; i < 40 && b.currentURI.spec != url; i++) await wait(100);
        const back = b.currentURI.spec;
        win.gBrowser.removeTab(t);
        return JSON.stringify({ button: true, viewURL, head, text: text.slice(0, 3000), back, shotError, clickError });
      },
    });
    const checkModules = ["SiteCheck", "Rules", "Technology"].map(n => `moz-src:///browser/components/aicontrol/sitecheck/${n}.sys.mjs`);
    AIControl.tools.register({
      name: "rig_sitecheck_loaded",
      description: "Rig: which modules of the site check are loaded.",
      inputSchema: { type: "object", additionalProperties: false },
      handler: async () => checkModules.filter(m => Cu.isESModuleLoaded(m)).join() || "none",
    });
    AIControl.tools.register({
      name: "rig_sitecheck_person",
      description: "Rig: open url, choose Check this site in the main menu, read the report, press the known-holes button.",
      inputSchema: { type: "object", properties: { url: { type: "string" }, other: { type: "string" }, shot: { type: "string" } }, required: ["url", "other"], additionalProperties: false },
      handler: async ({ url, other, shot }) => { try {
        const wait = ms => new Promise(r => setTimeoutFn(r, ms));
        const until = async test => { for (let i = 0; i < 100 && !test(); i++) await wait(100); return test(); };
        const out = { errors: [] };
        const listener = { observe(m) { if (m instanceof Ci.nsIScriptError && !(m.flags & 1) && /sitecheck|SiteCheck/i.test(m.sourceName + m.errorMessage)) out.errors.push(m.errorMessage); } };
        Services.console.registerListener(listener);
        const system = { triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal() };
        const menuItem = async () => {
          win.PanelUI.show();
          await until(() => win.PanelUI.panel.state == "open");
          const item = win.PanelUI.mainView.querySelector("#appMenu-check-site-button");
          const state = { label: item?.getAttribute("label") ?? "", off: !!item?.hasAttribute("disabled"), after: item?.previousElementSibling?.id ?? "" };
          return { item, state };
        };
        const t = win.gBrowser.addTab(other, system);
        win.gBrowser.selectedTab = t;
        await until(() => !t.linkedBrowser.webProgress.isLoadingDocument);
        out.offElsewhere = (await menuItem()).state.off;
        win.PanelUI.hide();
        await until(() => win.PanelUI.panel.state == "closed");
        t.linkedBrowser.fixupAndLoadURIString(url, system);
        await until(() => t.linkedBrowser.currentURI.spec == url && !t.linkedBrowser.webProgress.isLoadingDocument);
        await wait(300);
        const { item, state } = await menuItem();
        out.item = state.label;
        out.after = state.after;
        out.off = state.off;
        item?.click();
        await until(() => win.gBrowser.selectedBrowser.currentURI.spec.startsWith("about:sitecheck"));
        const report = win.gBrowser.selectedTab;
        const doc = () => report.linkedBrowser.contentDocument;
        await until(() => /\d+ broken|Nothing to fix|could not|no longer/.test(doc()?.getElementById("state")?.textContent ?? ""));
        if (!doc()) {
          const all = Services.console.getMessageArray().map(m => String(m.message ?? m)).filter(m => /check|Panel/i.test(m)).slice(-4);
          return JSON.stringify({ ...out, errors: ["the report did not open", ...win.gBrowser.tabs.map(x => `${x.linkedBrowser.currentURI.spec} ${x.linkedBrowser.remoteType}`), ...all] });
        }
        out.state = doc().getElementById("state").textContent;
        out.text = doc().body.textContent.replace(/\s+/g, " ").slice(0, 6000);
        doc().getElementById("lookup").click();
        await until(() => /Asked about|did not answer/.test(doc().getElementById("lookupText").textContent));
        out.afterLookup = doc().getElementById("found").textContent.replace(/\s+/g, " ").slice(0, 3000) + doc().getElementById("lookupText").textContent;
        if (shot) {
          const el = doc().documentElement;
          const bmp = await report.linkedBrowser.browsingContext.currentWindowGlobal.drawSnapshot(new win.DOMRect(0, 0, el.clientWidth, Math.min(el.scrollHeight, 2600)), 1, "white");
          const c = win.document.createElementNS("http://www.w3.org/1999/xhtml", "canvas");
          c.width = bmp.width; c.height = bmp.height;
          c.getContext("2d").drawImage(bmp, 0, 0);
          await IOUtils.write(shot, Uint8Array.from(win.atob(c.toDataURL("image/png").split(",")[1]), ch => ch.charCodeAt(0)));
        }
        win.gBrowser.removeTab(report);
        win.gBrowser.removeTab(t);
        Services.console.unregisterListener(listener);
        return JSON.stringify(out);
      } catch (e) { return JSON.stringify({ errors: [`${e} ${e.stack ?? ""}`.slice(0, 600)] }); } },
    });
    AIControl.tools.register({
      name: "rig_startup",
      description: "Rig: startup times (ms from process start) and whether the text view button exists.",
      inputSchema: { type: "object", additionalProperties: false },
      handler: async () => {
        const i = Services.startup.getStartupInfo();
        const ms = d => (d ? d - i.process : null);
        return JSON.stringify({ firstPaint: ms(i.firstPaint2 ?? i.firstPaint), sessionRestored: ms(i.sessionRestored), button: !!win.document.getElementById("ai-view-button") });
      },
    });
    AIControl.tools.register({
      name: "rig_loadtime",
      description: "Rig: load an address n times in a normal tab; load-event times in ms.",
      inputSchema: { type: "object", properties: { url: { type: "string" }, n: { type: "integer" } }, required: ["url"], additionalProperties: false },
      handler: async ({ url, n = 10 }) => { try {
        const times = [];
        const t = win.gBrowser.addTab("about:blank", { triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal() });
        win.gBrowser.selectedTab = t;
        for (let k = 0; k < n; k++) {
          const b = t.linkedBrowser;
          const t0 = ChromeUtils.now();
          b.fixupAndLoadURIString(url + (url.includes("?") ? "&" : "?") + "k=" + k, { triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal() });
          await new Promise(r => setTimeoutFn(r, 30));
          for (let i = 0; i < 200 && b.webProgress.isLoadingDocument; i++) await new Promise(r => setTimeoutFn(r, 5));
          times.push(Math.round(ChromeUtils.now() - t0));
        }
        win.gBrowser.removeTab(t);
        return JSON.stringify(times);
      } catch (e) { return JSON.stringify({ error: String(e) + " " + (e.stack || "").slice(0, 300) }); } },
    });
    AIControl.tools.register({
      name: "rig_clear",
      description: "Rig: clear the HTTP and image caches.",
      inputSchema: { type: "object", additionalProperties: false },
      handler: async () => {
        Services.cache2.clear();
        try {
          Cc["@mozilla.org/image/tools;1"].getService(Ci.imgITools).getImgCacheForDocument(null).clearCache(false);
        } catch (e) {}
        return "cleared";
      },
    });
    await IOUtils.writeJSON(outPath + ".port", { port: results.port });
    while (!(await IOUtils.exists(outPath + ".stop"))) {
      await new Promise(r => setTimeoutFn(r, 300));
    }
    await AIControl.stop();
  }

  Services.obs.addObserver(function observer(subject) {
    Services.obs.removeObserver(observer, "browser-delayed-startup-finished");
    const win = subject;
    IOUtils = win.IOUtils;
    setTimeoutFn = win.setTimeout.bind(win);
    (async () => {
      try {
        if (mode == "bench") {
          await bench(win);
        }
      } catch (e) {
        results.error = `${e}\n${e.stack}`;
      }
      dump(`AICONTROL_RIG_RESULT ${JSON.stringify(results)}\n`);
      try {
        await IOUtils.writeJSON(outPath, results);
      } finally {
        Services.startup.quit(Ci.nsIAppStartup.eForceQuit);
      }
    })();
  }, "browser-delayed-startup-finished");
})();
