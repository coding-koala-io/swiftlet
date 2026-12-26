// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at http://mozilla.org/MPL/2.0/.
// External client checks against a running ai-dev browser: real HTTP requests
// from another process (Node's fetch, like the AI applications use), plus raw
// sockets for headers fetch will not send. Usage: node client_test.mjs <port> <token>
import net from "node:net";

const [port, token] = process.argv.slice(2);
const url = `http://127.0.0.1:${port}/mcp`;
const results = [];
const record = (name, ok, detail) => results.push({ name, ok, detail });

async function post(message, headers = {}, signal) {
  const r = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json, text/event-stream",
      Authorization: `Bearer ${token}`,
      ...headers,
    },
    body: JSON.stringify(message),
    signal,
  });
  const text = await r.text();
  return { status: r.status, headers: r.headers, json: text ? JSON.parse(text) : null };
}

function raw(text) {
  return new Promise(resolve => {
    const s = net.connect(Number(port), "127.0.0.1", () => s.write(text));
    let data = "";
    s.on("data", d => (data += d));
    s.on("close", () => resolve(data));
    s.on("error", e => resolve(`error ${e.code}`));
  });
}
const status = text => Number(text.split(" ")[1]);
const req = (lines, body = "") =>
  `POST /mcp HTTP/1.1\r\n${lines.join("\r\n")}\r\nContent-Length: ${Buffer.byteLength(body)}\r\n\r\n${body}`;
const PING = JSON.stringify({ jsonrpc: "2.0", id: 1, method: "ping" });
const good = [`Host: 127.0.0.1:${port}`, "Content-Type: application/json", `Authorization: Bearer ${token}`];

// Security checks with real requests.
record("good raw request -> 200", status(await raw(req(good, PING))) == 200);
record("wrong Host -> 403", status(await raw(req([`Host: evil.example:${port}`, ...good.slice(1)], PING))) == 403);
record("Origin header -> 403", status(await raw(req([...good, "Origin: https://evil.example"], PING))) == 403);
record("Origin: null -> 403", status(await raw(req([...good, "Origin: null"], PING))) == 403);
record("no token -> 401", status(await raw(req(good.slice(0, 2), PING))) == 401);
record("wrong token -> 401", status(await raw(req([...good.slice(0, 2), "Authorization: Bearer AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"], PING))) == 401);
record("text/plain -> 415", status(await raw(req([good[0], "Content-Type: text/plain", good[2]], PING))) == 415);
const pre = await raw(`OPTIONS /mcp HTTP/1.1\r\nHost: 127.0.0.1:${port}\r\nOrigin: https://evil.example\r\nAccess-Control-Request-Method: POST\r\n\r\n`);
record("CORS preflight -> 403, no CORS headers", status(pre) == 403 && !/access-control/i.test(pre), pre.split("\r\n")[0]);
record("GET -> 405", status(await raw(`GET /mcp HTTP/1.1\r\nHost: 127.0.0.1:${port}\r\n\r\n`)) == 405);
record("body over 1 MiB (headers only) -> 413", status(await raw(`POST /mcp HTTP/1.1\r\n${good.join("\r\n")}\r\nContent-Length: 2000000\r\n\r\n`)) == 413);
record("malformed JSON -> 400", status(await raw(req(good, "{oops"))) == 400);
record("garbage -> 400", status(await raw("\x00\x01garbage\r\n\r\n")) == 400);

// MCP over Node fetch (undici sends sec-fetch-mode and keeps no Origin).
const init = await post({ jsonrpc: "2.0", id: 1, method: "initialize",
  params: { protocolVersion: "2025-11-25", capabilities: {}, clientInfo: { name: "node-test", version: "1" } } });
record("legacy initialize", init.status == 200 && init.json.result.protocolVersion == "2025-11-25", JSON.stringify(init.json.result.serverInfo));
const note = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
  body: JSON.stringify({ jsonrpc: "2.0", method: "notifications/initialized" }) });
record("notifications/initialized -> 202", note.status == 202);
const list = await post({ jsonrpc: "2.0", id: 2, method: "tools/list" }, { "MCP-Protocol-Version": "2025-11-25" });
record("legacy tools/list", list.json.result.tools.map(t => t.name).join(",") == "echo,slow", JSON.stringify(list.json.result.tools.map(t => t.name)));
const meta = { "io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientCapabilities": {},
  "io.modelcontextprotocol/clientInfo": { name: "node-test", version: "1" } };
const mh = m => ({ "MCP-Protocol-Version": "2026-07-28", "Mcp-Method": m });
const disc = await post({ jsonrpc: "2.0", id: 3, method: "server/discover", params: { _meta: meta } }, mh("server/discover"));
record("modern server/discover", disc.status == 200 && disc.json.result.resultType == "complete", JSON.stringify(disc.json.result.supportedVersions));
const call = await post({ jsonrpc: "2.0", id: 4, method: "tools/call", params: { name: "echo", arguments: { text: "hello" }, _meta: meta } },
  { ...mh("tools/call"), "Mcp-Name": "echo" });
record("modern tools/call echo", call.json.result.content[0].text == "hello", JSON.stringify(call.json.result));
const unknown = await post({ jsonrpc: "2.0", id: 5, method: "tools/call", params: { name: "nope", arguments: {} } }, { "MCP-Protocol-Version": "2025-11-25" });
record("unknown tool -> -32602", unknown.json.error?.code == -32602, JSON.stringify(unknown.json));
const badv = await post({ jsonrpc: "2.0", id: 6, method: "tools/list", params: { _meta: { ...meta, "io.modelcontextprotocol/protocolVersion": "2099-01-01" } } },
  { "MCP-Protocol-Version": "2099-01-01", "Mcp-Method": "tools/list" });
record("unsupported version -> 400 -32022", badv.status == 400 && badv.json.error.code == -32022, JSON.stringify(badv.json.error.data));
const nometh = await post({ jsonrpc: "2.0", id: 7, method: "foo/bar", params: { _meta: meta } }, mh("foo/bar"));
record("modern unknown method -> 404 -32601", nometh.status == 404 && nometh.json.error.code == -32601);

// Cancellation by closing the connection.
const controller = new AbortController();
const t0 = Date.now();
const slow = post({ jsonrpc: "2.0", id: 8, method: "tools/call", params: { name: "slow", arguments: {} } }, { "MCP-Protocol-Version": "2025-11-25" }, controller.signal).catch(e => e.name);
setTimeout(() => controller.abort(), 500);
record("client abort ends the call", (await slow) == "AbortError", `${Date.now() - t0} ms`);

console.log(JSON.stringify(results, null, 1));
console.log(`PASSED ${results.filter(r => r.ok).length}/${results.length}`);
