/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */
// Chrome-side checks of change "chromeflat" (run by test_chromeflat.py as the body of an
// async function; SITE is the local test page's address). Returns the facts per surface;
// the Python side judges them.
const $ = id => document.getElementById(id);
const sleep = t => new Promise(r => setTimeout(r, t));
const until = async (test, ms = 5000) => { const end = Date.now() + ms; while (!test() && Date.now() < end) await sleep(50); return test(); };
const parentOf = e => e.assignedSlot ?? e.parentElement ?? e.getRootNode()?.host ?? null;
const shown = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility != "hidden"; };
const label = e => (e.getAttribute?.("label") || e.id || e.className || e.localName).toString().slice(0, 50);
const px = v => parseFloat(v) || 0;

function rgba(s) {
  let m = s.match(/rgba?\(([^)]+)\)/);
  if (m) { const p = m[1].split(/[ ,/]+/).filter(Boolean).map(Number); return [p[0], p[1], p[2], p[3] ?? 1]; }
  m = s.match(/color\(srgb ([^)]+)\)/);
  if (m) { const p = m[1].split(/[ /]+/).filter(Boolean).map(Number); return [p[0] * 255, p[1] * 255, p[2] * 255, p[3] ?? 1]; }
  return [0, 0, 0, 0];
}
const over = (top, under) => { const a = top[3]; return [0, 1, 2].map(i => top[i] * a + under[i] * (1 - a)).concat(1); };
function background(e, dark) {
  const layers = [];
  for (let n = e; n; n = parentOf(n)) {
    if (n.nodeType != 1) continue;
    const c = rgba(getComputedStyle(n).backgroundColor);
    if (c[3] > 0) layers.push(c);
    if (c[3] >= 1) break;
  }
  let bg = dark ? [28, 27, 34, 1] : [255, 255, 255, 1];
  for (const l of layers.reverse()) bg = over(l, bg);
  return bg;
}
const lum = c => { const f = v => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }; return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]); };
const contrast = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };

// Site pictures (favicons, search engine icons) are the sites' own and keep their shape and colours.
const SITEPIC = /^(https?:|data:|page-icon:|cached-favicon:|moz-remote-image:|blob:)/;
const urls = s => [...(s || "").matchAll(/url\("?([^")]+)"?\)/g)].map(m => m[1]);
const pictures = new Map();
async function pictureColours(u) {
  if (!pictures.has(u)) {
    pictures.set(u, (async () => {
      if (!/\.svg(#.*)?$/.test(u)) return ["not a drawing"];
      try {
        const text = await (await fetch(u.replace(/#.*/, ""))).text();
        const found = new Set();
        for (const m of text.matchAll(/(?:fill|stroke|stop-color|color)\s*[:=]\s*"?\s*([^";)\s>]+)/g)) {
          const v = m[1].toLowerCase();
          if (!/^(none|context-fill|context-stroke|currentcolor|transparent|inherit)$/.test(v) && !v.startsWith("url(")) found.add(v);
        }
        return [...found];
      } catch (e) { return ["unreadable " + e]; }
    })());
  }
  return pictures.get(u);
}

function walk(root, out = []) {
  for (const e of [root, ...root.querySelectorAll("*")]) {
    out.push(e);
    if (e.shadowRoot) walk(e.shadowRoot, out);
  }
  return out;
}

async function inspect(name, root, dark, { rows = false, context = false, subview = null } = {}) {
  const r = { name, corners: [], shadows: [], colours: [], rows: [], rowCount: 0, greyed: [], contrast: [], space: null };
  const all = walk(root).filter(e => e.nodeType == 1 && e.getBoundingClientRect && shown(e));
  for (const e of all) {
    const s = getComputedStyle(e);
    const box = e.getBoundingClientRect();
    const pics = [...urls(s.listStyleImage), ...urls(s.backgroundImage), ...(e.localName == "img" && e.src ? [e.src] : [])];
    const site = pics.some(u => SITEPIC.test(u)) || e.classList.contains("tab-icon-image") || (e.localName == "img" && SITEPIC.test(e.src || ""));
    for (const pseudo of [null, "::before", "::after"]) {
      const ps = pseudo ? getComputedStyle(e, pseudo) : s;
      if (pseudo && (ps.content == "none" || ps.display == "none")) continue;
      const rad = Math.max(...["borderTopLeftRadius", "borderTopRightRadius", "borderBottomLeftRadius", "borderBottomRightRadius"].map(k => px(ps[k])));
      // A corner that cannot show (box of 8 px or less: dots, knobs) is not judged.
      if (rad > 4 && !site && Math.min(box.width, box.height) > 8) r.corners.push(`${e.localName} ${label(e)}${pseudo || ""} ${rad}px`);
      if (ps.boxShadow && ps.boxShadow != "none" && !/^(rgba\(0, 0, 0, 0\)|transparent)/.test(ps.boxShadow)) r.shadows.push(`${label(e)}${pseudo || ""} ${ps.boxShadow.slice(0, 60)}`);
    }
    if (!site) {
      for (const u of pics) {
        if (SITEPIC.test(u)) continue;
        const c = await pictureColours(u);
        if (c.length > 1) r.colours.push(`${label(e)} ${u.split("/").pop()} ${c.join(" ")}`);
      }
    }
    const isRow = rows && (["menuitem", "menu"].includes(e.localName) && e.parentElement?.localName == "menupopup" ||
      e.classList.contains("subviewbutton") && !e.closest(".toolbaritem-combined-buttons"));
    if (isRow) {
      r.rowCount++;
      if (Math.abs(box.height - 28) > 0.5) r.rows.push(`${label(e)} ${box.height}`);
      if (context && (e.disabled || e.hasAttribute("disabled"))) r.greyed.push(label(e));
    }
    // Text: rows and anything holding its own text.
    const ownText = [...e.childNodes].some(n => n.nodeType == 3 && n.textContent.trim()) || (isRow && e.getAttribute("label")) || e.localName == "label" && (e.value || e.textContent).trim();
    if (ownText && s.opacity > 0.01 && !e.closest?.("[disabled]")) {
      const c = contrast(rgba(s.color), background(e, dark));
      if (c < 4.5) r.contrast.push(`${label(e)} ${c.toFixed(2)}`);
    }
  }
  if (subview) {
    const kids = walk(subview).filter(e => e.nodeType == 1 && e != subview && shown(e) && !e.children.length);
    const bottom = Math.max(...kids.map(e => e.getBoundingClientRect().bottom));
    r.space = Math.round(subview.getBoundingClientRect().bottom - bottom);
  }
  return r;
}

const dark = matchMedia("(prefers-color-scheme: dark)").matches;
const out = { dark, surfaces: [], promo: [], facts: {} };
const visibleIds = ids => ids.filter(id => { const e = $(id) ?? PanelMultiView.getViewNode(document, id); return e && shown(e); });
const PROMO = ["appMenu-fxa-status2", "appMenu-fxa-sign-in-promo", "PanelUI-history-sync-promo", "PanelUI-bookmarks-sync-promo",
  "appMenu_feedbackPage", "context-sendpagetodevice", "context-sendlinktodevice", "context_sendTabToDevice",
  "context-openlinkinusercontext-menu", "context_reopenInContainer", "menu_newUserContext"];

async function openPanel(show, popup) {
  const shownP = new Promise(r => popup.addEventListener("popupshown", r, { once: true }));
  show();
  await Promise.race([shownP, sleep(5000)]);
  await sleep(350);
}
async function closePopup(p) {
  if (p.state == "closed") return;
  const hidden = new Promise(r => p.addEventListener("popuphidden", r, { once: true }));
  p.hidePopup?.();
  await Promise.race([hidden, sleep(3000)]);
}

// A page with a link and a field, from the local test server.
const tab = gBrowser.selectedTab = gBrowser.addTab(SITE + "/page", { triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal() });
await until(() => tab.linkedBrowser.currentURI.spec.startsWith(SITE) && !tab.hasAttribute("busy"), 15000);
await sleep(500);

// Main menu and its subviews.
await openPanel(() => PanelUI.show(), PanelUI.panel);
out.surfaces.push(await inspect("main menu", PanelUI.mainView, dark, { rows: true }));
out.promo.push(...visibleIds(PROMO));
out.facts.syncRow = visibleIds(["appMenu-swiftlet-sync-button"]).length == 1;
for (const [id, view] of [["appMenu-history-button", "PanelUI-history"], ["appMenu-bookmarks-button", "PanelUI-bookmarks"],
  ["appMenu-help-button2", "PanelUI-helpView"], ["appMenu-more-button2", "appmenu-moreTools"]]) {
  const v = PanelMultiView.getViewNode(document, view);
  await PanelUI.showSubView(view, PanelMultiView.getViewNode(document, id));
  await until(() => v.hasAttribute("current") && !v.closest("panelmultiview")?.hasAttribute("transitioning"), 3000);
  await sleep(500);
  out.surfaces.push(await inspect(view, v, dark, { rows: true, subview: v }));
  out.promo.push(...visibleIds(PROMO));
  v.closest("panelmultiview")?.goBack?.();
  await sleep(400);
}
PanelUI.hide();
await sleep(400);

// Right-click menus: page, link, field, tab, toolbar.
async function rightClick(target, popup) {
  const shownP = new Promise(r => popup.addEventListener("popupshown", r, { once: true }));
  const b = target.getBoundingClientRect();
  for (const t of ["mousedown", "contextmenu", "mouseup"]) {
    window.synthesizeMouseEvent(t, b.left + Math.min(20, b.width / 2), b.top + b.height / 2, { button: 2, clickCount: 1, inputSource: 1 }, { isDOMEventSynthesized: false });
  }
  await Promise.race([shownP, sleep(5000)]);
  await sleep(400);
}
function inPage(sel) {
  const b = gBrowser.selectedBrowser.getBoundingClientRect();
  return { getBoundingClientRect: () => ({ left: b.left + POS[sel][0], top: b.top + POS[sel][1], width: 40, height: 10 }) };
}
const POS = { "h1": [60, 30], "a": [60, 80], "input": [60, 130] };
const cm = $("contentAreaContextMenu");
for (const [what, sel] of [["page menu", "h1"], ["link menu", "a"], ["field menu", "input"]]) {
  await rightClick(inPage(sel), cm);
  out.surfaces.push(await inspect(what, cm, dark, { rows: true, context: true }));
  out.promo.push(...visibleIds(PROMO));
  await closePopup(cm);
}
const tcm = $("tabContextMenu");
await rightClick(gBrowser.selectedTab, tcm);
out.surfaces.push(await inspect("tab menu", tcm, dark, { rows: true, context: true }));
out.promo.push(...visibleIds(PROMO));
await closePopup(tcm);
const bcm = $("toolbar-context-menu");
await rightClick($("reload-button"), bcm);
out.surfaces.push(await inspect("toolbar menu", bcm, dark, { rows: true, context: true }));
await closePopup(bcm);

// File menu of the menu bar.
setToolbarVisibility($("toolbar-menubar"), true, false, false);
await sleep(300);
const fm = $("menu_FilePopup");
await openPanel(() => $("file-menu").openMenu(true), fm);
out.surfaces.push(await inspect("file menu", fm, dark, { rows: true }));
out.promo.push(...visibleIds(PROMO));
await closePopup(fm);
setToolbarVisibility($("toolbar-menubar"), false, false, false);

// Site information of a plain http page: one plain statement, no drawing.
if (window.gTrustPanelHandler) {
  gTrustPanelHandler.showPopup();
  await until(() => $("trustpanel-popup")?.state == "open", 5000);
  await sleep(800);
  const tp = $("trustpanel-popup");
  out.surfaces.push(await inspect("site information", tp, dark));
  const seen = walk(tp).filter(e => e.nodeType == 1 && shown(e)).flatMap(e => [...e.childNodes].filter(n => n.nodeType == 3).map(n => n.textContent.trim()).concat(e.localName == "label" ? [e.value || ""] : [])).filter(Boolean).join(" ");
  out.facts.trust = { plainhttp: tp.hasAttribute("plainhttp"), connection: tp.getAttribute("connection"), text: seen.slice(0, 300),
    suspicious: /suspicious|Be careful/i.test(seen), drawing: visibleIds(["trustpanel-graphic-image", "trustpanel-graphic-image-legacy"]).length };
  await closePopup(tp);
}

// AI menu and extensions panel.
const ai = $("ai-control-button");
if (ai) {
  ai.click();
  await until(() => document.querySelector("panel[panelopen]"), 4000); await sleep(800);
  const v = PanelMultiView.getViewNode(document, "ai-control-panel");
  if (v) out.surfaces.push(await inspect("AI menu", v, dark));
  document.querySelector("panel[panelopen]")?.hidePopup(); await sleep(400);
}
const ep = $("unified-extensions-panel");
await openPanel(() => gUnifiedExtensions.togglePanel(), ep);
out.surfaces.push(await inspect("extensions", ep, dark));
await closePopup(ep);

// Customize: palette and footer, no drawing.
gCustomizeMode.enter();
await until(() => document.documentElement.hasAttribute("customizing"), 8000); await sleep(800);
out.surfaces.push(await inspect("customize palette", $("customization-palette"), dark));
const holder = $("customization-panelHolder");
out.facts.dragon = holder ? getComputedStyle($("widget-overflow-fixed-list"), "::before").display : "none";
out.facts.footer = [...$("customization-footer").querySelectorAll(":scope > :is(checkbox, button, label)")].filter(shown).map(label);
out.facts.palette = [...$("customization-palette").children].filter(shown).map(e => e.id.replace("wrapper-", ""));
gCustomizeMode.exit();
await until(() => !document.documentElement.hasAttribute("customizing"), 8000); await sleep(500);

// Toggle: square track, 2px knob (one token everywhere).
const t = document.createElement("moz-toggle"); document.documentElement.append(t); await sleep(300);
const tb = t.shadowRoot?.querySelector(".toggle-button");
out.facts.toggle = tb ? [getComputedStyle(tb).borderTopLeftRadius, getComputedStyle(tb, "::before").borderTopLeftRadius] : null;
t.remove();

// Containers: their rows come back as soon as one is in use.
const ct = gBrowser.addTab("about:blank", { userContextId: 1, triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal() });
await sleep(300);
setToolbarVisibility($("toolbar-menubar"), true, false, false);
await openPanel(() => $("file-menu").openMenu(true), fm);
out.facts.containerRowInUse = visibleIds(["menu_newUserContext"]).length == 1;
await closePopup(fm);
setToolbarVisibility($("toolbar-menubar"), false, false, false);
gBrowser.removeTab(ct);

// Private window: neutral dark, not purple, and it says "Private".
const pw = OpenBrowserWindow({ private: true });
await until(() => pw.document.readyState == "complete" && pw.gBrowser?.selectedBrowser, 10000); await sleep(1500);
// What shows behind the toolbar: its own colour over the window colour.
const pbar = [pw.document.getElementById("nav-bar"), pw.document.getElementById("TabsToolbar")].map(e => background(e, dark)).reduce((a, b) => Math.max(...a.slice(0, 3)) - Math.min(...a.slice(0, 3)) >= Math.max(...b.slice(0, 3)) - Math.min(...b.slice(0, 3)) ? a : b);
const ind = pw.document.querySelector(".private-browsing-indicator-button");
out.facts.private = { bar: pbar.slice(0, 3).map(Math.round), tint: Math.round(Math.max(...pbar.slice(0, 3)) - Math.min(...pbar.slice(0, 3))),
  label: ind && shown(ind) ? ind.querySelector(".toolbarbutton-text")?.textContent || ind.getAttribute("label") : null,
  labelShown: !!ind?.querySelector(".toolbarbutton-text") && shown(ind.querySelector(".toolbarbutton-text")) };
pw.close(); await sleep(500);

// Address bar: no flexible spaces beside it.
out.facts.springs = [...document.querySelectorAll("#nav-bar toolbarspring")].map(s => s.getBoundingClientRect().width);
return out;
