// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at http://mozilla.org/MPL/2.0/.
// The AI's tabs are in the background, where CSS animations do not run.
// A page whose text fades in (opacity 0 until an animation runs) must still
// give the AI its text. Exit code = number of failures.
import { Helper, PORT, startBrowser, startServer } from "./lib.mjs";
const L = `http://127.0.0.1:${PORT}`;
const results = [];
const check = (name, ok, detail = "") => {
  results.push({ name, ok });
  console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail ? ` -- ${detail}` : ""}`);
};
const server = await startServer();
const b = await startBrowser("fade");
const h = new Helper(b.profile);
try {
  const open = await h.call("tab_open", { url: `${L}/fade-page` });
  const tab = /tab=(t\d+)/.exec(open.text)?.[1];
  const v = await h.call("page_view", { tab });
  check("page_view right after tab_open: text that fades in", /FADEFACT-307/.test(v.text), v.text.replace(/\s+/g, " ").slice(0, 300));
  await h.call("tab_close", { tab });
  const r = await h.call("read_pages", { urls: [`${L}/fade-page`], via: "fast" });
  check("read_pages: text that fades in", /FADEFACT-307/.test(r.text), r.text.replace(/\s+/g, " ").slice(0, 300));
  const t = await h.call("read_pages", { urls: [`${L}/fade-page`], via: "tab" });
  check("read_pages via=tab: text that fades in", /FADEFACT-307/.test(t.text), t.text.replace(/\s+/g, " ").slice(0, 300));
} finally {
  await h.close();
  console.log("browser exit", await b.stop());
  server.close();
}
const failed = results.filter(r => !r.ok).length;
console.log(`${results.length - failed} passed, ${failed} failed`);
process.exit(failed);
