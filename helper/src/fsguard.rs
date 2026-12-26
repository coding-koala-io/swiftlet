// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at http://mozilla.org/MPL/2.0/.
//! Opens the browser's AI control files only if they are private.
//!
//! Each file or folder is opened once, and every check is made on the opened
//! handle, never on the path again. Refused:
//! - links and junctions (the handle is opened on the link itself);
//! - on Windows: an owner other than the current user, SYSTEM or
//!   Administrators, and any permission entry that lets another account read
//!   or change it (only the current user, SYSTEM and Administrators may);
//!   files with more than one name (hard links);
//! - on Linux/macOS: group or other access as before (token: any; endpoint
//!   and folders: write).
//! Folder handles are held open without delete sharing while the file inside
//! is read, so the folder cannot be renamed or replaced in between.

#[cfg(unix)]
use std::fs::File;
#[cfg(unix)]
use std::path::Path;

/// Why a file was refused, in plain words for the user. Never contains file content.
pub type Refusal = String;

#[derive(Clone, Copy, PartialEq)]
pub enum Kind {
    Dir,
    /// Secret: nobody else may read or change it.
    Secret,
    /// Not secret, but nobody else may change it (Unix); on Windows the same as Secret.
    Public,
}

fn fix_hint() -> &'static str {
    "To fix it, turn AI control off and on again in the browser (about:ai-control), which rewrites these files privately. If that does not help, open the item's Properties, Security tab, and remove every entry except your own account, SYSTEM and Administrators. Then try again."
}

#[cfg(windows)]
pub use win::open;

#[cfg(windows)]
mod win {
    use super::{fix_hint, Kind, Refusal};
    use std::fs::{File, OpenOptions};
    use std::os::windows::fs::OpenOptionsExt;
    use std::os::windows::io::AsRawHandle;
    use std::path::Path;
    use std::sync::OnceLock;
    use windows_sys::Win32::Foundation::{CloseHandle, LocalFree, ERROR_SUCCESS, HANDLE};
    use windows_sys::Win32::Security::Authorization::{ConvertSidToStringSidW, GetSecurityInfo, SE_FILE_OBJECT};
    use windows_sys::Win32::Security::{
        GetAce, GetLengthSid, GetTokenInformation, LookupAccountSidW, TokenUser, ACE_HEADER, ACL, DACL_SECURITY_INFORMATION,
        OWNER_SECURITY_INFORMATION, PSECURITY_DESCRIPTOR, PSID, SID_NAME_USE, TOKEN_QUERY, TOKEN_USER,
    };
    use windows_sys::Win32::Storage::FileSystem::{
        FileAttributeTagInfo, GetFileInformationByHandle, GetFileInformationByHandleEx, BY_HANDLE_FILE_INFORMATION,
        FILE_ATTRIBUTE_DIRECTORY, FILE_ATTRIBUTE_REPARSE_POINT, FILE_ATTRIBUTE_TAG_INFO, FILE_FLAG_BACKUP_SEMANTICS,
        FILE_FLAG_OPEN_REPARSE_POINT, FILE_GENERIC_READ, FILE_READ_ATTRIBUTES, FILE_SHARE_DELETE, FILE_SHARE_READ,
        FILE_SHARE_WRITE, READ_CONTROL,
    };
    use windows_sys::Win32::System::Threading::{GetCurrentProcess, OpenProcessToken};

    const SYSTEM: &[u8] = &[1, 1, 0, 0, 0, 0, 0, 5, 18, 0, 0, 0];
    const ADMINISTRATORS: &[u8] = &[1, 2, 0, 0, 0, 0, 0, 5, 32, 0, 0, 0, 0x20, 2, 0, 0];
    /// OWNER RIGHTS: stands for the owner, which is already checked to be one of ours.
    const OWNER_RIGHTS: &[u8] = &[1, 1, 0, 0, 0, 0, 0, 3, 4, 0, 0, 0];

    /// Rights that do not let anyone read or change the content or the permissions.
    const HARMLESS: u32 = 0x0010_0000 // SYNCHRONIZE
        | 0x0002_0000 // READ_CONTROL
        | 0x80 // FILE_READ_ATTRIBUTES
        | 0x08 // FILE_READ_EA
        | 0x20 // FILE_EXECUTE / FILE_TRAVERSE
        | 0x2000_0000; // GENERIC_EXECUTE
    const INHERIT_ONLY: u8 = 0x08;

    unsafe fn sid_bytes(sid: PSID) -> Vec<u8> {
        if sid.is_null() {
            return Vec::new();
        }
        let n = GetLengthSid(sid) as usize;
        std::slice::from_raw_parts(sid as *const u8, n).to_vec()
    }

    fn current_user() -> Option<&'static [u8]> {
        static ME: OnceLock<Option<Vec<u8>>> = OnceLock::new();
        ME.get_or_init(|| unsafe {
            let mut tok: HANDLE = std::ptr::null_mut();
            if OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &mut tok) == 0 {
                return None;
            }
            let mut buf = vec![0u64; 64]; // 512 bytes, 8-aligned
            let mut len = 0u32;
            let ok = GetTokenInformation(tok, TokenUser, buf.as_mut_ptr().cast(), 512, &mut len);
            CloseHandle(tok);
            if ok == 0 {
                return None;
            }
            let tu = &*(buf.as_ptr() as *const TOKEN_USER);
            Some(sid_bytes(tu.User.Sid))
        })
        .as_deref()
    }

    fn wide_to_string(w: &[u16]) -> String {
        String::from_utf16_lossy(&w[..w.iter().position(|&c| c == 0).unwrap_or(w.len())])
    }

    /// "DOMAIN\name (S-1-...)" for the message.
    unsafe fn describe(sid: PSID) -> String {
        let mut text = String::new();
        let mut s: *mut u16 = std::ptr::null_mut();
        if ConvertSidToStringSidW(sid, &mut s) != 0 && !s.is_null() {
            let mut n = 0;
            while *s.add(n) != 0 {
                n += 1;
            }
            text = String::from_utf16_lossy(std::slice::from_raw_parts(s, n));
            LocalFree(s.cast());
        }
        let (mut name, mut dom) = ([0u16; 256], [0u16; 256]);
        let (mut nl, mut dl) = (256u32, 256u32);
        let mut use_: SID_NAME_USE = 0;
        if LookupAccountSidW(std::ptr::null(), sid, name.as_mut_ptr(), &mut nl, dom.as_mut_ptr(), &mut dl, &mut use_) != 0 {
            let (n, d) = (wide_to_string(&name), wide_to_string(&dom));
            let full = if d.is_empty() { n } else { format!("{d}\\{n}") };
            return format!("{full} {text}").trim().to_string();
        }
        text
    }

    struct SecInfo(PSECURITY_DESCRIPTOR);
    impl Drop for SecInfo {
        fn drop(&mut self) {
            unsafe { LocalFree(self.0) };
        }
    }

    /// Checks owner and permissions of an opened handle.
    fn check_security(h: HANDLE, what: &str, path: &Path) -> Result<(), Refusal> {
        let me = current_user().ok_or_else(|| format!("Nothing was sent: the helper could not find out which account it runs as, so it cannot check {what} ({}).", path.display()))?;
        let ours = |b: &[u8]| b == me || b == SYSTEM || b == ADMINISTRATORS;
        let mut owner: PSID = std::ptr::null_mut();
        let mut dacl: *mut ACL = std::ptr::null_mut();
        let mut sd: PSECURITY_DESCRIPTOR = std::ptr::null_mut();
        let rc = unsafe {
            GetSecurityInfo(h, SE_FILE_OBJECT, OWNER_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION, &mut owner, std::ptr::null_mut(), &mut dacl, std::ptr::null_mut(), &mut sd)
        };
        if rc != ERROR_SUCCESS {
            return Err(format!("Nothing was sent: the helper could not read the permissions of {what} ({}). {}", path.display(), fix_hint()));
        }
        let _free = SecInfo(sd);
        let owner_b = unsafe { sid_bytes(owner) };
        if !ours(&owner_b) {
            return Err(format!(
                "Nothing was sent: {what} ({}) belongs to another account ({}), not to you. Only you, SYSTEM or Administrators may own it. {}",
                path.display(),
                unsafe { describe(owner) },
                fix_hint()
            ));
        }
        if dacl.is_null() {
            return Err(format!("Nothing was sent: {what} ({}) has no permission list at all, so every account on this computer can read and change it. {}", path.display(), fix_hint()));
        }
        let count = unsafe { (*dacl).AceCount };
        let mut others = Vec::new();
        for i in 0..count as u32 {
            let mut ace: *mut core::ffi::c_void = std::ptr::null_mut();
            if unsafe { GetAce(dacl, i, &mut ace) } == 0 || ace.is_null() {
                return Err(format!("Nothing was sent: the helper could not read the permissions of {what} ({}). {}", path.display(), fix_hint()));
            }
            let hdr = unsafe { &*(ace as *const ACE_HEADER) };
            if hdr.AceFlags & INHERIT_ONLY != 0 {
                continue; // applies only to items created inside later; those are checked themselves
            }
            match hdr.AceType {
                // ACCESS_ALLOWED and ACCESS_ALLOWED_CALLBACK: header, mask, SID.
                0 | 9 => {
                    let mask = unsafe { *((ace as *const u8).add(4) as *const u32) };
                    let sid = unsafe { (ace as *mut u8).add(8) } as PSID;
                    let b = unsafe { sid_bytes(sid) };
                    if !ours(&b) && b != OWNER_RIGHTS && mask & !HARMLESS != 0 {
                        others.push(unsafe { describe(sid) });
                    }
                }
                // Deny entries only take rights away.
                1 | 6 | 10 | 12 => {}
                // Object-specific allow entries do not belong on files; refuse rather than guess.
                _ => others.push("an unusual permission entry".to_string()),
            }
        }
        if !others.is_empty() {
            others.dedup();
            return Err(format!(
                "Nothing was sent: {what} ({}) can be read or changed by other accounts on this computer: {}. Only you, SYSTEM and Administrators may have access. {}",
                path.display(),
                others.join(", "),
                fix_hint()
            ));
        }
        Ok(())
    }

    /// Opens `path` once and checks the opened handle.
    pub fn open(path: &Path, kind: Kind, what: &str) -> Result<File, Refusal> {
        let dir = kind == Kind::Dir;
        let mut o = OpenOptions::new();
        if dir {
            // No delete sharing: while this handle is open the folder cannot be renamed or replaced.
            o.access_mode(READ_CONTROL | FILE_READ_ATTRIBUTES)
                .share_mode(FILE_SHARE_READ | FILE_SHARE_WRITE)
                .custom_flags(FILE_FLAG_OPEN_REPARSE_POINT | FILE_FLAG_BACKUP_SEMANTICS);
        } else {
            // Every check below is made on this handle, so sharing does not matter for them.
            o.access_mode(FILE_GENERIC_READ)
                .share_mode(FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE)
                .custom_flags(FILE_FLAG_OPEN_REPARSE_POINT);
        }
        let f = o.open(path).map_err(|_| format!("Nothing was sent: {what} ({}) could not be opened.", path.display()))?;
        let h = f.as_raw_handle() as HANDLE;
        let mut tag = FILE_ATTRIBUTE_TAG_INFO { FileAttributes: 0, ReparseTag: 0 };
        let ok = unsafe { GetFileInformationByHandleEx(h, FileAttributeTagInfo, (&mut tag as *mut FILE_ATTRIBUTE_TAG_INFO).cast(), std::mem::size_of::<FILE_ATTRIBUTE_TAG_INFO>() as u32) };
        if ok == 0 {
            return Err(format!("Nothing was sent: the helper could not inspect {what} ({}).", path.display()));
        }
        if tag.FileAttributes & FILE_ATTRIBUTE_REPARSE_POINT != 0 {
            return Err(format!(
                "Nothing was sent: {what} ({}) is a link or junction that points somewhere else. The browser never creates one there. Remove the link, then turn AI control off and on again in the browser.",
                path.display()
            ));
        }
        if (tag.FileAttributes & FILE_ATTRIBUTE_DIRECTORY != 0) != dir {
            return Err(format!("Nothing was sent: {what} ({}) is not a {}. Turn AI control off and on again in the browser.", path.display(), if dir { "folder" } else { "file" }));
        }
        if !dir {
            let mut info: BY_HANDLE_FILE_INFORMATION = unsafe { std::mem::zeroed() };
            if unsafe { GetFileInformationByHandle(h, &mut info) } == 0 || info.nNumberOfLinks != 1 {
                return Err(format!(
                    "Nothing was sent: {what} ({}) also exists under another name (a hard link), so someone else may control it. Turn AI control off and on again in the browser.",
                    path.display()
                ));
            }
        }
        check_security(h, what, path)?;
        Ok(f)
    }
}

#[cfg(unix)]
pub fn open(path: &Path, kind: Kind, what: &str) -> Result<File, Refusal> {
    use std::os::unix::fs::PermissionsExt;
    let link = std::fs::symlink_metadata(path).map(|m| m.file_type().is_symlink()).unwrap_or(false);
    if link {
        return Err(format!("Nothing was sent: {what} ({}) is a link that points somewhere else. Remove it, then turn AI control off and on again in the browser.", path.display()));
    }
    let f = File::open(path).map_err(|_| format!("Nothing was sent: {what} ({}) could not be opened.", path.display()))?;
    let m = f.metadata().map_err(|_| format!("Nothing was sent: the helper could not inspect {what} ({}).", path.display()))?;
    if m.is_dir() != (kind == Kind::Dir) {
        return Err(format!("Nothing was sent: {what} ({}) is not a {}.", path.display(), if kind == Kind::Dir { "folder" } else { "file" }));
    }
    let forbidden = if kind == Kind::Secret { 0o077 } else { 0o022 };
    if m.permissions().mode() & forbidden != 0 {
        return Err(format!(
            "Nothing was sent: {what} ({}) can be read or changed by other accounts on this computer. Run: chmod go-rwx \"{}\", then try again.",
            path.display(),
            path.display()
        ));
    }
    let _ = fix_hint;
    Ok(f)
}
