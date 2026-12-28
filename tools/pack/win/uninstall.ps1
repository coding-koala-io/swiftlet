# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
<#
Remove Swiftlet as install.ps1 made it, and nothing else.

  powershell -NoProfile -ExecutionPolicy Bypass -File "<Target>\uninstall.ps1"
      [-Target <folder>] [-DesktopDir <folder>] [-StartMenuDir <folder>] [-RemoveProfile] [-Ask]

-Target: the install folder. Default: the folder of this script when it is an
install (the installed copy of this file), else %LOCALAPPDATA%\<NAME> ($NAME below).

-Ask: asks first and keeps the window open at the end (Windows' own Uninstall button
starts it so). -RegistryRoot: the key install.ps1 was given (tests only).

What it removes:
  - the shortcuts "<NAME>" named in <Target>\shortcuts.txt and in -DesktopDir
    and -StartMenuDir (default: Windows' known folders for the desktop and
    the Start menu), each only when it points at <Target>\<NAME>.cmd;
  - <Target>, only if install.ps1 made it (its marker file names this user,
    this user owns it, its permissions are the ones install.ps1 sets);
  - the entries install.ps1 made in this user's part of the registry (Installed apps,
    Default apps, Open with), only those of this install (windows-id.txt);
  - the entries that Mozilla's program wrote for <Target> into this user's
    part of the registry (HKCU\Software\Mozilla\Firefox; start times and the
    like). Only entries whose name starts with <Target>\ go; those of an
    installed Firefox stay;
  - with -RemoveProfile only: the profile folder named in
    <Target>\profile-folder.txt, only if install.ps1 made it (its own marker
    file). Without -RemoveProfile the profile is kept (bookmarks, settings,
    logins) and a later install uses it again. Profiles copied from Firefox
    ("<profile> from Firefox") are always kept; their shortcuts are removed.
It stops before removing anything when a program of <Target> runs or the
profile is in use, or when a folder was not made by install.ps1.
Folders are removed with rmdir, which removes a link inside them as a link
and never what it points to. No administrator rights.
#>
param(
  [string] $Target = "",
  [string] $DesktopDir = "",
  [string] $StartMenuDir = "",
  [switch] $RemoveProfile,
  [switch] $Ask,
  [string] $RegistryRoot = "Software"
)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version 2

$NAME = "Swiftlet"
$MARKER = "installed-by-install.ps1.txt"
$PROFILE_MARKER = "made-by-install.ps1.txt"
$START_CMD = "$NAME.cmd"
$LINK = "$NAME.lnk"

$system32 = Join-Path $env:SystemRoot "System32"
if (-not (Test-Path (Join-Path $system32 "icacls.exe"))) { $system32 = "C:\Windows\System32" }
$icacls = Join-Path $system32 "icacls.exe"
$cmd = Join-Path $system32 "cmd.exe"

$me = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
$system = New-Object System.Security.Principal.SecurityIdentifier "S-1-5-18"
$admins = New-Object System.Security.Principal.SecurityIdentifier "S-1-5-32-544"
$RX = [System.Security.AccessControl.FileSystemRights]"ReadAndExecute, Synchronize"
$MODIFY = [System.Security.AccessControl.FileSystemRights]"Modify, Synchronize"
$FULL = [System.Security.AccessControl.FileSystemRights]::FullControl

function Stop-Uninstall([string] $message) {
  Write-Host "STOPPED: $message"
  if ($Ask) { [void](Read-Host "Press Enter to close") }
  exit 1
}

if ($RegistryRoot -notmatch '^Software(\\SwiftletTest-[A-Za-z0-9]+)?$') { Stop-Uninstall "-RegistryRoot is for tests only (Software\SwiftletTest-...)." }

function Get-FullPath([string] $path) {
  return [System.IO.Path]::GetFullPath($path).TrimEnd("\")
}

# The same checks as install.ps1: made by it, for this user, with its permissions.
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

function Get-Entries-For([System.Security.AccessControl.FileSystemRights] $userRights) {
  $flags = "ContainerInherit, ObjectInherit"
  return @(
    ("{0}:{1}:Allow:{2}:False" -f $system.Value, [int][System.Security.AccessControl.FileSystemRights]::FullControl, $flags),
    ("{0}:{1}:Allow:{2}:False" -f $admins.Value, [int][System.Security.AccessControl.FileSystemRights]::FullControl, $flags),
    ("{0}:{1}:Allow:{2}:False" -f $me.Value, [int]$userRights, $flags))
}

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
  return "its permissions are not the ones install.ps1 sets: $($e.Entries -join ', ')"
}

# Through the Explorer shell: WScript.Shell cannot open a name with letters outside the PC's code page.
function Get-LinkTarget([string] $lnk) {
  try {
    $folder = (New-Object -ComObject Shell.Application).NameSpace((Split-Path -Parent $lnk))
    return $folder.ParseName((Split-Path -Leaf $lnk)).GetLink.Path
  } catch { return $null }
}

# rmdir /s /q removes a junction or link inside as a link, never its target.
function Remove-Folder([string] $path) {
  & $cmd /d /c "rmdir /s /q `"$path`""
  if (Test-Path -LiteralPath $path) { Stop-Uninstall "could not remove $path completely (a file in it is open?)" }
}

# ------------------------------------------------------------------ checks
if (-not $Target) {
  if (Test-Path -LiteralPath (Join-Path $PSScriptRoot $MARKER)) { $Target = $PSScriptRoot } else { $Target = Join-Path $env:LOCALAPPDATA $NAME }
}
$Target = Get-FullPath $Target
if (-not (Test-Path -LiteralPath $Target -PathType Container)) { Stop-Uninstall "$Target does not exist. Nothing was changed." }
$why = Test-OurFolder $Target $MARKER @($RX, $MODIFY)
if ($why) { Stop-Uninstall "$Target was not made by install.ps1 ($why). Nothing was changed." }

$running = @(Get-CimInstance Win32_Process | Where-Object {
    $_.ExecutablePath -and $_.ExecutablePath.StartsWith("$Target\", [StringComparison]::OrdinalIgnoreCase) })
if ($running.Count -gt 0) { Stop-Uninstall "$NAME in $Target is running ($($running.Count) programs); close it (and any AI app using its swiftlet-agent.exe) and try again. Nothing was changed." }

$ProfileDir = $null
$pf = Join-Path $Target "profile-folder.txt"
if (Test-Path -LiteralPath $pf) { $ProfileDir = Get-FullPath (Get-Content -LiteralPath $pf -TotalCount 1).Trim() }
if ($RemoveProfile -and $ProfileDir -and (Test-Path -LiteralPath $ProfileDir)) {
  $why = Test-OurFolder $ProfileDir $PROFILE_MARKER @($FULL)
  if ($why) { Stop-Uninstall "$ProfileDir was not made by install.ps1 ($why). Nothing was changed." }
  # Firefox holds parent.lock open while it uses the profile.
  $lock = Join-Path $ProfileDir "parent.lock"
  if (Test-Path -LiteralPath $lock) {
    try { [System.IO.File]::Open($lock, "Open", "ReadWrite", "None").Close() }
    catch { Stop-Uninstall "the profile $ProfileDir is in use; close the browser using it and try again. Nothing was changed." }
  }
}

# Shortcuts: the ones install.ps1 wrote down plus the given or known folders.
if (-not $DesktopDir) { $DesktopDir = [Environment]::GetFolderPath([Environment+SpecialFolder]::DesktopDirectory) }
if (-not $StartMenuDir) { $StartMenuDir = [Environment]::GetFolderPath([Environment+SpecialFolder]::Programs) }
$candidates = @()
$sf = Join-Path $Target "shortcuts.txt"
if (Test-Path -LiteralPath $sf) { $candidates += @(Get-Content -LiteralPath $sf | Where-Object { $_.Trim() }) }
foreach ($d in @($DesktopDir, $StartMenuDir)) {
  if (-not $d) { continue }
  $candidates += (Join-Path $d $LINK)
  # The profiles copied from Firefox (move.ps1) have their own "<NAME> <profile>" shortcuts.
  if (Test-Path -LiteralPath $d) { $candidates += @(Get-ChildItem -LiteralPath $d -Filter "$NAME *.lnk" -File | ForEach-Object { $_.FullName }) }
}
$startCmd = Join-Path $Target $START_CMD
$seen = @{}
$links = @()
foreach ($lnk in $candidates) {
  $lnk = Get-FullPath $lnk
  if ($seen.ContainsKey($lnk.ToLowerInvariant())) { continue }
  $seen[$lnk.ToLowerInvariant()] = 1
  if (-not (Test-Path -LiteralPath $lnk -PathType Leaf)) { continue }
  $to = Get-LinkTarget $lnk
  if ($to -and [string]::Equals($to, $startCmd, [StringComparison]::OrdinalIgnoreCase)) { $links += $lnk }
  else { Write-Host "kept $lnk (it points at `"$to`", not at this install)" }
}

# The id of this install's Windows entries; none when an earlier version installed it.
$windowsId = $null
$idFile = Join-Path $Target "windows-id.txt"
if (Test-Path -LiteralPath $idFile) {
  $windowsId = "$(Get-Content -LiteralPath $idFile -TotalCount 1)".Trim()
  if ($windowsId -notmatch '^[0-9A-F]{16}$') { $windowsId = $null }
}

if ($Ask) {
  Write-Host "Remove $NAME from this PC?"
  if ($ProfileDir) { Write-Host "Your bookmarks, passwords and settings stay in $ProfileDir." }
  if ((Read-Host "Type Y and press Enter to remove it, or only Enter to keep it") -notmatch '^\s*y') {
    Write-Host "Nothing was changed."
    exit 0
  }
}

# ------------------------------------------------------------------ remove
foreach ($lnk in $links) {
  Remove-Item -LiteralPath $lnk -Force
  Write-Host "removed shortcut $lnk"
}
# Not inside the folder that goes away (also the process's own current folder,
# which Set-Location does not change).
Set-Location -LiteralPath (Split-Path -Parent $Target)
[System.IO.Directory]::SetCurrentDirectory((Split-Path -Parent $Target))
# This user owns the folder and may open it for removal.
& $icacls $Target /grant "*$($me.Value):(OI)(CI)F" /Q | Out-Null
if ($LASTEXITCODE -ne 0) { Stop-Uninstall "could not open $Target for removal (icacls $LASTEXITCODE)" }
Remove-Folder $Target
Write-Host "removed $Target"
$gone = 0
foreach ($n in @("Launcher", "PreXULSkeletonUISettings", "DllPrefetchExperiment", "Default Browser Agent")) {
  $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey("Software\Mozilla\Firefox\$n", $true)
  if (-not $key) { continue }
  foreach ($v in $key.GetValueNames()) {
    if ($v.StartsWith("$Target\", [StringComparison]::OrdinalIgnoreCase)) { $key.DeleteValue($v, $false); $gone++ }
  }
  $key.Close()
}
Write-Host "removed $gone registry entries of $Target"
if ($windowsId) {
  $software = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey($RegistryRoot, $true)
  foreach ($k in @("Microsoft\Windows\CurrentVersion\Uninstall\$NAME-$windowsId", "Clients\StartMenuInternet\$NAME-$windowsId",
                   "Classes\${NAME}URL-$windowsId", "Classes\${NAME}HTML-$windowsId", "Classes\${NAME}PDF-$windowsId")) {
    $software.DeleteSubKeyTree($k, $false)
  }
  $key = $software.OpenSubKey("RegisteredApplications", $true)
  if ($key) { $key.DeleteValue("$NAME-$windowsId", $false); $key.Close() }
  foreach ($ext in @(".htm", ".html", ".xhtml", ".shtml", ".svg", ".webp", ".pdf")) {
    $key = $software.OpenSubKey("Classes\$ext\OpenWithProgids", $true)
    if (-not $key) { continue }
    foreach ($kind in @("HTML", "PDF")) { $key.DeleteValue("$NAME$kind-$windowsId", $false) }
    $key.Close()
    # a key that is empty now was made for this entry
    foreach ($k in @("Classes\$ext\OpenWithProgids", "Classes\$ext")) {
      $key = $software.OpenSubKey($k)
      $empty = $key.ValueCount -eq 0 -and $key.SubKeyCount -eq 0
      $key.Close()
      if (-not $empty) { break }
      $software.DeleteSubKey($k, $false)
    }
  }
  $software.Close()
  if ($RegistryRoot -eq "Software") {
    try {
      $env:LIB = $null
      Add-Type -Namespace Swiftlet -Name Shell -MemberDefinition '[DllImport("shell32.dll")] public static extern void SHChangeNotify(int id, int flags, System.IntPtr a, System.IntPtr b);'
      [Swiftlet.Shell]::SHChangeNotify(0x08000000, 0, [IntPtr]::Zero, [IntPtr]::Zero)
    } catch { }      # Windows shows the change after the next sign-in
  }
  Write-Host "removed $NAME from Windows' Installed apps and Default apps"
}
if ($ProfileDir -and (Test-Path -LiteralPath $ProfileDir)) {
  if ($RemoveProfile) {
    Remove-Folder $ProfileDir
    Write-Host "removed $ProfileDir"
  } else {
    Write-Host "kept $ProfileDir (your bookmarks and settings; -RemoveProfile removes it, or install again to use it)"
  }
}
if ($ProfileDir -and (Test-Path -LiteralPath "$ProfileDir from Firefox")) {
  Write-Host "kept $ProfileDir from Firefox (the profiles you copied from Firefox, with their passwords; delete that folder if you do not need them)"
}
Write-Host "OK: $NAME is uninstalled."
if ($Ask) { [void](Read-Host "Press Enter to close") }
exit 0
