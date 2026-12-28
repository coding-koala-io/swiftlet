// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at http://mozilla.org/MPL/2.0/.
// Rig helpers: local test server (127.0.0.1:8833), the ai-page browser
// (headless, new temporary profile) and the real swiftlet-agent.exe helper
// spoken to over stdio like an AI app. Stops only what it started.
import { spawn } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
const WWW = path.join(path.dirname(fileURLToPath(import.meta.url)), "www");

export const BASE = path.join(process.env.FFP_WORK, "tests", "ai");
export const RUN = `${BASE}/run`;
const FIREFOX = process.env.FFP_PAGE_FIREFOX + (process.platform == "win32" ? "/firefox.exe" : "/firefox");
const HELPER = process.env.FFP_HELPER;
export const PORT = Number(process.env.FFP_PORT_PAGE);
export const sleep = ms => new Promise(r => setTimeout(r, ms));
// A rig that does a person's steps in the AI menu: the menu shows "This page"
// only while no AI call runs, so the rig starts the steps and the result is
// asked for until it is there.
export async function personSteps(h, name, args) {
  await h.call(name, args);
  for (let i = 0; i < 90; i++) {
    await sleep(1500);
    const text = (await h.call(`${name}_result`)).text;
    if (text != "pending") return text;
  }
  return "pending";
}
export const tokens = s => Math.ceil(String(s).length / 4);

export const hits = {};
export function startServer() {
  const server = http.createServer((req, res) => {
    const u = new URL(req.url, `http://127.0.0.1:${PORT}`);
    hits[u.pathname] = (hits[u.pathname] ?? 0) + 1;
    const send = (body, type = "text/html; charset=utf-8") => {
      res.writeHead(200, { "Content-Type": type });
      res.end(body);
    };
    if (u.pathname == "/img-page") {
      return send(`<!doctype html><title>Pictures</title><style>@font-face{font-family:x;src:url(/font.woff2)} body{font-family:x}</style><main><h1>Gallery</h1><p>${"Words about pictures. ".repeat(40)}</p>${[1, 2, 3, 4, 5].map(i => `<img src="/pic${i}.png" alt="">`).join("")}<video src="/clip.mp4"></video><iframe src="http://localhost:${PORT}/frame"></iframe></main>`);
    }
    if (/^\/(pic\d\.png|font\.woff2|clip\.mp4|frame)$/.test(u.pathname)) {
      res.writeHead(200, { "Content-Type": "application/octet-stream" });
      return res.end("x");
    }
    if (u.pathname == "/slow-page") {
      // Text first, then the connection stays open for 4 s.
      res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
      res.write(`<!doctype html><title>Slow</title><main><h1>Slow page</h1><p>${"The main text is here early. ".repeat(100)}</p>`);
      return setTimeout(() => res.end("<p>Late footer</p></main>"), 4000);
    }
    if (u.pathname == "/js-page") {
      // A page built by script: a shell, then the text after a fetch.
      return send(`<!doctype html><title>App</title><body><div id=app>Loading…</div><script>setTimeout(() => fetch("/api/data").then(r => r.json()).then(d => { document.getElementById("app").innerHTML = "<main><h1>" + d.title + "</h1><p>" + d.text + "</p></main>"; }), 300);</script>`);
    }
    if (u.pathname == "/api/data") {
      return setTimeout(() => send(JSON.stringify({ title: "Crate facts", text: "The answer code is JSFACT-913. ".repeat(20) }), "application/json"), 900);
    }
    if (u.pathname == "/raf-page") {
      // Like many script sites: a shell whose hidden labels already hold text,
      // and data asked for only once the page is drawn (animation frame, a
      // short start-up, then an IntersectionObserver), as a background tab never is.
      const labels = Array.from({ length: 12 }, (_, i) => `<span class=ph>City number ${i} weather forecast</span>`).join("");
      return send(`<!doctype html><title>Weather</title><style>.ph{display:none}</style><main><h1>Your weather</h1><div id=cards>${labels}<div class=skeleton></div></div></main><script>requestAnimationFrame(() => setTimeout(() => { const o = new IntersectionObserver(e => { if (!e[0].isIntersecting) return; o.disconnect(); fetch("/api/raf").then(r => r.json()).then(d => { document.getElementById("cards").innerHTML = d.cities.map(c => "<p>" + c + "</p>").join(""); }); }); o.observe(document.getElementById("cards")); }, 400));</script>`);
    }
    if (u.pathname == "/fade-page") {
      // Like script sites built with a "page mounted" fade-in: the text is in
      // the page from the start but at opacity 0 until a CSS animation runs,
      // which it never does in a tab that is not drawn.
      const rows = Array.from({ length: 8 }, (_, i) => `<p>Game ${i}: Raptors ${100 + i} Wizards ${90 + i} final score FADEFACT-${300 + i}</p>`).join("");
      return send(`<!doctype html><title>Scores</title><style>@keyframes mounted{from{opacity:0}to{opacity:1}}.page{animation:mounted .3s ease-in both}</style><header><a href="/">Home</a> <a href="/scores">Scores</a></header><main><div class=page><h1>Scoreboard</h1>${rows}</div></main>`);
    }
    if (u.pathname == "/held-fade") {
      // Like shops whose content waits for the first frame: the main part is
      // in the page at opacity 0 (with an opacity transition) and a script
      // shows it in an animation frame, which a tab that is not drawn never
      // runs. The header shows enough text that the page does not look blank.
      const nav = Array.from({ length: 12 }, (_, i) => `<a href="/c${i}">Department number ${i} of the shop</a>`).join(" ");
      const items = Array.from({ length: 12 }, (_, i) => `<li>Product ${i}: a solid oak table with four chairs, price ${100 + i} dollars HELDFACT-${700 + i}</li>`).join("");
      return send(`<!doctype html><title>Shop</title><style>.grid{opacity:0;transition:opacity .25s}.grid.on{opacity:1}</style><header><h1>The shop</h1><nav>${nav}</nav></header><main><p>Welcome to the shop, today's deals are below.</p><div class=grid><ul>${items}</ul></div></main><script>requestAnimationFrame(() => document.querySelector(".grid").classList.add("on"));</script>`);
    }
    if (u.pathname == "/held-cells") {
      // Like a score ticker: many small cards, each fading in by its own CSS
      // animation (each under 200 characters), next to text already shown.
      const text = Array.from({ length: 10 }, (_, i) => `<p>News paragraph ${i} about the season so far, with enough words to read.</p>`).join("");
      const cells = Array.from({ length: 10 }, (_, i) => `<div class=cell>Game ${i}: Hawks ${100 + i} Nets ${90 + i} final CELLFACT-${400 + i}</div>`).join("");
      return send(`<!doctype html><title>Scores</title><style>@keyframes pop{from{opacity:0}to{opacity:1}}.cell{animation:pop .2s ease-in both}</style><main><h1>Scores</h1><section>${cells}</section>${text}</main>`);
    }
    if (u.pathname == "/held-skeleton") {
      // Like a shop front: placeholders (grey gradient boxes) in the first
      // screen, filled with products only once the page is drawn
      // (IntersectionObserver), here 400 ms after that.
      const text = Array.from({ length: 8 }, (_, i) => `<p>Store news ${i}: opening hours and delivery information for this week.</p>`).join("");
      return send(`<!doctype html><title>Front</title><style>.sk{height:300px;width:900px;background:linear-gradient(to right,#eee,#fff,#eee)}</style><main><h1>Front page</h1>${text}<div id=list><div class=sk></div><div class=sk></div></div></main><script>new IntersectionObserver((e, o) => { if (!e[0].isIntersecting) return; o.disconnect(); setTimeout(() => { document.getElementById("list").innerHTML = Array.from({ length: 6 }, (_, i) => "<p>Product " + i + " lamp " + (20 + i) + " dollars SKELFACT-" + (500 + i) + "</p>").join(""); }, 400); }).observe(document.getElementById("list"));</script>`);
    }
    if (u.pathname == "/late-list") {
      // Like a shop front with much text at once, whose product lists come
      // from the site's own request before the page has loaded (a slow
      // picture keeps it loading).
      const text = Array.from({ length: 30 }, (_, i) => `<p>Shop news ${i}: opening hours, delivery areas and returns for this week.</p>`).join("");
      return send(`<!doctype html><title>Front</title><main><h1>Front</h1>${text}<ul id=list></ul><img src="/slow-img" width=10 height=10></main><script>fetch("/api/list").then(r => r.json()).then(a => { document.getElementById("list").innerHTML = a.map(t => "<li>" + t + "</li>").join(""); });</script>`);
    }
    if (u.pathname == "/api/list") {
      return setTimeout(() => send(JSON.stringify(Array.from({ length: 6 }, (_, i) => `New lower price: lamp ${i} for ${20 + i} dollars LISTFACT-${600 + i}`)), "application/json"), 600);
    }
    if (u.pathname == "/slow-img") {
      return setTimeout(() => { res.writeHead(200, { "content-type": "image/gif" }); res.end(Buffer.from("R0lGODlhAQABAAAAACw=", "base64")); }, 2500);
    }
    if (u.pathname == "/held-plain") {
      // An ordinary page: text shown at once, a tooltip and a fixed banner at
      // opacity 0, a picture box. Nothing here waits for being drawn.
      const text = Array.from({ length: 14 }, (_, i) => `<p>Plain paragraph ${i} of an ordinary article that needs no help at all.</p>`).join("");
      return send(`<!doctype html><title>Plain</title><style>.tip{position:absolute;opacity:0}.ban{position:fixed;bottom:0;opacity:0}.pic{width:900px;height:300px;background:url(/pic1.png)}</style><main><h1>Plain article</h1>${text}<div class=pic></div><span class=tip>${"Tooltip words. ".repeat(30)}</span></main><div class=ban>${"Banner words. ".repeat(30)}</div>`);
    }
    if (u.pathname == "/api/raf") {
      return setTimeout(() => send(JSON.stringify({ cities: ["Sydney 16.5 degrees RAFFACT-552", "Melbourne 14.1 degrees", "Hobart 11.0 degrees"] }), "application/json"), 300);
    }
    if (u.pathname == "/js-forever") {
      // A script app that never gets its data: little text, its own requests never end.
      return send(`<!doctype html><title>Stuck</title><main><p>Steady words: loading the app.</p></main><script>const go = () => fetch("/api/slow").then(go, go); go();</script>`);
    }
    if (u.pathname == "/api/slow") {
      return setTimeout(() => send("{}", "application/json"), 6000);
    }
    if (u.pathname == "/portal") {
      const links = Array.from({ length: 40 }, (_, i) => `<li><a href="/story${i}">Story number ${i} headline</a></li>`).join("");
      return send(`<!doctype html><title>Portal</title><header><nav><ul><li><a href="/a">NAVFACT Sport</a></li><li><a href="/b">Weather</a></li><li><a href="/c">Culture</a></li><li><a href="/d">Travel</a></li><li><a href="/e">Earth</a></li><li><a href="/f">Video</a></li><li><a href="/g">Live</a></li></ul></nav></header><main><ul>${links}</ul></main><footer>Footer text</footer>`);
    }
    if (u.pathname == "/long") {
      return send(`<!doctype html><title>Long</title><main><h1>Long page</h1>${Array.from({ length: 400 }, (_, i) => `<p>Paragraph ${i} of the long page with some words to read here.</p>`).join("")}<p>LASTPARA-77</p></main>`);
    }
    if (u.pathname == "/table-page") {
      return send(`<!doctype html><title>Table</title><main><h1>Prices</h1><ul><li>One</li><li>Two <a href="/x">link</a></li></ul><table><tr><th>Item</th><th>Price</th></tr><tr><td><a href="/cup">Cup</a></td><td>$4.50</td></tr><tr><td>Plate</td><td>$7.25</td></tr></table></main>`);
    }
    if (u.pathname == "/form.html") {
      return send(fs.readFileSync(path.join(WWW, "form.html")));
    }
    if (u.pathname == "/done") {
      const p = Object.fromEntries(u.searchParams);
      return send(`<!doctype html><title>Done</title><main><h1>Request received</h1><p>Thank you ${escape(p.name)}. A ${escape(p.colour)} sample goes to ${escape(p.email)}. Reference ORD-4711.</p></main>`);
    }
    if (u.pathname == "/search") {
      return send(`<!doctype html><title>Results</title><main><h1>Results for ${escape(u.searchParams.get("q"))}</h1><p>3 items found</p><ul><li>Blue cup $4.50</li><li>Blue plate $7.25</li><li>Blue bowl $6.00</li></ul></main>`);
    }
    if (u.pathname == "/md-page") {
      if (/text\/markdown/.test(req.headers.accept || "")) {
        return send("# Native page\n\nThis came as Markdown. Code 7731.\n", "text/markdown; charset=utf-8");
      }
      return send("<!doctype html><title>Native page</title><main><h1>Native page</h1><p>This came as HTML. Code 7731.</p></main>");
    }
    res.writeHead(404);
    res.end("not found");
  });
  const escape = s => String(s ?? "").replace(/[<>&"]/g, c => `&#${c.charCodeAt(0)};`);
  return new Promise(r => server.listen(PORT, "127.0.0.1", () => r(server)));
}

export function freeGB() {
  return os.freemem() / 2 ** 30;
}

export async function startBrowser(name, extraPrefs = []) {
  if (freeGB() < Number(process.env.FFP_MIN_FREE_GB || 12)) {
    throw new Error(`Only ${freeGB().toFixed(1)} GB free memory; need 12`);
  }
  const profile = path.join(RUN, `profile-${name}`);
  fs.rmSync(profile, { recursive: true, force: true });
  fs.mkdirSync(profile, { recursive: true });
  const prefs = [
    'user_pref("browser.shell.checkDefaultBrowser", false);',
    'user_pref("browser.startup.homepage_override.mstone", "ignore");',
    'user_pref("browser.aboutwelcome.enabled", false);',
    'user_pref("startup.homepage_welcome_url", "about:blank");',
    'user_pref("browser.startup.page", 0);',
    'user_pref("datareporting.policy.dataSubmissionEnabled", false);',
    'user_pref("toolkit.telemetry.reportingpolicy.firstRun", false);',
    'user_pref("app.update.disabledForTesting", true);',
    'user_pref("browser.bypassAutoTriggerActions", true);',
    'user_pref("browser.privacySegmentation.createdShortcut", true);',
    'user_pref("browser.shell.customIcon.perUserStartMenuShortcutCreated", true);',
    'user_pref("termsofuse.bypassNotification", true);',
    `user_pref("browser.aicontrol.allowedLocalAddresses", "127.0.0.1:${PORT}");`,
    ...extraPrefs,
  ];
  fs.writeFileSync(path.join(profile, "user.js"), prefs.join("\n") + "\n");
  const out = path.join(RUN, `result-${name}.json`);
  for (const f of [out, `${out}.port`, `${out}.stop`]) {
    fs.rmSync(f, { force: true });
  }
  const log = fs.openSync(path.join(RUN, `log-${name}.txt`), "w");
  const child = spawn(FIREFOX, ["-headless", "-no-remote", "-wait-for-browser", "-profile", profile, "-purgecaches"], {
    env: { ...process.env, AICONTROL_RIG_MODE: "bench", AICONTROL_RIG_OUT: out, MOZ_CRASHREPORTER_DISABLE: "1" },
    stdio: ["ignore", log, log],
  });
  const exited = new Promise(r => child.on("exit", code => r(code)));
  for (let i = 0; i < 600 && !fs.existsSync(`${out}.port`); i++) {
    await sleep(100);
  }
  if (!fs.existsSync(`${out}.port`)) {
    child.kill();
    throw new Error("browser did not start AI control");
  }
  fs.writeFileSync(path.join(RUN, "empty-profiles.ini"), "");
  return {
    child,
    profile,
    out,
    async stop() {
      fs.writeFileSync(`${out}.stop`, "");
      const code = await Promise.race([exited, sleep(30000).then(() => "timeout")]);
      if (code == "timeout") {
        child.kill();
      }
      return code;
    },
  };
}

export class Helper {
  constructor(profile) {
    this.pending = new Map();
    this.nextId = 1;
    this.err = "";
    this.child = spawn(HELPER, ["--client", "bench", "--profile", profile, "--profiles-ini", path.join(RUN, "empty-profiles.ini")], {
      stdio: ["pipe", "pipe", "pipe"],
    });
    let buffer = "";
    this.child.stdout.on("data", d => {
      buffer += d;
      let nl;
      while ((nl = buffer.indexOf("\n")) >= 0) {
        const line = buffer.slice(0, nl);
        buffer = buffer.slice(nl + 1);
        try {
          const msg = JSON.parse(line);
          this.pending.get(msg.id)?.(msg);
          this.pending.delete(msg.id);
        } catch (e) {}
      }
    });
    this.child.stderr.on("data", d => (this.err += d));
    this.calls = 0;
    this.replyTokens = 0;
  }
  rpc(method, params = {}, timeoutMs = 90000) {
    const id = this.nextId++;
    const message = {
      jsonrpc: "2.0", id, method,
      params: { ...params, _meta: {
        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientInfo": { name: "bench", version: "1" },
        "io.modelcontextprotocol/clientCapabilities": {},
      } },
    };
    return new Promise(resolve => {
      this.pending.set(id, resolve);
      this.child.stdin.write(JSON.stringify(message) + "\n");
      setTimeout(() => {
        if (this.pending.has(id)) {
          this.pending.delete(id);
          resolve({ timeout: true });
        }
      }, timeoutMs);
    });
  }
  /** Call a tool; returns {text, ms, isError}. Counts calls and reply tokens unless rig. */
  async call(name, args = {}) {
    const t0 = performance.now();
    const r = await this.rpc("tools/call", { name, arguments: args });
    const ms = performance.now() - t0;
    const res = r.result ?? {};
    const text = (res.content ?? []).map(b => b.text ?? "").join("\n") || (r.error ? `ERROR ${JSON.stringify(r.error)}` : r.timeout ? "TIMEOUT" : "");
    if (!name.startsWith("rig_")) {
      this.calls++;
      this.replyTokens += tokens(text);
    }
    return { text, ms, isError: !!res.isError || !!r.error || !!r.timeout };
  }
  async close() {
    this.child.stdin.end();
    await sleep(500);
    if (this.child.exitCode === null) {
      this.child.kill();
    }
  }
}
