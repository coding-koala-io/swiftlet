// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at http://mozilla.org/MPL/2.0/.
// Tests for "one page, two views" over the real helper. Run after pack.py
// (with the change: all pass) and after pack.py --without (src-ai only:
// they fail). Exit code = number of failures.
import { BASE, Helper, PORT, hits, personSteps, startBrowser, startServer } from "./lib.mjs";

const L = `http://127.0.0.1:${PORT}`;
const results = [];
const check = (name, ok, detail = "") => {
  results.push({ name, ok });
  console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail ? ` -- ${detail}` : ""}`);
};
const jp = text => { try { return JSON.parse(text); } catch (e) { return null; } };
const refOf = (text, re) => text.split("\n").filter(l => re.test(l)).map(l => /\[(e\d+)\]/.exec(l)?.[1]).find(Boolean);

const server = await startServer();
const b = await startBrowser("test");
const h = new Helper(b.profile);
try {
  const list = await h.rpc("tools/list", {});
  const names = (list.result?.tools ?? []).map(t => t.name);
  check("tools page_view and read_pages are offered", names.includes("page_view") && names.includes("read_pages"), names.join(","));

  const open = await h.call("tab_open", { url: `${L}/form.html` });
  const tab = /tab=(t\d+)/.exec(open.text)?.[1];
  const v1 = await h.call("page_view", { tab });
  check("view is Markdown with headings", /^# Order a sample$/m.test(v1.text) && /^## Search the catalogue$/m.test(v1.text), v1.text.slice(0, 200));
  check("main content: navigation and footer links left out", !/Privacy|About/.test(v1.text) && /navigation links left out/.test(v1.text));
  check("label text not repeated next to its control", (v1.text.match(/Full name/g) ?? []).length == 1);
  const all = await h.call("page_view", { tab, scope: "all" });
  check("scope=all keeps the navigation links", /\[Privacy\]\(\/privacy\)\[e\d+\]/.test(all.text));
  const v2 = await h.call("page_view", { tab });
  check("unchanged elements keep their references", refOf(v1.text, /textbox "Full name"/) == refOf(v2.text, /textbox "Full name"/));
  const name = refOf(v2.text, /textbox "Full name"/);
  const typed = await h.call("type", { tab, ref: name, text: "Ada" });
  check("type works with a page_view reference", !typed.isError, typed.text.slice(0, 120));
  const ch = await h.call("page_view", { tab, changes: true });
  check("changes: only the changed line comes back", /value="Ada"/.test(ch.text) && !/Order a sample/.test(ch.text), ch.text.split("\n").slice(-4).join(" | "));
  const sec = await h.call("page_view", { tab, section: "Search the catalogue" });
  check("section: one heading's part", /searchbox/.test(sec.text) && !/Full name/.test(sec.text));
  const fnd = await h.call("page_view", { tab, find: "Colour" });
  check("find: lines with the word", /combobox "Colour"/.test(fnd.text) && !/Search the catalogue/.test(fnd.text));
  const sel = await h.call("select", { tab, ref: refOf(v2.text, /combobox "Colour"/), option: "Blue" });
  const send = await h.call("click", { tab, ref: refOf(v2.text, /button "Send request"/) });
  const done = await h.call("page_view", { tab });
  check("select and click with page_view references send the form", !sel.isError && !send.isError && /ORD-4711/.test(done.text), done.text.slice(-200));
  const human = await h.call("rig_aiview", { tab });
  check("about:aiview shows the person the same view", /Request received/.test(human.text) && /ORD-4711/.test(human.text) && /\[e\d+\]/.test(human.text) === /\[e\d+\]/.test(done.text), human.text.slice(0, 160));
  await h.call("tab_close", { tab });

  const small = await h.call("read_pages", { urls: [`${L}/slow-page`], via: "fast", max_tokens: 200 });
  check("max_tokens: a part stays under the limit and says there is more", /part 1\/[2-9]/.test(small.text) && small.text.length < 200 * 4 + 600, `${small.text.length} chars`);

  const md = await h.call("read_pages", { urls: [`${L}/md-page`] });
  check("native Markdown is used when the address offers it", /via=native-markdown/.test(md.text) && /came as Markdown/.test(md.text));
  const html = await h.call("read_pages", { urls: [`${L}/md-page`], via: "fast" });
  check("fallback to the live page", /came as HTML/.test(html.text));

  const before = { ...hits };
  const fast = await h.call("read_pages", { urls: [`${L}/img-page`], via: "fast" });
  const got = p => (hits[p] ?? 0) - (before[p] ?? 0);
  check("fast mode: no images, fonts, media or other sites' frames loaded", /Words about pictures/.test(fast.text) && got("/pic1.png") + got("/font.woff2") + got("/clip.mp4") + got("/frame") == 0,
    JSON.stringify({ pic: got("/pic1.png"), font: got("/font.woff2"), video: got("/clip.mp4"), frame: got("/frame") }));
  const before2 = { ...hits };
  await h.call("read_pages", { urls: [`${L}/img-page`], via: "tab" });
  check("the normal tab does load the images (the check above is real)", (hits["/pic1.png"] ?? 0) - (before2["/pic1.png"] ?? 0) > 0);

  const slow = await h.call("read_pages", { urls: [`${L}/slow-page`], via: "fast" });
  check("fast mode answers when the text is there, before the page finishes", /main text is here early/.test(slow.text) && slow.ms < 3000, `${Math.round(slow.ms)} ms`);

  const many = await h.call("read_pages", { urls: [`${L}/md-page`, `${L}/img-page`, `${L}/slow-page`, `${L}/form.html`], via: "fast", max_tokens: 200 });
  const manyStats = jp((await h.call("rig_last")).text) ?? [];
  check("several addresses: a reading tab is reused for the next address", manyStats.some(x => x.timing?.reused === true), JSON.stringify(manyStats.map(x => x.timing?.reused)));
  await new Promise(r => setTimeout(r, 800));
  const tabsLeft = await h.call("tabs_list");
  check("several addresses in one call, tabs closed after", (many.text.match(/^page \d:/gm) ?? []).length == 4 && !/127\.0\.0\.1/.test(tabsLeft.text), tabsLeft.text.slice(0, 120));

  // Round 2: pages built by script, list pages, long pages, sleeping tabs, the button.
  const jsRead = await h.call("read_pages", { urls: [`${L}/js-page`], via: "fast" });
  check("read_pages waits for text a script builds after a fetch", /JSFACT-913/.test(jsRead.text), jsRead.text.slice(0, 160));
  const jsOpen = await h.call("tab_open", { url: `${L}/js-page` });
  const jsTab = /tab=(t\d+)/.exec(jsOpen.text)?.[1];
  const jsView = await h.call("page_view", { tab: jsTab });
  check("page_view right after tab_open waits for text a script builds", /JSFACT-913/.test(jsView.text), jsView.text.slice(0, 160));
  await h.call("tab_close", { tab: jsTab });
  const t0 = Date.now();
  const tick = await h.call("read_pages", { urls: [`${L}/js-forever`], via: "fast" });
  check("a page that never stops changing: answer within about 5 s, saying so", /still changing/.test(tick.text) && /Steady words/.test(tick.text) && Date.now() - t0 < 8000, `${Date.now() - t0} ms`);
  const pOpen = await h.call("tab_open", { url: `${L}/portal` });
  const pTab = /tab=(t\d+)/.exec(pOpen.text)?.[1];
  const portal = await h.call("page_view", { tab: pTab });
  check("list or portal page: whole page in short form, navigation joined", /short form/.test(portal.text) && /\[NAVFACT Sport\]\[e\d+\] · \[Weather\]/.test(portal.text) && /Story number 3 headline/.test(portal.text), portal.text.slice(0, 300));
  const fmain = await h.call("page_view", { tab: pOpen && pTab, scope: "main" });
  check("scope=main still leaves the navigation out", !/NAVFACT/.test(fmain.text));
  await h.call("tab_close", { tab: pTab });
  const lOpen = await h.call("tab_open", { url: `${L}/long` });
  const lTab = /tab=(t\d+)/.exec(lOpen.text)?.[1];
  const l1 = await h.call("page_view", { tab: lTab, max_tokens: 500 });
  const st = jp((await h.call("rig_viewstats")).text);
  check("long page: only the part asked for is read, and more is offered", st?.cutEarly === true && /more: page=2/.test(l1.text) && !/LASTPARA/.test(l1.text), JSON.stringify(st));
  const lf = await h.call("page_view", { tab: lTab, find: "LASTPARA" });
  check("find still searches the whole page", /LASTPARA-77/.test(lf.text));
  // Sleeping tab: its saved text, without waking it.
  const other = await h.call("tab_open", { url: `${L}/table-page` });
  const otherTab = /tab=(t\d+)/.exec(other.text)?.[1];
  const slept = jp((await h.call("rig_discard", { tab: lTab })).text);
  const asleep = await h.call("page_view", { tab: lTab, find: "Paragraph 3 " });
  const still = jp((await h.call("rig_pending", { tab: lTab })).text);
  check("sleeping tab: saved text with its age, tab not woken", slept?.pending && still?.pending && /saved text of view v\d+, \d+ s old/.test(asleep.text) && /Paragraph 3 of/.test(asleep.text), asleep.text.slice(0, 240));
  await h.call("tab_close", { tab: lTab });
  await h.call("tab_close", { tab: otherTab });
  // The person's view, from the AI control menu.
  const pv = jp(await personSteps(h, "rig_person_view", { url: `${L}/portal`, ...(process.env.SHOT ? { shot: process.env.SHOT } : {}) }));
  const say = JSON.stringify(pv);
  check("AI menu: How AI sees this page is there, and off where there is no web page", pv?.buttons?.["view-page"]?.label == "How AI sees this page" && pv.buttons["view-page"].off === false && pv.elsewhere?.["view-page"]?.off === true, say.slice(0, 600));
  check("AI menu: it shows the page's text and closes the menu", /^about:aiview\?view=/.test(pv?.viewURL) && pv?.menuClosed && pv?.title == "How AI sees this page" && /Story number 3 headline/.test(pv?.text), say.slice(0, 900));
  check("the view says what the AI gets (words, links)", /not a picture: [\d,]+ words, [\d,]+ links?/.test(pv?.facts ?? ""), pv?.facts);
  check("the view without JavaScript is asked from the site", /^AI search sites read the page without running its scripts/.test(pv?.searchFacts ?? "") && /They get/.test(pv?.searchFacts ?? "") && /\S/.test(pv?.searchText ?? ""), pv?.searchFacts);
  // change pagetidy
  check("plain names: Apps on this computer, AI search sites; no token count", pv?.labels?.join() == "Apps on this computer,AI search sites" && !/token/i.test((pv?.facts ?? "") + (pv?.searchFacts ?? "")), say.slice(0, 600));
  check("the right title from the start, nothing appears and disappears while it loads", pv?.load?.titles?.join() == "How AI sees this page" && pv.load.flashes.length == 0 && pv.load.moves.length == 0, JSON.stringify(pv?.load));
  check("page language, main area and the shared page look", Array.isArray(pv?.style) && pv.style.length == 0, JSON.stringify(pv?.style));
  check("after a reload the view is there again", pv?.reloaded === true, say.slice(-600));
  check("a view no longer kept is made again while a tab shows the page", pv?.remade === true, say.slice(-600));
  check("a view no longer kept, page not open: normal text, a way back, no error text", /no longer kept/.test(pv?.notKept?.state ?? "") && pv.notKept.stateTag == "p" && !/monospace/.test(pv.notKept.font) && !pv.notKept.view && !pv.notKept.person && pv.notKept.back && !/Error|error:|undefined/.test(pv.notKept.state), JSON.stringify(pv?.notKept));
  check("Back to the page goes back", pv?.back == `${L}/portal`, pv?.back);
  check("AI menu: AI settings opens the settings page", pv?.manage == "about:ai-control", pv?.manage);
  check("the old address bar button and main menu item are gone", pv?.oldPlaces?.length === 0, say.slice(-200));
  // Tool descriptions: the cheap tool for reading is named in both.
  const tl = (list.result?.tools ?? []);
  const desc = n => tl.find(t => t.name == n)?.description ?? "";
  check("descriptions: read_pages for reading, page_view for acting", /read_pages/.test(desc("page_view")) && /page_view/.test(desc("read_pages")) && /tab_open/.test(desc("read_pages")));
} finally {
  await h.close();
  console.log("browser exit", await b.stop());
  server.close();
}
const failed = results.filter(r => !r.ok).length;
console.log(`${results.length - failed} passed, ${failed} failed`);
process.exit(failed);
