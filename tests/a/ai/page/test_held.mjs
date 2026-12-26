// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at http://mozilla.org/MPL/2.0/.
// Text an undrawn AI tab holds back (aigaps). AI tabs and reading tabs are
// not drawn; some pages show parts only once drawn: see-through content
// shown in the first animation frame, many small fade-ins, placeholders
// filled once visible. An ordinary page must not be drawn for nothing.
// Exit code = number of failures.
import { Helper, PORT, sleep, startBrowser, startServer } from "./lib.mjs";
const L = `http://127.0.0.1:${PORT}`;
const results = [];
const check = (name, ok, detail = "") => {
  results.push({ name, ok });
  console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail ? ` -- ${String(detail).replace(/\s+/g, " ").slice(0, 300)}` : ""}`);
};
const server = await startServer();
const b = await startBrowser("held");
const h = new Helper(b.profile);
const view = async (path, args = {}) => {
  const open = await h.call("tab_open", { url: `${L}${path}` });
  const tab = /tab=(t\d+)/.exec(open.text)?.[1];
  const v = await h.call("page_view", { tab, ...args });
  return { tab, v: v.text };
};
try {
  // 1. See-through content shown in the first frame.
  let { tab, v } = await view("/held-fade");
  check("page_view: content at opacity 0 until the first frame", /HELDFACT-711/.test(v), v.slice(-300));
  await h.call("tab_close", { tab });
  let r = await h.call("read_pages", { urls: [`${L}/held-fade`], via: "fast" });
  check("read_pages: content at opacity 0 until the first frame", /HELDFACT-711/.test(r.text), r.text.slice(-300));

  // 2. Many small fade-ins next to text already shown.
  ({ tab, v } = await view("/held-cells"));
  check("page_view: many small parts fading in", /CELLFACT-409/.test(v), v.slice(0, 300));
  await h.call("tab_close", { tab });
  r = await h.call("read_pages", { urls: [`${L}/held-cells`], via: "fast" });
  check("read_pages: many small parts fading in", /CELLFACT-409/.test(r.text), r.text.slice(0, 300));

  // 3. Placeholders filled once the page is drawn: the first view says so,
  // a view a moment later has the products.
  ({ tab, v } = await view("/held-skeleton"));
  check("page_view: placeholders are reported", /placeholders/.test(v), v.slice(0, 400));
  await sleep(1500);
  const v2 = (await h.call("page_view", { tab })).text;
  check("page_view 1.5 s later: placeholders filled in", /SKELFACT-505/.test(v2), v2.slice(-300));
  await h.call("tab_close", { tab });

  // 4. An ordinary page is not drawn and gets no note.
  ({ tab, v } = await view("/held-plain"));
  const st = JSON.parse((await h.call("rig_state", { tab })).text);
  check("ordinary page: not drawn, no note, its text", !st.docShellIsActive && !/placeholders|still changing/.test(v) && /Plain paragraph 13/.test(v), JSON.stringify(st) + " " + v.slice(0, 200));
  const stats = JSON.parse((await h.call("rig_viewstats")).text);
  check("ordinary page: the wait did not draw it", !(stats.drawn >= 0), JSON.stringify(stats));
  await h.call("tab_close", { tab });
} finally {
  await h.close();
  console.log("browser exit", await b.stop());
  server.close();
}
const failed = results.filter(r => !r.ok).length;
console.log(`${results.length - failed} passed, ${failed} failed`);
process.exit(failed);
