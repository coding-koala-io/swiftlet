# What the browser must provide for swiftlet-agent — agreement version 2

The helper (swiftlet-agent 0.2) is a plain relay. Every safety decision (Host/Origin
checks, client approval, Guard, log) stays in the browser. This document is the whole
browser half; it replaces version 1, which is no longer accepted by the helper. The
words MUST / MUST NOT are requirements; the helper's tests (tests/relay.rs, "stand-in
browser") follow this text.

What changed from version 1, and why:
- One TCP connection carries exactly the hello and one MCP request. In version 1 the
  check and the request used two connections, so a program that took over the port in
  between received the full request and could invent the answer.
- Every reply to an MCP request is signed by the browser, and the helper checks it
  before using, storing or logging anything from it.
- The proof now also covers the challenge; the request MAC also covers the path.
- Streamed (SSE) replies are removed. The plain token login (`Authorization: Bearer`)
  is removed. `endpoint.json` is version 2.

## 0. Notation

- `K` = SHA-256 of the token text (UTF-8, without the trailing newline), 32 bytes.
- `HMAC(K, text)` = HMAC-SHA256 with key `K` over the UTF-8 bytes of `text`; written as
  64 lowercase hex digits.
- `hex(SHA-256(x))` = 64 lowercase hex digits.
- `\n` is one byte 0x0A. Signed texts have no trailing newline.
- `client` matches `[a-z0-9][a-z0-9_-]{0,63}`. `port` is the decimal TCP port the
  browser is **actually listening on** (no leading zeros). `nonce` and `challenge` are
  exactly 64 lowercase hex digits. `path` is the request path exactly as it appears in
  the request line (it equals `path` in endpoint.json). `status` is the 3-digit HTTP
  status code sent in the status line.

## 1. Files in the profile folder

`<profile>/aicontrol/clients/<client>.token` — written when the user adds a client in
about:ai-control. Content: the token text, 32 to 256 printable ASCII characters
(recommended: 43-char base64url of 32 random bytes), an optional trailing newline.
Revoking a client deletes the file and the stored `K`.

`<profile>/aicontrol/endpoint.json` (at most 4 KiB), written after the listener is up,
deleted on clean shutdown or when AI control is turned off:

    {"version":2,"host":"127.0.0.1","port":49731,"path":"/mcp",
     "hello":"/aicontrol/hello","pid":1234,"instance":"<random hex, new every start>"}

- `version` MUST be the number 2. The helper refuses every other version with a clear
  message and never falls back: version 1 means "update the browser", 3 or more means
  "update the helper".
- `host` MUST be exactly `127.0.0.1`. `path` and `hello` are required, start with `/`,
  at most 256 printable ASCII characters without spaces, `?` or `#`, and differ.
  `instance` (at most 128 characters) lets the helper notice a restart.
- The file may be stale after a crash; the proof makes that safe.
- Write it to a temporary name in the same folder and rename it over the old one.

### Who may read or change these files

The helper refuses (and sends nothing) unless all of this holds:

- Windows: the `aicontrol` folder, the `aicontrol/clients` folder, every token file and
  `endpoint.json` are owned by the current user (or Administrators or SYSTEM), and
  their permission list lets nobody except the current user, SYSTEM and Administrators
  read or change them (entries that only allow synchronise, read-permissions,
  read-attributes, read-extended-attributes or execute are tolerated). None of them may
  be a link or junction; files must have exactly one name (no hard links).
  **The browser MUST create `aicontrol` with inheritance switched off** (protected
  DACL) and exactly three entries: current user, SYSTEM, Administrators, each Full
  control, inherited by sub-folders and files. On this PC the real profile folder hands
  read access to a local group of sandbox accounts, and on D:\ every signed-in user may
  change files, so inheriting from the profile folder is not enough.
- Linux/macOS: no links; token files have no group/other bits (0600); `endpoint.json`
  and both folders are not writable by group or others (0700 recommended).

### The stored key is as sensitive as the token

With the plain token login gone, `K` is the only credential: anyone who has `K` can
prove to be the browser to the helper, and can send requests the browser accepts. `K`
therefore MUST be protected exactly like the token file:
- store it only inside the profile's `aicontrol` folder (same private permissions) or
  in the operating system's secret store (Windows DPAPI bound to the user, macOS
  Keychain, libsecret); never in prefs.js, session store, Sync, telemetry, crash
  reports, about:support, logs or the console;
- compare MACs in constant time; delete `K` when the client is revoked;
- never accept `K` or the token from a web page or over the network.

## 2. The connection: exactly two requests

The helper opens a TCP connection to `127.0.0.1:port` and sends, on that connection
only, (A) the hello and then (B) one MCP request. HTTP/1.1, `Content-Length` bodies,
no pipelining (B is sent only after the whole reply to A was received).

Common guard for both (as before): `Host` MUST be exactly `127.0.0.1:<port>`, no
`Origin` header, `Content-Type: application/json`. Otherwise reply 403 and close.

Browser rules for each accepted connection:
1. The first request MUST be `POST <hello>`. Anything else: reply 401 (unsigned) and close.
2. After a successful hello the connection holds exactly one challenge, bound to this
   connection and this client. There is **no shared pool**: a challenge is never
   accepted on any other connection.
3. The second request MUST be `POST <path>`, arriving within 30 seconds of the hello
   reply. Otherwise close the connection (the challenge is forgotten).
4. After replying to the second request, close the connection. A third request is
   never read.
5. The browser MAY limit open connections that have not finished their hello (for
   example 16) and close the oldest. On Windows the listening socket SHOULD be bound
   with `SO_EXCLUSIVEADDRUSE` so no other program can share the port.

If the connection breaks after the hello (the hello reply says `Connection: close`, or
the request cannot be written), the helper starts again from a new hello on a new
connection, once. It never sends the request on another connection than the one
whose hello it checked.

## 3. (A) The hello: `POST <hello>`

Request body: `{"client":"codex","nonce":"<64 lowercase hex>","key":"<64 lowercase hex>"}`

- `key = HMAC(K, "swiftlet-agent-hello-v2\n" + client + "\n" + port + "\n" + nonce)`: shows
  that the sender holds the app's key, without sending it. (Added on 23 Dec 2026: without
  it a program that only knew an app's name could use up that app's hello limit and keep
  it out, and could find out which names are connected.)

The browser MUST check that the body has exactly these three fields, that `client`
matches the name pattern and that `nonce` and `key` are exactly 64 lowercase hex digits
(otherwise 400 and close; this keeps the proof from being usable to sign any other
text). Then it MUST check `key` in constant time. For a name it does not know it MUST
do the same work with a throw-away key, and answer an unknown name, a revoked app and
a wrong key with the same `401` and the same body, so names cannot be found out.

Rate limits: hellos with a right key MAY be limited per client and in total (only the
app itself can use those up); hellos with a wrong key share one limit of their own,
answered with `429` when used up. A program without the key can therefore never use up
the limit of a real app.

Reply `200`, `Content-Type: application/json`, a `Content-Length` of at most 4096,
**no** `Connection: close`, and nothing after the body:

    {"proof":"<64 hex>","challenge":"<64 hex>"}

- `challenge`: 32 fresh random bytes as lowercase hex.
- `proof = HMAC(K, "swiftlet-agent-proof-v2\n" + client + "\n" + port + "\n" + nonce + "\n" + challenge)`

Unknown or revoked client, or wrong key: reply `401` and close (the helper then shows a
fixed "the browser refused this app" text; this reply is not signed, so it is never
trusted for anything else). `429`: the helper waits about a second and tries once more
with a new hello, then tells the app that the browser is refusing logins for a moment.

The helper reads at most 4 KiB of this reply, requires `Content-Length`, checks the
proof in constant time, and on any failure (wrong, missing, late after 5 s, not JSON,
chunked, no length) sends nothing more to that port.

## 4. (B) The MCP request: `POST <path>`

Headers the helper sends: `Host`, `Content-Type: application/json`,
`Accept: application/json`, `Content-Length`, `Connection: close`,
`MCP-Protocol-Version`, `Mcp-Method`, `Mcp-Name` (tools/call, prompts/get,
resources/read), `Mcp-Param-*` (x-mcp-header), and

    Authorization: SwiftletAgent client="codex", challenge="<hex>", mac="<hex>"

- `mac = HMAC(K, "swiftlet-agent-request-v2\n" + client + "\n" + port + "\n" + challenge + "\n" + path + "\n" + hex(SHA-256(raw body bytes as received)))`
- The browser MUST check: `client` equals the hello's client; `challenge` equals this
  connection's challenge; the MAC (constant time). The challenge is used up by this
  request whatever the outcome. On failure reply `401` (signed, see 5) and close.
- The browser MUST act only on the signed body. The `Mcp-*` headers are not signed;
  they MUST agree with the body (otherwise 400 + `-32020`, as before).
- Then the normal checks: client approval doorhanger, Guard, log.
- The JSON-RPC `id` the browser sees is chosen by the helper (`"swiftlet-agent-<n>"`);
  the reply MUST carry the same id. The helper restores the app's own id.

## 5. Every reply to the MCP request is signed

Every reply to (B), whatever the status (200, 202, 400, 401, 403, 404, 500 ...), MUST
carry exactly one header

    Swiftlet-Agent-Reply-Mac: <64 lowercase hex>

    = HMAC(K, "swiftlet-agent-reply-v2\n" + client + "\n" + port + "\n" + challenge + "\n"
                + status + "\n" + hex(SHA-256(request body)) + "\n" + hex(SHA-256(reply body)))

- `reply body` = the exact bytes of the message body (after removing chunked framing,
  if any; `Content-Length` is recommended). An empty body (202) hashes the empty string.
- `request body` = the raw body of (B) as received, so a reply cannot be moved to
  another request even inside one browser.
- The helper checks this before it relays, stores or logs anything as coming from the
  browser. A missing, repeated or wrong signature gives the app one fixed message
  ("The browser's answer could not be confirmed, so it was not used ..."); nothing from
  that reply reaches the app, the stored tool list or the log.
- Only a tool list from a checked reply is stored and served while the browser is
  closed; otherwise the helper serves its built-in copy (`src/tools.json`).

Reply content is unchanged: one JSON object, `Content-Type: application/json`.

**No streaming in version 2.** The browser answers plain JSON only, so `text/event-stream`
replies are removed: the helper sends `Accept: application/json` only and refuses a
streamed reply (even a signed one) with a fixed message. Progress notifications are
therefore not relayed. A later version that needs streaming would sign each event:
`HMAC(K, "swiftlet-agent-event-v3\n" + client + "\n" + port + "\n" + challenge + "\n" + seq + "\n" + hex(SHA-256(event data)))`
with `seq` counting from 0 and the final response event marked, so events cannot be
dropped, reordered or cut off unnoticed.

## 6. Cancellation and closing

The helper never half-closes: it never shuts down its sending side while it still
wants a reply. Any end of the connection from the helper's side (FIN or reset) before
the browser has written its reply means **cancel this request**: stop the tool, send
nothing more. No cancel message is sent to the browser.

When the AI app closes the helper's input, the helper waits up to 2 seconds for
replies on their way, then closes the remaining connections (cancelling them).

## 7. MCP version the browser speaks

Modern MCP **2026-07-28**, stateless: no `initialize`, no `Mcp-Session-Id`. Each request
carries `_meta["io.modelcontextprotocol/protocolVersion"]`, `.../clientCapabilities` and
usually `.../clientInfo`. The browser must implement `server/discover`, `tools/list`,
`tools/call`, validate header/body agreement (400 + `-32020`), answer unknown versions
with 400 + `-32022`, unknown methods with 404 + `-32601` — all signed as in 5.

Older apps that still use `initialize` are bridged by the helper: it answers
`initialize` itself and adds the `_meta` fields to every request, so the browser never
sees the older style through the helper.

**Apps that connect directly by web address are no longer supported**: the plain
`Authorization: Bearer <token>` login is removed. The browser MUST answer any request
without the hello and `SwiftletAgent` authorization of this document with 401.

## 8. Tool list

The helper answers `subscriptions/listen` itself and sends
`notifications/tools/list_changed` when a newly started browser (new `instance`) has a
different tool list than the app last saw. When the browser is unreachable it serves the
last checked list it saw, or the built-in copy in `src/tools.json`, which must be kept
in step with the browser's real tools (same repository, same build).

## 9. Example (test vectors)

Token text `example-token-0123456789abcdefghijklmnopqrstuv`, client `codex`, port
`49731`, nonce = `11` repeated 32 times, challenge = `22` repeated 32 times, path `/mcp`,
request body `{"jsonrpc":"2.0","id":"swiftlet-agent-0","method":"tools/list","params":{}}`,
reply body `{"jsonrpc":"2.0","id":"swiftlet-agent-0","result":{"tools":[]}}`, status 200:

    K       = b6874d09c99a3b02e337d9ba7367e178fd7410749b320a78028b715a6428e09d
    key     = c9bb62838a79d31e2b05e1d7c89aa58519e8dcfd3d4f52ae7cf1ebd809c094ad
    proof   = d1ca1ecc260ac1eb47c5a3b065e2151da11b51459a6354118165e84dbf22169b
    mac     = 221f64c8e3481768ca63d985761ea1f78265bb6ac9e535ec32d29150c13312a9
    reply   = 9972dcd912e09ad4dd840520042c028514f6eea9029024770b32c69398eb4dc2

(checked by `auth::tests::browser_side_vectors`.)
