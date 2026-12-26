// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at http://mozilla.org/MPL/2.0/.
// Prints adblock-syntax exception rules ("@@...") for every request pattern that Firefox's
// built-in webcompat add-on (SmartBlock shims) watches with a blocking webRequest listener.
// usage: node shim_exceptions.js <path to browser/extensions/webcompat/data/shims.js>
const shims = require(require("path").resolve(process.argv[2]));
const out = new Set();
for (const s of shims) {
  if (s.disabled || s.isMissingFiles) continue;
  for (const m of s.matches || []) {
    const ent = typeof m === "string" ? { patterns: [m] } : m;
    if (!(ent.target || s.file || s.runFirst)) continue;   // the same test as lib/shims.js
    for (const p of ent.patterns) {
      const r = /^(\*|https?):\/\/([^/]+)(\/.*)$/.exec(p);
      if (!r) continue;
      let host = r[2], path = r[3];
      if (host === "*") continue;                 // any host: not expressible narrowly; skip
      host = host.replace(/^\*\./, "");
      path = path.replace(/\*+$/, "");           // trailing * is implied in adblock syntax
      out.add(`@@||${host}${path}`);
    }
  }
}
console.log([...out].sort().join("\n"));
