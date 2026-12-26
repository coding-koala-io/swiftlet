// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at http://mozilla.org/MPL/2.0/.
//! Header mirroring required of Streamable HTTP clients by MCP 2026-07-28:
//! `Mcp-Name`, and `Mcp-Param-{Name}` for tool parameters marked `x-mcp-header`.

use crate::auth;
use serde_json::Value;

pub type HeaderSpec = Vec<(String, Vec<String>)>;

fn tchar(c: u8) -> bool {
    c.is_ascii_alphanumeric() || b"!#$%&'*+-.^_`|~".contains(&c)
}

fn count_all(v: &Value) -> usize {
    match v {
        Value::Object(m) => m.iter().map(|(k, x)| (k == "x-mcp-header") as usize + count_all(x)).sum(),
        Value::Array(a) => a.iter().map(count_all).sum(),
        _ => 0,
    }
}

fn walk(schema: &Value, path: &mut Vec<String>, out: &mut HeaderSpec) -> Result<(), &'static str> {
    let Some(props) = schema.get("properties").and_then(Value::as_object) else { return Ok(()) };
    for (k, s) in props {
        path.push(k.clone());
        if let Some(h) = s.get("x-mcp-header") {
            let h = h.as_str().ok_or("x-mcp-header is not a string")?;
            if h.is_empty() || !h.bytes().all(tchar) {
                return Err("x-mcp-header is not a valid header name");
            }
            if out.iter().any(|(o, _)| o.eq_ignore_ascii_case(h)) {
                return Err("x-mcp-header is used twice");
            }
            match s.get("type").and_then(Value::as_str) {
                Some("string" | "integer" | "boolean") => {}
                _ => return Err("x-mcp-header on a non-primitive parameter"),
            }
            out.push((h.to_string(), path.clone()));
        }
        walk(s, path, out)?;
        path.pop();
    }
    Ok(())
}

/// Returns the headers a tool's inputSchema asks for, or why the tool is invalid.
pub fn spec_for(input_schema: &Value) -> Result<HeaderSpec, &'static str> {
    let mut out = Vec::new();
    walk(input_schema, &mut Vec::new(), &mut out)?;
    if count_all(input_schema) != out.len() {
        return Err("x-mcp-header outside statically reachable properties");
    }
    Ok(out)
}

/// Encodes a header value per the spec's Value Encoding rules.
pub fn encode(s: &str) -> String {
    let plain = s.bytes().all(|c| c == b'\t' || (0x20..0x7f).contains(&c))
        && !s.starts_with([' ', '\t'])
        && !s.ends_with([' ', '\t'])
        && !(s.starts_with("=?base64?") && s.ends_with("?="));
    if plain {
        s.to_string()
    } else {
        format!("=?base64?{}?=", auth::base64(s.as_bytes()))
    }
}

pub fn values(spec: &HeaderSpec, args: &Value) -> Vec<(String, String)> {
    const SAFE: i64 = (1 << 53) - 1;
    let mut out = Vec::new();
    for (name, path) in spec {
        let mut v = args;
        let mut ok = true;
        for p in path {
            match v.get(p) {
                Some(x) => v = x,
                None => {
                    ok = false;
                    break;
                }
            }
        }
        if !ok {
            continue;
        }
        let s = match v {
            Value::String(s) => s.clone(),
            Value::Bool(b) => b.to_string(),
            Value::Number(n) => match n.as_i64() {
                Some(i) if (-SAFE..=SAFE).contains(&i) => i.to_string(),
                _ => continue,
            },
            _ => continue,
        };
        out.push((format!("Mcp-Param-{name}"), encode(&s)));
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    #[test]
    fn spec_and_values() {
        let s = json!({"type":"object","properties":{"region":{"type":"string","x-mcp-header":"Region"},"q":{"type":"string"}}});
        let spec = spec_for(&s).unwrap();
        assert_eq!(values(&spec, &json!({"region":"us-west1"})), vec![("Mcp-Param-Region".into(), "us-west1".into())]);
        assert_eq!(encode("line1\nline2"), "=?base64?bGluZTEKbGluZTI=?=");
        assert_eq!(encode("=?base64?literal?="), "=?base64?PT9iYXNlNjQ/bGl0ZXJhbD89?=");
        let bad = json!({"type":"object","properties":{"a":{"type":"array","items":{"type":"string","x-mcp-header":"A"}}}});
        assert!(spec_for(&bad).is_err());
        let num = json!({"type":"object","properties":{"a":{"type":"number","x-mcp-header":"A"}}});
        assert!(spec_for(&num).is_err());
    }
}
