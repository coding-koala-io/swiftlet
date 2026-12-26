// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at http://mozilla.org/MPL/2.0/.
//! Finding the browser profile, its endpoint.json and this client's token file.

use crate::auth;
use crate::fsguard::{self, Kind};
use serde_json::Value;
use std::fs;
use std::io::Read;
use std::path::{Path, PathBuf};

const MAX_ENDPOINT_FILE: u64 = 4096;
const MAX_TOKEN_FILE: u64 = 1024;

#[derive(Debug, Clone, PartialEq)]
pub enum Problem {
    /// No profile has a token file for this client.
    NotSetUp,
    /// Several profiles have one; the user must pick with --profile.
    Ambiguous(Vec<String>),
    /// --profile names nothing we can find.
    ProfileNotFound,
    /// No endpoint.json, or nothing listening on its port.
    NotRunning,
    /// Something answered on the saved port but could not prove it is our browser.
    NotVerified,
    /// A file exists but is unusable (reason is fixed text, never file content).
    BadFile(&'static str),
    /// A file or folder other accounts can read or change, or a link (full message for the user).
    Unsafe(String),
    /// endpoint.json is of another version than 2 (never falls back to an older way).
    Version(u64),
}

const ENDPOINT_VERSION: u64 = 2;

pub struct Config {
    pub client: String,
    pub profile: Option<String>,
    pub profiles_ini: Option<PathBuf>,
}

#[derive(Clone, Debug, PartialEq)]
pub struct Endpoint {
    pub port: u16,
    pub path: String,
    pub hello: String,
    /// Changes every time the browser starts listening (used to notice restarts).
    pub instance: String,
}

pub struct Target {
    pub endpoint: Endpoint,
    pub key: [u8; 32],
}

pub fn valid_client_name(s: &str) -> bool {
    let b = s.as_bytes();
    !b.is_empty()
        && b.len() <= 64
        && (b[0].is_ascii_lowercase() || b[0].is_ascii_digit())
        && b.iter().all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || *c == b'-' || *c == b'_')
}

fn default_ini_paths() -> Vec<PathBuf> {
    let mut v = Vec::new();
    #[cfg(windows)]
    if let Some(a) = std::env::var_os("APPDATA") {
        v.push(PathBuf::from(a).join("Mozilla").join("Firefox").join("profiles.ini"));
    }
    #[cfg(unix)]
    {
        let home = std::env::var_os("HOME").map(PathBuf::from);
        let xdg = std::env::var_os("XDG_CONFIG_HOME")
            .map(PathBuf::from)
            .or_else(|| home.as_ref().map(|h| h.join(".config")));
        if let Some(x) = xdg {
            v.push(x.join("mozilla").join("firefox").join("profiles.ini"));
        }
        if let Some(h) = home {
            v.push(h.join(".mozilla").join("firefox").join("profiles.ini"));
        }
    }
    v
}

struct IniProfile {
    name: String,
    dir: PathBuf,
}

fn parse_profiles_ini(ini: &Path) -> Vec<IniProfile> {
    let Ok(text) = read_capped(ini, 256 * 1024) else { return Vec::new() };
    let base = ini.parent().unwrap_or(Path::new("."));
    let mut out = Vec::new();
    let mut in_profile = false;
    let (mut name, mut path, mut rel) = (None::<String>, None::<String>, true);
    let flush = |name: &mut Option<String>, path: &mut Option<String>, rel: bool, out: &mut Vec<IniProfile>| {
        if let Some(p) = path.take() {
            let dir = if rel { base.join(p.replace('/', std::path::MAIN_SEPARATOR_STR)) } else { PathBuf::from(p) };
            out.push(IniProfile { name: name.take().unwrap_or_default(), dir });
        }
        *name = None;
    };
    for raw in text.lines() {
        let line = raw.trim_end_matches('\r').trim();
        if line.starts_with('[') {
            if in_profile {
                flush(&mut name, &mut path, rel, &mut out);
            }
            in_profile = line.len() > 9 && line[1..].starts_with("Profile") && line.ends_with(']');
            rel = true;
            continue;
        }
        if !in_profile {
            continue;
        }
        if let Some((k, v)) = line.split_once('=') {
            match k.trim() {
                "Name" => name = Some(v.trim().to_string()),
                "Path" => path = Some(v.trim().to_string()),
                "IsRelative" => rel = v.trim() == "1",
                _ => {}
            }
        }
    }
    if in_profile {
        flush(&mut name, &mut path, rel, &mut out);
    }
    out
}

fn read_capped(p: &Path, cap: u64) -> std::io::Result<String> {
    let f = fs::File::open(p)?;
    let mut s = String::new();
    f.take(cap + 1).read_to_string(&mut s)?;
    if s.len() as u64 > cap {
        return Err(std::io::Error::new(std::io::ErrorKind::InvalidData, "too large"));
    }
    Ok(s)
}

pub fn token_path(dir: &Path, client: &str) -> PathBuf {
    dir.join("aicontrol").join("clients").join(format!("{client}.token"))
}

/// Picks the profile folder.
/// 1. `--profile <folder>`: used as is.
/// 2. `--profile <name>`: the profile with that Name (or folder name) in profiles.ini.
/// 3. Otherwise: the only profile that has a token file for this client.
pub fn find_profile(cfg: &Config) -> Result<PathBuf, Problem> {
    let inis = match &cfg.profiles_ini {
        Some(p) => vec![p.clone()],
        None => default_ini_paths(),
    };
    let mut all: Vec<IniProfile> = Vec::new();
    for ini in &inis {
        for p in parse_profiles_ini(ini) {
            if !all.iter().any(|q| q.dir == p.dir) {
                all.push(p);
            }
        }
    }
    if let Some(want) = &cfg.profile {
        let as_dir = PathBuf::from(want);
        if as_dir.is_absolute() && as_dir.is_dir() {
            return Ok(as_dir);
        }
        let hits: Vec<&IniProfile> = all
            .iter()
            .filter(|p| p.name == *want || p.dir.file_name().is_some_and(|f| f.to_string_lossy() == *want))
            .collect();
        return match hits.len() {
            1 => Ok(hits[0].dir.clone()),
            0 => Err(Problem::ProfileNotFound),
            _ => Err(Problem::Ambiguous(hits.iter().map(|p| p.name.clone()).collect())),
        };
    }
    let with_token: Vec<&IniProfile> = all.iter().filter(|p| token_path(&p.dir, &cfg.client).is_file()).collect();
    match with_token.len() {
        0 => Err(Problem::NotSetUp),
        1 => Ok(with_token[0].dir.clone()),
        _ => Err(Problem::Ambiguous(with_token.iter().map(|p| p.name.clone()).collect())),
    }
}

/// Reads at most `cap` bytes from an already checked file.
fn read_handle(f: fs::File, cap: u64) -> std::io::Result<String> {
    let mut s = String::new();
    f.take(cap + 1).read_to_string(&mut s)?;
    if s.len() as u64 > cap {
        return Err(std::io::Error::new(std::io::ErrorKind::InvalidData, "too large"));
    }
    Ok(s)
}

/// Opens the aicontrol folder (and `sub` below it) and checks both. The
/// returned handles must stay alive while the file inside is opened and read.
fn open_folders(dir: &Path, sub: Option<&str>) -> Result<(PathBuf, Vec<fs::File>), Problem> {
    let ai = dir.join("aicontrol");
    let mut held = vec![fsguard::open(&ai, Kind::Dir, "the browser's AI control folder").map_err(Problem::Unsafe)?];
    let mut here = ai;
    if let Some(s) = sub {
        here = here.join(s);
        held.push(fsguard::open(&here, Kind::Dir, "the folder of app tokens").map_err(Problem::Unsafe)?);
    }
    Ok((here, held))
}

/// Reads the token file and returns the key (SHA-256 of the token). The
/// token text itself is dropped here and never leaves this function.
pub fn read_key(dir: &Path, client: &str) -> Result<[u8; 32], Problem> {
    let p = token_path(dir, client);
    if !p.is_file() {
        return Err(Problem::NotSetUp);
    }
    let (_, _held) = open_folders(dir, Some("clients"))?;
    let f = fsguard::open(&p, Kind::Secret, "the token file for this app").map_err(Problem::Unsafe)?;
    if f.metadata().map(|m| m.len() > MAX_TOKEN_FILE).unwrap_or(true) {
        return Err(Problem::BadFile("token file is too large"));
    }
    let text = read_handle(f, MAX_TOKEN_FILE).map_err(|_| Problem::BadFile("token file cannot be read"))?;
    let tok = text.trim();
    if tok.len() < 32 || tok.len() > 256 || !tok.bytes().all(|c| c.is_ascii_graphic()) {
        return Err(Problem::BadFile("token file has the wrong format"));
    }
    Ok(auth::key_from_token(tok))
}

fn safe_path(s: &str) -> bool {
    s.starts_with('/') && s.len() <= 256 && s.bytes().all(|c| c.is_ascii_graphic() && c != b'?' && c != b'#')
}

pub fn read_endpoint(dir: &Path) -> Result<Endpoint, Problem> {
    let p = dir.join("aicontrol").join("endpoint.json");
    if !p.exists() && fs::symlink_metadata(&p).is_err() {
        return Err(Problem::NotRunning);
    }
    let (_, _held) = open_folders(dir, None)?;
    let f = fsguard::open(&p, Kind::Public, "the browser's address file (endpoint.json)").map_err(Problem::Unsafe)?;
    if f.metadata().map(|m| m.len() > MAX_ENDPOINT_FILE).unwrap_or(true) {
        return Err(Problem::BadFile("endpoint.json is too large"));
    }
    let text = read_handle(f, MAX_ENDPOINT_FILE).map_err(|_| Problem::NotRunning)?;
    let v: Value = serde_json::from_str(&text).map_err(|_| Problem::BadFile("endpoint.json is not valid JSON"))?;
    let bad = Problem::BadFile("endpoint.json has the wrong format");
    match v.get("version").and_then(Value::as_u64) {
        Some(ENDPOINT_VERSION) => {}
        Some(other) => return Err(Problem::Version(other)),
        None => return Err(bad),
    }
    if v.get("host").and_then(Value::as_str) != Some("127.0.0.1") {
        return Err(bad);
    }
    let port = v.get("port").and_then(Value::as_u64).filter(|p| (1..=65535).contains(p)).ok_or(bad.clone())? as u16;
    // Version 2: path and hello are required (no defaults).
    let path = v.get("path").and_then(Value::as_str).ok_or(bad.clone())?.to_string();
    let hello = v.get("hello").and_then(Value::as_str).ok_or(bad.clone())?.to_string();
    let instance = v.get("instance").and_then(Value::as_str).unwrap_or("").to_string();
    if !safe_path(&path) || !safe_path(&hello) || path == hello || instance.len() > 128 {
        return Err(bad);
    }
    Ok(Endpoint { port, path, hello, instance })
}

pub fn resolve(cfg: &Config) -> Result<Target, Problem> {
    let dir = find_profile(cfg)?;
    let key = read_key(&dir, &cfg.client)?;
    let endpoint = read_endpoint(&dir)?;
    Ok(Target { endpoint, key })
}
