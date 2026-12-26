// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at http://mozilla.org/MPL/2.0/.
//! Talking to the browser (BROWSER-SIDE.md version 2).
//!
//! One TCP connection carries exactly two requests:
//! 1. the hello: {client, nonce, key}, key = HMAC(key, hello-v2|client|port|nonce)
//!    (the secret itself is not in it), so the browser tells the real app
//!    from a program that only knows its name. The browser answers with
//!    a fresh challenge and proof = HMAC(key, proof-v2|client|port|nonce|challenge),
//!    which only the real browser, listening on *this* port, can make. The
//!    browser keeps the challenge with this connection only.
//! 2. the MCP request, on the same connection, with a MAC over the challenge,
//!    the path and the body. The browser signs its reply over the challenge,
//!    the HTTP status, the request body and the reply body; the reply is
//!    checked before anything from it is used.
//! A program that takes over the port between the two never sees the
//! request: it is never sent on another connection. If the connection breaks
//! after the hello, the helper starts again with a new hello.

use crate::auth;
use crate::http::{self, Conn, HttpError, Response};
use crate::profile::{Config, Problem, Target};
use serde_json::{json, Value};
use std::net::TcpStream;
use std::time::Duration;

const HELLO_TIMEOUT: Duration = Duration::from_secs(5);
const HELLO_MAX: u64 = 4096;
pub const REPLY_HEADER: &str = "Swiftlet-Agent-Reply-Mac";

#[derive(Debug)]
pub enum UpError {
    /// Browser closed, AI control off, not set up, or not verified.
    Offline(Problem),
    /// 401/403. `signed`: the refusal of the request carried the browser's
    /// reply signature. The hello's 401/403 is never signed (the browser
    /// cannot sign for an app it does not know), so any program on the port
    /// can send it; only a signed refusal may change what the helper keeps.
    Refused { status: u16, signed: bool },
    /// The browser answered 429 to the hello twice: too many attempts right now.
    Busy,
    TimedOut,
    BadReply(&'static str),
    /// The reply had no valid signature: nothing from it may be used.
    Unconfirmed,
    Cancelled,
}

fn from_http(e: HttpError) -> UpError {
    match e {
        HttpError::Unreachable | HttpError::SendFailed => UpError::Offline(Problem::NotRunning),
        HttpError::TimedOut => UpError::TimedOut,
        HttpError::Malformed(m) => UpError::BadReply(m),
    }
}

enum Hello {
    /// Proven; the connection is ready for the request.
    Ready(Conn, String),
    /// Proven, but the connection cannot carry the request: start again.
    Broken,
    /// 429: too many hellos at the browser now; try once more after a pause.
    Busy,
}

const BUSY_PAUSE: Duration = Duration::from_millis(1100);

/// Proves the listener on the saved port is our browser and returns the
/// connection together with the challenge that belongs to it.
fn hello(cfg: &Config, t: &Target, conn: Conn) -> Result<Hello, UpError> {
    let nonce = auth::hex(&auth::random32().ok_or(UpError::BadReply("no system randomness"))?);
    let ep = &t.endpoint;
    let key = auth::hex(&auth::hmac(&t.key, auth::hello_message(&cfg.client, ep.port, &nonce).as_bytes()));
    let body = serde_json::to_vec(&json!({"client": cfg.client, "nonce": nonce, "key": key})).unwrap();
    let not_ours = || UpError::Offline(Problem::NotVerified);
    let mut resp = conn.post(ep.port, &ep.hello, &[], &body, true, HELLO_TIMEOUT).map_err(|e| match e {
        // Anything that does not speak our hello is treated as "not our browser".
        HttpError::Malformed(_) | HttpError::TimedOut => not_ours(),
        e => from_http(e),
    })?;
    if resp.status == 429 {
        // Unproven like a 401; only ever leads to one more try and a fixed message.
        return Ok(Hello::Busy);
    }
    if resp.status == 401 || resp.status == 403 {
        // Probably our browser, but it does not know this client (revoked or never added).
        // Unproven, so it only ever produces a fixed message.
        return Err(UpError::Refused { status: resp.status, signed: false });
    }
    if resp.status != 200 || resp.content_type() != "application/json" {
        return Err(not_ours());
    }
    // Only a Content-Length body of at most 4 KiB is read; nothing past it.
    match resp.content_length() {
        Some(n) if n <= HELLO_MAX => {}
        _ => return Err(not_ours()),
    }
    let raw = resp.body.read_capped(HELLO_MAX).map_err(|_| not_ours())?;
    let v: Value = serde_json::from_slice(&raw).map_err(|_| not_ours())?;
    let proof = v.get("proof").and_then(Value::as_str).and_then(auth::unhex32);
    let challenge = v.get("challenge").and_then(Value::as_str).filter(|c| auth::unhex32(c).is_some());
    let (Some(proof), Some(challenge)) = (proof, challenge) else { return Err(not_ours()) };
    let expect = auth::hmac(&t.key, auth::proof_message(&cfg.client, ep.port, &nonce, challenge).as_bytes());
    if !auth::ct_eq(&proof, &expect) {
        return Err(not_ours());
    }
    let challenge = challenge.to_string();
    if resp.closes() {
        return Ok(Hello::Broken);
    }
    match resp.body.into_conn() {
        Some(conn) => Ok(Hello::Ready(conn, challenge)),
        // The browser sent more than the hello reply: it is not following the agreement.
        None => Err(UpError::BadReply("extra data after the hello reply")),
    }
}

pub enum Outcome {
    /// The final JSON-RPC message (response) for a request.
    Message(Value),
    /// 202 Accepted (for notifications).
    Accepted,
}

/// Checks the reply signature. Returns the body only if it is genuine.
fn checked_body(cfg: &Config, t: &Target, challenge: &str, request_body: &[u8], resp: &mut Response) -> Result<Vec<u8>, UpError> {
    let macs: Vec<&str> = resp.headers.iter().filter(|(k, _)| k.eq_ignore_ascii_case(REPLY_HEADER)).map(|(_, v)| v.as_str()).collect();
    let [mac] = macs.as_slice() else { return Err(UpError::Unconfirmed) };
    let Some(mac) = auth::unhex32(mac) else { return Err(UpError::Unconfirmed) };
    let raw = resp.body.read_capped(http::MAX_BODY).map_err(|e| match e {
        HttpError::TimedOut => UpError::TimedOut,
        _ => UpError::Unconfirmed,
    })?;
    let text = auth::reply_message(&cfg.client, t.endpoint.port, challenge, resp.status, request_body, &raw);
    if !auth::ct_eq(&mac, &auth::hmac(&t.key, text.as_bytes())) {
        return Err(UpError::Unconfirmed);
    }
    Ok(raw)
}

/// Sends one MCP message. `on_abort_handle` receives a clone of each socket
/// so the caller can cancel (by closing it); it returns false if the request
/// was already cancelled.
pub fn send(
    cfg: &Config,
    t: &Target,
    body: &[u8],
    extra_headers: Vec<(String, String)>,
    timeout: Duration,
    on_abort_handle: &mut dyn FnMut(TcpStream) -> bool,
) -> Result<Outcome, UpError> {
    let ep = &t.endpoint;
    let mut busy_retried = false;
    let mut attempt = 0;
    while attempt < 2 {
        let conn = Conn::connect(ep.port).map_err(from_http)?;
        if let Ok(clone) = conn.stream().try_clone() {
            if !on_abort_handle(clone) {
                http::abort(conn.stream());
                return Err(UpError::Cancelled);
            }
        }
        let (conn, challenge) = match hello(cfg, t, conn)? {
            Hello::Ready(c, ch) => (c, ch),
            Hello::Busy if !busy_retried => {
                busy_retried = true;
                std::thread::sleep(BUSY_PAUSE);
                continue;
            }
            Hello::Busy => return Err(UpError::Busy),
            Hello::Broken if attempt == 0 => {
                attempt += 1;
                continue;
            }
            Hello::Broken => return Err(UpError::BadReply("the browser closed the connection after the hello")),
        };
        let mac = auth::hmac(&t.key, auth::request_message(&cfg.client, ep.port, &challenge, &ep.path, body).as_bytes());
        let mut headers = vec![
            ("Accept".to_string(), "application/json".to_string()),
            (
                "Authorization".to_string(),
                format!("SwiftletAgent client=\"{}\", challenge=\"{}\", mac=\"{}\"", cfg.client, challenge, auth::hex(&mac)),
            ),
        ];
        headers.extend(extra_headers.iter().cloned());
        let mut resp = match conn.post(ep.port, &ep.path, &headers, body, false, timeout) {
            // The request was not fully sent, so the browser cannot have acted on it.
            Err(HttpError::SendFailed) if attempt == 0 => {
                attempt += 1;
                continue;
            }
            Err(e) => return Err(from_http(e)),
            Ok(r) => r,
        };
        let raw = checked_body(cfg, t, &challenge, body, &mut resp)?;
        // From here on the reply is known to come from the browser.
        let ct = resp.content_type();
        if resp.status == 202 {
            return Ok(Outcome::Accepted);
        }
        if ct == "text/event-stream" {
            return Err(UpError::BadReply("the browser sent a streamed reply, which version 2 does not allow"));
        }
        let parsed: Option<Value> = if ct == "application/json" { serde_json::from_slice(&raw).ok() } else { None };
        let is_rpc = parsed.as_ref().is_some_and(|v| v.get("result").is_some() || v.get("error").is_some());
        return match (resp.status, parsed) {
            (200, Some(v)) if is_rpc => Ok(Outcome::Message(v)),
            (200, _) => Err(UpError::BadReply("reply is not JSON-RPC")),
            // Modern MCP errors (400 version/header, 404 unknown method, 401/403 with a JSON-RPC body).
            (400..=499, Some(v)) if is_rpc => Ok(Outcome::Message(v)),
            (401 | 403, _) => Err(UpError::Refused { status: resp.status, signed: true }),
            _ => Err(UpError::BadReply("unexpected HTTP status")),
        };
    }
    Err(UpError::Offline(Problem::NotRunning))
}
