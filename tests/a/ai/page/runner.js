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
    // The AI control menu, opened as a person does; press(action) is a real click on one of its buttons.
    const aiMenu = async () => {
      const wait = ms => new Promise(r => setTimeoutFn(r, ms));
      const { AIControlUI } = ChromeUtils.importESModule("moz-src:///browser/components/aicontrol/ui/AIControlUI.sys.mjs");
      const { CustomizableUI } = ChromeUtils.importESModule("moz-src:///browser/components/customizableui/CustomizableUI.sys.mjs");
      if (!CustomizableUI.getPlacementOfWidget("ai-control-button")) {
        CustomizableUI.addWidgetToArea("ai-control-button", CustomizableUI.AREA_NAVBAR);
      }
      // no AI app of this computer is looked at
      Object.assign(AIControlUI.connector, { installed: async () => [], profileOf: async () => null });
      AIControlUI.showPanel(null, win.document.getElementById("ai-control-button"));
      let view, panel;
      for (let i = 0; i < 100 && !(panel?.state == "open" && view.querySelector('moz-button[data-action="view-page"]')); i++) {
        await wait(100);
        view = win.document.getElementById("ai-control-panel");
        panel = view?.closest("panel");
      }
      await wait(300);
      const buttons = Object.fromEntries([...view.querySelectorAll("moz-button")].map(b => [b.dataset.action, { label: b.getAttribute("label") ?? b.label, off: !!b.disabled }]));
      return {
        view, panel, buttons,
        async press(action) {
          let b = null;
          for (let i = 0; i < 50 && !(b = view.querySelector(`moz-button[data-action="${action}"]`)); i++) await wait(100);
          await b.updateComplete;
          b.scrollIntoView({ block: "center" });
          const r = b.getBoundingClientRect(), x = r.x + r.width / 2, y = r.y + r.height / 2;
          win.synthesizeMouseEvent("mousedown", x, y, { button: 0, buttons: 1, clickCount: 1 });
          win.synthesizeMouseEvent("mouseup", x, y, { button: 0, buttons: 0, clickCount: 1 });
        },
        async close() {
          panel.hidePopup();
          for (let i = 0; i < 50 && panel.state != "closed"; i++) await wait(100);
        },
      };
    };
    // The menu shows "This page" only while no AI call runs, and a rig is
    // itself a call: these rigs start the person's steps and return; NAME_result
    // gives the result once the steps are done (or "pending").
    const { AIControlUI: UI } = ChromeUtils.importESModule("moz-src:///browser/components/aicontrol/ui/AIControlUI.sys.mjs");
    const personRig = (name, description, inputSchema, steps) => {
      let result = null;
      AIControl.tools.register({
        name: `${name}_result`,
        description: `Rig: the result of ${name}, or pending.`,
        inputSchema: { type: "object", additionalProperties: false },
        handler: async () => result ?? "pending",
      });
      AIControl.tools.register({
        name, description: `${description} (result through ${name}_result)`, inputSchema,
        handler: async args => {
          result = null;
          setTimeoutFn(async () => {
            for (let i = 0; i < 100 && UI.state == "acting"; i++) await new Promise(r => setTimeoutFn(r, 100));
            result = await steps(args);
          }, 200);
          return "started";
        },
      });
    };
    // The developer tools' tab a tool opened in, once it is ready (change devtools).
    const toolTab = async (tab, id) => {
      const wait = ms => new Promise(r => setTimeoutFn(r, ms));
      const { require } = ChromeUtils.importESModule("resource://devtools/shared/loader/Loader.sys.mjs");
      let tb = null;
      for (let i = 0; i < 100; i++) {
        if (Cu.isESModuleLoaded("resource://devtools/shared/loader/Loader.sys.mjs")) {
          tb = require("devtools/client/framework/devtools").gDevTools.getToolboxForTab(tab);
          if (tb?.currentToolId == id && tb.getPanel(id)) break;
        }
        await wait(100);
      }
      return tb?.getPanel(id) ? { toolbox: tb, doc: tb.getPanel(id).panelWin.document, win: tb.getPanel(id).panelWin } : null;
    };
    const closeTools = async tab => {
      const { require } = ChromeUtils.importESModule("resource://devtools/shared/loader/Loader.sys.mjs");
      await require("devtools/client/framework/devtools").gDevTools.closeToolboxForTab(tab);
    };
    const personViewSteps = async ({ url, shot }) => { try {
        const wait = ms => new Promise(r => setTimeoutFn(r, ms));
        const until = async test => { for (let i = 0; i < 100 && !test(); i++) await wait(100); return test(); };
        const system = { triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal() };
        const t = win.gBrowser.addTab("about:blank", system);
        win.gBrowser.selectedTab = t;
        const b = t.linkedBrowser;
        let menu = await aiMenu();
        const out = { elsewhere: menu.buttons };
        await menu.close();
        b.fixupAndLoadURIString(url, system);
        await until(() => b.currentURI.spec == url && !b.webProgress.isLoadingDocument);
        await wait(300);
        menu = await aiMenu();
        out.buttons = menu.buttons;
        out.icons = [...menu.view.querySelectorAll('moz-button[data-action$="-page"]')].map(x => x.getAttribute("iconsrc"));
        await menu.press("view-page");
        const tool = await toolTab(t, "aiview");
        out.menuClosed = menu.panel.state != "open";
        out.opened = !!tool;
        const $ = id => tool?.doc.getElementById(id);
        await until(() => /\S/.test($("view")?.textContent ?? ""));
        out.title = tool?.doc.title;
        out.url = win.gBrowser.selectedBrowser.currentURI.spec;
        out.facts = $("facts")?.textContent;
        out.text = $("view")?.textContent.slice(0, 3000);
        out.labels = ["app", "search"].map(id => $(id)?.textContent);
        if (shot) {
          const el = tool.doc.documentElement;
          const c = tool.doc.createElement("canvas");
          c.width = el.clientWidth; c.height = el.clientHeight;
          c.getContext("2d").drawWindow(tool.win, 0, 0, c.width, c.height, "white");
          await IOUtils.write(shot, Uint8Array.from(win.atob(c.toDataURL("image/png").split(",")[1]), ch => ch.charCodeAt(0)));
        }
        $("search").click();
        await until(() => /They get|did not answer/.test($("facts").textContent));
        out.searchFacts = $("facts").textContent;
        out.searchText = $("view").textContent.slice(0, 3000);
        // the page changes: the view is made again for it, the apps' text first
        b.reload();
        await wait(300);
        await until(() => !b.webProgress.isLoadingDocument && $("app").getAttribute("aria-pressed") == "true" && /Story number 3 headline/.test($("view")?.textContent ?? ""));
        out.reloaded = /Story number 3 headline/.test($("view")?.textContent ?? "");
        b.fixupAndLoadURIString("about:robots", system);
        await until(() => /works on web pages/.test($("empty")?.textContent ?? ""));
        out.notWeb = { text: $("empty")?.textContent, view: $("view")?.textContent, buttons: !$("app").hidden };
        await closeTools(t);
        menu = await aiMenu();
        await menu.press("manage");
        await until(() => win.gBrowser.selectedBrowser.currentURI.spec == "about:ai-control");
        out.manage = win.gBrowser.selectedBrowser.currentURI.spec;
        if (win.gBrowser.selectedTab != t) win.gBrowser.removeTab(win.gBrowser.selectedTab);
        win.gBrowser.removeTab(t);
        out.oldPlaces = ["ai-view-button", "appMenu-check-site-button"].filter(id => win.document.getElementById(id));
        return JSON.stringify(out);
      } catch (e) { return JSON.stringify({ error: `${e} ${e.stack ?? ""}`.slice(0, 600) }); } };
    personRig("rig_person_view", "Rig: open a normal tab at url, choose AI view in the AI menu, return both views from the developer tools, reload, go to a page that is not a web page.",
      { type: "object", properties: { url: { type: "string" }, shot: { type: "string" } }, required: ["url"], additionalProperties: false }, personViewSteps);
    const checkModules = ["SiteCheck", "Rules", "Technology"].map(n => `moz-src:///browser/components/aicontrol/sitecheck/${n}.sys.mjs`);
    AIControl.tools.register({
      name: "rig_sitecheck_loaded",
      description: "Rig: which modules of the site check are loaded.",
      inputSchema: { type: "object", additionalProperties: false },
      handler: async () => checkModules.filter(m => Cu.isESModuleLoaded(m)).join() || "none",
    });
    personRig("rig_sitecheck_person", "Rig: open url, choose Site check in the AI menu, read the report in the developer tools, press the known-holes button.",
      { type: "object", properties: { url: { type: "string" }, other: { type: "string" }, shot: { type: "string" } }, required: ["url", "other"], additionalProperties: false },
      async ({ url, other, shot }) => { try {
        const wait = ms => new Promise(r => setTimeoutFn(r, ms));
        const until = async test => { for (let i = 0; i < 100 && !test(); i++) await wait(100); return test(); };
        const out = { errors: [] };
        const listener = { observe(m) { if (m instanceof Ci.nsIScriptError && !(m.flags & 1) && /sitecheck|SiteCheck|aicontrol\/devtools/i.test(m.sourceName + m.errorMessage)) out.errors.push(m.errorMessage); } };
        Services.console.registerListener(listener);
        const system = { triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal() };
        const t = win.gBrowser.addTab(other, system);
        win.gBrowser.selectedTab = t;
        await until(() => !t.linkedBrowser.webProgress.isLoadingDocument);
        let menu = await aiMenu();
        out.offElsewhere = menu.buttons["check-page"]?.off;
        await menu.close();
        t.linkedBrowser.fixupAndLoadURIString(url, system);
        await until(() => t.linkedBrowser.currentURI.spec == url && !t.linkedBrowser.webProgress.isLoadingDocument);
        await wait(300);
        menu = await aiMenu();
        out.item = menu.buttons["check-page"]?.label;
        out.off = menu.buttons["check-page"]?.off;
        const tabs = win.gBrowser.tabs.length;
        await menu.press("check-page");
        const tool = await toolTab(t, "sitecheck");
        out.sameTabs = win.gBrowser.tabs.length == tabs && win.gBrowser.selectedTab == t;
        if (!tool) {
          return JSON.stringify({ ...out, errors: ["the Site check tab did not open", ...out.errors] });
        }
        const doc = () => tool.doc;
        await until(() => /\d+ (broken|to improve|good to know|fine)|could not|nothing found/.test(doc().getElementById("state")?.textContent + doc().getElementById("empty")?.textContent));
        out.state = doc().getElementById("state").textContent;
        out.text = doc().body.textContent.replace(/\s+/g, " ").slice(0, 6000);
        out.topics = [...doc().querySelectorAll("#found .topic > summary")].map(s => [s.querySelector(".title").textContent, s.querySelector(".count").textContent, s.parentNode.open]);
        out.levels = [...doc().querySelectorAll("#found .topic")].map(box => [...box.querySelectorAll(".finding")].map(f => f.dataset.level));
        out.examples = [...doc().querySelectorAll(".examples li")].map(li => ({ first: li.firstChild?.nodeType == 3 ? li.firstChild.data : "", code: li.querySelector(".code")?.textContent ?? "" }));
        const SC = ChromeUtils.importESModule("moz-src:///browser/components/aicontrol/sitecheck/SiteCheck.sys.mjs");
        out.copied = SC.reportText(tool.win.swiftletTool.report);
        doc().getElementById("lookup").click();
        await until(() => /Asked about|did not answer/.test(doc().getElementById("lookupText")?.textContent ?? ""));
        out.afterLookup = doc().getElementById("found").textContent.replace(/\s+/g, " ").slice(0, 3000);
        // the page changes: the report says so and offers Check again
        t.linkedBrowser.reload();
        await until(() => !doc().getElementById("changed").hidden);
        out.changed = !doc().getElementById("changed").hidden && doc().getElementById("changed").textContent.replace(/\s+/g, " ").trim();
        if (shot) {
          const el = doc().documentElement;
          const c = doc().createElement("canvas");
          c.width = el.clientWidth; c.height = el.clientHeight;
          c.getContext("2d").drawWindow(tool.win, 0, 0, c.width, c.height, "white");
          await IOUtils.write(shot, Uint8Array.from(win.atob(c.toDataURL("image/png").split(",")[1]), ch => ch.charCodeAt(0)));
        }
        await closeTools(t);
        win.gBrowser.removeTab(t);
        Services.console.unregisterListener(listener);
        return JSON.stringify(out);
      } catch (e) { return JSON.stringify({ errors: [`${e} ${e.stack ?? ""}`.slice(0, 600)] }); } });
    AIControl.tools.register({
      name: "rig_startup",
      description: "Rig: startup times (ms from process start) and whether the code of the AI view is loaded.",
      inputSchema: { type: "object", additionalProperties: false },
      handler: async () => {
        const i = Services.startup.getStartupInfo();
        const ms = d => (d ? d - i.process : null);
        return JSON.stringify({ firstPaint: ms(i.firstPaint2 ?? i.firstPaint), sessionRestored: ms(i.sessionRestored), menuLoaded: Cu.isESModuleLoaded("moz-src:///browser/components/aicontrol/tools/pageview.sys.mjs") });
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
