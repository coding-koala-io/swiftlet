// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at http://mozilla.org/MPL/2.0/.
// Local test server of the tab-sleep rig. Binds 127.0.0.1 only.
// Usage: node server.mjs [port]   (default 8809)
import http from "node:http";
import fs from "node:fs";

const port = Number(process.argv[2] || process.env.FFP_PORT_SERVER);
// The test video is Mozilla's picture-in-picture test file. It is not in this project: it is read
// from the Firefox source tree (config.json "firefox_source", passed as FFP_FIREFOX_SOURCE), or
// from FFP_TEST_VIDEO.
const VIDEO = process.env.FFP_TEST_VIDEO ||
  `${process.env.FFP_FIREFOX_SOURCE || "."}/toolkit/components/pictureinpicture/tests/test-video-long.mp4`;

function page(title, body = "", head = "") {
  return `<!doctype html><html><head><meta charset="utf-8"><title>${title}</title>${head}</head><body>${body}</body></html>`;
}

// 20 seconds of a quiet 440 Hz tone, 8 kHz mono 16 bit.
function tone() {
  const rate = 8000, seconds = 20, n = rate * seconds;
  const buf = Buffer.alloc(44 + n * 2);
  buf.write("RIFF", 0); buf.writeUInt32LE(36 + n * 2, 4); buf.write("WAVE", 8);
  buf.write("fmt ", 12); buf.writeUInt32LE(16, 16); buf.writeUInt16LE(1, 20);
  buf.writeUInt16LE(1, 22); buf.writeUInt32LE(rate, 24); buf.writeUInt32LE(rate * 2, 28);
  buf.writeUInt16LE(2, 32); buf.writeUInt16LE(16, 34); buf.write("data", 36);
  buf.writeUInt32LE(n * 2, 40);
  for (let i = 0; i < n; i++) {
    buf.writeInt16LE(Math.round(Math.sin((2 * Math.PI * 440 * i) / rate) * 3000), 44 + i * 2);
  }
  return buf;
}
const TONE = tone();
const open = new Set();

const server = http.createServer((req, res) => {
  const url = new URL(req.url, `http://127.0.0.1:${port}`);
  const q = url.searchParams;
  const title = q.get("title") || url.pathname.slice(1) || "page";
  const headers = { "Cache-Control": "no-store", "Content-Type": "text/html; charset=utf-8" };
  const send = (body, extra = {}) => {
    res.writeHead(200, { ...headers, ...extra });
    res.end(body);
  };
  switch (url.pathname) {
    case "/page":
      return send(page(title, `<p>${title}</p>`));
    case "/hello":
      return send(page(title, "hello"));
    case "/tall":
      // Scrolls itself once (to ?scroll=), then shows its scroll position in
      // its title. history.state marks "already scrolled", so a page loaded
      // again by session restore does not scroll itself.
      return send(page(title, `<div style="height:20000px;background:linear-gradient(white,#ccf)">${title}</div>`,
        `<script>
          addEventListener("load", () => {
            if (!history.state) { scrollTo(0, ${Number(q.get("scroll") || 0)}); history.replaceState({ scrolled: 1 }, ""); }
          });
          addEventListener("scroll", () => { document.title = "y=" + Math.round(scrollY); });
        </script>`));
    case "/form": {
      // The field named by ?field= gets the focus; typing shows in the title.
      const field = (q.get("field") || "name").replace(/\W/g, "");
      return send(page(title,
        `<form action="/page" method="get"><input id="name" name="title" value="">` +
        `<textarea id="notes" name="notes"></textarea><input id="pw" type="password">` +
        `<div id="rich" contenteditable="true" style="min-height:2em"></div><button id="send">Send</button></form>` +
        `<script>const f = () => document.getElementById("${field}").focus(); f(); addEventListener("focus", f);` +
        ` addEventListener("input", () => { document.title = "typed"; });</script>`));
    }
    case "/edit": {
      // Editors and fields session restore does not collect. ?kind= picks
      // one; it gets the focus; typing shows "typed" in the title.
      const kind = (q.get("kind") || "rich").replace(/\W/g, "");
      const cache = q.get("cache") ? { "Cache-Control": "max-age=600" } : {};
      const common = `const typed = () => { document.title = "typed"; };
        addEventListener("input", typed, true);
        addEventListener("pageshow", e => { if (e.persisted) document.title = "back " + (field().value ?? field().textContent).length; });
        const go = () => field().focus(); addEventListener("load", go); addEventListener("focus", go);`;
      const kinds = {
        rich: [`<div id="f" contenteditable="true" style="min-height:2em"></div>`, `window.field = () => document.getElementById("f");`],
        pw: [`<input id="f" type="password">`, `window.field = () => document.getElementById("f");`],
        card: [`<input id="f" autocomplete="cc-number" name="cardnumber">`, `window.field = () => document.getElementById("f");`],
        off: [`<input id="f" autocomplete="off" name="q">`, `window.field = () => document.getElementById("f");`],
        design: [``, `document.designMode = "on"; window.field = () => document.body;`],
        shadow: [`<text-box id="host"></text-box>`,
          `customElements.define("text-box", class extends HTMLElement { constructor() { super();
             const root = this.attachShadow({ mode: "closed" }); root.innerHTML = "<textarea></textarea>"; this.t = root.firstChild; } });
           window.field = () => document.getElementById("host").t;`],
        // An editor that draws its own text: it takes each key out of a
        // hidden text area at once (own) or a moment later (ownlater).
        own: [`<div id="drawn"></div><textarea id="f" style="opacity:0;width:1px;height:1px"></textarea>`,
          `window.field = () => document.getElementById("f");
           field().addEventListener("input", () => { document.getElementById("drawn").append(field().value); field().value = ""; });`],
        ownlater: [`<div id="drawn"></div><textarea id="f" style="opacity:0;width:1px;height:1px"></textarea>`,
          `window.field = () => document.getElementById("f");
           field().addEventListener("input", () => setTimeout(() => { document.getElementById("drawn").append(field().value); field().value = ""; }, 0));`],
        // A chat box: Enter sends the message and empties the box.
        chat: [`<div id="log"></div><div id="f" contenteditable="true" style="min-height:2em"></div>`,
          `window.field = () => document.getElementById("f");
           field().addEventListener("keydown", e => { if (e.key == "Enter") { e.preventDefault();
             const m = document.createElement("p"); m.textContent = field().textContent; document.getElementById("log").append(m);
             field().textContent = ""; document.title = "sent"; } });`],
        // The page takes the edited element away soon after the typing.
        remove: [`<div id="f" contenteditable="true" style="min-height:2em"></div>`,
          `window.field = () => document.getElementById("f") ?? document.body;
           addEventListener("input", () => setTimeout(() => { document.getElementById("f")?.remove(); document.title = "removed"; }, 1500), { once: true });`],
        // The page tries to stop every key and input event from being seen.
        stop: [`<input id="f" type="password">`,
          `window.field = () => document.getElementById("f");
           for (const t of ["keydown", "keypress", "keyup", "beforeinput", "input", "textInput", "compositionstart", "compositionend"]) {
             for (const target of [window, document]) { target.addEventListener(t, e => { e.stopImmediatePropagation(); e.stopPropagation(); }, true);
               target.addEventListener(t, e => { e.stopImmediatePropagation(); e.stopPropagation(); }, false); } }`],
      };
      const [body, script] = kinds[kind];
      return send(page(title, body, `<script>${common} addEventListener("DOMContentLoaded", () => { ${script} });</script>`), cache);
    }
    case "/frames": {
      // Two frames from two other sites (site-a.test, site-b.test): a
      // password field and a rich editor. The Tab key moves the focus into
      // frame a's field, a second Tab into frame b's.
      const host = req.headers.host.split(":")[1] || port;
      const css = "position:absolute;left:0;width:400px;height:100px;border:0";
      return send(page(title,
        `<iframe id="a" style="${css};top:0" src="http://site-a.test:${host}/frame?kind=pw"></iframe>` +
        `<iframe id="b" style="${css};top:200px" src="http://site-b.test:${host}/frame?kind=rich"></iframe>`,
        `<script>addEventListener("message", e => { if (e.data == "typed" || e.data == "empty") document.title = e.data; });</script>`));
    }
    case "/frame": {
      // The field fills the top 300 x 40 px of the frame.
      const rich = q.get("kind") == "rich";
      const css = "position:absolute;left:0;top:0;width:300px;height:40px;margin:0";
      return send(page("frame", rich ? `<div id="f" contenteditable="true" style="${css}"></div>` : `<input id="f" type="password" style="${css}">`,
        `<script>const f = () => document.getElementById("f");
          addEventListener("input", () => parent.postMessage("typed", "*"));</script>`));
    }
    case "/postform":
      // A form sent with POST; Enter sends it.
      return send(page(title, `<form method="post" action="/posted"><input id="f" name="name"></form>`,
        `<script>const go = () => document.getElementById("f").focus(); addEventListener("load", go); addEventListener("focus", go);
          addEventListener("input", () => { document.title = "typed"; });</script>`));
    case "/posted": {
      let size = 0;
      req.on("data", d => (size += d.length));
      req.on("end", () => send(page(req.method == "POST" ? "posted" : "not posted", `answer to a ${req.method} of ${size} bytes`)));
      return undefined;
    }
    case "/requests": {
      // ?mode=upload: a key press sends 1 MB, the answer never comes;
      // stream: a key press starts an answer that keeps arriving;
      // poll: the page itself starts a long request 4 s after loading.
      const mode = (q.get("mode") || "upload").replace(/\W/g, "");
      const start = {
        upload: `fetch("/hold", { method: "POST", body: "x".repeat(1 << 20) }).catch(() => {});`,
        stream: `fetch("/stream").then(async r => { const rd = r.body.getReader(); let n = 0;
                   for (;;) { const { done, value } = await rd.read(); if (done) break; n += value.length; window.got = n; } }).catch(() => {});`,
        poll: `fetch("/hold").catch(() => {});`,
      }[mode];
      const trigger = mode == "poll"
        ? `setTimeout(() => { ${start} document.title = "polling"; }, 4000);`
        : `addEventListener("keydown", () => { if (!window.started) { window.started = 1; ${start} } document.title = "user acted"; });`;
      // No field to type into: only the request can keep the tab awake.
      return send(page(title, `requests ${mode}`, `<script>${trigger}</script>`));
    }
    case "/hold":
      // Reads what is sent and never answers (until the test ends).
      req.resume();
      open.add(res);
      req.on("close", () => open.delete(res));
      return undefined;
    case "/stream": {
      // An answer that keeps arriving: a few bytes every 300 ms for 3 minutes.
      res.writeHead(200, { "Content-Type": "text/plain", "Cache-Control": "no-store" });
      let n = 0;
      const timer = setInterval(() => {
        res.write("part of the answer\n");
        if (++n >= 600) {
          clearInterval(timer);
          res.end();
        }
      }, 300);
      req.on("close", () => clearInterval(timer));
      return undefined;
    }
    case "/perf": {
      // Counts input events; the title shows how many and how long from
      // the first to the last. ?kind=textarea|rich; the field starts with
      // 20 KB of text.
      const rich = q.get("kind") == "rich";
      const text = "lorem ipsum dolor sit amet ".repeat(800);
      return send(page(title, rich ? `<div id="f" contenteditable="true">${text}</div>` : `<textarea id="f" cols="80" rows="10">${text}</textarea>`,
        `<script>const go = () => { const f = document.getElementById("f"); f.focus(); };
          addEventListener("load", go); addEventListener("focus", go);
          // ms: from the first input of this burst of keys (a pause of
          // 300 ms starts a new burst) to the last.
          let n = 0, first = 0, last = -1e9;
          addEventListener("input", () => { const t = performance.now(); if (t - last > 300) first = t; last = t; n++;
            document.title = "n=" + n + " ms=" + (t - first).toFixed(1); });</script>`));
    }
    case "/beforeunload":
      // Asks "leave this page?"; pages may ask only after the user did
      // something, so it has a field to type into.
      return send(page(title, `asks before leaving <input id="name">`,
        `<script>addEventListener("beforeunload", e => { e.preventDefault(); e.returnValue = "x"; });` +
        ` addEventListener("load", () => document.getElementById("name").focus());` +
        ` addEventListener("focus", () => document.getElementById("name").focus());` +
        ` addEventListener("keydown", () => { document.title = "user acted"; });</script>`));
    case "/audio":
      return send(page(title, `<audio id="a" src="/tone.wav" loop autoplay onplaying="document.title='playing'"></audio>`));
    case "/call":
      // A call: two connected peer connections with a data channel.
      return send(page(title, "call", `<script>
        (async () => {
          const a = new RTCPeerConnection(), b = new RTCPeerConnection();
          a.onicecandidate = e => e.candidate && b.addIceCandidate(e.candidate);
          b.onicecandidate = e => e.candidate && a.addIceCandidate(e.candidate);
          const ch = a.createDataChannel("x");
          ch.onopen = () => { document.title = "call on"; };
          await a.setLocalDescription(); await b.setRemoteDescription(a.localDescription);
          await b.setLocalDescription(); await a.setRemoteDescription(b.localDescription);
          window.pcs = [a, b, ch];
        })().catch(e => { document.title = "call error " + e; });
      </script>`));
    case "/tone.wav":
      res.writeHead(200, { "Content-Type": "audio/wav", "Content-Length": TONE.length });
      return res.end(TONE);
    case "/video":
      if (q.get("pause")) {
        // Plays, then pauses at ?pause= seconds (a video the user stopped).
        return send(page(title, `<video id="v" src="/video.mp4" muted autoplay width="320" height="180"></video>`,
          `<script>addEventListener("DOMContentLoaded", () => { const v = document.getElementById("v");
            v.addEventListener("timeupdate", () => { if (!v.paused && v.currentTime >= ${Number(q.get("pause"))}) { v.pause(); v.muted = false; document.title = "paused at " + Math.floor(v.currentTime); } }); });</script>`));
      }
      if (q.get("still")) {
        // Never played: at its start.
        return send(page(title, `<video id="v" src="/video.mp4" muted preload="auto" width="320" height="180" onloadeddata="document.title='ready'"></video>`));
      }
      return send(page(title, `<video id="v" src="/video.mp4" loop muted autoplay width="320" height="180" onplaying="document.title='playing'"></video>`));
    case "/video.mp4": {
      const data = fs.readFileSync(VIDEO);
      res.writeHead(200, { "Content-Type": "video/mp4", "Content-Length": data.length });
      return res.end(data);
    }
    case "/mic":
      // Microphone (fake device in the test profile): a recording or call.
      return send(page(title, "mic",
        `<script>navigator.mediaDevices.getUserMedia({audio: true}).then(s => { window.stream = s; document.title = "mic on"; },` +
        ` e => { document.title = "mic error " + e.name; });</script>`));
    case "/slow":
      // Never finishes loading (until the test ends).
      res.writeHead(200, headers);
      res.write(`<!doctype html><title>${title}</title><body>loading...`);
      open.add(res);
      req.on("close", () => open.delete(res));
      return undefined;
    case "/download": {
      // A slow attachment: 1 KB every 200 ms for about 2 minutes.
      res.writeHead(200, {
        "Content-Type": "application/octet-stream",
        "Content-Disposition": 'attachment; filename="tabsleep-test.bin"',
        "Content-Length": 600 * 1024,
      });
      let sent = 0;
      const timer = setInterval(() => {
        res.write(Buffer.alloc(1024, 65));
        if (++sent >= 600) {
          clearInterval(timer);
          res.end();
        }
      }, 200);
      req.on("close", () => clearInterval(timer));
      return undefined;
    }
    case "/raw":
      // Pages given in the address: the HTML in ?b64= (base64url).
      return send(Buffer.from(q.get("b64") || "", "base64url").toString("utf-8"));
    case "/hang":
      // A request that never answers (until the test ends).
      res.writeHead(200, { "Content-Type": "text/plain" });
      res.write(" ");
      open.add(res);
      req.on("close", () => open.delete(res));
      return undefined;
    case "/worker.js":
      // A dedicated worker doing a long job (it counts).
      res.writeHead(200, { "Content-Type": "text/javascript", "Cache-Control": "no-store" });
      return res.end("let n = 0; setInterval(() => postMessage(++n), 200);");
    default:
      res.writeHead(404, headers);
      return res.end("not found");
  }
});
server.listen(port, "127.0.0.1", () => console.log(`tab-sleep server on 127.0.0.1:${port}`));
