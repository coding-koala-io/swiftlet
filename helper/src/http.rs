// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at http://mozilla.org/MPL/2.0/.
//! A deliberately small, strict HTTP/1.1 client for 127.0.0.1 only.
//! A connection carries at most two requests (the hello, then one MCP
//! request); see BROWSER-SIDE.md version 2.

use std::io::{self, BufRead, BufReader, Read, Write};
use std::net::{Ipv4Addr, Shutdown, SocketAddr, TcpStream};
use std::time::{Duration, Instant};

pub const MAX_HEAD: usize = 32 * 1024;
pub const MAX_HEADERS: usize = 100;
pub const MAX_BODY: u64 = 64 * 1024 * 1024;
const CONNECT_TIMEOUT: Duration = Duration::from_secs(2);

#[derive(Debug)]
pub enum HttpError {
    /// Nothing is listening, or the connection was refused/reset before a reply.
    Unreachable,
    TimedOut,
    /// The other side sent something that is not strict HTTP/1.1, or too much of it.
    Malformed(&'static str),
    /// The request could not be written completely (so the other side cannot have acted on it).
    SendFailed,
}

/// A reader that enforces an overall deadline on every read.
pub struct Timed {
    stream: TcpStream,
    deadline: Instant,
}

impl Read for Timed {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        let now = Instant::now();
        if now >= self.deadline {
            return Err(io::ErrorKind::TimedOut.into());
        }
        let left = (self.deadline - now).max(Duration::from_millis(1));
        self.stream.set_read_timeout(Some(left))?;
        self.stream.read(buf)
    }
}

pub struct Response {
    pub status: u16,
    pub headers: Vec<(String, String)>,
    pub body: Body,
}

impl Response {
    pub fn header(&self, name: &str) -> Option<&str> {
        self.headers
            .iter()
            .find(|(k, _)| k.eq_ignore_ascii_case(name))
            .map(|(_, v)| v.as_str())
    }
    pub fn content_type(&self) -> String {
        self.header("content-type")
            .unwrap_or("")
            .split(';')
            .next()
            .unwrap_or("")
            .trim()
            .to_ascii_lowercase()
    }
}

enum Framing {
    Length(u64),
    Chunked { left_in_chunk: u64, done: bool },
    Close,
}

pub struct Body {
    r: BufReader<Timed>,
    framing: Framing,
    total: u64,
    cap: u64,
}

/// An open connection to 127.0.0.1, ready for the next request.
pub struct Conn {
    r: BufReader<Timed>,
}

fn map_io(e: io::Error) -> HttpError {
    match e.kind() {
        io::ErrorKind::TimedOut | io::ErrorKind::WouldBlock => HttpError::TimedOut,
        io::ErrorKind::InvalidData => HttpError::Malformed("bad body framing"),
        _ => HttpError::Unreachable,
    }
}

impl Body {
    fn count(&mut self, n: usize) -> io::Result<()> {
        self.total += n as u64;
        if self.total > self.cap {
            return Err(io::Error::new(io::ErrorKind::InvalidData, "body too large"));
        }
        Ok(())
    }

    fn read_chunk_size(&mut self) -> io::Result<u64> {
        let line = read_line_crlf(&mut self.r, 1024)?;
        let hexpart = line.split(';').next().unwrap_or("").trim();
        if hexpart.is_empty() || hexpart.len() > 15 || !hexpart.bytes().all(|c| c.is_ascii_hexdigit()) {
            return Err(io::Error::new(io::ErrorKind::InvalidData, "bad chunk size"));
        }
        Ok(u64::from_str_radix(hexpart, 16).unwrap())
    }

    /// Reads the whole remaining body into memory; more than `cap` bytes is an error
    /// (and nothing past `cap` is read).
    pub fn read_capped(&mut self, cap: u64) -> Result<Vec<u8>, HttpError> {
        self.cap = cap.min(MAX_BODY);
        let mut out = Vec::new();
        let mut buf = [0u8; 16384];
        loop {
            let n = self.read(&mut buf).map_err(map_io)?;
            if n == 0 {
                return Ok(out);
            }
            out.extend_from_slice(&buf[..n]);
        }
    }

    /// The connection, if this body was read to its end and nothing more was sent.
    pub fn into_conn(self) -> Option<Conn> {
        let done = matches!(self.framing, Framing::Length(0) | Framing::Chunked { done: true, .. });
        (done && self.r.buffer().is_empty()).then_some(Conn { r: self.r })
    }
}

impl Read for Body {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        if buf.is_empty() {
            return Ok(0);
        }
        match self.framing {
            Framing::Length(0) => Ok(0),
            Framing::Length(left) => {
                let want = (buf.len() as u64).min(left) as usize;
                let n = self.r.read(&mut buf[..want])?;
                if n == 0 {
                    return Err(io::Error::new(io::ErrorKind::InvalidData, "body ended early"));
                }
                self.framing = Framing::Length(left - n as u64);
                self.count(n)?;
                Ok(n)
            }
            Framing::Close => {
                let n = self.r.read(buf)?;
                self.count(n)?;
                Ok(n)
            }
            Framing::Chunked { done: true, .. } => Ok(0),
            Framing::Chunked { left_in_chunk, .. } => {
                let mut left = left_in_chunk;
                if left == 0 {
                    left = self.read_chunk_size()?;
                    if left == 0 {
                        // Trailers: read until the empty line.
                        loop {
                            let l = read_line_crlf(&mut self.r, 8192)?;
                            if l.is_empty() {
                                break;
                            }
                        }
                        self.framing = Framing::Chunked { left_in_chunk: 0, done: true };
                        return Ok(0);
                    }
                }
                let want = (buf.len() as u64).min(left) as usize;
                let n = self.r.read(&mut buf[..want])?;
                if n == 0 {
                    return Err(io::Error::new(io::ErrorKind::InvalidData, "chunk ended early"));
                }
                left -= n as u64;
                if left == 0 {
                    let crlf = read_line_crlf(&mut self.r, 2)?;
                    if !crlf.is_empty() {
                        return Err(io::Error::new(io::ErrorKind::InvalidData, "missing chunk CRLF"));
                    }
                }
                self.framing = Framing::Chunked { left_in_chunk: left, done: false };
                self.count(n)?;
                Ok(n)
            }
        }
    }
}

/// Reads a CRLF-terminated line (strict: bare LF is rejected), returning it without CRLF.
fn read_line_crlf<R: BufRead>(r: &mut R, cap: usize) -> io::Result<String> {
    let mut v = Vec::new();
    let mut limited = r.take(cap as u64 + 2);
    limited.read_until(b'\n', &mut v)?;
    if v.is_empty() {
        return Err(io::Error::new(io::ErrorKind::UnexpectedEof, "closed"));
    }
    if !v.ends_with(b"\r\n") {
        return Err(io::Error::new(io::ErrorKind::InvalidData, "line not CRLF terminated or too long"));
    }
    v.truncate(v.len() - 2);
    String::from_utf8(v).map_err(|_| io::Error::new(io::ErrorKind::InvalidData, "non-UTF-8 header"))
}

fn header_safe(v: &str) -> bool {
    v.bytes().all(|c| c == b'\t' || (0x20..0x7f).contains(&c))
}

impl Conn {
    pub fn connect(port: u16) -> Result<Conn, HttpError> {
        let addr = SocketAddr::from((Ipv4Addr::LOCALHOST, port));
        // On loopback a connect that times out means nothing usable is listening
        // (Windows retries refused loopback connects for about two seconds).
        let s = TcpStream::connect_timeout(&addr, CONNECT_TIMEOUT).map_err(|_| HttpError::Unreachable)?;
        let _ = s.set_nodelay(true);
        Ok(Conn { r: BufReader::with_capacity(16384, Timed { stream: s, deadline: Instant::now() }) })
    }

    pub fn stream(&self) -> &TcpStream {
        &self.r.get_ref().stream
    }

    /// Sends one POST and reads the response head. With `keep_alive` the
    /// request does not ask the server to close (used for the hello only).
    pub fn post(
        mut self,
        port: u16,
        path: &str,
        headers: &[(String, String)],
        body: &[u8],
        keep_alive: bool,
        timeout: Duration,
    ) -> Result<Response, HttpError> {
        let deadline = Instant::now() + timeout;
        let mut head = format!(
            "POST {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nContent-Type: application/json\r\nContent-Length: {}\r\n{}",
            body.len(),
            if keep_alive { "" } else { "Connection: close\r\n" }
        );
        for (k, v) in headers {
            if !header_safe(k) || !header_safe(v) || k.contains(':') {
                return Err(HttpError::Malformed("unsafe header"));
            }
            head.push_str(k);
            head.push_str(": ");
            head.push_str(v);
            head.push_str("\r\n");
        }
        head.push_str("\r\n");
        self.r.get_mut().deadline = deadline;
        let stream = self.stream();
        let _ = stream.set_write_timeout(Some(timeout));
        let mut w = stream;
        w.write_all(head.as_bytes()).and_then(|_| w.write_all(body)).and_then(|_| w.flush()).map_err(|e| match e.kind() {
            io::ErrorKind::TimedOut | io::ErrorKind::WouldBlock => HttpError::TimedOut,
            _ => HttpError::SendFailed,
        })?;
        let mut r = self.r;
        loop {
            let mut used = 0usize;
            let status_line = read_line_crlf(&mut r, MAX_HEAD).map_err(map_head_err)?;
            used += status_line.len();
            let mut parts = status_line.splitn(3, ' ');
            let ver = parts.next().unwrap_or("");
            let code = parts.next().unwrap_or("");
            if ver != "HTTP/1.1" || code.len() != 3 || !code.bytes().all(|c| c.is_ascii_digit()) {
                return Err(HttpError::Malformed("bad status line"));
            }
            let status: u16 = code.parse().unwrap();
            let mut headers = Vec::new();
            loop {
                let line = read_line_crlf(&mut r, MAX_HEAD).map_err(map_head_err)?;
                used += line.len() + 2;
                if used > MAX_HEAD || headers.len() > MAX_HEADERS {
                    return Err(HttpError::Malformed("response head too large"));
                }
                if line.is_empty() {
                    break;
                }
                if line.starts_with(' ') || line.starts_with('\t') {
                    return Err(HttpError::Malformed("folded header"));
                }
                let (k, v) = line.split_once(':').ok_or(HttpError::Malformed("bad header"))?;
                if k.is_empty() || !k.bytes().all(|c| c.is_ascii_graphic()) {
                    return Err(HttpError::Malformed("bad header name"));
                }
                headers.push((k.to_string(), v.trim().to_string()));
            }
            if (100..200).contains(&status) {
                continue; // 100 Continue and friends carry no body
            }
            let mut te = None;
            let mut cl: Option<u64> = None;
            for (k, v) in &headers {
                if k.eq_ignore_ascii_case("transfer-encoding") {
                    if !v.eq_ignore_ascii_case("chunked") || te.is_some() {
                        return Err(HttpError::Malformed("unsupported transfer-encoding"));
                    }
                    te = Some(());
                } else if k.eq_ignore_ascii_case("content-length") {
                    if v.is_empty() || v.len() > 15 || !v.bytes().all(|c| c.is_ascii_digit()) {
                        return Err(HttpError::Malformed("bad content-length"));
                    }
                    let n: u64 = v.parse().unwrap();
                    if cl.is_some_and(|o| o != n) {
                        return Err(HttpError::Malformed("conflicting content-length"));
                    }
                    cl = Some(n);
                }
            }
            let framing = match (te, cl) {
                (Some(_), Some(_)) => return Err(HttpError::Malformed("both chunked and length")),
                (Some(_), None) => Framing::Chunked { left_in_chunk: 0, done: false },
                (None, Some(n)) if n > MAX_BODY => return Err(HttpError::Malformed("body too large")),
                (None, Some(n)) => Framing::Length(n),
                (None, None) if status == 204 || status == 304 => Framing::Length(0),
                (None, None) => Framing::Close,
            };
            return Ok(Response { status, headers, body: Body { r, framing, total: 0, cap: MAX_BODY } });
        }
    }
}

impl Response {
    /// The declared Content-Length, if the body is framed that way.
    pub fn content_length(&self) -> Option<u64> {
        match self.body.framing {
            Framing::Length(n) => Some(n),
            _ => None,
        }
    }
    /// True if the server says it will close the connection after this reply.
    pub fn closes(&self) -> bool {
        self.headers
            .iter()
            .any(|(k, v)| k.eq_ignore_ascii_case("connection") && v.split(',').any(|t| t.trim().eq_ignore_ascii_case("close")))
    }
}

fn map_head_err(e: io::Error) -> HttpError {
    match e.kind() {
        io::ErrorKind::TimedOut | io::ErrorKind::WouldBlock => HttpError::TimedOut,
        io::ErrorKind::InvalidData => HttpError::Malformed("bad response head"),
        _ => HttpError::Unreachable,
    }
}

pub fn abort(s: &TcpStream) {
    let _ = s.shutdown(Shutdown::Both);
}
