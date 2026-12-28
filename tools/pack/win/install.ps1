<#
This Source Code Form is subject to the terms of the Mozilla Public
License, v. 2.0. If a copy of the MPL was not distributed with this
file, You can obtain one at http://mozilla.org/MPL/2.0/.

Install Swiftlet: it is BUILT on this PC from your installed official Firefox
(nothing of Mozilla's is in this download) into one new folder of its own,
which this Windows user can read and run but not change, and its profile in a
second new folder that only this user, SYSTEM and Administrators can open.
No administrator rights. It tells Windows about <NAME> in this user's part of the
registry (listed below), so that <NAME> is under Installed apps and can be chosen as the
default browser; it never makes itself the default. Mozilla's program itself notes start
times of its folder under HKCU\Software\Mozilla\Firefox. uninstall.ps1 removes all of it.

  powershell -NoProfile -ExecutionPolicy Bypass -File install.ps1
      [-Target "%LOCALAPPDATA%\<NAME>"] [-ProfileDir "<Target> profile"]
      [-Firefox "C:\Program Files\Mozilla Firefox"] [-Python <folder of python.exe>]
      [-DesktopDir <folder>] [-StartMenuDir <folder>] [-NoShortcuts]
      [-AdListFrom http://127.0.0.1:PORT] [-Help]

<NAME> is the product name, set once below ($NAME = "Swiftlet"): the
default folders, the start and update scripts, the shortcuts and the icon
file are all named from it. -Help prints this usage with the real names.

Needs: the official 64-bit Firefox of the version this release is made for
(package\package.json "firefox"; another version stops with one sentence),
and Python 3.12 or newer (python.org, "for this user" is enough), found in
-Python, else in the usual install folders (%LOCALAPPDATA%\Programs\Python,
C:\Program Files\Python3xx). The internet, once, for the ad lists.

What it does, in this order (it stops at the first problem; a new install
then removes the folders it made, a reinstall keeps the old Swiftlet):
  1. checks the Firefox version, Python and the folders;
  2. copies the package, the scripts, the icon and Python into -Target;
  3. makes the ad list from the public lists (package\adlist.py);
  4. builds Swiftlet into -Target\firefox (package\make.py): our changes are
     applied to the files of your Firefox, every Mozilla file stays byte for
     byte as it is, then one headless start check;
  5. sets the permissions below, makes the shortcuts and the Windows entries.
-AdListFrom is for tests only: the ad lists are taken from a local stand-in
server (http://127.0.0.1:PORT/<name>) instead of their public addresses.

What goes into -Target (everything needed to start, update and uninstall):
  firefox\              the built Swiftlet, with swiftlet-agent.exe and swiftlet.exe
                        (Mozilla's firefox.exe with <NAME>'s name and picture, for Task
                        Manager and the taskbar; package\ownexe.py)
  <NAME>.cmd            starts it with the profile in -ProfileDir; passes on
                        an address or file given to it
  <NAME> update.cmd     refreshes the ad list and rebuilds Swiftlet when the
                        installed Firefox has updated (or the ad list is new)
  uninstall.ps1         removes what this script made (see that file)
  <NAME>.ico            the icon of the shortcuts
  package\              the build package: make.py (the build program), our
                        changes, the files they change in their release and
                        changed form, mozpack, the helper, the ad list and
                        adlist.py; updates need nothing else
  cache-cleared-for.txt fingerprint of the browser files the profile's
                        startupCache was last removed for
  python\               a copy of Python (without site-packages and Scripts),
                        so the update does not start a Python this user can
                        change in place
  profile-folder.txt    the profile folder, read by the start and update scripts
  firefox-folder.txt    the official Firefox folder, read by the start and update scripts
  shortcuts.txt         the shortcuts this script made, read by uninstall.ps1
  windows-id.txt        the id of this install's Windows entries
  installed-by-install.ps1.txt
                        this user's security id; marks the folder as made by
                        this script and lets the update script open and close
                        write access

Shortcuts: "<NAME>" on this user's desktop and in this user's Start menu
(Programs), pointing at <Target>\<NAME>.cmd, started minimized so no command
window stays open. Each carries the browser's taskbar id "<NAME>.Browser"
(System.AppUserModel.ID), the id every browser window has, so Windows shows
the windows under this shortcut's icon and a pin starts <NAME>.cmd. The
folders are Windows' known folders (a desktop moved to OneDrive is found);
-DesktopDir and -StartMenuDir name other folders (tests), -NoShortcuts makes
none. An existing shortcut of that name is replaced only if it points at this
install.

Run it from your own PowerShell window, not from inside an app that runs in
a Windows app package: Windows gives such apps a private copy of new files
under %APPDATA%, where the Start menu lives, so the Start menu shortcut would
be invisible to Windows. The script warns when it sees that this happened.

Windows entries (all under HKCU\Software; ID = "<NAME>-" + 16 digits made from -Target):
  Microsoft\Windows\CurrentVersion\Uninstall\ID   Installed apps: name, icon, version, size,
                        and Uninstall, which runs uninstall.ps1
  Clients\StartMenuInternet\ID, RegisteredApplications "ID"
                        <NAME> in Windows' Default apps list, as a web browser
  Classes\<NAME>URL-..., <NAME>HTML-..., <NAME>PDF-...
                        what a link, web file or PDF opens once you chose <NAME> for it:
                        package\open.py, which passes one address or file to <NAME>
  Classes\.htm (.html, .xhtml, .shtml, .svg, .webp, .pdf)\OpenWithProgids
                        <NAME> in "Open with"; what opens these files now stays as it is
-RegistryRoot names another key for them (tests: Software\SwiftletTest-...).

Permissions of -Target (inheritance from the parent folder is off):
  SYSTEM: full control. Administrators: full control.
  This Windows user: read and run only. No other account has any access.
The update script gives this user write access for the time make.py runs and
takes it away again at the end, also after a failure. While write access is
open (here and in the update), write-open.txt says so; the start script takes
write access away only when it finds that file (an install or update that was
cut off), so a normal start does not touch the permissions.

Permissions of -ProfileDir (inheritance off): this user, SYSTEM and
Administrators: full control. No other account has any access.

Old compiled scripts: Firefox keeps them in <profile>\startupCache and
throws them away only when its build number changes, which our rebuilds keep.
Whenever the browser files differ from the ones the cache was last removed for,
this script (and the update script) removes -ProfileDir\startupCache, only
that folder, only in the profile this script made, only while the browser is
closed (package\clear-startup-cache.ps1). A reinstall over a running copy
stops before anything is changed.

IMPORTANT, what this does NOT protect against: this user owns both folders
(Windows makes the creator the owner), and an owner can always change a
folder's permissions. So any program running as this user, AI apps that can
run commands included, can give itself write access again and then change
omni.ja, policies.json or swiftlet-agent.exe. These permissions only stop
other accounts on this PC, and stop accidents. Only a folder owned by an
administrator (made by an administrator, for example under
C:\Program Files, and updated by an administrator) prevents that.

Safety rules of this script:
  - It makes -Target and -ProfileDir itself. An existing folder is touched
    only if this script made it (its marker file names this user, this user
    owns it and its permissions are exactly the ones set here); any other
    existing folder is refused and left as it is.
  - It never changes permissions of any existing folder it did not make;
    the parent folder of -Target and -ProfileDir must exist already.
  - New folders are made with their final permissions in one step, so no
    other account can put anything in them in between, and the install
    stops before copying if the folder appears between the check and the
    creation.
  - The installed copy refuses AI_BASE_PYTHON and AI_BASE_OFFICIAL (they
    name another Python or Firefox, for tests of the uninstalled copy).
  - Every program is started by its full path.
#>
param(
  [string] $Target = "",
  [string] $ProfileDir = "",
  [string] $Source = $PSScriptRoot,
  [string] $Firefox = "",
  [string] $Python = "",
  [string] $AdListFrom = "",
  [string] $DesktopDir = "",
  [string] $StartMenuDir = "",
  [switch] $NoShortcuts,
  [string] $RegistryRoot = "Software",
  [switch] $Help
)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version 2

# The one value every name below comes from.
$NAME = "Swiftlet"
$DEFAULT_TARGET = Join-Path $env:LOCALAPPDATA $NAME
$START_CMD = "$NAME.cmd"
$UPDATE_CMD = "$NAME update.cmd"
$MOVE_CMD = "$NAME move from Firefox.cmd"
$ICON = "$NAME.ico"
$LINK = "$NAME.lnk"
# The browser's Windows taskbar identity (AppUserModelID), the same rule as
# the brand change (BrandTaskbar in BrowserGlue): the name's letters and digits + ".Browser".
# Written into the shortcuts, so the running windows, the shortcuts and a pin of
# either are one taskbar button with the Swiftlet icon that starts <NAME>.cmd.
$TASKBAR_ID = ($NAME -replace '[^A-Za-z0-9]', '') + ".Browser"
$UNINSTALL = "uninstall.ps1"
$ID_FILE = "windows-id.txt"
$HOMEPAGE = "https://github.com/coding-koala-io/swiftlet"
$OPENS = @(".htm", ".html", ".xhtml", ".shtml", ".svg", ".webp", ".pdf")

if ($Help) {
  Write-Host "Install $NAME (no administrator rights; not made the default browser):"
  Write-Host "  powershell -NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
  Write-Host "      [-Target `"$DEFAULT_TARGET`"] [-ProfileDir `"$DEFAULT_TARGET profile`"]"
  Write-Host "      [-Firefox `"C:\Program Files\Mozilla Firefox`"] [-Python <folder of python.exe>]"
  Write-Host "      [-DesktopDir <folder>] [-StartMenuDir <folder>] [-NoShortcuts]"
  Write-Host "Shortcuts `"$NAME`" go to the desktop and the Start menu unless -NoShortcuts."
  Write-Host "Afterwards: start with `"<Target>\$START_CMD`", update with `"<Target>\$UPDATE_CMD`","
  Write-Host "remove with `"<Target>\$UNINSTALL`" (keeps the profile unless -RemoveProfile)."
  exit 0
}
if ($RegistryRoot -notmatch '^Software(\\SwiftletTest-[A-Za-z0-9]+)?$') { Write-Host "STOPPED: -RegistryRoot is for tests only (Software\SwiftletTest-...)."; exit 1 }
if (-not $Target) { $Target = $DEFAULT_TARGET }
if (-not $ProfileDir) { $ProfileDir = "$Target profile" }

$system32 = Join-Path $env:SystemRoot "System32"
if (-not (Test-Path (Join-Path $system32 "icacls.exe"))) { $system32 = "C:\Windows\System32" }
$icacls = Join-Path $system32 "icacls.exe"
$MARKER = "installed-by-install.ps1.txt"
# Present only while this user has write access (install or update running, or cut off).
$OPEN_MARK = "write-open.txt"
$PROFILE_MARKER = "made-by-install.ps1.txt"
$RIG_FILES = @("defaults\pref\autoconfig.js", "aicontrol-rig.cfg")

$me = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
$system = New-Object System.Security.Principal.SecurityIdentifier "S-1-5-18"
$admins = New-Object System.Security.Principal.SecurityIdentifier "S-1-5-32-544"
$all = [System.Security.AccessControl.InheritanceFlags]"ContainerInherit, ObjectInherit"
$none = [System.Security.AccessControl.PropagationFlags]::None
$allow = [System.Security.AccessControl.AccessControlType]::Allow

function Stop-Install([string] $message) {
  Write-Host "STOPPED: $message"
  exit 1
}

function Get-FullPath([string] $path) {
  return [System.IO.Path]::GetFullPath($path).TrimEnd("\")
}

function New-Sec([System.Security.AccessControl.FileSystemRights] $userRights) {
  $sec = New-Object System.Security.AccessControl.DirectorySecurity
  $sec.SetAccessRuleProtection($true, $false)   # inheritance off, nothing copied
  $sec.SetOwner($me)
  foreach ($rule in @(
      (New-Object System.Security.AccessControl.FileSystemAccessRule $system, "FullControl", $all, $none, $allow),
      (New-Object System.Security.AccessControl.FileSystemAccessRule $admins, "FullControl", $all, $none, $allow),
      (New-Object System.Security.AccessControl.FileSystemAccessRule $me, $userRights, $all, $none, $allow))) {
    $sec.AddAccessRule($rule)
  }
  return $sec
}

# A new folder, made with its final permissions in one step. Creating a
# folder with permissions returns quietly when the folder exists already
# (keeping that folder's permissions), so the folder is made under a random
# name beside it and then renamed; the rename fails if $path appeared since
# the checks above (made by someone else meanwhile), before anything is
# copied into it.
function New-LockedFolder([string] $path, [System.Security.AccessControl.FileSystemRights] $userRights) {
  $sec = New-Sec $userRights
  $temp = Join-Path (Split-Path -Parent $path) (".install-" + [guid]::NewGuid().ToString("N"))
  $ext = [Type]::GetType("System.IO.FileSystemAclExtensions, System.IO.FileSystem.AccessControl")
  if ($ext) {
    $ext::Create((New-Object System.IO.DirectoryInfo $temp), $sec)   # PowerShell 7
  } else {
    [void][System.IO.Directory]::CreateDirectory($temp, $sec)         # Windows PowerShell 5.1
  }
  try {
    [System.IO.Directory]::Move($temp, $path)
  } catch {
    Remove-Item -LiteralPath $temp -Recurse -Force -ErrorAction SilentlyContinue
    Stop-Install "$path appeared while installing (made by someone else?). Nothing was copied into it."
  }
}

# The explicit entries of a folder, as "sid:rights:inheritance", sorted.
function Get-Entries([string] $path) {
  $acl = Get-Acl -LiteralPath $path
  $list = foreach ($r in $acl.Access) {
    $sid = $r.IdentityReference.Translate([System.Security.Principal.SecurityIdentifier]).Value
    "{0}:{1}:{2}:{3}:{4}" -f $sid, [int]$r.FileSystemRights, $r.AccessControlType, $r.InheritanceFlags, $r.IsInherited
  }
  return [pscustomobject]@{
    Protected = $acl.AreAccessRulesProtected
    Owner = $acl.GetOwner([System.Security.Principal.SecurityIdentifier]).Value
    Entries = @($list | Sort-Object)
  }
}

# Whether an existing folder is one this script made for this user, with
# exactly the permissions it sets (user rights: one of $userRightsAllowed).
function Test-OurFolder([string] $path, [string] $marker, [string[]] $userRightsAllowed) {
  $markerFile = Join-Path $path $marker
  if (-not (Test-Path -LiteralPath $markerFile -PathType Leaf)) { return "it has no $marker" }
  if ((Get-Content -LiteralPath $markerFile -TotalCount 1).Trim() -ne $me.Value) { return "its $marker names another user" }
  $e = Get-Entries $path
  if ($e.Owner -ne $me.Value) { return "it is owned by $($e.Owner), not by this user" }
  if (-not $e.Protected) { return "it inherits permissions from its parent" }
  foreach ($rights in $userRightsAllowed) {
    $want = @((Get-Entries-For $rights) | Sort-Object)
    if (($e.Entries -join "|") -eq ($want -join "|")) { return $null }
  }
  return "its permissions are not the ones this script sets: $($e.Entries -join ', ')"
}

function Get-Entries-For([System.Security.AccessControl.FileSystemRights] $userRights) {
  $flags = "ContainerInherit, ObjectInherit"
  return @(
    ("{0}:{1}:Allow:{2}:False" -f $system.Value, [int][System.Security.AccessControl.FileSystemRights]::FullControl, $flags),
    ("{0}:{1}:Allow:{2}:False" -f $admins.Value, [int][System.Security.AccessControl.FileSystemRights]::FullControl, $flags),
    ("{0}:{1}:Allow:{2}:False" -f $me.Value, [int]$userRights, $flags))
}

function Invoke-Checked([string] $exe, [string[]] $arguments) {
  $out = & $exe @arguments 2>&1 | Out-String   # shown only when it fails
  if ($LASTEXITCODE -ne 0) { Write-Host $out.Trim(); Stop-Install "$exe $($arguments -join ' ') failed ($LASTEXITCODE)" }
}

# Where a shortcut file points, or $null when it is not a shortcut we can read.
function Get-LinkTarget([string] $lnk) {
  try { return (New-Object -ComObject WScript.Shell).CreateShortcut($lnk).TargetPath } catch { return $null }
}

# A file written under %APPDATA% by a program inside a Windows app package
# lands in that package's private copy (...\Packages\<app>\LocalCache\Roaming)
# and is not seen by Windows itself (Explorer, the Start menu).
function Get-PrivateCopy([string] $path) {
  $roaming = Get-FullPath $env:APPDATA
  if (-not $path.StartsWith("$roaming\", [StringComparison]::OrdinalIgnoreCase)) { return $null }
  $rel = $path.Substring($roaming.Length + 1)
  $packages = Join-Path $env:LOCALAPPDATA "Packages"
  if (-not (Test-Path -LiteralPath $packages)) { return $null }
  foreach ($p in Get-ChildItem -LiteralPath $packages -Directory -Force -ErrorAction SilentlyContinue) {
    $copy = Join-Path $p.FullName (Join-Path "LocalCache\Roaming" $rel)
    if (Test-Path -LiteralPath $copy) { return $copy }
  }
  return $null
}

# Sets System.AppUserModel.ID of a shortcut file through the shell's property store.
function Set-LinkAppId([string] $lnk, [string] $id) {
  if (-not ("SwiftletLinkProps" -as [type])) {
    $env:LIB = $null     # Add-Type fails when this developer setting names a folder that is gone
    Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class SwiftletLinkProps {
  [StructLayout(LayoutKind.Sequential, Pack = 4)]
  public struct PropertyKey { public Guid fmtid; public uint pid; }
  [StructLayout(LayoutKind.Sequential)]
  public struct PropVariant { public ushort vt; public ushort r1, r2, r3; public IntPtr p; public IntPtr p2; }
  [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IPropertyStore {
    void GetCount(out uint c);
    void GetAt(uint i, out PropertyKey k);
    void GetValue(ref PropertyKey k, out PropVariant v);
    void SetValue(ref PropertyKey k, ref PropVariant v);
    void Commit();
  }
  [DllImport("shell32.dll", CharSet = CharSet.Unicode, PreserveSig = false)]
  static extern void SHGetPropertyStoreFromParsingName(string path, IntPtr bc, int flags, ref Guid iid,
    [MarshalAs(UnmanagedType.Interface)] out IPropertyStore store);
  public static void SetAppId(string path, string id) {
    Guid iid = typeof(IPropertyStore).GUID;
    IPropertyStore store;
    SHGetPropertyStoreFromParsingName(path, IntPtr.Zero, 2 /* GPS_READWRITE */, ref iid, out store);
    try {
      PropertyKey key = new PropertyKey { fmtid = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), pid = 5 };
      PropVariant v = new PropVariant { vt = 31 /* VT_LPWSTR */, p = Marshal.StringToCoTaskMemUni(id) };
      try { store.SetValue(ref key, ref v); store.Commit(); }
      finally { Marshal.FreeCoTaskMem(v.p); }
    } finally { Marshal.ReleaseComObject(store); }
  }
}
"@
  }
  [SwiftletLinkProps]::SetAppId($lnk, $id)
}

# Tells Windows about this install, for this user only (the list is in the text at the top).
function Set-RegistryKey([string] $path, [hashtable] $values) {
  $key = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey("$RegistryRoot\$path")
  try {
    foreach ($n in $values.Keys) {
      if ($values[$n] -is [int]) { $key.SetValue($n, $values[$n], [Microsoft.Win32.RegistryValueKind]::DWord) }
      else { $key.SetValue($n, [string]$values[$n], [Microsoft.Win32.RegistryValueKind]::String) }
    }
  } finally { $key.Close() }
}

# Whether Windows itself sees a key: an app from the Store (and what it starts) can have a
# private copy of the registry; Windows' own service answers from the real one.
function Test-WindowsSees([string] $path) {
  try {
    $users = [uint32]2147483651
    $answer = Invoke-CimMethod -Namespace root/cimv2 -ClassName StdRegProv -MethodName EnumKey -Arguments @{ hDefKey = $users; sSubKeyName = "$($me.Value)\$path" }
    return $answer.ReturnValue -eq 0
  } catch { return $true }
}

function Add-WindowsEntries([string] $version) {
  $id = "$NAME-$WINDOWS_ID"
  $icon = (Join-Path $Target $ICON) + ",0"
  $open = "`"" + (Join-Path $Target "python\pythonw.exe") + "`" -I -S -B `"" + (Join-Path $Target "package\open.py") + "`""
  $about = "A fast, light web browser built from Mozilla Firefox."
  $classes = @{ URL = "$NAME web address"; HTML = "$NAME web page"; PDF = "$NAME PDF file" }
  foreach ($kind in $classes.Keys) {
    $c = "Classes\$NAME$kind-$WINDOWS_ID"
    $v = @{ "" = $classes[$kind]; "FriendlyTypeName" = $classes[$kind] }
    if ($kind -eq "URL") { $v["URL Protocol"] = ""; $v["EditFlags"] = 2 }
    Set-RegistryKey $c $v
    Set-RegistryKey "$c\Application" @{ ApplicationName = $NAME; ApplicationDescription = $about; ApplicationIcon = $icon; AppUserModelID = $TASKBAR_ID }
    Set-RegistryKey "$c\DefaultIcon" @{ "" = $icon }
    Set-RegistryKey "$c\shell\open" @{ FriendlyAppName = $NAME }
    Set-RegistryKey "$c\shell\open\command" @{ "" = "$open `"%1`"" }
  }
  $client = "Clients\StartMenuInternet\$id"
  Set-RegistryKey $client @{ "" = $NAME }
  Set-RegistryKey "$client\DefaultIcon" @{ "" = $icon }
  Set-RegistryKey "$client\shell\open\command" @{ "" = $open }
  Set-RegistryKey "$client\Capabilities" @{ ApplicationName = $NAME; ApplicationDescription = $about; ApplicationIcon = $icon }
  Set-RegistryKey "$client\Capabilities\StartMenu" @{ StartMenuInternet = $id }
  Set-RegistryKey "$client\Capabilities\URLAssociations" @{ http = "${NAME}URL-$WINDOWS_ID"; https = "${NAME}URL-$WINDOWS_ID" }
  $files = @{}
  foreach ($ext in $OPENS) {
    $files[$ext] = $(if ($ext -eq ".pdf") { "${NAME}PDF-$WINDOWS_ID" } else { "${NAME}HTML-$WINDOWS_ID" })
    Set-RegistryKey "Classes\$ext\OpenWithProgids" @{ $files[$ext] = "" }
  }
  Set-RegistryKey "$client\Capabilities\FileAssociations" $files
  Set-RegistryKey "RegisteredApplications" @{ $id = "$RegistryRoot\$client\Capabilities" }

  $size = (Get-ChildItem -LiteralPath $Target -Recurse -Force -File | Measure-Object -Property Length -Sum).Sum
  $remove = "`"" + (Join-Path $system32 "WindowsPowerShell\v1.0\powershell.exe") + "`" -NoProfile -ExecutionPolicy Bypass -File `"" + (Join-Path $Target $UNINSTALL) + "`""
  Set-RegistryKey "Microsoft\Windows\CurrentVersion\Uninstall\$id" @{
    DisplayName = $NAME; DisplayVersion = $version; DisplayIcon = $icon; Publisher = "$NAME project"
    InstallLocation = $Target; InstallDate = (Get-Date).ToString("yyyyMMdd"); EstimatedSize = [int]($size / 1024)
    URLInfoAbout = $HOMEPAGE; UninstallString = "$remove -Ask"; QuietUninstallString = $remove; NoModify = 1; NoRepair = 1
  }
  # Windows reads its lists again (not for a test key).
  if ($RegistryRoot -eq "Software") {
    $env:LIB = $null
    Add-Type -Namespace Swiftlet -Name Shell -MemberDefinition '[DllImport("shell32.dll")] public static extern void SHChangeNotify(int id, int flags, System.IntPtr a, System.IntPtr b);'
    [Swiftlet.Shell]::SHChangeNotify(0x08000000, 0, [IntPtr]::Zero, [IntPtr]::Zero)
    if (-not (Test-WindowsSees "$RegistryRoot\$client")) {
      Write-Host "WARNING: this window belongs to an app that Windows gives a private copy of the registry, so"
      Write-Host "         Installed apps and Default apps will not show $NAME. Run this installer again from"
      Write-Host "         your own PowerShell window (Start menu > Windows PowerShell)."
      return
    }
  }
  Write-Host "Windows lists $NAME under Installed apps, and under Default apps as a web browser you can choose."
}

# Rights icacls gives for (OI)(CI)RX and (OI)(CI)M, as Windows stores them.
$RX = [System.Security.AccessControl.FileSystemRights]"ReadAndExecute, Synchronize"
$MODIFY = [System.Security.AccessControl.FileSystemRights]"Modify, Synchronize"
$FULL = [System.Security.AccessControl.FileSystemRights]::FullControl

# ------------------------------------------------------------------ checks
$Source = Get-FullPath $Source
foreach ($f in @($START_CMD, $UPDATE_CMD, $MOVE_CMD, $UNINSTALL, $ICON, "package\move.py", "package\move.ps1", "package\make.py", "package\adlist.py", "package\package.json", "package\clear-startup-cache.ps1", "package\ownexe.py", "package\open.py")) {
  if (-not (Test-Path -LiteralPath (Join-Path $Source $f))) { Stop-Install "$Source\$f is missing; unpack the whole release again." }
}
# 1. The Firefox version first: this release is made for exactly one version.
$need = (Get-Content -LiteralPath (Join-Path $Source "package\package.json") -Raw | ConvertFrom-Json).firefox
if (-not $Firefox) { $Firefox = Join-Path $env:ProgramFiles "Mozilla Firefox" }
$Firefox = Get-FullPath $Firefox
$have = $null
$appIni = Join-Path $Firefox "application.ini"
if ((Test-Path -LiteralPath (Join-Path $Firefox "firefox.exe")) -and (Test-Path -LiteralPath $appIni)) {
  $line = Get-Content -LiteralPath $appIni | Where-Object { $_ -match '^Version=' } | Select-Object -First 1
  if ($line) { $have = $line.Substring(8).Trim() }
}
if (-not $have) {
  Stop-Install "no official Firefox found in `"$Firefox`": install Firefox $need (64-bit) from mozilla.org, or name its folder with -Firefox."
}
if ($have -ne $need) {
  $older = $false
  try { $older = ([version]($have -replace '[^0-9.].*$', '')) -lt ([version]($need -replace '[^0-9.].*$', '')) } catch { }
  if ($older) {
    Stop-Install "this $NAME release needs Firefox $need and your Firefox is ${have}: update Firefox (Help > About Firefox), then run this again."
  }
  Stop-Install "this $NAME release is made for Firefox $need and your Firefox is ${have}: a newer $NAME release made for Firefox $have is needed."
}
Write-Host "Firefox $have found in $Firefox (the version this release is made for)."

# 2. Python 3.12 or newer (a python.org install; never one from the current folder or the Store stub).
function Test-Python([string] $dir) {
  $exe = Join-Path $dir "python.exe"
  if (-not (Test-Path -LiteralPath $exe -PathType Leaf) -or -not (Test-Path -LiteralPath (Join-Path $dir "Lib\os.py"))) { return $false }
  $v = & $exe -I -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
  if ($LASTEXITCODE -ne 0 -or -not $v) { return $false }
  return ([version]$v.Trim()) -ge ([version]"3.12")
}
if ($Python) {
  $Python = Get-FullPath $Python
  if (-not (Test-Python $Python)) { Stop-Install "no Python 3.12 or newer in `"$Python`" (python.exe and its Lib folder)." }
} else {
  $candidates = @()
  foreach ($root in @((Join-Path $env:LOCALAPPDATA "Programs\Python"), $env:ProgramFiles)) {
    if ($root -and (Test-Path -LiteralPath $root)) {
      $candidates += Get-ChildItem -LiteralPath $root -Directory -Filter "Python3*" -ErrorAction SilentlyContinue |
        Sort-Object { [int](($_.Name -replace '^Python3', '') -replace '[^0-9].*$', '0') } -Descending | ForEach-Object { $_.FullName }
    }
  }
  $Python = $candidates | Where-Object { Test-Python $_ } | Select-Object -First 1
  if (-not $Python) {
    Stop-Install "$NAME needs Python 3.12 or newer to build itself and none was found: install it from python.org (for this user is enough), then run this again, or name its folder with -Python."
  }
}
Write-Host "Python found in $Python."
if ($AdListFrom -and $AdListFrom -notmatch '^http://(127\.0\.0\.1|localhost):\d+/?$') {
  Stop-Install "-AdListFrom is for a local test server only (http://127.0.0.1:PORT)."
}

$Target = Get-FullPath $Target
$ProfileDir = Get-FullPath $ProfileDir
foreach ($p in @($Target, $ProfileDir)) {
  $parent = Split-Path -Parent $p
  if (-not $parent -or -not (Test-Path -LiteralPath $parent -PathType Container)) {
    Stop-Install "the parent folder of $p does not exist; this script makes no other folders"
  }
}
if ($Target -eq $ProfileDir -or $ProfileDir.StartsWith("$Target\", "OrdinalIgnoreCase") -or $Target.StartsWith("$ProfileDir\", "OrdinalIgnoreCase")) {
  Stop-Install "the profile must be in its own folder, not in or around the product folder"
}
if ($Target.StartsWith("$Source\", "OrdinalIgnoreCase") -or $Target -eq $Source) {
  Stop-Install "the target must not be inside the release folder"
}
if ($Target.StartsWith("$Firefox\", "OrdinalIgnoreCase") -or $Target -eq $Firefox -or $Firefox.StartsWith("$Target\", "OrdinalIgnoreCase")) {
  Stop-Install "the target must not be in or around the Firefox folder"
}

# Shortcut folders: Windows' known folders unless named (a redirected desktop is found).
$linkDirs = @()
if (-not $NoShortcuts) {
  if (-not $DesktopDir) { $DesktopDir = [Environment]::GetFolderPath([Environment+SpecialFolder]::DesktopDirectory) }
  if (-not $StartMenuDir) { $StartMenuDir = [Environment]::GetFolderPath([Environment+SpecialFolder]::Programs) }
  foreach ($d in @($DesktopDir, $StartMenuDir)) {
    if (-not $d -or -not (Test-Path -LiteralPath $d -PathType Container)) { Stop-Install "the shortcut folder `"$d`" does not exist (or use -NoShortcuts)" }
    $linkDirs += Get-FullPath $d
  }
}
$startCmd = Join-Path $Target $START_CMD
$sha = [System.Security.Cryptography.SHA256]::Create()
$digest = $sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($Target.ToLowerInvariant()))
$WINDOWS_ID = [BitConverter]::ToString($digest, 0, 8).Replace("-", "")
$links = @()
foreach ($d in $linkDirs) {
  $lnk = Join-Path $d $LINK
  if (Test-Path -LiteralPath $lnk) {
    $to = Get-LinkTarget $lnk
    if (-not $to -or -not [string]::Equals($to, $startCmd, [StringComparison]::OrdinalIgnoreCase)) {
      Stop-Install "$lnk exists and points at `"$to`", not at this install. Nothing was changed."
    }
  }
  $links += $lnk
}

$reinstall = $false
if (Test-Path -LiteralPath $Target) {
  $why = Test-OurFolder $Target $MARKER @($RX, $MODIFY)
  if ($why) { Stop-Install "$Target exists and was not made by this script ($why). Nothing was changed." }
  $reinstall = $true
}
# A copy that is running (or a profile in use) is never changed.
if ($reinstall) {
  $d = (Join-Path $Target "firefox") + "\"
  $running = @(Get-CimInstance Win32_Process | Where-Object {
      $_.ExecutablePath -and $_.ExecutablePath.StartsWith($d, [StringComparison]::OrdinalIgnoreCase) })
  if ($running.Count -gt 0) { Stop-Install "$NAME in $Target is running; close it (and any AI app using its swiftlet-agent.exe) and try again. Nothing was changed." }
}
$profileExists = Test-Path -LiteralPath $ProfileDir
if ($profileExists) {
  $why = Test-OurFolder $ProfileDir $PROFILE_MARKER @($FULL)
  if ($why) { Stop-Install "$ProfileDir exists and was not made by this script ($why). Nothing was changed." }
}

# ------------------------------------------------------------------ profile
Write-Host "Installing $NAME into $Target, its profile (bookmarks, settings) into $ProfileDir."
Write-Host "Swiftlet is built from your Firefox on this PC; this takes about two minutes."
$madeProfile = $false
if (-not $profileExists) {
  New-LockedFolder $ProfileDir $FULL
  Set-Content -LiteralPath (Join-Path $ProfileDir $PROFILE_MARKER) -Value $me.Value -Encoding ascii
  $madeProfile = $true
  Write-Host "made the profile folder $ProfileDir (only this user, SYSTEM and Administrators can open it)"
} else {
  Write-Host "kept the profile folder $ProfileDir (made by this script before; bookmarks and settings stay)"
}

# ------------------------------------------------------------------ product
$opened = $false
$madeTarget = $false
$built = $false
try {
  if ($reinstall) {
    # Ours: open write access for the copy, closed again below. The old firefox\ stays
    # until make.py has built and checked the new one (it switches only at the end).
    Invoke-Checked $icacls @($Target, "/grant", "*$($me.Value):(OI)(CI)M", "/Q")
    $opened = $true
    Set-Content -LiteralPath (Join-Path $Target $OPEN_MARK) -Value "open" -Encoding ascii
    foreach ($old in @("python", "package", "work", $START_CMD, $UPDATE_CMD, $MOVE_CMD, $UNINSTALL, $ICON, "shortcuts.txt",
                       "profile-folder.txt", "firefox-folder.txt", $ID_FILE)) {
      $p = Join-Path $Target $old
      if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Recurse -Force }
    }
  } else {
    # Write access for this user only while the files are copied in and built.
    New-LockedFolder $Target $MODIFY
    $opened = $true
    $madeTarget = $true
    Set-Content -LiteralPath (Join-Path $Target $OPEN_MARK) -Value "open" -Encoding ascii
  }
  foreach ($f in @($START_CMD, $UPDATE_CMD, $MOVE_CMD, $UNINSTALL, $ICON)) {
    Copy-Item -LiteralPath (Join-Path $Source $f) -Destination $Target
  }
  # The build package (no compiled Python files).
  Copy-Item -LiteralPath (Join-Path $Source "package") -Destination (Join-Path $Target "package") -Recurse
  Get-ChildItem -LiteralPath (Join-Path $Target "package") -Recurse -Force -Directory -Filter "__pycache__" |
    ForEach-Object { Remove-Item -LiteralPath $_.FullName -Recurse -Force }
  # Python, without installed packages and their programs.
  $py = Join-Path $Target "python"
  New-Item -ItemType Directory -Path $py | Out-Null
  Get-ChildItem -LiteralPath $Python -Force | Where-Object { $_.Name -notin @("Scripts", "Doc", "Lib") } |
    ForEach-Object { Copy-Item -LiteralPath $_.FullName -Destination $py -Recurse }
  New-Item -ItemType Directory -Path (Join-Path $py "Lib\site-packages") | Out-Null
  Get-ChildItem -LiteralPath (Join-Path $Python "Lib") -Force |
    Where-Object { $_.Name -notin @("site-packages", "__pycache__") } |
    ForEach-Object { Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $py "Lib") -Recurse }
  $pyExe = Join-Path $py "python.exe"
  Set-Content -LiteralPath (Join-Path $Target "profile-folder.txt") -Value $ProfileDir -Encoding ascii -NoNewline
  Set-Content -LiteralPath (Join-Path $Target "firefox-folder.txt") -Value $Firefox -Encoding ascii -NoNewline
  Set-Content -LiteralPath (Join-Path $Target "shortcuts.txt") -Value $links -Encoding ascii
  Set-Content -LiteralPath (Join-Path $Target $ID_FILE) -Value $WINDOWS_ID -Encoding ascii -NoNewline
  Set-Content -LiteralPath (Join-Path $Target $MARKER) -Value $me.Value -Encoding ascii
  # 3. The ad list, from the public lists (or the local test server of -AdListFrom).
  Write-Host ""
  Write-Host "Making the ad list from the public lists..."
  $adArgs = @("-I", "-B", (Join-Path $Target "package\adlist.py"), "--force")
  if ($AdListFrom) { $adArgs += @("--from-url", $AdListFrom) }
  & $pyExe @adArgs
  if ($LASTEXITCODE -ne 0) {
    throw "the ad lists could not be made (the line above says why): check the internet connection and run this installer again."
  }
  # 4. Build Swiftlet from the official Firefox.
  Write-Host ""
  Write-Host "Building $NAME from Firefox $have..."
  & $pyExe -I -B (Join-Path $Target "package\make.py") --official $Firefox --base $Target
  if ($LASTEXITCODE -ne 0) {
    throw "the build did not finish (the STOPPED line above says why)."
  }
  $built = $true
  # Old compiled scripts of the previous browser files (only <profile>\startupCache).
  $ps = Join-Path $system32 "WindowsPowerShell\v1.0\powershell.exe"
  $savedModulePath = $env:PSModulePath
  $env:PSModulePath = $null   # a PowerShell 7 module path breaks Windows PowerShell's own modules
  try {
    & $ps -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Target "package\clear-startup-cache.ps1") `
      -Firefox (Join-Path $Target "firefox") -ProfileDir $ProfileDir -Stamp (Join-Path $Target "cache-cleared-for.txt")
    if ($LASTEXITCODE -ne 0) { Write-Host "WARNING: the old compiled scripts were not removed (see the line above)." }
  } finally { $env:PSModulePath = $savedModulePath }
  # Every file and folder inside only inherits (no own permissions copied in).
  Invoke-Checked $icacls @("$Target\*", "/reset", "/T", "/C", "/Q")
} catch {
  $why = "$_"
  if ($madeTarget) {
    # A new install that did not finish: the folders it made are removed again.
    & $icacls $Target /grant "*$($me.Value):(OI)(CI)F" /Q | Out-Null
    Remove-Item -LiteralPath $Target -Recurse -Force -ErrorAction SilentlyContinue
    if ($madeProfile) { Remove-Item -LiteralPath $ProfileDir -Recurse -Force -ErrorAction SilentlyContinue }
    $opened = $false
    Stop-Install "$why Nothing is left installed."
  }
  Stop-Install "$why The $NAME that was installed before stays as it was."
} finally {
  if ($opened) {
    # Read and run only for this user, whatever happened above.
    Remove-Item -LiteralPath (Join-Path $Target $OPEN_MARK) -Force -ErrorAction SilentlyContinue
    & $icacls $Target /grant:r "*$($me.Value):(OI)(CI)RX" /Q | Out-Null
    if ($LASTEXITCODE -ne 0) {
      Set-Content -LiteralPath (Join-Path $Target $OPEN_MARK) -Value "open" -Encoding ascii -ErrorAction SilentlyContinue
      Write-Host "WARNING: could not take away write access from $Target"
    }
  }
}

$why = Test-OurFolder $Target $MARKER @($RX)
if ($why) { Stop-Install "the permissions of $Target are not as planned: $why" }
$why = Test-OurFolder $ProfileDir $PROFILE_MARKER @($FULL)
if ($why) { Stop-Install "the permissions of $ProfileDir are not as planned: $why" }

# ------------------------------------------------------------------ shortcuts
# Started minimized: the start script closes its window as soon as the browser
# runs, and shows it only for a message.
$shell = $null
foreach ($lnk in $links) {
  if (-not $shell) { $shell = New-Object -ComObject WScript.Shell }
  $s = $shell.CreateShortcut($lnk)
  $s.TargetPath = $startCmd
  $s.Arguments = ""
  $s.WorkingDirectory = $Target
  $s.IconLocation = (Join-Path $Target $ICON) + ",0"
  $s.WindowStyle = 7
  $s.Description = "Start $NAME"
  $s.Save()
  try { Set-LinkAppId $lnk $TASKBAR_ID } catch { Stop-Install "could not give $lnk the taskbar id $TASKBAR_ID`: $_" }
  Write-Host "shortcut $lnk (taskbar id $TASKBAR_ID)"
  $copy = Get-PrivateCopy $lnk
  if ($copy) {
    Write-Host "WARNING: Windows put this shortcut in an app's private copy of your AppData folder ($copy),"
    Write-Host "         so the Start menu will not show it. Run this installer again from your own PowerShell"
    Write-Host "         window (Start menu > Windows PowerShell), not from inside that app."
  }
}

# ------------------------------------------------------------------ Windows
try {
  $package = Get-Content -LiteralPath (Join-Path $Target "package\package.json") -Raw | ConvertFrom-Json
  Add-WindowsEntries $(if ($package.PSObject.Properties["release"]) { $package.release } else { $have })
} catch { Write-Host "WARNING: Windows does not list $NAME under Installed apps or Default apps: $_" }

Write-Host "OK: $NAME is installed in $Target (you can run it but not change it; only an update changes it). Profile: $ProfileDir."
Write-Host "Start $NAME with `"$startCmd`"$(if ($links) { ' or the ' + $NAME + ' shortcut' }). Update it with `"$(Join-Path $Target $UPDATE_CMD)`"."
Write-Host "Copy your Firefox profiles into it with `"$(Join-Path $Target $MOVE_CMD)`"."
Write-Host "Remove it under Settings > Apps, or with `"$(Join-Path $Target $UNINSTALL)`" (keeps the profile unless -RemoveProfile)."
Write-Host "AI apps (Claude Code, Codex, Antigravity) control $NAME through $Target\firefox\swiftlet-agent.exe;"
Write-Host "connect each one to that file again (README.md says how)."
exit 0
