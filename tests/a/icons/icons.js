/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */
// Chrome-side part of test_icons.py (change "icons"), run as the body of an async function.
// PAGE is a local test page, LOOKS the profile colours to try, SHOTS true when pictures are wanted.
// Returns facts; the Python side judges them.
const $ = s => document.querySelector(s);
const sleep = t => new Promise(r => setTimeout(r, t));
const until = async (test, ms = 8000) => { const end = Date.now() + ms; while (!test() && Date.now() < end) await sleep(50); return test(); };
const { CustomizableUI } = ChromeUtils.importESModule("moz-src:///browser/components/customizableui/CustomizableUI.sys.mjs");
const dpr = window.devicePixelRatio;
const out = { dpr, dark: matchMedia("(prefers-color-scheme: dark)").matches, rtl: document.documentElement.matches(":-moz-locale-dir(rtl)"), buttons: {}, tiles: [], shots: {} };

// Everyday buttons on the toolbar (the light look shows some only when needed: here always)
for (const id of ["home-button", "sidebar-button", "downloads-button", "unified-extensions-button", "fxa-toolbar-menu-button"]) {
  if (!CustomizableUI.getPlacementOfWidget(id)) CustomizableUI.addWidgetToArea(id, "nav-bar");
}
document.documentElement.removeAttribute("remotecontrol");
const style = document.createElementNS("http://www.w3.org/1999/xhtml", "style");
style.textContent = "#fxa-toolbar-menu-button, #alltabs-button, #unified-extensions-button { display: flex !important; }";
document.documentElement.append(style);
gBrowser.selectedBrowser.loadURI(Services.io.newURI(PAGE), { triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal() });
await until(() => gBrowser.currentURI.spec == PAGE && !gBrowser.selectedBrowser.webProgress.isLoadingDocument);
gBrowser.addTab("about:blank", { triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal() });
await until(() => $("#star-button-box") && !$("#star-button-box").hidden);
await sleep(800);

const canvas = (w, h) => { const c = document.createElementNS("http://www.w3.org/1999/xhtml", "canvas"); c.width = w; c.height = h; return c; };
// The rectangle r (CSS px) drawn at `scale` device pixels per CSS px.
function raster(r, scale) {
  const c = canvas(Math.round(r.width * scale), Math.round(r.height * scale));
  const x = c.getContext("2d", { willReadFrequently: true });
  x.scale(scale, scale);
  x.drawWindow(window, r.left, r.top, r.width, r.height, "rgb(255,0,255)");
  return { c, data: x.getImageData(0, 0, c.width, c.height).data, w: c.width, h: c.height };
}
const lum = (r, g, b) => [r, g, b].map(v => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }).reduce((n, v, i) => n + v * [0.2126, 0.7152, 0.0722][i], 0);
const ratio = (a, b) => (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
const px = (img, x, y) => { const i = (y * img.w + x) * 4; return [img.data[i], img.data[i + 1], img.data[i + 2]]; };

// One picture: its 16 px box (the icon's content box) with 2 px around, at `scale`.
function measure(img16, bgAt, scale) {
  const r = img16.getBoundingClientRect(), cs = getComputedStyle(img16);
  const pl = parseFloat(cs.paddingLeft) + parseFloat(cs.borderLeftWidth), pt = parseFloat(cs.paddingTop) + parseFloat(cs.borderTopWidth);
  const box = { left: r.left + pl - 2, top: r.top + pt - 2, width: 20, height: 20 };
  const img = raster(box, scale);
  const bg = px(img, Math.round(bgAt[0] * scale), Math.round(bgAt[1] * scale));
  const lb = lum(...bg);
  let best = 1, ink = 0, solid = 0, clipped = 0;
  const cons = [];
  for (let y = 0; y < img.h; y++) {
    for (let x = 0; x < img.w; x++) {
      const c = ratio(lum(...px(img, x, y)), lb);
      if (c > 1.15) {
        cons.push(c);
        best = Math.max(best, c);
        // ink outside the 16 px box is cut or stray
        if (x < 2 * scale - 0.5 || y < 2 * scale - 0.5 || x >= 18 * scale + 0.5 || y >= 18 * scale + 0.5) clipped++;
      }
    }
  }
  ink = cons.length;
  solid = cons.filter(c => c >= 1 + (best - 1) * 0.8).length;
  return { contrast: Math.round(best * 100) / 100, ink, solid: ink ? Math.round(solid / ink * 100) / 100 : 0, clipped, img };
}
// alpha-like mask of a picture against its background, 16 px box at 4x
function mask(m) {
  const s = m.img.w / 20, bg = px(m.img, 1, 1), lb = lum(...bg), bits = [];
  for (let y = 2 * s; y < 18 * s; y++) for (let x = 2 * s; x < 18 * s; x++) bits.push(ratio(lum(...px(m.img, x, y)), lb) > 1.5 ? 1 : 0);
  return bits;
}
// the shape: the picture with its inside filled (everything the outside cannot reach)
function shape(bits, n = 64) {
  const out = new Uint8Array(n * n), todo = [];
  for (let i = 0; i < n; i++) todo.push(i, n * n - 1 - i, i * n, i * n + n - 1);
  while (todo.length) {
    const k = todo.pop();
    if (k < 0 || k >= n * n || out[k] || bits[k]) continue;
    out[k] = 1;
    const x = k % n;
    todo.push(k - n, k + n);
    if (x > 0) todo.push(k - 1);
    if (x < n - 1) todo.push(k + 1);
  }
  return bits.map((_, k) => out[k] ? 0 : 1);
}
const iou = (a, b) => { let i = 0, u = 0; a.forEach((v, k) => { i += v & b[k]; u += v | b[k]; }); return u ? Math.round(i / u * 100) / 100 : 1; };

// [name, button, icon element, background sample (CSS px in the 20 px box)]
const iconOf = b => b.querySelector("#downloads-indicator-icon, #fxa-avatar-image, :scope > .toolbarbutton-badge-stack > .toolbarbutton-icon, :scope > .toolbarbutton-icon") || b;
const list = [
  ["back", "#back-button"], ["forward", "#forward-button"], ["reload", "#reload-button"], ["home", "#home-button"],
  ["newtab", "#tabs-newtab-button"], ["alltabs", "#alltabs-button"], ["downloads", "#downloads-button"],
  ["extensions", "#unified-extensions-button"], ["account", "#fxa-toolbar-menu-button"], ["ai", "#ai-control-button"],
  ["profiles", "#swiftlet-profiles-button"], ["quick", "#swiftlet-quick-button"], ["menu", "#PanelUI-menu-button"],
  ["sidebar", "#sidebar-button"],
];
for (const id of ["back-button", "forward-button"]) $("#" + id).removeAttribute("disabled");
await sleep(300);
const srcOf = e => { const cs = getComputedStyle(e); const m = cs.listStyleImage.match(/url\("?([^")]+)"?\)/); return m ? m[1] : e.getAttribute("src") || ""; };
async function text(u) { try { return await (await fetch(u)).text(); } catch (e) { return "unreadable " + e; } }
const IU = InspectorUtils;
async function states(name, button, icon, bgAt, extra = {}) {
  const r = { src: srcOf(icon), states: {} };
  r.svg = await text(r.src);
  for (const st of ["normal", "hover", "active"]) {
    if (st != "normal") IU.addPseudoClassLock(button, ":" + st);
    await sleep(60);
    const m4 = measure(icon, bgAt, 4);
    const at = measure(icon, bgAt, dpr);
    r.states[st] = { contrast: m4.contrast, ink: at.ink, solid: at.solid, clipped: at.clipped, solid4: m4.solid };
    if (st == "normal") { r.mask = mask(m4); r.shot = m4.img.c; r.shot1 = at.img.c; }
    if (st != "normal") IU.removePseudoClassLock(button, ":" + st);
  }
  Object.assign(r, extra);
  out.buttons[name] = r;
}
for (const [name, sel] of list) {
  const b = $(sel);
  if (!b) { out.buttons[name] = { missing: true }; continue; }
  await states(name, b, iconOf(b), [0.5, 10]);
}
// the close button of the selected tab (12 px picture in a 20 px box)
{
  const b = gBrowser.selectedTab.querySelector(".tab-close-button");
  const r = { src: srcOf(b), states: {} };
  r.svg = await text(r.src);
  const m4 = measure(b, [0.5, 10], 4), at = measure(b, [0.5, 10], dpr);
  r.states.normal = { contrast: m4.contrast, ink: at.ink, solid: at.solid, clipped: 0, solid4: m4.solid };
  r.shot = m4.img.c; r.shot1 = at.img.c;
  out.buttons.closetab = r;
}
// the star, empty and filled (a real bookmark of the page)
gBrowser.selectedTab = gBrowser.tabs[0];
await sleep(500);
const star = $("#star-button");
await states("star", star, star, [0.5, 10]);
const bm = await PlacesUtils.bookmarks.insert({ parentGuid: PlacesUtils.bookmarks.unfiledGuid, url: PAGE, title: "Test page" });
await until(() => star.hasAttribute("starred"));
await sleep(300);
await states("starOn", star, star, [0.5, 10]);
await PlacesUtils.bookmarks.remove(bm);
// the AI control in each state (the picture its code sets)
const ai = $("#ai-control-button");
const keepImage = ai.getAttribute("image"), keepState = ai.getAttribute("aicontrol-state");
for (const [look, state] of [["on", "connected"], ["active", "acting"], ["paused", "paused"]]) {
  ai.setAttribute("image", `chrome://browser/content/aicontrol/ai-control-${look}.svg`);
  ai.setAttribute("aicontrol-state", state);
  await sleep(300);
  await states("ai-" + look, ai, iconOf(ai), [0.5, 10]);
}
ai.setAttribute("image", keepImage);
ai.setAttribute("aicontrol-state", keepState ?? "");
// stop: shown while a page loads (the Python side loads a slow page for the real switch)
{
  const reload = $("#reload-button"), stop = $("#stop-button");
  // as while a page loads: shown and not switched off
  reload.setAttribute("displaystop", "true");
  stop.removeAttribute("disabled");
  await sleep(200);
  await states("stop", stop, iconOf(stop), [0.5, 10]);
  reload.removeAttribute("displaystop");
}
// the Profiles button on a tile in several profile colours
const { paintProfilesButton } = ChromeUtils.importESModule("moz-src:///browser/components/customizableui/CustomizableWidgets.sys.mjs");
const pb = $("#swiftlet-profiles-button");
for (const [back, front] of LOOKS) {
  Services.prefs.setStringPref("swiftlet.profile.look", JSON.stringify({ name: "Work", image: "chrome://browser/content/profiles/assets/16_briefcase.svg", back, front }));
  paintProfilesButton(pb);
  await sleep(300);
  const icon = iconOf(pb);
  // the person against its tile: tile sampled at its left edge, beside the shoulders' line
  const m = measure(icon, [3, 6], 4);
  out.tiles.push({ back, front, tile: !!pb.hasAttribute("own-picture"), src: srcOf(icon), contrast: m.contrast, shot: m.img.c });
}
Services.prefs.clearUserPref("swiftlet.profile.look");
paintProfilesButton(pb);
await sleep(300);
await states("profiles", pb, iconOf(pb), [0.5, 10]);

// pictures that must not look alike: star, AI control, Profiles (the drawn pixels)
const M = out.buttons;
// compared as shapes (outline with its inside), so that two outlines of a similar star count as alike
const S = k => shape(M[k].mask);
out.alike = { starAi: iou(S("star"), S("ai")), starProfiles: iou(S("star"), S("profiles")), aiProfiles: iou(S("ai"), S("profiles")),
  accountProfiles: iou(S("account"), S("profiles")), starAiActing: iou(S("starOn"), S("ai-active")) };
// back drawn mirrored? (compare with forward)
// where the arrow heads point: the mean column (0-15) of the ink in rows 3.5-6 (the heads' upper arms)
const headX = m => { let n = 0, sx = 0; m.forEach((v, k) => { const y = Math.floor(k / 64) / 4, x = (k % 64) / 4; if (v && y >= 3.5 && y <= 6) { n++; sx += x; } }); return n ? Math.round(sx / n * 10) / 10 : -1; };
out.heads = { back: headX(M.back.mask), forward: headX(M.forward.mask), reload: headX(M.reload.mask) };
out.backTransform = getComputedStyle(iconOf($("#back-button"))).transform;

// the download animation still plays (not with reduced motion: Firefox's own rule)
{
  const anchor = $("#downloads-indicator-anchor");
  DownloadsIndicatorView.showEventNotification("start");
  await sleep(150);
  const img = $("#downloads-indicator-start-image");
  out.download = { animate: $("#downloads-button").hasAttribute("animate") || anchor?.hasAttribute("animate"),
    running: img ? img.getAnimations().length : -1, sprite: img ? getComputedStyle(img).listStyleImage : "" };
}

if (SHOTS) {
  // a sheet: every picture of this run at 4x, then the real toolbar at its own scale
  const order = Object.keys(M).filter(k => M[k].shot);
  const cell = 80, sheet = canvas(cell * order.length, cell * 2 + 8);
  const x = sheet.getContext("2d");
  x.imageSmoothingEnabled = false;
  order.forEach((k, i) => {
    x.drawImage(M[k].shot, i * cell, 0, cell, cell);
    x.drawImage(M[k].shot1, i * cell, cell + 8, cell, cell);  // the real pixels, enlarged
  });
  out.shots.sheet = sheet.toDataURL("image/png");
  out.shots.order = order;
  const tiles = canvas(80 * out.tiles.length, 80), t = tiles.getContext("2d");
  out.tiles.forEach((v, i) => t.drawImage(v.shot, i * 80, 0, 80, 80));
  out.shots.tiles = tiles.toDataURL("image/png");
  const tb = $("#navigator-toolbox").getBoundingClientRect();
  out.shots.toolbar = raster({ left: 0, top: 0, width: window.innerWidth, height: tb.bottom }, dpr).c.toDataURL("image/png");
}
for (const v of Object.values(M)) { delete v.shot; delete v.shot1; delete v.mask; }
for (const v of out.tiles) delete v.shot;
return out;
