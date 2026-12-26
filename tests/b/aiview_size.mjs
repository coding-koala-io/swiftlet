// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at http://mozilla.org/MPL/2.0/.
// Budget: size of the AI view's answers on saved local pages (tests (b)).
//   node aiview_size.mjs FIREFOX_DIR OUT.json      (FIREFOX_DIR unused: the page copy
//   FFP_PAGE_FIREFOX is the browser under test with the test loader; runner.py makes it)
// For each local page of the page rig: characters of page_view (main content) and of
// read_pages (same pages in one call). Smaller with the same facts = cheaper for the AI.
// The facts are checked too: a page whose fact is missing counts as a failure metric.
import fs from "node:fs";
import { Helper, PORT, startBrowser, startServer } from "../a/ai/page/lib.mjs";

const out = process.argv[3];
const L = `http://127.0.0.1:${PORT}`;
const PAGES = [
  ["/form.html", /Order a sample/],
  ["/table-page", /\$7\.25/],
  ["/portal", /Story number 39 headline/],
  ["/long", /LASTPARA-77/],
  ["/js-page", /JSFACT-913/],
];
// The long page is cut on purpose (only the part asked for is read, "more: page=2" offered;
// a.ai.pageview checks that), so its last paragraph is never in the first part: counting it as
// missing made the rule "0 facts missing" fail on our build every time (25 Dec 2026). Its fact
// counts as present when the answer offers the next part, and a search of the whole page
// (find) must still return it; a failed search counts as a missing fact.
const CUT = "/long";
const has = (p, fact, text) => fact.test(text) || (p == CUT && /more: page=\d/.test(text));
const metrics = {};
const detail = {};
const server = await startServer();
const b = await startBrowser("budget");
const h = new Helper(b.profile);
let missing = 0;
try {
  let total = 0;
  const tabs = [];
  for (const [p, fact] of PAGES) {
    const open = await h.call("tab_open", { url: `${L}${p}` });
    const tab = /tab=(t\d+)/.exec(open.text)?.[1];
    tabs.push(tab);
    const v = await h.call("page_view", { tab });
    const n = v.text.length;
    total += n;
    detail[p] = { chars: n, fact: has(p, fact, v.text) };
    if (!has(p, fact, v.text)) missing++;
    if (p == CUT) {
      const f = await h.call("page_view", { tab, find: "LASTPARA" });
      detail[p].found = fact.test(f.text);
      if (!detail[p].found) missing++;
    }
  }
  metrics["aiview.page_view_chars"] = total;
  const rp = await h.call("read_pages", { urls: PAGES.map(([p]) => `${L}${p}`) });
  metrics["aiview.read_pages_chars"] = rp.text.length;
  // read_pages answers every page in one text; the cut page's part is offered with "more"
  missing += PAGES.filter(([p, fact]) => !(fact.test(rp.text) || (p == CUT && new RegExp(`page ${PAGES.findIndex(([q]) => q == CUT) + 1}: [^\\n]*more: page=\\d`).test(rp.text)))).length;
  metrics["aiview.facts_missing"] = missing;
} catch (e) {
  detail.error = String(e);
} finally {
  await h.close();
  await b.stop();
  server.close();
}
fs.writeFileSync(out, JSON.stringify({ time: new Date().toISOString(), metrics, detail }, null, 1));
console.log(JSON.stringify(metrics));
process.exit(0);
