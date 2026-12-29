/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */
// Reads an error page as a person sees it (run by test_errorpages.py as the body of a function
// whose argument is the page's document; open shadow roots included). Returns plain facts.
const doc = arguments[0] || document;
const win = doc.defaultView;
const all = [];
(function walk(root) {
  for (const e of root.querySelectorAll("*")) {
    all.push(e);
    if (e.shadowRoot) walk(e.shadowRoot);
  }
})(doc);
const shown = e => e.checkVisibility?.({ visibilityProperty: true }) && e.getBoundingClientRect().width > 0;
const text = e => (e.innerText ?? e.textContent ?? "").replace(/\s+/g, " ").trim();
const rgba = s => { const m = s.match(/rgba?\(([^)]+)\)/); if (!m) return null; const p = m[1].split(/[ ,/]+/).filter(Boolean).map(Number); return [p[0], p[1], p[2], p[3] ?? 1]; };
const parentOf = e => e.assignedSlot ?? e.parentElement ?? e.getRootNode()?.host ?? null;
function background(e) {
  const layers = [];
  for (let n = e; n && n.nodeType == 1; n = parentOf(n)) {
    const c = rgba(win.getComputedStyle(n).backgroundColor);
    if (c && c[3] > 0) layers.push(c);
    if (c && c[3] >= 1) break;
  }
  let bg = win.matchMedia("(prefers-color-scheme: dark)").matches ? [28, 27, 34] : [255, 255, 255];
  for (const l of layers.reverse()) bg = [0, 1, 2].map(i => l[i] * l[3] + bg[i] * (1 - l[3]));
  return bg;
}
const lum = c => [0, 1, 2].map(i => { const v = c[i] / 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }).reduce((n, v, i) => n + v * [0.2126, 0.7152, 0.0722][i], 0);
const ratio = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };

const visible = all.filter(e => shown(e));
const h1 = visible.filter(e => e.localName == "h1").map(text).filter(Boolean);
const intro = visible.find(e => e.id == "error-intro" || e.id == "errorShortDesc" || e.classList.contains("intro"));
const items = visible.filter(e => e.localName == "li").map(text).filter(Boolean);
const buttons = visible.filter(e => (e.localName == "button" && !e.closest?.("moz-button")) || e.localName == "moz-button")
  .filter(e => !(e.localName == "button" && e.getRootNode().host?.localName == "moz-button"))
  .map(e => ({ label: text(e) || e.getAttribute("label") || e.getAttribute("aria-label") || "", id: e.id,
               primary: e.getAttribute("type") == "primary" || e.classList.contains("primary") }));
const code = visible.find(e => e.classList?.contains("error-code") || e.id == "errorCode" || /^(Error code|Code)\b/i.test(text(e)) && text(e).length < 120 && !e.querySelector("p, div"));
const codeStyle = code && win.getComputedStyle(code);
// texts of every visible leaf with words: size and contrast
const low = [];
for (const e of visible) {
  if (![...e.childNodes].some(n => n.nodeType == 3 && n.textContent.trim())) continue;
  const s = win.getComputedStyle(e), c = rgba(s.color);
  if (!c) continue;
  const r = ratio(c, background(e));
  if (r < 4.5) low.push(`${text(e).slice(0, 40)}: ${r.toFixed(2)}`);
}
const pictures = visible.filter(e => e.localName == "img" || (e.localName == "svg" && e.classList.contains("line-picture"))).map(e => ({ src: e.currentSrc || e.src, w: Math.round(e.getBoundingClientRect().width), h: Math.round(e.getBoundingClientRect().height) }));
// the focused control as a person names it: the outermost button in the chain of shadow roots
const focused = (() => { let a = doc.activeElement; while (a && a.localName != "moz-button" && a.localName != "button" && a.shadowRoot?.activeElement) a = a.shadowRoot.activeElement; return a ? (text(a) || a.getAttribute("label") || a.id || a.localName) : null; })();
const focusHost = (() => { let a = doc.activeElement; const ids = []; while (a) { ids.push(a.id || a.localName); a = a.shadowRoot?.activeElement; } return ids; })();
return {
  url: doc.documentURI, title: doc.title, h1, intro: intro ? text(intro) : null, items, buttons,
  code: code ? text(code) : null, codeSize: codeStyle ? parseFloat(codeStyle.fontSize) : null,
  codeSelectable: codeStyle ? codeStyle.userSelect != "none" : null,
  codeLast: code ? (() => { const b = code.getBoundingClientRect(); return visible.every(e => !(e.localName == "moz-button" || e.localName == "button") || e.getBoundingClientRect().bottom <= b.top + 1); })() : null,
  lowContrast: low, pictures, focused, focusHost,
  overflow: doc.documentElement.scrollWidth - doc.documentElement.clientWidth,
  words: text(doc.body).length, body: text(doc.body).slice(0, 1500),
};
