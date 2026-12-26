// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at http://mozilla.org/MPL/2.0/.
/* ai-base rig runner (ai-setup runner + ai-base checks + ai-stop commands). Loaded by aicontrol-rig.cfg (autoconfig) only when the
 * AICONTROL_RIG_MODE environment variable is set. Not part of the product. */

(function () {
  const env = name => Services.env.get(name);
  const mode = env("AICONTROL_RIG_MODE");
  const outPath = env("AICONTROL_RIG_OUT");
  const results = { mode, events: [] };
  const log = (...args) => results.events.push(args.map(String).join(" "));
  const AI_URL = "moz-src:///browser/components/aicontrol/AIControl.sys.mjs";

  function loadedAIModules() {
    return Cu.loadedESModules.filter(url => url.includes("aicontrol"));
  }

  async function finish() {
    dump(`AICONTROL_RIG_RESULT ${JSON.stringify(results)}\n`);
    try {
      await IOUtils.writeJSON(outPath, results);
    } catch (e) {
      dump(`AICONTROL_RIG_WRITE_FAILED ${e}\n`);
    } finally {
      Services.startup.quit(Ci.nsIAppStartup.eForceQuit);
    }
  }

  function waitTopic(topic, ms = 10000) {
    return new Promise((resolve, reject) => {
      const timer = setTimeoutFn(() => reject(new Error(`no ${topic}`)), ms);
      const obs = (subject, t, data) => {
        Services.obs.removeObserver(obs, topic);
        clearTimeoutFn(timer);
        resolve(data);
      };
      Services.obs.addObserver(obs, topic);
    });
  }

  let setTimeoutFn, clearTimeoutFn;
  // The autoconfig global lacks these; they are taken from the first window.
  // eslint-disable-next-line no-shadow
  let IOUtils, PathUtils, ChromeUtils;

  async function modeStartup() {
    results.prefEnabled = Services.prefs.getBoolPref(
      "browser.aicontrol.enabled",
      false
    );
    results.prefHasUserValue = Services.prefs.prefHasUserValue(
      "browser.aicontrol.enabled"
    );
    results.loadedAtIdle = loadedAIModules();
    results.totalModules = Cu.loadedESModules.length;
    if (results.prefEnabled) {
      // keepOn case: started by BrowserGlue at startup.
      const { AIControl } = ChromeUtils.importESModule(AI_URL);
      for (let i = 0; i < 50 && !AIControl.running; i++) {
        await new Promise(r => setTimeoutFn(r, 100));
      }
      results.runningAtIdle = AIControl.running;
      results.port = AIControl.port;
    }
  }

  async function modePrefSwitch() {
    results.loadedBefore = loadedAIModules();
    const started = waitTopic("ai-control-started");
    Services.prefs.setBoolPref("browser.aicontrol.enabled", true);
    results.portFromTopic = Number(await started);
    results.loadedWhileOn = loadedAIModules();
    const { AIControl } = ChromeUtils.importESModule(AI_URL);
    results.running = AIControl.running;
    const endpointPath = PathUtils.join(
      PathUtils.profileDir,
      "aicontrol",
      "endpoint.json"
    );
    results.endpoint = await IOUtils.readJSON(endpointPath);

    // Hold the port open so the driver can probe it from outside.
    const holdMs = Number(env("AICONTROL_RIG_HOLD_MS") || 0);
    if (holdMs) {
      await IOUtils.writeJSON(outPath + ".port", { port: AIControl.port });
      await new Promise(r => setTimeoutFn(r, holdMs));
    }

    const stopped = waitTopic("ai-control-stopped");
    Services.prefs.setBoolPref("browser.aicontrol.enabled", false);
    await stopped;
    results.runningAfterOff = AIControl.running;
    results.portAfterOff = AIControl.port;
    results.endpointExistsAfterOff = await IOUtils.exists(endpointPath);
    const socket = Cc["@mozilla.org/network/server-socket;1"].createInstance(
      Ci.nsIServerSocket
    );
    socket.init(results.portFromTopic, true, -1);
    results.portRebindableAfterOff = socket.port == results.portFromTopic;
    socket.close();

    // Policy: the pref turns itself back off.
    Services.prefs.setBoolPref("remote.policy.disabled", true);
    Services.prefs.setBoolPref("browser.aicontrol.enabled", true);
    await new Promise(r => setTimeoutFn(r, 1000));
    results.policyRunning = AIControl.running;
    results.policyPrefAfter = Services.prefs.getBoolPref(
      "browser.aicontrol.enabled"
    );
    Services.prefs.clearUserPref("remote.policy.disabled");
  }

  async function modeServe(win) {
    const { AIControl } = ChromeUtils.importESModule(AI_URL);
    const { TestClients } = ChromeUtils.importESModule(
      "moz-src:///browser/components/aicontrol/Clients.sys.mjs"
    );
    const blockLocalPort = env("AICONTROL_RIG_BLOCK") != "0";
    const port = await AIControl.start({
      clients: new TestClients(env("AICONTROL_RIG_TOKEN")),
      blockLocalPort,
    });
    AIControl.tools.register({
      name: "echo",
      description: "Returns its text.",
      inputSchema: {
        type: "object",
        properties: { text: { type: "string" } },
        required: ["text"],
        additionalProperties: false,
      },
      handler: async ({ text }) => text,
    });
    AIControl.tools.register({
      name: "slow",
      description: "Waits up to 30 seconds or until cancelled.",
      inputSchema: { type: "object", additionalProperties: false },
      handler: (_args, call) =>
        new Promise((resolve, reject) => {
          const timer = setTimeoutFn(() => resolve("finished"), 30000);
          call.signal.addEventListener("abort", () => {
            clearTimeoutFn(timer);
            log("slow cancelled:", call.signal.reason?.message);
            reject(call.signal.reason);
          });
        }),
    });
    AIControl.tools.addCallListener((phase, call, result) =>
      log("call", phase, call.tool.name, JSON.stringify(result ?? null))
    );
    results.port = port;
    results.blockLocalPort = blockLocalPort;
    await IOUtils.writeJSON(outPath + ".port", { port });

    const page = env("AICONTROL_RIG_PAGE");
    if (page) {
      win.gBrowser.selectedTab = win.gBrowser.addTab(
        `${page}?port=${port}&token=${env("AICONTROL_RIG_TOKEN")}`,
        {
          triggeringPrincipal:
            Services.scriptSecurityManager.getSystemPrincipal(),
        }
      );
    }

    const stopFile = outPath + ".stop";
    while (!(await IOUtils.exists(stopFile))) {
      await new Promise(r => setTimeoutFn(r, 300));
    }
    results.connectionsAtEnd = AIControl.tools.runningCalls.length;
    await AIControl.stop();
  }

  // ai-base: the product copy behaves like official Firefox, is kept apart
  // from the installed one, and AI control stays off and unloaded.
  async function modeBaseCheck(win) {
    const { AppConstants } = ChromeUtils.importESModule(
      "resource://gre/modules/AppConstants.sys.mjs"
    );
    const { AddonManager } = ChromeUtils.importESModule(
      "resource://gre/modules/AddonManager.sys.mjs"
    );
    results.loadedAtIdle = loadedAIModules();
    results.aiPrefDefault = Services.prefs
      .getDefaultBranch("")
      .getBoolPref("browser.aicontrol.enabled", "missing");
    results.aiPrefValue = Services.prefs.getBoolPref("browser.aicontrol.enabled", "missing");
    results.buildID = Services.appinfo.appBuildID;
    results.updateChannel = Services.prefs.getDefaultBranch("").getCharPref("app.update.channel", "");
    results.policyStatus = Services.policies.status; // 1 = active
    results.activePolicies = Services.policies.getActivePolicies();
    results.appUpdateAllowed = Services.policies.isAllowed("appUpdate");
    const us = Cc["@mozilla.org/updates/update-service;1"].getService(
      Ci.nsIApplicationUpdateService
    );
    results.updateServiceDisabled = us.disabled;
    results.backgroundUpdatePref = Services.prefs.getBoolPref("app.update.background.enabled", "missing");
    results.shellCheckDefault = Services.prefs.getBoolPref("browser.shell.checkDefaultBrowser");
    results.shellCheckLocked = Services.prefs.prefIsLocked("browser.shell.checkDefaultBrowser");
    results.signaturesRequiredPref = Services.prefs.getBoolPref("xpinstall.signatures.required");
    results.MOZ_REQUIRE_SIGNING = AppConstants.MOZ_REQUIRE_SIGNING;
    results.loadedAfterChecks = loadedAIModules();

    // An unsigned add-on: a normal install must be refused for its missing
    // signature; the same file as a temporary add-on (allowed unsigned) shows
    // the file itself is fine.
    const xpi = Services.dirsvc.get("ProfD", Ci.nsIFile);
    xpi.append("unsigned-test.xpi");
    const zw = Cc["@mozilla.org/zipwriter;1"].createInstance(Ci.nsIZipWriter);
    zw.open(xpi, 0x02 | 0x08 | 0x20);
    const sis = Cc["@mozilla.org/io/string-input-stream;1"].createInstance(
      Ci.nsIStringInputStream
    );
    sis.setByteStringData(
      JSON.stringify({
        manifest_version: 2,
        name: "ai-base unsigned test",
        version: "1.0",
        browser_specific_settings: { gecko: { id: "unsigned-test@ai-base.invalid" } },
      })
    );
    zw.addEntryStream("manifest.json", Date.now() * 1000, Ci.nsIZipWriter.COMPRESSION_NONE, sis, false);
    zw.close();
    const install = await AddonManager.getInstallForFile(xpi);
    results.unsignedInstall = {
      state: install.state,
      error: install.error,
      errorIsSignatureRequired: install.error == AddonManager.ERROR_SIGNEDSTATE_REQUIRED,
    };
    if (!install.error) {
      try {
        await install.install();
        results.unsignedInstall.installed = "INSTALLED (BAD)";
      } catch (e) {
        results.unsignedInstall.installError = String(e);
      }
    }
    try {
      const addon = await AddonManager.installTemporaryAddon(xpi);
      results.temporaryInstall = `ok ${addon.id} signedState=${addon.signedState}`;
      await addon.uninstall();
    } catch (e) {
      results.temporaryInstall = `failed: ${e}`;
    }

    // An https page.
    const tab = win.gBrowser.addTab("https://example.com/", {
      triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal(),
    });
    win.gBrowser.selectedTab = tab;
    const b = tab.linkedBrowser;
    for (let i = 0; i < 300; i++) {
      await new Promise(r => setTimeoutFn(r, 100));
      if (b.currentURI.spec.startsWith("https://example.com") && !b.webProgress.isLoadingDocument && b.contentTitle) {
        break;
      }
    }
    const sec = b.securityUI;
    results.https = {
      url: b.currentURI.spec,
      title: b.contentTitle,
      secure: !!(sec.state & Ci.nsIWebProgressListener.STATE_IS_SECURE),
      broken: !!(sec.state & Ci.nsIWebProgressListener.STATE_IS_BROKEN),
      issuer: sec.secInfo?.serverCert?.issuerOrganization ?? null,
    };
    results.loadedAtEnd = loadedAIModules();
  }

  // Without automation the test-only paths must refuse to work.
  async function modeNormalCheck() {
    const { TestClients, generateToken } = ChromeUtils.importESModule(
      "moz-src:///browser/components/aicontrol/Clients.sys.mjs"
    );
    try {
      new TestClients(generateToken());
      results.testClients = "constructed (BAD)";
    } catch (e) {
      results.testClients = `refused: ${e.message}`;
    }
    const { AIControl } = ChromeUtils.importESModule(AI_URL);
    try {
      await AIControl.start({ blockLocalPort: false });
      results.unblockedStart = "started (BAD)";
      await AIControl.stop();
    } catch (e) {
      results.unblockedStart = `refused: ${e.message}`;
    }
  }

  // Runs xpcshell test files with a small stand-in for the xpcshell harness.
  function modeBrowsertest(win) {
    return modeXpcshell(win, env("AICONTROL_RIG_FOLDER") || "browser");
  }

  async function modeXpcshell(win, folder = "xpcshell") {
    Services.io
      .getProtocolHandler("resource")
      .QueryInterface(Ci.nsIResProtocolHandler)
      .setSubstitution(
        "aicontrol-tests",
        Services.io.newURI(
          `${env("AICONTROL_RIG_TESTROOT")}${folder}/`
        )
      );
    const dir = "resource://aicontrol-tests/";
    // ai-ui rig: test files may come from another folder (screens.js), and
    // a screenshot helper of the test browser's own window is offered.
    const extraDir = env("AICONTROL_RIG_DIR");
    if (extraDir) {
      Services.io
        .getProtocolHandler("resource")
        .QueryInterface(Ci.nsIResProtocolHandler)
        .setSubstitution("aicontrol-rigdir", Services.io.newURI(extraDir));
    }
    const fileDir = extraDir ? "resource://aicontrol-rigdir/" : dir;
    win.__aiControlScreenshot = async (name, target = win) => {
      const scale = target.devicePixelRatio;
      const bitmap =
        await target.browsingContext.currentWindowGlobal.drawSnapshot(
          null,
          scale,
          "white"
        );
      const canvas = target.document.createElementNS(
        "http://www.w3.org/1999/xhtml",
        "canvas"
      );
      canvas.width = bitmap.width;
      canvas.height = bitmap.height;
      canvas.getContext("2d").drawImage(bitmap, 0, 0);
      const blob = await new Promise(r => canvas.toBlob(r, "image/png"));
      const bytes = new Uint8Array(await blob.arrayBuffer());
      const path = outPath.replace(/\.json$/, "") + `-${name}.png`;
      await IOUtils.write(path, bytes);
      log("screenshot", path);
      return path;
    };
    const files = env("AICONTROL_RIG_TESTS").split(",");
    const skip = new Set((env("AICONTROL_RIG_SKIP") || "").split(","));
    results.files = {};
    for (const [index, file] of files.entries()) {
      // skipped: tasks (or parts) that reported todo(false, ...) instead of
      // running their checks. A task that ran no check at all fails.
      const record = { passed: 0, failed: [], skipped: [], tasks: [] };
      results.files[results.files[file] ? `${file}#${index}` : file] = record;
      const tasks = [];
      const cleanups = [];
      let current = "";
      const pass = () => record.passed++;
      const fail = msg => record.failed.push(`${current}: ${msg}`);
      const same = (a, b) => {
        try {
          return JSON.stringify(a) === JSON.stringify(b);
        } catch (e) {
          return false;
        }
      };
      const check = (cond, msg) => (cond ? pass() : fail(msg));
      const Assert = {
        ok: (v, m) => check(!!v, `ok ${m ?? ""} (got ${v})`),
        equal: (a, b, m) => check(a == b, `equal ${m ?? ""}: ${a} != ${b}`),
        notEqual: (a, b, m) => check(a != b, `notEqual ${m ?? ""}: ${a}`),
        strictEqual: (a, b, m) =>
          check(a === b, `strictEqual ${m ?? ""}: ${a} !== ${b}`),
        greater: (a, b, m) => check(a > b, `greater ${m ?? ""}: ${a} <= ${b}`),
        less: (a, b, m) => check(a < b, `less ${m ?? ""}: ${a} >= ${b}`),
        lessOrEqual: (a, b, m) =>
          check(a <= b, `lessOrEqual ${m ?? ""}: ${a} > ${b}`),
        deepEqual: (a, b, m) =>
          check(
            same(a, b),
            `deepEqual ${m ?? ""}: ${JSON.stringify(a)} vs ${JSON.stringify(b)}`
          ),
        stringContains: (s, sub, m) =>
          check(String(s).includes(sub), `stringContains ${m ?? ""}: ${s}`),
        throws(fn, re, m) {
          try {
            fn();
            fail(`throws ${m ?? ""}: did not throw`);
          } catch (e) {
            check(!re || re.test(String(e)), `throws ${m ?? ""}: ${e}`);
          }
        },
        async rejects(p, re, m) {
          try {
            await p;
            fail(`rejects ${m ?? ""}: resolved`);
          } catch (e) {
            check(!re || re.test(String(e)), `rejects ${m ?? ""}: ${e}`);
          }
        },
      };
      const scope = new win.Object();
      Object.assign(scope, {
        Assert,
        add_task: fn => tasks.push(fn),
        add_setup: fn => tasks.push(fn),
        info: m => log("info", m),
        todo: (cond, m) => {
          if (!cond) {
            record.skipped.push(`${current}: ${m ?? ""}`);
          } else {
            fail(`todo passed unexpectedly: ${m ?? ""}`);
          }
        },
        do_get_profile: () => {},
        registerCleanupFunction: fn => cleanups.push(fn),
        executeSoon: fn => Services.tm.dispatchToMainThread(fn),
        do_timeout: (ms, fn) => setTimeoutFn(fn, ms),
      });
      try {
        Services.scriptloader.loadSubScript(dir + "head.js", scope);
        Services.scriptloader.loadSubScript(fileDir + file, scope);
        for (const task of tasks) {
          current = task.name || "setup";
          dump(`AICONTROL_RIG_TASK ${file} ${current} ${new Date().toISOString()}\n`);
          if (skip.has(current)) {
            record.tasks.push(`${current}: SKIPPED (by the rig)`);
            record.skipped.push(`${current}: skipped by AICONTROL_RIG_SKIP`);
            continue;
          }
          const before = record.failed.length;
          const checksBefore = record.passed + record.failed.length;
          const skippedBefore = record.skipped.length;
          try {
            await Promise.race([
              task(),
              new Promise((_, reject) =>
                setTimeoutFn(() => reject(new Error("task timed out")), Number(env("AICONTROL_RIG_TASK_MS")) || 40000)
              ),
            ]);
          } catch (e) {
            fail(`threw ${e}\n${e.stack}`);
          }
          const checks = record.passed + record.failed.length - checksBefore;
          let verdict = record.failed.length == before ? "pass" : "FAIL";
          if (verdict == "pass" && record.skipped.length > skippedBefore) {
            verdict = "SKIPPED";
          } else if (verdict == "pass" && checks == 0 && current != "setup") {
            fail("no check ran (silently skipped?)");
            verdict = "FAIL";
          }
          record.tasks.push(`${current}: ${verdict} (${checks} checks)`);
        }
      } catch (e) {
        fail(`load ${e}\n${e.stack}`);
      }
      for (const fn of cleanups.reverse()) {
        try {
          await fn();
        } catch (e) {
          fail(`cleanup ${e}`);
        }
      }
    }
  }

  // End to end with the real helper: real client store, real doorhanger,
  // real ProfileClientAuthority. The driver (e2e_driver.mjs) talks to
  // swiftlet-agent.exe and steers this side through command files.
  async function modeE2E(win) {
    const { AIControl } = ChromeUtils.importESModule(AI_URL);
    const { getClientStore } = ChromeUtils.importESModule(
      "moz-src:///browser/components/aicontrol/Clients.sys.mjs"
    );
    const { FileAccess } = ChromeUtils.importESModule(
      "moz-src:///browser/components/aicontrol/FileAccess.sys.mjs"
    );
    const store = getClientStore();
    const CLIENT = "e2e-test";
    if (env("AICONTROL_RIG_E2E_ADD") == "1") {
      // The token goes to the token file only; it is never logged.
      const added = await store.add({ id: CLIENT, name: "E2E test app" });
      results.tokenPath = added.tokenPath;
    }
    results.clientsAtStart = (await store.list()).map(c => `${c.id}:${c.approval}`);
    const tokenPath = store.tokenPath(CLIENT);
    if (await IOUtils.exists(tokenPath)) {
      results.tokenAccess = await FileAccess.describeAccess(tokenPath);
      results.folderAccess = await FileAccess.describeAccess(store.folder);
    }

    const port = await AIControl.start();
    AIControl.tools.register({
      name: "echo",
      description: "Returns its text.",
      inputSchema: {
        type: "object",
        properties: { text: { type: "string" } },
        required: ["text"],
        additionalProperties: false,
      },
      handler: async ({ text }) => `echo: ${text}`,
    });
    AIControl.tools.register({
      name: "slow",
      description: "Waits ms milliseconds (default 60 seconds) or until cancelled.",
      inputSchema: {
        type: "object",
        properties: { ms: { type: "integer" }, label: { type: "string" } },
        additionalProperties: false,
      },
      handler: ({ ms = 60000, label = "" }, call) =>
        new Promise((resolve, reject) => {
          log("slow started", label);
          const timer = setTimeoutFn(() => {
            log("slow finished", label);
            resolve(`finished ${label}`);
          }, ms);
          call.signal.addEventListener("abort", () => {
            clearTimeoutFn(timer);
            log("slow cancelled:", label, String(call.signal.reason?.message ?? call.signal.reason));
            reject(call.signal.reason);
          });
        }),
    });
    AIControl.tools.addCallListener((phase, call) =>
      log("call", phase, call.tool.name, call.client?.id)
    );
    results.port = port;
    results.endpoint = await IOUtils.readJSON(
      PathUtils.join(PathUtils.profileDir, "aicontrol", "endpoint.json")
    );

    // Answer doorhangers as scripted: first an Enter key and an early
    // click, which must change nothing, then the scripted answer.
    const answers = (env("AICONTROL_RIG_ANSWERS") || "").split(",").filter(Boolean);
    results.prompts = [];
    const sleep = ms => new Promise(r => setTimeoutFn(r, ms));
    let busy = false;
    const seen = new WeakSet();
    const watch = win.setInterval(async () => {
      if (busy) {
        return;
      }
      const browser = win.gBrowser.selectedBrowser;
      const n = win.PopupNotifications.getNotification("ai-control-approval", browser);
      if (!n || seen.has(n)) {
        return;
      }
      seen.add(n);
      busy = true;
      const record = { message: n.message, name: n.options.name, secondName: n.options.secondName };
      results.prompts.push(record);
      const present = () =>
        !!win.PopupNotifications.getNotification("ai-control-approval", browser);
      try {
        await sleep(50);
        // A trusted Enter key in the window.
        try {
          const tip = Cc["@mozilla.org/text-input-processor;1"].createInstance(Ci.nsITextInputProcessor);
          tip.beginInputTransactionForTests(win);
          const enter = new win.KeyboardEvent("", { key: "Enter", code: "Enter", keyCode: 13 });
          tip.keydown(enter);
          tip.keyup(enter);
          record.focusedWhenEnter = String(Services.focus.focusedElement?.localName ?? Services.focus.focusedWindow?.location?.href);
          await sleep(150);
          record.afterEnter = present() ? "still shown" : "GONE";
        } catch (e) {
          record.afterEnter = `could not send Enter: ${e}`;
        }
        // An early press of "Allow once" and an early "Always".
        let el = win.PopupNotifications.panel.querySelector("popupnotification");
        record.panelOpen = win.PopupNotifications.isPanelOpen;
        el?.button?.click();
        await sleep(100);
        record.afterEarlyClick = present() ? "still shown" : "GONE";
        // An early "Always" from the menu (no delay in PopupNotifications
        // itself) must not approve: answered as no answer, and the client
        // stays "ask".
        if (env("AICONTROL_RIG_EARLY_ALWAYS") == "1" && results.prompts.length == 1) {
          [...el.menupopup.children].find(m => m.action?.label == "Always for this app")?.doCommand();
          await sleep(200);
          record.afterEarlyAlways = present() ? "still shown" : "removed";
          return;
        }
        const answer = answers.shift() ?? "none";
        record.answer = answer;
        if (answer == "none") {
          return;
        }
        await sleep(1500);
        if (!present()) {
          record.result = "gone before answer";
          return;
        }
        win.focus();
        await sleep(300);
        record.windowActive = Services.focus.activeWindow == win;
        // ai-base: the panel opens only once the window is active; on this
        // PC the test window may start in the background, so look again.
        for (let i = 0; i < 20 && !win.PopupNotifications.isPanelOpen; i++) {
          await sleep(100);
        }
        el = win.PopupNotifications.panel.querySelector("popupnotification");
        record.panelOpenAtAnswer = win.PopupNotifications.isPanelOpen;
        record.debug = { dismissed: n.dismissed, hasFocus: win.document.hasFocus(), windowState: win.windowState, panelState: win.PopupNotifications.panel.state, anchor: String(n.anchorElement?.id), anchorHidden: n.anchorElement ? win.getComputedStyle(n.anchorElement).display : "none", wasDismissedBy: n.wasDismissed, url: browser.currentURI.spec, fullscreen: win.document.fullscreenElement ? 1 : 0, sizemode: win.document.documentElement.getAttribute("sizemode"), urlbarFocused: win.gURLBar.focused, tabModal: !!win.gDialogBox?.isOpen, dialogUrl: String(win.gDialogBox?._dialog?._frame?.contentWindow?.location?.href ?? win.gDialogBox?._dialog?._openedURL) };
        if (answer == "deny") {
          el.secondaryButton.click();
        } else if (answer == "once") {
          el.button.click();
        } else if (answer == "always") {
          const item = [...el.menupopup.children].find(m => m.action?.label == "Always for this app");
          item.doCommand();
        }
        await sleep(200);
        record.result = present() ? "still shown after the answer" : "answered through the UI";
        if (present()) {
          // The window could not be activated: answer through the action
          // callback (proves the wiring, not the button).
          const action = answer == "once" ? n.mainAction
            : n.secondaryActions.find(a => a.label == (answer == "deny" ? "Deny" : "Always for this app"));
          action.callback({ source: "button" });
          win.PopupNotifications.remove(n);
          record.result = "answered through the action callback (window inactive)";
        }
      } catch (e) {
        record.error = String(e);
      } finally {
        busy = false;
      }
    }, 100);

    // Commands from the driver.
    const cmdFile = outPath + ".cmd";
    await IOUtils.writeJSON(outPath + ".port", { port });
    for (;;) {
      await sleep(200);
      if (!(await IOUtils.exists(cmdFile))) {
        continue;
      }
      const cmd = (await IOUtils.readUTF8(cmdFile)).trim();
      await IOUtils.remove(cmdFile);
      log("command", cmd);
      if (cmd == "stop" || cmd == "disconnect") {
        // As the Stop button / the panel's Disconnect do.
        const { AIControlUI } = ChromeUtils.importESModule(
          "moz-src:///browser/components/aicontrol/ui/AIControlUI.sys.mjs"
        );
        if (cmd == "stop") {
          AIControlUI.stop();
        } else {
          AIControlUI.disconnect(CLIENT);
        }
      } else if (cmd == "reset") {
        AIControl.clients.resetSessionDecision(CLIENT);
      } else if (cmd == "revoke") {
        results.revoked = await store.revoke(CLIENT);
        results.tokenFileAfterRevoke = await IOUtils.exists(tokenPath);
      } else if (cmd == "quit") {
        break;
      }
      await IOUtils.writeUTF8(outPath + ".ack", cmd);
    }
    win.clearInterval(watch);
    results.clientsAtEnd = (await store.list()).map(c => `${c.id}:${c.approval}`);
    await AIControl.stop();
  }


  // about:ai-control end to end, as a person and an AI app would do it.
  // Normal mode (not automation): real client store, real doorhanger. The
  // page is driven by clicks; the driver (e2e_setup.mjs) runs the copied
  // setup with the real helper. The clipboard is a stand-in in this browser
  // only, so the computer's clipboard is never touched.
  async function modeSetupE2E(win) {
    const sleep = ms => new Promise(r => setTimeoutFn(r, ms));
    const shots = env("AICONTROL_SHOTS");
    const until = async (fn, what, ms = 15000) => {
      const end = Date.now() + ms;
      while (Date.now() < end) {
        const v = await fn();
        if (v) {
          return v;
        }
        await sleep(50);
      }
      throw new Error(`timed out: ${what}`);
    };
    const registrar = Components.manager.QueryInterface(Ci.nsIComponentRegistrar);
    const copied = [];
    const mock = {
      QueryInterface: ChromeUtils.generateQI(["nsIClipboardHelper"]),
      copyString: t => copied.push(t),
      copyStringToClipboard: t => copied.push(t),
    };
    registrar.registerFactory(
      Components.ID("{0b5c2d55-7e0e-4a4b-9a43-0d6b2f8e1c11}"),
      "rig clipboard",
      "@mozilla.org/widget/clipboardhelper;1",
      { createInstance: iid => mock.QueryInterface(iid) }
    );

    const tab = win.gBrowser.addTab("about:ai-control", {
      triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal(),
    });
    win.gBrowser.selectedTab = tab;
    const browser = tab.linkedBrowser;
    await until(() => browser.contentDocument?.documentElement?.dataset.ready == "true", "page ready");
    const doc = browser.contentDocument;
    const $ = id => doc.getElementById(id);
    const press = async el => {
      (el.buttonEl ?? el.inputEl ?? el).click();
      await sleep(150);
    };
    const shot = async name => {
      if (!shots) {
        return;
      }
      await sleep(300);
      const w = doc.documentElement.clientWidth;
      const h = Math.min(doc.documentElement.scrollHeight, 6000);
      const bitmap = await browser.browsingContext.currentWindowGlobal.drawSnapshot(
        new win.DOMRect(0, 0, w, h), browser.contentWindow.devicePixelRatio, "white");
      const canvas = win.document.createElementNS("http://www.w3.org/1999/xhtml", "canvas");
      canvas.width = bitmap.width;
      canvas.height = bitmap.height;
      canvas.getContext("2d").drawImage(bitmap, 0, 0);
      const blob = await new Promise(r => canvas.toBlob(r, "image/png"));
      await IOUtils.write(PathUtils.join(shots, `${name}.png`), new Uint8Array(await blob.arrayBuffer()));
      log("screenshot", name);
    };
    const rowOf = id => doc.querySelector(`.app-row[data-id="${id}"]`);

    // 1. Turn on with the switch.
    results.runningBeforeOn =
      ChromeUtils.importESModule(AI_URL).AIControl.running;
    await press($("switch"));
    const { AIControl } = ChromeUtils.importESModule(AI_URL);
    await until(() => AIControl.running, "AI control on");
    results.prefAfterSwitch = Services.prefs.getBoolPref("browser.aicontrol.enabled");
    results.pageSaysOn = doc.body.dataset.aiControl;

    // 2. Connect a stand-in app under "Other app".
    const other = doc.querySelector('.app-block[data-kind="other"]');
    other.querySelector(".other-name-input").value = "Stand-in app";
    await press(other.querySelector(".connect"));
    await until(() => !other.querySelector(".setup-result").hidden, "setup text shown");
    await press(other.querySelector(".copy"));
    const text = copied.at(-1);
    results.copiedEqualsShown = text == other.querySelector(".setup-code").textContent;
    const clientId = JSON.parse(text).mcpServers["swiftlet"].args[1];
    results.clientId = clientId;
    const { getClientStore } = ChromeUtils.importESModule(
      "moz-src:///browser/components/aicontrol/Clients.sys.mjs");
    const token = (await IOUtils.readUTF8(getClientStore().tokenPath(clientId))).trim();
    results.tokenInCopiedText = text.includes(token);
    results.tokenOnPage = doc.body.innerHTML.includes(token);
    await IOUtils.writeUTF8(outPath + ".setup", text);
    await shot("e2e-1-connected");

    // 3. The approval question: answer "Allow once" with the button.
    results.prompts = [];
    let answered = false;
    const watch = win.setInterval(async () => {
      const n = win.PopupNotifications.getNotification("ai-control-approval", win.gBrowser.selectedBrowser);
      if (!n || answered) {
        return;
      }
      answered = true;
      const record = { message: n.message, name: n.options?.name };
      results.prompts.push(record);
      record.pageState = rowOf(clientId)?.dataset.state;
      await shot("e2e-2-waiting-for-approval");
      // The page refreshes app states once a second: wait for it to show the
      // question (at most 5 s), only while the question is still waiting.
      const askStart = Date.now();
      while (
        rowOf(clientId)?.dataset.state != "asking" &&
        Date.now() - askStart < 5000 &&
        win.PopupNotifications.getNotification("ai-control-approval", win.gBrowser.selectedBrowser)
      ) {
        await sleep(50);
      }
      record.pageStateAfterShot = rowOf(clientId)?.dataset.state;
      record.askingSeenAfterMs = Date.now() - askStart;
      await sleep(1500);
      win.focus();
      await sleep(300);
      const el = win.PopupNotifications.panel.querySelector("popupnotification");
      el?.button?.click();
      await sleep(300);
      if (win.PopupNotifications.getNotification("ai-control-approval", win.gBrowser.selectedBrowser)) {
        n.mainAction.callback({ source: "button" });
        win.PopupNotifications.remove(n);
        record.result = "answered through the action callback (window inactive)";
      } else {
        record.result = "answered with the Allow button";
      }
    }, 100);

    // 4. Commands from the driver.
    const cmdFile = outPath + ".cmd";
    await IOUtils.writeJSON(outPath + ".port", { port: AIControl.port });
    for (;;) {
      await sleep(200);
      if (!(await IOUtils.exists(cmdFile))) {
        continue;
      }
      const cmd = (await IOUtils.readUTF8(cmdFile)).trim();
      await IOUtils.remove(cmdFile);
      log("command", cmd);
      if (cmd == "check") {
        await until(() => doc.querySelector(`#activity-rows tr[data-app="${clientId}"]`), "call in the list");
        await sleep(400);
        const tr = doc.querySelector(`#activity-rows tr[data-app="${clientId}"]`);
        results.activityRow = [...tr.children].map(td => td.textContent.trim());
        results.lastUsed = rowOf(clientId).querySelector(".last-used").textContent;
        results.stateAfterApproval = rowOf(clientId).dataset.state;
        await shot("e2e-3-call-in-activity");
      } else if (cmd == "remove") {
        const r = rowOf(clientId);
        await press(r.querySelector(".remove"));
        results.confirmText = r.querySelector(".remove-confirm-text").textContent;
        await press(r.querySelector(".remove-yes"));
        await until(() => !rowOf(clientId), "row removed");
        results.tokenFileAfterRemove = await IOUtils.exists(getClientStore().tokenPath(clientId));
        await shot("e2e-4-removed");
      } else if (cmd == "check2") {
        await sleep(600);
        results.activityAfterRemove = [...doc.querySelectorAll(`#activity-rows tr[data-app="${clientId}"]`)]
          .map(tr => [...tr.children].map(td => td.textContent.trim()).join(" | "));
      } else if (cmd == "quit") {
        break;
      }
      await IOUtils.writeUTF8(outPath + ".ack", cmd);
    }
    win.clearInterval(watch);
    await AIControl.stop();
  }

  Services.obs.addObserver(function onIdle() {
    Services.obs.removeObserver(onIdle, "browser-startup-idle-tasks-finished");
    const win = Services.wm.getMostRecentWindow("navigator:browser");
    IOUtils = win.IOUtils;
    PathUtils = win.PathUtils;
    ChromeUtils = win.ChromeUtils;
    setTimeoutFn = win.setTimeout.bind(win);
    clearTimeoutFn = win.clearTimeout.bind(win);
    results.isInAutomation = Cu.isInAutomation;
    results.version = Services.appinfo.version;
    const run = {
      startup: modeStartup,
      prefswitch: modePrefSwitch,
      serve: modeServe,
      basecheck: modeBaseCheck,
      normalcheck: modeNormalCheck,
      xpcshell: modeXpcshell,
      browsertest: modeBrowsertest,
      setupe2e: modeSetupE2E,
      e2e: modeE2E,
    }[mode];
    run(win)
      .catch(e => {
        results.fatal = `${e}\n${e.stack}`;
      })
      .finally(finish);
  }, "browser-startup-idle-tasks-finished");
})();
