// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at http://mozilla.org/MPL/2.0/.
// about:ai-control end to end with the real helper. Starts the ai-setup test
// browser (normal mode, new temporary profile), which turns AI control on and
// connects a stand-in app through the page (runner.js modeSetupE2E). Then
// runs the copied setup exactly as an AI app would (program + arguments from
// the copied block), talks MCP over stdio, and checks approval, a call, the
// activity list, removal and the refused call after it.
// Never reads or prints the key. Stops only the processes it started.
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const SCRATCH = path.join(process.env.FFP_WORK, "tests", "run");
const PROFILE = path.join(SCRATCH, "profile-e2e-setup");
const OUT = path.join(SCRATCH, "result-e2e-setup.json");
const FIREFOX = process.env.FFP_RIG_FIREFOX + (process.platform != "win32" ? "/firefox" : fs.existsSync(process.env.FFP_RIG_FIREFOX + "/swiftlet.exe") ? "/swiftlet.exe" : "/firefox.exe");
// The helper reads profiles.ini under APPDATA; give it an empty folder so it
// never opens the computer's real one.
const FAKE_APPDATA = path.join(SCRATCH, "empty-appdata");
const MODERN = "2026-07-28";

const steps = [];
const step = (name, ok, detail = "") => {
  steps.push({ name, ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail ? " -- " + String(detail).slice(0, 300) : ""}`);
};
const sleep = ms => new Promise(r => setTimeout(r, ms));

if (os.freemem() / 2 ** 30 < Number(process.env.FFP_MIN_FREE_GB || 8)) {
  throw new Error("less than 8 GB free");
}
fs.rmSync(PROFILE, { recursive: true, force: true });
fs.mkdirSync(PROFILE, { recursive: true });
fs.mkdirSync(FAKE_APPDATA, { recursive: true });
fs.writeFileSync(
  path.join(PROFILE, "user.js"),
  [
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
  ].join("\n") + "\n"
);
for (const f of [OUT, `${OUT}.port`, `${OUT}.cmd`, `${OUT}.ack`, `${OUT}.setup`]) {
  fs.rmSync(f, { force: true });
}

const logFile = fs.openSync(path.join(SCRATCH, "log-e2e-setup.txt"), "w");
const browser = spawn(FIREFOX, ["-no-remote", "-wait-for-browser", "-profile", PROFILE, ...(process.env.NEXT_HEADLESS ? ["-headless"] : [])], {
  env: {
    ...process.env,
    AICONTROL_RIG_MODE: "setupe2e",
    AICONTROL_RIG_OUT: OUT,
    AICONTROL_SHOTS: path.join(process.env.FFP_WORK, "tests", "run", "shots-setup"),
    MOZ_CRASHREPORTER_DISABLE: "1",
  },
  stdio: ["ignore", logFile, logFile],
});
try {
  os.setPriority(browser.pid, os.constants.priority.PRIORITY_BELOW_NORMAL);
} catch (e) {}
const browserExit = new Promise(r => browser.on("exit", r));

async function command(cmd) {
  fs.rmSync(`${OUT}.ack`, { force: true });
  fs.writeFileSync(`${OUT}.cmd`, cmd);
  if (cmd == "quit") {
    const code = await Promise.race([browserExit, sleep(30000).then(() => "timeout")]);
    if (code == "timeout") {
      browser.kill(); // only our own child
    }
    return code;
  }
  for (let i = 0; i < 300 && !fs.existsSync(`${OUT}.ack`); i++) {
    await sleep(100);
  }
}

let helper = null;
let refusedByHelper = false;
try {
  for (let i = 0; i < 900 && !fs.existsSync(`${OUT}.setup`); i++) {
    await sleep(100);
  }
  const copied = fs.readFileSync(`${OUT}.setup`, "utf8");
  const server = JSON.parse(copied).mcpServers["swiftlet"];
  step("the page gave a settings block for the stand-in app", !!server?.command, JSON.stringify(server));
  // ai-base has no space in its folder (the ai-setup copy, "fire fox", checks that case).
  step("the helper path is beside firefox.exe",
    server.command == path.join(path.dirname(FIREFOX), process.platform == "win32" ? "swiftlet-agent.exe" : "swiftlet-agent"),
    server.command);

  // Start it exactly as the AI app would: that program, those arguments.
  helper = spawn(server.command, server.args, {
    stdio: ["pipe", "pipe", "pipe"],
    env: { ...process.env, APPDATA: FAKE_APPDATA },
  });
  const pending = new Map();
  let buffer = "";
  let stderr = "";
  helper.stdout.on("data", d => {
    buffer += d;
    let nl;
    while ((nl = buffer.indexOf("\n")) >= 0) {
      const line = buffer.slice(0, nl);
      buffer = buffer.slice(nl + 1);
      const msg = JSON.parse(line);
      pending.get(msg.id)?.(msg);
      pending.delete(msg.id);
    }
  });
  helper.stderr.on("data", d => (stderr += d));
  let nextId = 1;
  const mcp = (method, params = {}) => {
    const id = nextId++;
    return new Promise(resolve => {
      pending.set(id, resolve);
      helper.stdin.write(JSON.stringify({
        jsonrpc: "2.0", id, method,
        params: { ...params, _meta: {
          "io.modelcontextprotocol/protocolVersion": MODERN,
          "io.modelcontextprotocol/clientInfo": { name: "Stand-in app", version: "1" },
          "io.modelcontextprotocol/clientCapabilities": {},
        } },
      }) + "\n");
      setTimeout(() => pending.has(id) && (pending.delete(id), resolve({ timeout: true })), 90000);
    });
  };
  const text = r => r?.result?.content?.map(c => c.text).join("\n") ?? r?.error?.message ?? JSON.stringify(r).slice(0, 200);
  const failed = r => r?.result?.isError === true || !!r?.error;

  const list = await mcp("tools/list");
  const names = (list.result?.tools ?? []).map(t => t.name);
  step("approval asked and given: the browser's tools are listed", names.includes("tabs_list"), names.join(","));

  const call = await mcp("tools/call", { name: "tabs_list", arguments: {} });
  step("a call works after approval", !failed(call), text(call));

  await command("check");
  await command("remove");
  const after = await mcp("tools/call", { name: "tabs_list", arguments: {} });
  step("after Remove the next call is refused", failed(after), text(after));
  const listAfter = await mcp("tools/list");
  // The helper answers tools/list from its built-in copy when it cannot
  // reach the browser for this app; only the calls matter.
  console.log("INFO tools/list after Remove:", failed(listAfter) ? text(listAfter) : `${(listAfter.result?.tools ?? []).length} built-in tools`);
  refusedByHelper = /not set up/i.test(text(after));
  await command("check2");
  helper.stdin.end();
  await Promise.race([new Promise(r => helper.on("exit", r)), sleep(8000)]);
  if (helper.exitCode === null) {
    helper.kill(); // only our own child
  }
  helper = null;
} catch (e) {
  step("driver", false, e.stack);
} finally {
  if (helper) {
    helper.kill();
  }
}
const code = await command("quit");
const result = JSON.parse(fs.readFileSync(OUT, "utf8"));
console.log(`browser exit=${code} (0x${(Number(code) >>> 0).toString(16).padStart(8, "0")})`);
step("AI control was off before the switch", result.runningBeforeOn === false, String(result.runningBeforeOn));
step("the switch turned AI control on (pref and page)", result.prefAfterSwitch === true && result.pageSaysOn == "on");
step("Copy copied exactly the shown text", result.copiedEqualsShown === true);
step("the key is not in the copied text or on the page", result.tokenInCopiedText === false && result.tokenOnPage === false);
step("the approval question appeared once", result.prompts?.length == 1, JSON.stringify(result.prompts));
// The page refreshes app states once a second, so the first reading, taken the
// instant the question appears, may still be the stored setting; the second is
// taken once the page shows the question (waited for, at most 5 s, while the
// question is still waiting).
step("the page showed 'waiting for your answer' meanwhile",
  [result.prompts?.[0]?.pageState, result.prompts?.[0]?.pageStateAfterShot].includes("asking"),
  `${result.prompts?.[0]?.pageState} then ${result.prompts?.[0]?.pageStateAfterShot} after ${result.prompts?.[0]?.askingSeenAfterMs} ms`);
// One app in the list: no App column; the action in plain words.
step("the call is in the activity list", result.activityRow?.includes("Looked at its tabs") && !result.activityRow?.includes("Stand-in app"), JSON.stringify(result.activityRow));
step("the app shows a last-use time and 'allowed'", /Last used/.test(result.lastUsed ?? "") && result.stateAfterApproval == "allowed", `${result.lastUsed} / ${result.stateAfterApproval}`);
step("Remove deleted the key file", result.tokenFileAfterRemove === false);
step(
  "the refused call is logged, or the helper refused it before sending (key file gone)",
  refusedByHelper || (result.activityAfterRemove ?? []).some(r => /Refused/.test(r)),
  `${refusedByHelper ? "refused by the helper" : ""} ${JSON.stringify(result.activityAfterRemove)}`
);
step("browser exited cleanly", code === 0, String(code));
if (result.fatal) {
  step("runner", false, result.fatal);
}
fs.writeFileSync(path.join(SCRATCH, "e2e-setup-steps.json"), JSON.stringify({ steps, result }, null, 1));
const bad = steps.filter(s => !s.ok).length;
console.log(`${steps.length - bad} passed, ${bad} failed`);
process.exit(bad ? 1 : 0);
