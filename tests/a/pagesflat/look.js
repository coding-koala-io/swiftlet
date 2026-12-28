/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */
// The look rules of one page, window or dialog (test a.pagesflat.look). Runs in the
// document's own context; LOOK(doc, opt) returns what breaks the rules:
//   corners   a drawn box (background, border or shadow) with a corner over 4 px; site
//             pictures (pictures that come from the web) and radio buttons excepted
//   images    every picture shown (url, size), for the colour check in the browser chrome
//   promo     promotion and marketing words
//   current   the current item (selected page in a list of pages, tab, row) with a solid
//             colour fill instead of a light tint
//   text      text under 12 px, or contrast under 4.5:1 (3:1 for large text); disabled
//             controls excepted (WCAG)
//   links     links to a Mozilla or Firefox site other than the add-on store and Sync
//   buttons   visible button labels (for the Yes/No and sentence-case checks)
//   headings  visible headings
var LOOK = (doc, opt = {}) => {
  const win = doc.defaultView;
  const out = { corners: [], images: [], promo: [], current: [], text: [], links: [], buttons: [], headings: [], count: 0 };
  const cv = doc.createElementNS("http://www.w3.org/1999/xhtml", "canvas");
  cv.width = cv.height = 1;
  const cx = cv.getContext("2d", { willReadFrequently: true });
  const cache = new Map();
  const rgba = c => {
    if (cache.has(c)) {
      return cache.get(c);
    }
    let v = [0, 0, 0, 0];
    if (c && c != "transparent") {
      cx.clearRect(0, 0, 1, 1);
      cx.fillStyle = "rgba(0,0,0,0)";
      cx.fillStyle = c;
      cx.fillRect(0, 0, 1, 1);
      const d = cx.getImageData(0, 0, 1, 1).data;
      v = [d[0], d[1], d[2], d[3] / 255];
    }
    cache.set(c, v);
    return v;
  };
  const over = (top, bottom) => {
    const a = top[3];
    return [0, 1, 2].map(i => top[i] * a + bottom[i] * (1 - a)).concat(1);
  };
  const lum = c => {
    const f = v => {
      v /= 255;
      return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
    };
    return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]);
  };
  const ratio = (a, b) => {
    const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p);
    return (x + 0.05) / (y + 0.05);
  };
  const sat = c => {
    const [r, g, b] = c.slice(0, 3).map(v => v / 255);
    const mx = Math.max(r, g, b), mn = Math.min(r, g, b);
    const l = (mx + mn) / 2;
    return mx == mn ? 0 : (mx - mn) / (1 - Math.abs(2 * l - 1));
  };
  const up = e => e.assignedSlot || e.parentElement || e.getRootNode()?.host || null;
  const canvasColor = (() => {
    const d = doc.createElementNS("http://www.w3.org/1999/xhtml", "div");
    d.style.cssText = "position:absolute;width:0;height:0;background-color:Canvas";
    (doc.body || doc.documentElement).append(d);
    const c = rgba(win.getComputedStyle(d).backgroundColor);
    d.remove();
    return c;
  })();
  const name = e => {
    let s = e.localName;
    if (e.id) {
      s += "#" + e.id;
    } else if (typeof e.className == "string" && e.className.trim()) {
      s += "." + e.className.trim().split(/\s+/).slice(0, 2).join(".");
    }
    const h = e.getRootNode()?.host;
    return h ? `${h.localName}${h.id ? "#" + h.id : ""} > ${s}` : s;
  };
  // the colour under an element: its own and its ancestors' backgrounds until an opaque one
  const backdrop = e => {
    const layers = [];
    for (let n = e; n; n = up(n)) {
      if (n.nodeType != 1) {
        continue;
      }
      const s = win.getComputedStyle(n);
      if (s.backgroundImage != "none" && !/^url\(/.test(s.backgroundImage) && n != e) {
        return null; // a gradient under the text: not measured
      }
      const c = rgba(s.backgroundColor);
      if (c[3] > 0) {
        layers.push(c);
        if (c[3] >= 0.99) {
          break;
        }
      }
    }
    let b = canvasColor[3] ? canvasColor : [255, 255, 255, 1];
    for (const l of layers.reverse()) {
      b = over(l, b);
    }
    return b;
  };
  const opacity = e => {
    let o = 1;
    for (let n = e; n; n = up(n)) {
      if (n.nodeType == 1) {
        o *= parseFloat(win.getComputedStyle(n).opacity);
      }
    }
    return o;
  };
  const disabled = e => {
    for (let n = e; n; n = up(n)) {
      if (n.nodeType == 1 && (n.matches?.(":disabled") || n.hasAttribute("disabled") && n.getAttribute("disabled") != "false" || n.getAttribute("aria-disabled") == "true")) {
        return true;
      }
    }
    return false;
  };
  const seen = e => {
    try {
      if (!e.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true })) {
        return false;
      }
    } catch (x) {}
    const r = e.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  const PROMO = [/sign in to sync/i, /get your passwords on your other devices/i, /stay in sync/i, /sync and save data/i,
    /few extensions go a long way/i, /recommendations to help/i, /find your (first|next favou?rite) extension/i,
    /shape .* your way/i, /find more fresh looks/i, /good choice/i, /\bpsst\b/i, /is on guard/i, /creepy/i,
    /digital trail/i, /sneaky/i, /shields you/i, /safe spot/i, /watch out for breaches/i, /submit feedback/i,
    /share ideas/i, /personali[sz]ed protections/i, /keep your data private, encrypted/i, /instantly accessible/i,
    /enhanced tracking protection/i, /recommends some security improvements/i, /mozilla vpn/i, /mozilla monitor/i,
    /firefox relay/i, /tell a friend/i];
  const MOZ = /(^|\.)(mozilla\.(org|com|net)|firefox\.com|mozillafoundation\.org|mozilla\.community)$/i;
  const LINK_OK = /^(addons\.mozilla\.org|accounts\.firefox\.com|api\.accounts\.firefox\.com)$/i;
  const SITE = /^(https?|data|blob|moz-extension|page-icon|cached-favicon|moz-remote-image|moz-page-thumb|moz-icon):/i;
  const pushImage = (url, e, r) => {
    if (url && !SITE.test(url) && r.width >= 12 && r.height >= 12) {
      out.images.push({ url, w: Math.round(r.width), h: Math.round(r.height), where: name(e) });
    }
  };
  const urlsIn = v => [...(v || "").matchAll(/url\("?([^")]+)"?\)/g)].map(m => m[1]);
  const radius = (s, r) => {
    let m = 0;
    for (const k of ["borderTopLeftRadius", "borderTopRightRadius", "borderBottomLeftRadius", "borderBottomRightRadius"]) {
      for (const part of s[k].split(" ")) {
        const v = part.endsWith("%") ? (parseFloat(part) / 100) * Math.min(r.width, r.height) : parseFloat(part) || 0;
        m = Math.max(m, Math.min(v, Math.min(r.width, r.height) / 2));
      }
    }
    return m;
  };
  const drawn = s => {
    if (rgba(s.backgroundColor)[3] > 0.02 || s.backgroundImage != "none" || s.boxShadow != "none") {
      return true;
    }
    for (const side of ["Top", "Right", "Bottom", "Left"]) {
      if (parseFloat(s[`border${side}Width`]) > 0 && s[`border${side}Style`] != "none" && rgba(s[`border${side}Color`])[3] > 0.02) {
        return true;
      }
    }
    return false;
  };
  const radioLike = e => e.matches("input[type=radio], radio, .radio-check, moz-radio, [role=radio]") ||
    !!e.closest?.("radio, moz-radio") || e.getRootNode()?.host?.localName == "moz-radio" ||
    (e.localName == "input" && e.type == "radio");
  // The toggle's corners are the shared token of change 37 (chromeflat), not of this change.
  const toggle = e => e.localName == "moz-toggle" || e.getRootNode()?.host?.localName == "moz-toggle";
  const sitePicture = e => (e.localName == "img" && SITE.test(e.currentSrc || e.src || "")) ||
    e.matches(".favicon, .tab-icon-image, .site-icon, .icon.favicon, [is=favicon]") ||
    SITE.test(urlsIn(win.getComputedStyle(e).backgroundImage)[0] || "");
  const textOf = e => (e.localName == "label" || e.localName == "description") && e.hasAttribute("value") ? e.getAttribute("value") : null;
  const checkText = (e, text) => {
    if (opt.noText?.(e)) {
      return;
    }
    const s = win.getComputedStyle(e);
    const size = parseFloat(s.fontSize);
    if (size < 11.95) {
      out.text.push(`${name(e)} ${size}px "${text.slice(0, 40)}"`);
    }
    if (disabled(e) || e.closest?.("option, select")) {
      return;
    }
    const b = backdrop(e);
    if (!b) {
      return;
    }
    const c = rgba(s.color);
    c[3] *= opacity(e);
    const r = ratio(over(c, b), b);
    const large = size >= 23.95 || (size >= 18.6 && parseInt(s.fontWeight) >= 700);
    if (r < (large ? 3 : 4.5) - 0.005) {
      out.text.push(`${name(e)} contrast ${r.toFixed(2)} "${text.slice(0, 40)}"`);
    }
  };
  const walk = root => {
    for (let n = root.firstChild; n; n = n.nextSibling) {
      if (n.nodeType == 3) {
        const p = n.parentElement || n.parentNode?.host;
        const t = n.data.replace(/\s+/g, " ").trim();
        if (t && p && !/^(script|style|title|template)$/i.test(p.localName) && seen(p)) {
          const rg = doc.createRange();
          rg.selectNodeContents(n);
          const rr = rg.getBoundingClientRect();
          if (rr.width > 0 && rr.height > 0) {
            out.count++;
            checkText(p, t);
            for (const re of PROMO) {
              if (re.test(t)) {
                out.promo.push(t.slice(0, 120));
              }
            }
          }
        }
        continue;
      }
      if (n.nodeType != 1 || /^(script|style|template|head|browser|iframe)$/i.test(n.localName)) {
        continue;
      }
      if (!seen(n)) {
        // a box of no size (the about:processes root, display: contents) can still hold
        // visible parts: look inside unless it is hidden
        let shown = true;
        try {
          shown = n.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true });
        } catch (x) {}
        if (shown) {
          if (n.shadowRoot) {
            walk(n.shadowRoot);
          }
          walk(n);
        }
        continue;
      }
      const e = n, s = win.getComputedStyle(e), r = e.getBoundingClientRect();
      const v = textOf(e);
      if (v?.trim()) {
        out.count++;
        checkText(e, v);
        for (const re of PROMO) {
          if (re.test(v)) {
            out.promo.push(v.slice(0, 120));
          }
        }
      }
      for (const a of ["label", "aria-label", "title", "placeholder", "heading", "message", "description", "tooltiptext"]) {
        const t = e.getAttribute(a);
        if (t && PROMO.some(re => re.test(t)) && !e.shadowRoot) {
          out.promo.push(`[${a}] ${t.slice(0, 120)}`);
        }
      }
      if (r.width >= 6 && r.height >= 6 && drawn(s) && !radioLike(e) && !toggle(e) && !sitePicture(e)) {
        const m = radius(s, r);
        if (m > 4.5) {
          out.corners.push(`${name(e)} ${Math.round(m)}px`);
        }
      }
      // pictures: <img>, XUL images, backgrounds, list-style images and generated content
      if (e.localName == "img" && (e.currentSrc || e.src)) {
        pushImage(e.currentSrc || e.src, e, r);
      }
      if (e.localName == "image" && e.getAttribute("src")) {
        pushImage(e.getAttribute("src"), e, r);
      }
      for (const u of [...urlsIn(s.backgroundImage), ...urlsIn(s.listStyleImage), ...urlsIn(s.content)]) {
        pushImage(u, e, r);
      }
      for (const pe of ["::before", "::after"]) {
        const ps = win.getComputedStyle(e, pe);
        if (ps.content != "none" && ps.display != "none") {
          const w = parseFloat(ps.width) || 16, h = parseFloat(ps.height) || 16;
          for (const u of [...urlsIn(ps.backgroundImage), ...urlsIn(ps.content)]) {
            pushImage(u, e, { width: w, height: h });
          }
          const rr = { width: w, height: h };
          if (drawn(ps) && radius(ps, rr) > 4.5 && w >= 6 && h >= 6 && !radioLike(e) && !toggle(e)) {
            out.corners.push(`${name(e)}${pe} ${Math.round(radius(ps, rr))}px`);
          }
        }
      }
      // links
      const href = e.getAttribute("href");
      if (href && e.localName != "link") {
        try {
          const u = new URL(href, doc.baseURI);
          if (/^https?:$/.test(u.protocol) && MOZ.test(u.hostname) && !LINK_OK.test(u.hostname)) {
            out.links.push(`${name(e)} ${u.href.slice(0, 100)}`);
          }
        } catch (x) {}
      }
      // the current item
      const cur = e.matches("[selected]:not([selected=false]), [aria-selected=true], [aria-current=page], [aria-current=true], [checked].tab, .tab-button[selected]") &&
        !e.matches("option, menuitem, menulist, radio:not(#viewGroup > radio), checkbox, input, moz-radio, moz-checkbox, moz-toggle");
      if (cur) {
        const inner = e.shadowRoot?.querySelector("button, a, [part~=button]") || e;
        const c = rgba(win.getComputedStyle(inner).backgroundColor);
        if (c[3] >= 0.5 && sat(c) >= 0.35) {
          out.current.push(`${name(e)} rgb(${c.slice(0, 3).join(",")}) alpha ${c[3].toFixed(2)}`);
        }
      }
      if (e.matches("button, [role=button], moz-button")) {
        const t = (e.getAttribute("label") || e.innerText || e.textContent || "").replace(/\s+/g, " ").trim();
        if (t) {
          out.buttons.push(t);
        }
      }
      if (/^h[1-3]$/.test(e.localName) || e.matches(".title-text, #errorShortDesc, .dialog-title, [role=heading]")) {
        const t = e.textContent.replace(/\s+/g, " ").trim();
        if (t) {
          out.headings.push(t);
        }
      }
      if (e.shadowRoot) {
        walk(e.shadowRoot);
      }
      walk(e);
    }
  };
  try {
    doc.documentElement.namespaceURI; // XUL documents have the same API
    walk(doc.documentElement);
  } catch (x) {
    out.error = String(x) + " " + x.stack;
  }
  out.promo = [...new Set(out.promo)];
  for (const k of ["corners", "text", "links", "current"]) {
    out[k] = [...new Set(out[k])];
  }
  const seenImg = new Set();
  out.images = out.images.filter(i => !seenImg.has(i.url) && seenImg.add(i.url));
  return out;
};

// In the browser chrome: how many colours a picture has (hue spread of its coloured pixels).
var HUES = async (win, urls) => {
  const res = {};
  for (const u of urls) {
    try {
      const img = new win.Image();
      img.src = u;
      await img.decode();
      const W = Math.min(200, img.naturalWidth || 64), H = Math.min(200, img.naturalHeight || 64);
      const c = win.document.createElementNS("http://www.w3.org/1999/xhtml", "canvas");
      c.width = W;
      c.height = H;
      const x = c.getContext("2d");
      x.drawImage(img, 0, 0, W, H);
      const d = x.getImageData(0, 0, W, H).data;
      const hues = [];
      let opaque = 0;
      for (let i = 0; i < d.length; i += 4) {
        if (d[i + 3] < 128) {
          continue;
        }
        opaque++;
        const [r, g, b] = [d[i], d[i + 1], d[i + 2]].map(v => v / 255);
        const mx = Math.max(r, g, b), mn = Math.min(r, g, b), l = (mx + mn) / 2;
        const s = mx == mn ? 0 : (mx - mn) / (1 - Math.abs(2 * l - 1));
        if (s < 0.3 || mx - mn < 0.12) {
          continue;
        }
        let h;
        if (mx == r) {
          h = ((g - b) / (mx - mn)) % 6;
        } else if (mx == g) {
          h = (b - r) / (mx - mn) + 2;
        } else {
          h = (r - g) / (mx - mn) + 4;
        }
        hues.push((h * 60 + 360) % 360);
      }
      let spread = 0;
      if (hues.length >= Math.max(20, opaque * 0.03)) {
        // the smallest arc that holds 96 % of the coloured pixels
        hues.sort((a, b) => a - b);
        const n = hues.length, keep = Math.ceil(n * 0.96);
        let best = 360;
        for (let i = 0; i < n; i++) {
          const j = i + keep - 1;
          const arc = j < n ? hues[j] - hues[i] : hues[j - n] + 360 - hues[i];
          best = Math.min(best, arc);
        }
        spread = best;
      }
      res[u] = { spread: Math.round(spread), coloured: hues.length, opaque };
    } catch (e) {
      res[u] = { error: String(e) };
    }
  }
  return res;
};
