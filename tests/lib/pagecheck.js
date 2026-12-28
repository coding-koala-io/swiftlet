/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

// Checks of Swiftlet's own pages (change pagetidy), run in a browser window's chrome scope:
//   await pageCheck.watch(open, () => doc, ms)  -> {flashes, moves, titles}
//     flashes: parts shown while loading and hidden at the end; moves: buttons that moved.
//     Only counted once the page's stylesheets are in (a layout before that is never painted).
//   pageCheck.style(doc, {wide})  -> list of differences from the shared page look
//     (46rem wide unless wide, 15px text, h1 1.5rem/600, h2 1.125rem/600, buttons and search
//     fields 32 px high with 4 px corners and no shadow, secondary text at least 4.5:1,
//     page language, a main area).
// The test files read this file and put it in front of their own code (a window's chrome
// scope, or the AI page rig's autoconfig scope).
const pageCheck = (() => {
  const { setTimeout } = ChromeUtils.importESModule("resource://gre/modules/Timer.sys.mjs");
  const ready = d =>
    d && d.readyState != "loading" && d.body &&
    [...d.querySelectorAll("link[rel=stylesheet]")].every(l => {
      try {
        return l.sheet.cssRules.length >= 0;
      } catch (e) {
        return false;
      }
    });
  async function watch(open, doc, ms = 2500) {
    const seen = new Map();
    const titles = [];
    await open();
    const end = Date.now() + ms;
    while (Date.now() < end) {
      const d = doc();
      if (d && d.title && titles[titles.length - 1] != d.title) {
        titles.push(d.title);
      }
      if (ready(d)) {
        for (const e of d.querySelectorAll("main, nav, [id], button, h1, h2")) {
          const k = e.id ? `#${e.id}` : `${e.localName}:${e.textContent.trim().slice(0, 20)}`;
          const r = e.getBoundingClientRect();
          const s = r.width > 0 && r.height > 0 && e.checkVisibility() ? `${Math.round(r.top)},${Math.round(r.left)}` : "hid";
          const h = seen.get(k) ?? Object.assign([], { button: e.localName == "button" });
          if (h[h.length - 1] != s) {
            h.push(s);
          }
          seen.set(k, h);
        }
      }
      await new Promise(r => setTimeout(r, 5));
    }
    const flashes = [];
    const moves = [];
    for (const [k, h] of seen) {
      if (h[h.length - 1] == "hid" && h.some(s => s != "hid")) {
        flashes.push(`${k} ${h.join("|")}`);
      }
      if (h.button && new Set(h.filter(s => s != "hid")).size > 1) {
        moves.push(`${k} ${h.join("|")}`);
      }
    }
    return { flashes, moves, titles };
  }

  // colours: computed values of any form, through a canvas of the checked page
  let cx = null;
  const rgba = c => {
    cx.clearRect(0, 0, 1, 1);
    cx.fillStyle = "rgba(0,0,0,0)";
    cx.fillStyle = c;
    cx.fillRect(0, 0, 1, 1);
    const d = cx.getImageData(0, 0, 1, 1).data;
    return { r: d[0], g: d[1], b: d[2], a: d[3] / 255 };
  };
  const over = (f, b) => ({ r: f.r * f.a + b.r * (1 - f.a), g: f.g * f.a + b.g * (1 - f.a), b: f.b * f.a + b.b * (1 - f.a), a: 1 });
  const lum = c => {
    const t = x => ((x /= 255) <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4);
    return 0.2126 * t(c.r) + 0.7152 * t(c.g) + 0.0722 * t(c.b);
  };
  const ratio = (a, b) => {
    const [x, y] = [lum(a), lum(b)];
    return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
  };
  function background(el) {
    const w = el.ownerDocument.defaultView;
    let base = rgba(w.getComputedStyle(el.ownerDocument.documentElement).backgroundColor);
    if (base.a < 1) {
      base = over(base, { r: 255, g: 255, b: 255, a: 1 });
    }
    const layers = [];
    for (let n = el; n && n.nodeType == 1; n = n.parentElement) {
      const c = rgba(w.getComputedStyle(n).backgroundColor);
      if (c.a > 0) {
        layers.push(c);
      }
    }
    return layers.reverse().reduce((b, c) => over(c, b), base);
  }

  function style(d, { wide = false } = {}) {
    const w = d.defaultView;
    const cs = e => w.getComputedStyle(e);
    const rem = parseFloat(cs(d.documentElement).fontSize);
    const canvas = d.createElementNS("http://www.w3.org/1999/xhtml", "canvas");
    canvas.width = canvas.height = 1;
    cx = canvas.getContext("2d", { willReadFrequently: true });
    const out = [];
    const near = (a, b) => Math.abs(parseFloat(a) - b) < 0.6;
    if (d.documentElement.lang != "en") {
      out.push(`page language ${d.documentElement.lang || "missing"}`);
    }
    if (!d.querySelector("main")) {
      out.push("no main area");
    }
    if (!wide && !near(cs(d.body).maxWidth, 46 * rem)) {
      out.push(`width ${cs(d.body).maxWidth}`);
    }
    if (!near(cs(d.body).fontSize, 15)) {
      out.push(`text ${cs(d.body).fontSize}`);
    }
    for (const [sel, size] of [["h1", 1.5], ["h2", 1.125]]) {
      for (const h of d.querySelectorAll(sel)) {
        if (!near(cs(h).fontSize, size * rem) || cs(h).fontWeight != "600") {
          out.push(`${sel} ${cs(h).fontSize}/${cs(h).fontWeight}`);
        }
      }
    }
    for (const c of d.querySelectorAll("button, input[type=search]")) {
      if (!c.checkVisibility() || c.closest(".switch, #list")) {
        continue;
      }
      const h = c.getBoundingClientRect().height;
      if (Math.abs(h - 32) > 0.6 || cs(c).borderTopLeftRadius != "4px" || cs(c).boxShadow != "none") {
        out.push(`control ${c.id || c.textContent.trim()}: ${h}px, ${cs(c).borderTopLeftRadius}, ${cs(c).boxShadow}`);
      }
    }
    for (const sw of d.querySelectorAll(".switch")) {
      const h = sw.getBoundingClientRect().height;
      if (sw.checkVisibility() && Math.abs(h - 32) > 0.6) {
        out.push(`switch ${sw.id}: ${h}px`);
      }
    }
    for (const q of d.querySelectorAll(".quiet")) {
      if (q.checkVisibility() && q.textContent.trim()) {
        const r = ratio(over(rgba(cs(q).color), background(q)), background(q));
        if (r < 4.5) {
          out.push(`secondary text ${q.id || q.className} ${r.toFixed(2)}:1`);
        }
      }
    }
    return out;
  }
  return { watch, style };
})();
