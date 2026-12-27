// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at http://mozilla.org/MPL/2.0/.
// The AI cannot open or press about:import (change import), over the real helper: the person's
// own tab shows about:import (start page); the AI tries to open it, to go there, to follow a
// page's link to it, and to reach the person's tab. Exit code = number of failures.
import http from "node:http";
import { Helper, PORT, startBrowser } from "../ai/page/lib.mjs";

let bad = 0;
const check = (name, ok, detail = "") => {
  bad += !ok;
  console.log(`${ok ? "PASS" : "FAIL"} ${name}${ok || !detail ? "" : ` -- ${String(detail).slice(0, 700)}`}`);
};
const L = `http://127.0.0.1:${PORT}`;
const server = http.createServer((q, r) => {
  r.writeHead(200, { "content-type": "text/html; charset=utf-8" });
  r.end(`<!doctype html><html lang=en><title>Links</title><main><h1>Links</h1><p><a id=go href="about:import">Copy from Firefox</a></p></main></html>`);
});
await new Promise(r => server.listen(PORT, "127.0.0.1", r));
const b = await startBrowser("import", ['user_pref("browser.startup.page", 1);', 'user_pref("browser.startup.homepage", "about:import");']);
const h = new Helper(b.profile);
try {
  const open = await h.call("tab_open", { url: "about:import" });
  check("the AI cannot open about:import in a tab", open.isError && !/tab=t\d+/.test(open.text), open.text);

  const tab = /tab=(t\d+)/.exec((await h.call("tab_open", { url: `${L}/links` })).text)?.[1];
  await h.call("wait_for", { tab, text: "Copy from Firefox" });
  const nav = await h.call("navigate", { tab, url: "about:import" });
  check("the AI cannot go to about:import", nav.isError, nav.text);

  const snap = (await h.call("snapshot", { tab })).text;
  const id = /\[(e\d+)\][^\n]*Copy from Firefox/.exec(snap)?.[1];
  check("(the link is in the AI's snapshot)", !!id, snap);
  const click = await h.call("click", { tab, ref: id ?? "e1" });
  await new Promise(r => setTimeout(r, 1500));
  const after = await h.call("page_view", { tab });
  check("a click on a page's link to about:import leaves the AI's tab on the page", /Links/.test(after.text) && !/Copy everything from Firefox/.test(after.text), `${click.text} || ${after.text}`);

  const list = await h.call("tabs_list", {});
  check("the person's about:import tab is not among the AI's tabs", !/about:import|Copy everything from Firefox/.test(list.text), list.text);
  const mine = new Set([...list.text.matchAll(/\bt\d+\b/g)].map(m => m[0]));
  let reached = [];
  for (let n = 0; n < 12; n++) {
    const t = `t${n}`;
    if (mine.has(t)) {
      continue;
    }
    for (const [tool, args] of [["page_view", { tab: t }], ["click", { tab: t, ref: "e1" }], ["screenshot", { tab: t }]]) {
      const r = await h.call(tool, args);
      if (!r.isError || /Copy everything from Firefox|Passwords, bookmarks/.test(r.text)) {
        reached.push(`${tool} ${t}: ${r.text.slice(0, 120)}`);
      }
    }
  }
  check("the AI cannot read, press or see a tab that is not its own", reached.length == 0, reached.join(" | "));
} catch (e) {
  check("the test ran to its end", false, e.stack);
} finally {
  await h.close?.();
  await b.stop();
  server.closeAllConnections();
  server.close();
}
console.log(`${bad} failed`);
process.exit(bad);
