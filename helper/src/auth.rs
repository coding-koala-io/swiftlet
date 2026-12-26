// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at http://mozilla.org/MPL/2.0/.
//! Small crypto helpers: SHA-256, HMAC-SHA256, hex, random nonces and the
//! exact strings both sides sign. The browser must compute the same strings
//! (see BROWSER-SIDE.md).

use sha2::{Digest, Sha256};

pub const HELLO_LABEL: &str = "swiftlet-agent-hello-v2";
pub const PROOF_LABEL: &str = "swiftlet-agent-proof-v2";
pub const REQUEST_LABEL: &str = "swiftlet-agent-request-v2";
pub const REPLY_LABEL: &str = "swiftlet-agent-reply-v2";

pub fn sha256(data: &[u8]) -> [u8; 32] {
    let mut h = Sha256::new();
    h.update(data);
    h.finalize().into()
}

/// HMAC-SHA256 (RFC 2104) with a 32-byte key.
pub fn hmac(key: &[u8; 32], msg: &[u8]) -> [u8; 32] {
    let mut ipad = [0x36u8; 64];
    let mut opad = [0x5cu8; 64];
    for i in 0..32 {
        ipad[i] ^= key[i];
        opad[i] ^= key[i];
    }
    let mut inner = Sha256::new();
    inner.update(ipad);
    inner.update(msg);
    let inner: [u8; 32] = inner.finalize().into();
    let mut outer = Sha256::new();
    outer.update(opad);
    outer.update(inner);
    outer.finalize().into()
}

/// The key both sides use: SHA-256 of the token text. The browser stores
/// only this hash, so it can compute proofs without keeping the token.
pub fn key_from_token(token: &str) -> [u8; 32] {
    sha256(token.as_bytes())
}

// The four signed texts of BROWSER-SIDE.md version 2. Every field is
// fixed-format (client name, decimal port, 64 hex digits, a path without
// spaces or line breaks), so a text can never be read as a different one.

/// Signed by the helper in the hello, so the browser can tell the real app
/// from a program that only knows its name.
pub fn hello_message(client: &str, port: u16, nonce_hex: &str) -> String {
    format!("{HELLO_LABEL}\n{client}\n{port}\n{nonce_hex}")
}

pub fn proof_message(client: &str, port: u16, nonce_hex: &str, challenge_hex: &str) -> String {
    format!("{PROOF_LABEL}\n{client}\n{port}\n{nonce_hex}\n{challenge_hex}")
}

pub fn request_message(client: &str, port: u16, challenge_hex: &str, path: &str, body: &[u8]) -> String {
    format!("{REQUEST_LABEL}\n{client}\n{port}\n{challenge_hex}\n{path}\n{}", hex(&sha256(body)))
}

pub fn reply_message(client: &str, port: u16, challenge_hex: &str, status: u16, request_body: &[u8], reply_body: &[u8]) -> String {
    format!(
        "{REPLY_LABEL}\n{client}\n{port}\n{challenge_hex}\n{status}\n{}\n{}",
        hex(&sha256(request_body)),
        hex(&sha256(reply_body))
    )
}

pub fn hex(bytes: &[u8]) -> String {
    const D: &[u8; 16] = b"0123456789abcdef";
    let mut s = String::with_capacity(bytes.len() * 2);
    for b in bytes {
        s.push(D[(b >> 4) as usize] as char);
        s.push(D[(b & 15) as usize] as char);
    }
    s
}

/// Parses exactly 64 lowercase hex digits.
pub fn unhex32(s: &str) -> Option<[u8; 32]> {
    let b = s.as_bytes();
    if b.len() != 64 {
        return None;
    }
    let mut out = [0u8; 32];
    for i in 0..32 {
        let v = |c: u8| match c {
            b'0'..=b'9' => Some(c - b'0'),
            b'a'..=b'f' => Some(c - b'a' + 10),
            _ => None,
        };
        out[i] = (v(b[2 * i])? << 4) | v(b[2 * i + 1])?;
    }
    Some(out)
}

/// Constant-time comparison.
pub fn ct_eq(a: &[u8; 32], b: &[u8; 32]) -> bool {
    let mut d = 0u8;
    for i in 0..32 {
        d |= a[i] ^ b[i];
    }
    d == 0
}

pub fn random32() -> Option<[u8; 32]> {
    let mut b = [0u8; 32];
    getrandom::fill(&mut b).ok()?;
    Some(b)
}

pub fn base64(data: &[u8]) -> String {
    const T: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut s = String::with_capacity((data.len() + 2) / 3 * 4);
    for c in data.chunks(3) {
        let n = (c[0] as u32) << 16 | (*c.get(1).unwrap_or(&0) as u32) << 8 | *c.get(2).unwrap_or(&0) as u32;
        s.push(T[(n >> 18) as usize & 63] as char);
        s.push(T[(n >> 12) as usize & 63] as char);
        s.push(if c.len() > 1 { T[(n >> 6) as usize & 63] as char } else { '=' });
        s.push(if c.len() > 2 { T[n as usize & 63] as char } else { '=' });
    }
    s
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn hmac_rfc4231_case2_shape() {
        // RFC 4231 test case 2 uses a short key "Jefe"; pad it to our 32-byte key form.
        let mut k = [0u8; 32];
        k[..4].copy_from_slice(b"Jefe");
        assert_eq!(
            hex(&hmac(&k, b"what do ya want for nothing?")),
            "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843"
        );
    }
    /// The example in BROWSER-SIDE.md (computed independently with Python's hmac).
    #[test]
    fn browser_side_vectors() {
        let k = key_from_token("example-token-0123456789abcdefghijklmnopqrstuv");
        assert_eq!(hex(&k), "b6874d09c99a3b02e337d9ba7367e178fd7410749b320a78028b715a6428e09d");
        let (n, c) = ("11".repeat(32), "22".repeat(32));
        let req = br#"{"jsonrpc":"2.0","id":"swiftlet-agent-0","method":"tools/list","params":{}}"#;
        let rep = br#"{"jsonrpc":"2.0","id":"swiftlet-agent-0","result":{"tools":[]}}"#;
        let mac = |t: String| hex(&hmac(&k, t.as_bytes()));
        assert_eq!(mac(hello_message("codex", 49731, &n)), "c9bb62838a79d31e2b05e1d7c89aa58519e8dcfd3d4f52ae7cf1ebd809c094ad");
        assert_eq!(mac(proof_message("codex", 49731, &n, &c)), "d1ca1ecc260ac1eb47c5a3b065e2151da11b51459a6354118165e84dbf22169b");
        assert_eq!(mac(request_message("codex", 49731, &c, "/mcp", req)), "221f64c8e3481768ca63d985761ea1f78265bb6ac9e535ec32d29150c13312a9");
        assert_eq!(mac(reply_message("codex", 49731, &c, 200, req, rep)), "9972dcd912e09ad4dd840520042c028514f6eea9029024770b32c69398eb4dc2");
    }
    #[test]
    fn b64() {
        assert_eq!(base64("Hello, 世界".as_bytes()), "SGVsbG8sIOS4lueVjA==");
        assert_eq!(base64(b" padded "), "IHBhZGRlZCA=");
    }
}
