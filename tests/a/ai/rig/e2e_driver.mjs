// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at http://mozilla.org/MPL/2.0/.
// End-to-end check of AI control client approval with the real helper.
// Starts the ai-base test browser (normal mode, not automation) in a
// temporary profile, the real swiftlet-agent.exe with --profile pointing at
// it, and talks MCP to the helper over stdio like an AI app would.
// Never reads or prints the token. Stops only the processes it started.
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const SCRATCH = path.join(process.env.FFP_WORK, "tests", "run");
const PROFILE = path.join(SCRATCH, "profile-e2e");
const OUT = path.join(SCRATCH, "result-e2e");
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
    'user_pref("browser.aicontrol.loglevel", "Debug");',
    'user_pref("browser.dom.window.dump.enabled", true);',
    // ai-base: official builds show the Terms of Use dialog on first run,
    // which holds back doorhangers; Mozilla's own raptor test profile sets
    // this too. Self-compiled builds have it on by default.
    'user_pref("termsofuse.bypassNotification", true);',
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

async function main() {
  fs.rmSync(PROFILE, { recursive: true, force: true });
  writeUserJs();

  // ---- Browser run 1: connect the app, deny, then allow always.
  await startBrowser("run1", { add: true, answers: "deny,always" });
  const a = new Helper("window A");

  const discover = await a.mcp("server/discover");
  step("server/discover answered by the browser without approval", !!discover.result?.supportedVersions, JSON.stringify(discover.result?.supportedVersions));

  const list1 = await a.mcp("tools/list");
  step("deny: tools/list refused after the user pressed Deny", !toolNames(list1).includes("echo") && /denied/.test(text(list1)), text(list1));

  const call1 = await a.mcp("tools/call", { name: "echo", arguments: { text: "hi" } });
  step("deny: tools/call refused while denied (no second popup)", /denied/.test(text(call1)), text(call1));

  await command("reset");
  const list2 = await a.mcp("tools/list");
  step("approve: tools/list works after 'Always for this app'", toolNames(list2).includes("echo"), toolNames(list2).join(","));

  const call2 = await a.mcp("tools/call", { name: "echo", arguments: { text: "hi" } });
  step("call: test tool call works after approval", text(call2) == "echo: hi", text(call2));

  // ---- Two windows of the same app at once (two helper processes, both
  // numbering their requests from swiftlet-agent-0).
  const b = new Helper("window B");
  const bList = await b.mcp("tools/list");
  step("two windows: the second window gets the list", toolNames(bList).includes("echo"), toolNames(bList).length + " tools");
  const aSlow = a.mcp("tools/call", { name: "slow", arguments: { ms: 60000, label: "A" } });
  const bSlow = b.mcp("tools/call", { name: "slow", arguments: { ms: 4000, label: "B" } });
  const [aEcho, bEcho] = await Promise.all([
    a.mcp("tools/call", { name: "echo", arguments: { text: "from A" } }),
    b.mcp("tools/call", { name: "echo", arguments: { text: "from B" } }),
  ]);
  step("two windows: answers go to the right window", text(aEcho) == "echo: from A" && text(bEcho) == "echo: from B", `${text(aEcho)} / ${text(bEcho)}`);
  await sleep(500);
  // Window A goes away: its call is cancelled, B's goes on.
  await a.close();
  const bDone = await bSlow;
  step("two windows: closing one window cancels only its own call", text(bDone) == "finished B", text(bDone));
  const aDone = await Promise.race([aSlow, sleep(100).then(() => ({ cancelled: "window closed, no answer" }))]);
  console.log("window A slow:", JSON.stringify(aDone).slice(0, 200));

  // ---- The browser closes; window B keeps running.
  const endpointBefore = fs.readFileSync(path.join(PROFILE, "aicontrol", "endpoint.json"), "utf8");
  const run1 = await command("quit");
  const closedList = await b.mcp("tools/list");
  step("browser closed: the stored tool list is still shown", toolNames(closedList).includes("echo"), toolNames(closedList).length + " tools");
  const closedCall = await b.mcp("tools/call", { name: "echo", arguments: { text: "x" } });
  step("browser closed: a call says the browser is not running", failed(closedCall) && /not running/i.test(text(closedCall)), text(closedCall));

  const acl = {
    aicontrolFolder: icacls(path.join(PROFILE, "aicontrol")),
    clientsFolder: icacls(path.join(PROFILE, "aicontrol", "clients")),
    tokenFile: icacls(path.join(PROFILE, "aicontrol", "clients", "e2e-test.token")),
    clientsJson: icacls(path.join(PROFILE, "aicontrol", "clients", "clients.json")),
    activityLog: icacls(path.join(PROFILE, "aicontrol", "activity.jsonl")),
    ordinaryProfileFile: icacls(path.join(PROFILE, "prefs.js")),
  };
  console.log("ACL", JSON.stringify(acl, null, 1));

  // ---- The port is taken over after the browser is gone (as after a
  // crash: endpoint.json left behind).
  const oldPort = JSON.parse(endpointBefore).port;
  fs.writeFileSync(path.join(PROFILE, "aicontrol", "endpoint.json"), endpointBefore);
  let squatter = null;
  try {
    squatter = await squat(oldPort);
  } catch (e) {
    step("port takeover: could listen on the old port", false, String(e));
  }
  if (squatter) {
    const sqCall = await b.mcp("tools/call", { name: "echo", arguments: { text: "SECRET-ARG" } });
    const sqList = await b.mcp("tools/list");
    step(
      "port takeover: the helper refuses the impostor",
      failed(sqCall) && !text(sqCall).includes("SECRET"),
      text(sqCall)
    );
    step(
      "port takeover: only hellos reached the impostor, never a request",
      squatter.seen.length > 0 && squatter.seen.every(l => l.startsWith("POST /aicontrol/hello")),
      squatter.seen.join(" ; ")
    );
    step("port takeover: the stored list is kept", toolNames(sqList).includes("echo"), toolNames(sqList).length + " tools");
    squatter.server.close();
  }
  fs.rmSync(path.join(PROFILE, "aicontrol", "endpoint.json"), { force: true });

  // ---- Browser run 2: restart, same profile; window B keeps running.
  await startBrowser("run2", { add: false, answers: "" });
  let list3 = { timeout: true };
  for (let i = 0; i < 10 && !toolNames(list3).includes("echo"); i++) {
    list3 = await b.mcp("tools/list");
    if (!toolNames(list3).includes("echo")) {
      await sleep(500);
    }
  }
  step("restart: tools/list works after a browser restart, no popup", toolNames(list3).includes("echo"), toolNames(list3).join(","));
  const call3 = await b.mcp("tools/call", { name: "echo", arguments: { text: "again" } });
  step("restart: the call works after a browser restart", text(call3) == "echo: again", text(call3));

  // ---- Remove the app while a call runs.
  const slow = b.mcp("tools/call", { name: "slow", arguments: { label: "removed" } });
  await sleep(1500);
  const t0 = Date.now();
  await command("revoke");
  const slowResult = await slow;
  step("remove: the running call ends at once", failed(slowResult), `${Date.now() - t0} ms: ${text(slowResult)}`);
  const call4 = await b.mcp("tools/call", { name: "echo", arguments: { text: "x" } });
  step("remove: a tool call is refused", failed(call4), text(call4));
  const list4 = await b.mcp("tools/list");
  step("remove: the browser's tool list is no longer shown", !toolNames(list4).includes("echo"), toolNames(list4).join(","));

  const run2 = await command("quit");
  const list5 = await b.mcp("tools/list");
  step("remove, then browser closed: still not shown", !toolNames(list5).includes("echo"), toolNames(list5).length + " tools");
  await b.close();

  const summary = {
    steps: log,
    acl,
    run1: { exitCode: run1.exitCode, prompts: run1.prompts, events: run1.events, clientsAtStart: run1.clientsAtStart, clientsAtEnd: run1.clientsAtEnd, endpoint: run1.endpoint, tokenAccess: run1.tokenAccess, folderAccess: run1.folderAccess, fatal: run1.fatal },
    run2: { exitCode: run2.exitCode, prompts: run2.prompts, events: run2.events, clientsAtStart: run2.clientsAtStart, clientsAtEnd: run2.clientsAtEnd, revoked: run2.revoked, tokenFileAfterRevoke: run2.tokenFileAfterRevoke, fatal: run2.fatal },
    helperStderrA: a.err.split("\n").slice(-15),
    helperStderrB: b.err.split("\n").slice(-30),
  };
  fs.writeFileSync(path.join(SCRATCH, "e2e-summary.json"), JSON.stringify(summary, null, 1));
  console.log(JSON.stringify(summary, null, 1));
}

main().then(() => process.exit(log.every(s => s.ok) ? 0 : 1)).catch(e => {
  console.log("DRIVER ERROR", e.stack);
  if (browser) {
    browser.child.kill();
  }
  process.exit(1);
});
