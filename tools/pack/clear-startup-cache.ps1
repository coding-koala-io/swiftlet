# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
<#
Remove the folder "startupCache" from the AI copy's own profile when the
browser files changed since the last time this ran.

Why: Firefox keeps compiled scripts in <profile>\startupCache and throws them
away only when its version or build number changes. Our own rebuilds keep
Mozilla's build number, so without this step the old scripts can keep running.

  powershell -NoProfile -ExecutionPolicy Bypass -File clear-startup-cache.ps1
      -Firefox <folder of firefox.exe> -ProfileDir <profile folder> -Stamp <file>

Rules: only <ProfileDir>\startupCache is removed, and that of the profiles copied from
Firefox (move.ps1: "<ProfileDir> from Firefox\<name>"), nothing else; only when
<ProfileDir> is the profile install.ps1 made for this user (its marker file
names this user); only when no program from -Firefox is running and the
profile is not in use (its parent.lock can be opened alone). -Stamp holds the
fingerprint (sha256 of omni.ja, browser\omni.ja and application.ini) the cache
was last cleared for; it is written after the removal. If the browser is open,
nothing is removed and the stamp is not written, so the next update or install
does it.
Exit code: 0 = removed or nothing to do, 2 = not done (the line says why).
#>
param(
  [Parameter(Mandatory)] [string] $Firefox,
  [Parameter(Mandatory)] [string] $ProfileDir,
  [Parameter(Mandatory)] [string] $Stamp
)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version 2
$PROFILE_MARKER = "made-by-install.ps1.txt"
$me = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value

$Firefox = [System.IO.Path]::GetFullPath($Firefox).TrimEnd("\")
$ProfileDir = [System.IO.Path]::GetFullPath($ProfileDir).TrimEnd("\")

function Get-Fingerprint {
  $h = [System.Security.Cryptography.SHA256]::Create()
  $parts = foreach ($f in @("omni.ja", "browser\omni.ja", "application.ini")) {
    $p = Join-Path $Firefox $f
    if (-not (Test-Path -LiteralPath $p -PathType Leaf)) { return $null }
    $s = [System.IO.File]::OpenRead($p)
    try { [BitConverter]::ToString($h.ComputeHash($s)).Replace("-", "") } finally { $s.Dispose() }
  }
  return ($parts -join " ")
}

$now = Get-Fingerprint
if (-not $now) { Write-Host "Startup cache: no browser in $Firefox; nothing removed."; exit 2 }
$last = $null
if (Test-Path -LiteralPath $Stamp -PathType Leaf) { $last = (Get-Content -LiteralPath $Stamp -TotalCount 1) }
if ($last -eq $now) { Write-Host "Startup cache: browser files unchanged; nothing removed."; exit 0 }

$copies = "$ProfileDir from Firefox"
if (-not (Test-Path -LiteralPath $ProfileDir -PathType Container) -and -not (Test-Path -LiteralPath $copies)) {
  # No profile yet: nothing cached; remember the files.
  Set-Content -LiteralPath $Stamp -Value $now -Encoding ascii
  Write-Host "Startup cache: no profile yet; nothing to remove."
  exit 0
}
foreach ($p in @($ProfileDir, $copies)) {
  if (-not (Test-Path -LiteralPath $p)) { continue }
  $marker = Join-Path $p $PROFILE_MARKER
  if (-not (Test-Path -LiteralPath $marker -PathType Leaf) -or (Get-Content -LiteralPath $marker -TotalCount 1).Trim() -ne $me) {
    Write-Host "Startup cache: $p was not made by install.ps1 or move.ps1 for this user; left alone."
    exit 2
  }
}
$profiles = @($ProfileDir)
if (Test-Path -LiteralPath $copies) { $profiles += @(Get-ChildItem -LiteralPath $copies -Directory -Force | ForEach-Object { $_.FullName }) }

# Is the browser closed? No program from the copy, and the profile not in use.
$d = $Firefox + "\"
$running = @(Get-CimInstance Win32_Process | Where-Object {
    $_.ExecutablePath -and $_.ExecutablePath.StartsWith($d, [StringComparison]::OrdinalIgnoreCase) })
$inUse = $false
foreach ($p in $profiles) {
  $lock = Join-Path $p "parent.lock"
  if (Test-Path -LiteralPath $lock -PathType Leaf) {
    try {
      $s = [System.IO.File]::Open($lock, "Open", "ReadWrite", "None")
      $s.Dispose()
    } catch { $inUse = $true }
  }
}
if ($running.Count -gt 0 -or $inUse) {
  Write-Host "Startup cache: Swiftlet is open, so its old compiled scripts were not removed; close it and run the update again."
  exit 2
}

foreach ($p in $profiles) {
  $cache = Join-Path $p "startupCache"
  if (Test-Path -LiteralPath $cache) {
    $item = Get-Item -LiteralPath $cache -Force
    if ($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
      # A link: remove the link only, never what it points to.
      [System.IO.Directory]::Delete($cache, $false)
    } elseif ($item.PSIsContainer) {
      [System.IO.Directory]::Delete($cache, $true)
    } else {
      Write-Host "Startup cache: $cache is a file, not a folder; left alone."
      exit 2
    }
    Write-Host "Startup cache: removed $cache (the browser files changed)."
  } else {
    Write-Host "Startup cache: none in $p."
  }
}
Set-Content -LiteralPath $Stamp -Value $now -Encoding ascii
exit 0
