// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at http://mozilla.org/MPL/2.0/.
// End-to-end check of Stop and Disconnect with the real helper (signed answers).
// Starts the ai-login test browser (normal mode, not automation) in a
// temporary profile, the real swiftlet-agent.exe with --profile pointing at
// it, and talks MCP to the helper over stdio like an AI app would.
// Never reads or prints the token. Stops only the processes it started.
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const SCRATCH = path.join(process.env.FFP_WORK, "tests", "run");
const PROFILE = path.join(SCRATCH, "profile-e2e-stop");
const OUT = path.join(SCRATCH, "result-e2estop");
const FIREFOX = process.env.FFP_RIG_FIREFOX + (process.platform != "win32" ? "/firefox" : fs.existsSync(process.env.FFP_RIG_FIREFOX + "/swiftlet.exe") ? "/swiftlet.exe" : "/firefox.exe");
const HELPER = process.env.FFP_HELPER;
const EMPTY_INI = path.join(SCRATCH, "empty-profiles.ini");
const MODERN = "2026-07-28";

const log = [];
const step = (name, ok, detail = "") => {
  log.push({ name, ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail ? " -- " + detail : ""}`);
};
const sleep = ms => new Promise(r => setTimeout(r, ms));

function freeGB() {
  return os.freemem() / 2 ** 30;
}

function writeUserJs() {
  fs.mkdirSync(PROFILE, { recursive: true });
  const prefs = [
    'user_pref("browser.shell.checkDefaultBrowser", false);',
    'user_pref("browser.startup.homepage_override.mstone", "ignore");',
    'user_pref("browser.aboutwelcome.enabled", false);',
    'user_pref("startup.homepage_welcome_url", "about:blank");',
    'user_pref("browser.startup.page", 0);',
    'user_pref("datareporting.policy.dataSubmissionEnabled", false);',
    'user_pref("toolkit.telemetry.reportingpolicy.firstRun", false);',
    'user_pref("app.update.disabledForTesting", true);',
    'user_pref("browser.bypassAutoTriggerActions", true);',
    'user_pref("browser.privacySegmentation.createdShortcut", true);',
    'user_pref("browser.shell.customIcon.perUserStartMenuShortcutCreated", true);',
    // ai-base: official builds show Mozilla's Terms of Use on first run (see
    // e2e_driver.mjs); not what these runs test.
    'user_pref("termsofuse.bypassNotification", true);',
    // Which window is in front is decided inside the browser (as in
    // Mozilla's web-platform tests), so other programs' windows on this PC
    // cannot hold back the approval answer. The rule itself is unchanged.
    'user_pref("focusmanager.testmode", true);',
    'user_pref("browser.aicontrol.loglevel", "Debug");',
    'user_pref("browser.dom.window.dump.enabled", true);',
  ];
  fs.writeFileSync(path.join(PROFILE, "user.js"), prefs.join("\n") + "\n");
}

let browser = null;
async function startBrowser(name, { add, answers }) {
  if (freeGB() < Number(process.env.FFP_MIN_FREE_GB || 8)) {
    throw new Error(`Only ${freeGB().toFixed(1)} GB free`);
  }
  for (const f of [`${OUT}-${name}.json`, `${OUT}-${name}.json.port`, `${OUT}-${name}.json.cmd`]) {
    fs.rmSync(f, { force: true });
  }
  const out = fs.openSync(path.join(SCRATCH, `log-e2e-${name}.txt`), "w");
  const child = spawn(
    FIREFOX,
    ["-no-remote", "-wait-for-browser", "-profile", PROFILE, ...(process.env.NEXT_HEADLESS ? ["-headless"] : [])],
    {
      env: {
        ...process.env,
        AICONTROL_RIG_MODE: "e2e",
        AICONTROL_RIG_OUT: `${OUT}-${name}.json`,
        AICONTROL_RIG_E2E_ADD: add ? "1" : "0",
        AICONTROL_RIG_ANSWERS: answers,
        MOZ_CRASHREPORTER_DISABLE: "1",
      },
      stdio: ["ignore", out, out],
    }
  );
  try {
    os.setPriority(child.pid, os.constants.priority.PRIORITY_BELOW_NORMAL);
  } catch (e) {}
  browser = { child, name, exited: new Promise(r => child.on("exit", r)) };
  const portFile = `${OUT}-${name}.json.port`;
  for (let i = 0; i < 600 && !fs.existsSync(portFile); i++) {
    await sleep(100);
  }
  if (!fs.existsSync(portFile)) {
    throw new Error("browser did not start AI control");
  }
  return JSON.parse(fs.readFileSync(portFile, "utf8")).port;
}

async function command(cmd) {
  const file = `${OUT}-${browser.name}.json`;
  fs.rmSync(`${file}.ack`, { force: true });
  fs.writeFileSync(`${file}.cmd`, cmd);
  if (cmd == "quit") {
    const code = await Promise.race([browser.exited, sleep(30000).then(() => "timeout")]);
    if (code == "timeout") {
      // Only our own child, by its handle.
      browser.child.kill();
    }
    const result = JSON.parse(fs.readFileSync(file, "utf8"));
    // Every run reports the browser's exit code.
    result.exitCode = code;
    console.log(`browser ${browser.name} exit=${code} (0x${(Number(code) >>> 0).toString(16).padStart(8, "0")})`);
    browser = null;
    return result;
  }
  for (let i = 0; i < 100 && !fs.existsSync(`${file}.ack`); i++) {
    await sleep(100);
  }
  return null;
}

// The helper, as an AI app would start it. Each Helper is one app window
// (one swiftlet-agent.exe process), numbering its requests itself.
fs.writeFileSync(EMPTY_INI, "");
class Helper {
  constructor(name) {
    this.name = name;
    this.pending = new Map();
    this.err = "";
    this.nextId = 1;
    this.child = spawn(HELPER, ["--client", "e2e-test", "--profile", PROFILE, "--profiles-ini", EMPTY_INI], {
      stdio: ["pipe", "pipe", "pipe"],
    });
    this.exited = new Promise(r => this.child.on("exit", r));
    let buffer = "";
    this.child.stdout.on("data", d => {
      buffer += d;
      let nl;
      while ((nl = buffer.indexOf("\n")) >= 0) {
        const line = buffer.slice(0, nl);
        buffer = buffer.slice(nl + 1);
        const msg = JSON.parse(line);
        if (this.pending.has(msg.id)) {
          this.pending.get(msg.id)(msg);
          this.pending.delete(msg.id);
        }
      }
    });
    this.child.stderr.on("data", d => (this.err += d));
  }
  mcp(method, params = {}, timeoutMs = 90000) {
    const id = this.nextId++;
    const message = {
      jsonrpc: "2.0",
      id,
      method,
      params: {
        ...params,
        _meta: {
          "io.modelcontextprotocol/protocolVersion": MODERN,
          "io.modelcontextprotocol/clientInfo": { name: "e2e-test driver", version: "1" },
          "io.modelcontextprotocol/clientCapabilities": {},
        },
      },
    };
    return new Promise(resolve => {
      this.pending.set(id, resolve);
      this.child.stdin.write(JSON.stringify(message) + "\n");
      setTimeout(() => {
        if (this.pending.has(id)) {
          this.pending.delete(id);
          resolve({ timeout: true });
        }
      }, timeoutMs);
    });
  }
  async close() {
    this.child.stdin.end();
    await Promise.race([this.exited, sleep(8000)]);
    if (this.child.exitCode === null) {
      // Only our own child, by its handle.
      this.child.kill();
    }
  }
}
const text = r => r?.result?.content?.[0]?.text ?? r?.error?.message ?? JSON.stringify(r).slice(0, 200);
const toolNames = r => (r?.result?.tools ?? []).map(t => t.name);
const failed = r => r?.result?.isError === true || !!r?.error;

// What Windows itself says about who may open the files (icacls).
const { execFileSync } = await import("node:child_process");
const icacls = p => {
  try {
    return execFileSync("icacls", [p], { encoding: "utf8" }).trim().split(/\r?\n/).slice(0, -1).join(" | ");
  } catch (e) {
    return `icacls failed: ${e.message.split("\n")[0]}`;
  }
};

// A program that takes the browser's old port after the browser is gone
// and answers the hello with a proof it cannot make.
import net from "node:net";
function squat(port) {
  const seen = [];
  const server = net.createServer(socket => {
    let data = "";
    socket.on("data", d => {
      data += d;
      if (data.includes("\r\n\r\n")) {
        seen.push(data.split("\r\n")[0]);
        const body = JSON.stringify({ proof: "0".repeat(64), challenge: "1".repeat(64) });
        socket.write(`HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: ${body.length}\r\n\r\n${body}`);
        data = "";
      }
    });
    socket.on("error", () => {});
  });
  return new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(port, "127.0.0.1", () => resolve({ server, seen }));
  });
}

const STOPPED = /^Stopped by the user\. The action was cancelled and AI control is paused/;
const STOPPED_DISCONNECTED = /^Stopped by the user\. The action was cancelled and the user disconnected this app/;
const PAUSED = /^Paused by the user\./;
const DISCONNECTED = /^Disconnected by the user\./;

async function main() {
  fs.rmSync(PROFILE, { recursive: true, force: true });
  writeUserJs();

  // ---- Run 1: Stop.
  await startBrowser("run1", { add: true, answers: "always" });
  const a = new Helper("window A");
  const b = new Helper("window B");
  const list = await a.mcp("tools/list");
  step("connect: tools/list after 'Always'", toolNames(list).includes("slow"), toolNames(list).join(","));
  const echo = await b.mcp("tools/call", { name: "echo", arguments: { text: "hi" } });
  step("connect: a call works from window B", text(echo) == "echo: hi", text(echo));

  const aSlow = a.mcp("tools/call", { name: "slow", arguments: { label: "A" } });
  const bSlow = b.mcp("tools/call", { name: "slow", arguments: { label: "B" } });
  await sleep(1500);
  let t0 = Date.now();
  await command("stop");
  const [aStopped, bStopped] = await Promise.all([aSlow, bSlow]);
  const ms = Date.now() - t0;
  for (const [name, r] of [["A", aStopped], ["B", bStopped]]) {
    step(`stop: window ${name}'s running call is answered "Stopped by the user" (signed: the helper accepted it)`,
      r?.result?.isError === true && STOPPED.test(text(r)), `${ms} ms: ${text(r)}`);
  }
  step("stop: both answered within one second of the command", ms < 1000 + 250, `${ms} ms (includes up to 200 ms until the browser reads the command file)`);
  const later = await a.mcp("tools/call", { name: "echo", arguments: { text: "x" } });
  step("stop: a new call says AI control is paused", later?.result?.isError === true && PAUSED.test(text(later)), text(later));
  const run1 = await command("quit");

  // ---- Run 2: Disconnect (same profile; "Always" is stored).
  await startBrowser("run2", { add: false, answers: "" });
  let ok = null;
  for (let i = 0; i < 10 && text(ok) != "echo: again"; i++) {
    ok = await a.mcp("tools/call", { name: "echo", arguments: { text: "again" } });
    if (text(ok) != "echo: again") {
      await sleep(500);
    }
  }
  step("restart: calls work again (the pause ended when AI control was turned off)", text(ok) == "echo: again", text(ok));
  const aSlow2 = a.mcp("tools/call", { name: "slow", arguments: { label: "A2" } });
  const bSlow2 = b.mcp("tools/call", { name: "slow", arguments: { label: "B2" } });
  await sleep(1500);
  t0 = Date.now();
  await command("disconnect");
  const [aDis, bDis] = await Promise.all([aSlow2, bSlow2]);
  const ms2 = Date.now() - t0;
  for (const [name, r] of [["A", aDis], ["B", bDis]]) {
    step(`disconnect: window ${name}'s running call is answered "Stopped by the user" (disconnected)`,
      r?.result?.isError === true && STOPPED_DISCONNECTED.test(text(r)), `${ms2} ms: ${text(r)}`);
  }
  const aList = await a.mcp("tools/list");
  step("disconnect: tools/list of the app is refused", DISCONNECTED.test(text(aList)), JSON.stringify(aList).slice(0, 300));
  const bCall = await b.mcp("tools/call", { name: "echo", arguments: { text: "x" } });
  step("disconnect: a call from the other window is refused", failed(bCall) && DISCONNECTED.test(text(bCall)), text(bCall));
  const c = new Helper("window C");
  // (ping is answered by the helper itself, so ask the browser something.)
  const cCall = await c.mcp("tools/call", { name: "echo", arguments: { text: "from C" } });
  step("disconnect: a new window of the app is refused too", failed(cCall) && DISCONNECTED.test(text(cCall)), text(cCall));
  const run2 = await command("quit");
  for (const h of [a, b, c]) {
    await h.close();
  }
  const summary = {
    steps: log,
    run1: { exitCode: run1.exitCode, prompts: run1.prompts?.length, events: run1.events, fatal: run1.fatal },
    run2: { exitCode: run2.exitCode, events: run2.events, fatal: run2.fatal },
    helperStderrA: a.err.split("\n"),
    helperStderrB: b.err.split("\n"),
    helperStderrC: c.err.split("\n"),
  };
  fs.writeFileSync(path.join(SCRATCH, "e2e-stop-summary.json"), JSON.stringify(summary, null, 1));
  console.log(`steps: ${log.filter(s => s.ok).length} passed, ${log.filter(s => !s.ok).length} failed`);
}

main().catch(e => {
  console.log("FATAL", e);
  browser?.child.kill();
  process.exitCode = 1;
});
