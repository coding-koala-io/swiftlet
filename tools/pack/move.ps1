# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
<#
Copy Firefox profiles into an installed Swiftlet: a window lists them, you tick the ones you want.

  <Target>\Swiftlet move from Firefox.cmd        (double-click)
  powershell -NoProfile -STA -ExecutionPolicy Bypass -File "<Target>\package\move.ps1"
      [-Choose "Work;Home"]     no window: copy the profiles with these names
      [-Target <folder>]       another installed Swiftlet than the one this file is in
      [-FirefoxDir <folder>] [-DesktopDir <folder>] [-StartMenuDir <folder>]   (tests)
  For the browser's import page (Settings > Import data > Firefox: everything), no window,
  one line of plain-ASCII JSON as the answer:
      -Json -List              the Firefox profiles (move.py list)
      -Json -From <folder>     copy the listed profile in that folder, with its shortcuts
      -Json -Main <name>       make the copy in that folder the main one (move.py main)
      -Json -Undo              the first Swiftlet profile is the main one again

Each copy is a Swiftlet profile of its own in "<profile folder> from Firefox\<name>", in a folder
that only this user, SYSTEM and Administrators can open, with its own shortcut "Swiftlet <name>" on
the desktop and in the Start menu. The Swiftlet profile you have now is not changed. What is copied and
what is left out: move.py. Firefox's profiles are only read.
#>
param(
  [string] $Choose = "",
  [string] $Target = "",
  [string] $FirefoxDir = "",
  [string] $DesktopDir = "",
  [string] $StartMenuDir = "",
  [switch] $Json,
  [switch] $List,
  [string] $From = "",
  [string] $Main = "",
  [switch] $Undo
)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version 2
$NAME = "Swiftlet"
$PROFILE_MARKER = "made-by-install.ps1.txt"
$TASKBAR_ID = "$NAME.Browser"          # the same as install.ps1
if (-not $Target) { $Target = Split-Path -Parent $PSScriptRoot }
$Target = $Target.TrimEnd("\")
$startCmd = Join-Path $Target "$NAME.cmd"
$python = Join-Path $Target "python\python.exe"
$system32 = Join-Path $env:SystemRoot "System32"
if (-not (Test-Path (Join-Path $system32 "icacls.exe"))) { $system32 = "C:\Windows\System32" }

# One line of JSON with only ASCII letters (the console's code page cannot change the others).
function Write-Json($o) {
  $j = ConvertTo-Json $o -Compress
  [Console]::Out.WriteLine([regex]::Replace($j, '[^\x20-\x7e]', { param($m) '\u{0:x4}' -f [int][char]$m.Value }))
}
function Stop-Move([string] $message) {
  if ($Json) { Write-Json @{ ok = $false; why = $message } } else { Write-Host "STOPPED: $message" }
  exit 1
}

if (-not (Test-Path -LiteralPath $python) -or -not (Test-Path -LiteralPath (Join-Path $Target "profile-folder.txt"))) {
  Stop-Move "start this from an installed $NAME (install.ps1 first)."
}
$store = (Get-Content -LiteralPath (Join-Path $Target "profile-folder.txt") -TotalCount 1).Trim() + " from Firefox"
if (-not $DesktopDir) { $DesktopDir = [Environment]::GetFolderPath([Environment+SpecialFolder]::DesktopDirectory) }
if (-not $StartMenuDir) { $StartMenuDir = [Environment]::GetFolderPath([Environment+SpecialFolder]::Programs) }
$version = (Get-Content -LiteralPath (Join-Path $Target "firefox\application.ini") | Where-Object { $_ -match '^Version=' } | Select-Object -First 1).Substring(8).Trim()
$me = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value

# move.py answers in one line of plain-ASCII JSON.
function Invoke-Move([string[]] $arguments) {
  $all = @("-I", "-B", (Join-Path $PSScriptRoot "move.py")) + $arguments + @("--store", $store)
  if ($FirefoxDir) { $all += @("--firefox-dir", $FirefoxDir) }
  $out = & $python @all
  if (-not $out) { throw "the copy program gave no answer" }
  return (@($out)[-1] | ConvertFrom-Json)
}

function Get-Profiles { return @(Invoke-Move @("list") | ForEach-Object { $_ }) }

function Get-Size([long] $bytes) {
  if ($bytes -ge 1GB) { return "{0:0.0} GB" -f ($bytes / 1GB) }
  return "{0:0} MB" -f [Math]::Max(1, $bytes / 1MB)
}

# The folder of the copies, closed to other users before anything is copied into it.
function New-Store {
  $marker = Join-Path $store $PROFILE_MARKER
  if (Test-Path -LiteralPath $store) {
    if (-not (Test-Path -LiteralPath $marker)) { Stop-Move "$store exists and was not made by this program. Nothing was copied." }
    return
  }
  New-Item -ItemType Directory -Path $store | Out-Null
  & (Join-Path $system32 "icacls.exe") $store /inheritance:r /grant:r "*${me}:(OI)(CI)F" "*S-1-5-18:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F" /Q | Out-Null
  if ($LASTEXITCODE -ne 0) { [System.IO.Directory]::Delete($store); Stop-Move "could not close $store to other users. Nothing was copied." }
  Set-Content -LiteralPath $marker -Value $me -Encoding ascii
}

# Shortcuts through the shell's own interface: WScript.Shell loses letters outside the PC's code page.
# (Made when the first shortcut is made: compiling it takes a second.)
$SHORTCUT_TYPE = @"
using System;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
public static class SwiftletShortcut {
  [ComImport, Guid("00021401-0000-0000-C000-000000000046")] class ShellLink {}
  [ComImport, Guid("000214F9-0000-0000-C000-000000000046"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IShellLinkW {
    void GetPath(IntPtr a, int b, IntPtr c, uint d); void GetIDList(out IntPtr a); void SetIDList(IntPtr a);
    void GetDescription(IntPtr a, int b); void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string s);
    void GetWorkingDirectory(IntPtr a, int b); void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string s);
    void GetArguments(IntPtr a, int b); void SetArguments([MarshalAs(UnmanagedType.LPWStr)] string s);
    void GetHotkey(out short a); void SetHotkey(short a); void GetShowCmd(out int a); void SetShowCmd(int a);
    void GetIconLocation(IntPtr a, int b, out int c); void SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string s, int i);
    void SetRelativePath([MarshalAs(UnmanagedType.LPWStr)] string s, uint r); void Resolve(IntPtr a, uint b);
    void SetPath([MarshalAs(UnmanagedType.LPWStr)] string s);
  }
  [StructLayout(LayoutKind.Sequential, Pack = 4)] struct Key { public Guid f; public uint pid; }
  [StructLayout(LayoutKind.Sequential)] struct Var { public ushort vt, r1, r2, r3; public IntPtr p, p2; }
  [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IPropertyStore {
    void GetCount(out uint c); void GetAt(uint i, out Key k); void GetValue(ref Key k, out Var v);
    void SetValue(ref Key k, ref Var v); void Commit();
  }
  public static void Make(string lnk, string target, string args, string dir, string icon, string text, string id) {
    object o = new ShellLink();
    try {
      IShellLinkW l = (IShellLinkW)o;
      l.SetPath(target); l.SetArguments(args); l.SetWorkingDirectory(dir); l.SetIconLocation(icon, 0);
      l.SetDescription(text); l.SetShowCmd(7);
      Key k = new Key { f = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), pid = 5 };
      Var v = new Var { vt = 31, p = Marshal.StringToCoTaskMemUni(id) };
      try { ((IPropertyStore)o).SetValue(ref k, ref v); ((IPropertyStore)o).Commit(); }
      finally { Marshal.FreeCoTaskMem(v.p); }
      ((IPersistFile)o).Save(lnk, true);
    } finally { Marshal.ReleaseComObject(o); }
  }
}
"@

# ($who, not $name: PowerShell does not tell $name from $NAME.)
function Add-Shortcuts([string] $who, [string] $folder) {
  # no letters a file name cannot have, no writing-direction marks, at most 60 letters
  $safe = ($who -replace '[\\/:*?"<>|\x00-\x1f\u200e\u200f\u202a-\u202e\u2066-\u2069]', ' ' -replace '\s+', ' ').Trim(" .")
  if ($safe.Length -gt 60) { $safe = $safe.Substring(0, 60).Trim(" .") }
  if (-not $safe) { $safe = "profile" }
  if (-not ("SwiftletShortcut" -as [type])) { Add-Type -TypeDefinition $SHORTCUT_TYPE }
  $label = "$NAME $safe"
  for ($n = 2; @($DesktopDir, $StartMenuDir | Where-Object { Test-Path -LiteralPath (Join-Path $_ "$label.lnk") }).Count; $n++) { $label = "$NAME $safe $n" }
  foreach ($d in @($DesktopDir, $StartMenuDir)) {
    [SwiftletShortcut]::Make((Join-Path $d "$label.lnk"), $startCmd, "-profile `"$folder`"", $Target,
      (Join-Path $Target "$NAME.ico"), "Start $NAME with the profile $who", $TASKBAR_ID)
  }
  return $label
}

# Copies the given profiles; returns one line for each.
function Copy-Profiles($list) {
  New-Store
  foreach ($p in $list) {
    Write-Host "Copying $($p.name) ($(Get-Size $p.bytes))..."
    try {
      $r = Invoke-Move @("copy", "--from", $p.path, "--patches", (Join-Path $Target "package\patches"), "--version", $version)
      if ($r.ok) { $line = "Copied: $($p.name). Start it with `"$(Add-Shortcuts $p.name $r.to)`" on your desktop." }
      else { $line = "NOT copied: $($p.name). $($r.why)"; $script:failed = $true }
    } catch { $line = "NOT copied: $($p.name). $_"; $script:failed = $true }
    Write-Host $line
    $line
  }
}

if ($Json) {
  if ($List) {
    $all = @("-I", "-B", (Join-Path $PSScriptRoot "move.py"), "list", "--store", $store)
    if ($FirefoxDir) { $all += @("--firefox-dir", $FirefoxDir) }
    $out = @(& $python @all)
    if (-not $out.Count) { Stop-Move "the copy program gave no answer" }
    [Console]::Out.WriteLine($out[-1])
    exit 0
  }
  if ($Main -or $Undo) {
    $r = Invoke-Move $(if ($Undo) { @("main", "--undo") } else { @("main", "--set", $Main) })
    Write-Json $r
    exit [int](-not $r.ok)
  }
  $p = @(Get-Profiles | Where-Object { $_.path -eq $From })
  if ($p.Count -ne 1) { Stop-Move "that folder is not one of the Firefox profiles listed." }
  New-Store
  $r = Invoke-Move @("copy", "--from", $p[0].path, "--patches", (Join-Path $Target "package\patches"), "--version", $version)
  if ($r.ok) {
    try { $r | Add-Member -NotePropertyName shortcut -NotePropertyValue (Add-Shortcuts $p[0].name $r.to) }
    catch { $r | Add-Member -NotePropertyName shortcutError -NotePropertyValue "$_" }
  }
  Write-Json $r
  exit [int](-not $r.ok)
}

$failed = $false
$SYNC = "Firefox keeps everything it had. If you use Sync, sign in to it once in each copy."
if ($Choose) {
  $names = @($Choose -split ";")
  $list = @(Get-Profiles | Where-Object { $names -contains $_.name })
  foreach ($w in $names) {
    if (-not @($list | Where-Object { $_.name -eq $w }).Count) { Stop-Move "there is no Firefox profile named `"$w`"." }
  }
  Copy-Profiles $list | Out-Null
  Write-Host $SYNC
  exit [int]$failed
}

# ------------------------------------------------------------------ window
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()
$form = New-Object System.Windows.Forms.Form -Property @{
  Text = "Move from Firefox to $NAME"; ClientSize = "560,360"; MinimumSize = "480,300"; StartPosition = "CenterScreen"
  Font = [System.Drawing.SystemFonts]::MessageBoxFont; AutoScaleMode = "Dpi"
  Icon = [System.Drawing.Icon]::ExtractAssociatedIcon((Join-Path $Target "$NAME.ico"))
}
$text = New-Object System.Windows.Forms.Label -Property @{
  Dock = "Top"; Height = 62; Padding = "12,12,12,6"
  Text = "Tick the Firefox profiles to copy. Passwords, bookmarks, history, website sign-ins, add-ons and open tabs come along. Firefox keeps everything."
}
$view = New-Object System.Windows.Forms.ListView -Property @{
  Dock = "Fill"; View = "Details"; CheckBoxes = $true; FullRowSelect = $true; HeaderStyle = "Nonclickable"; BorderStyle = "None"
}
foreach ($c in @(@("Profile", 190), @("Size", 80), @("Last used", 100), @("", 165))) { [void]$view.Columns.Add($c[0], $c[1]) }
$bar = New-Object System.Windows.Forms.FlowLayoutPanel -Property @{ Dock = "Bottom"; Height = 52; FlowDirection = "RightToLeft"; Padding = "8,8,8,8" }
$close = New-Object System.Windows.Forms.Button -Property @{ Text = "Close"; Size = "90,30" }
$go = New-Object System.Windows.Forms.Button -Property @{ Text = "Copy"; Size = "90,30"; Enabled = $false }
$again = New-Object System.Windows.Forms.Button -Property @{ Text = "Look again"; Size = "100,30" }
$bar.Controls.AddRange(@($close, $go, $again))
$form.Controls.AddRange(@($view, $text, $bar))
$form.CancelButton = $close
$NOTE = @{ ready = ""; open = "Close Firefox first"; copied = "Copied before" }

function Update-View {
  $form.Cursor = "WaitCursor"
  $view.Items.Clear()
  foreach ($p in Get-Profiles) {
    $i = New-Object System.Windows.Forms.ListViewItem -ArgumentList $p.name
    [void]$i.SubItems.Add((Get-Size $p.bytes)); [void]$i.SubItems.Add($p.used); [void]$i.SubItems.Add($NOTE[$p.state])
    $i.Tag = $p
    if ($p.state -ne "ready") { $i.ForeColor = [System.Drawing.SystemColors]::GrayText }
    [void]$view.Items.Add($i)
  }
  if (-not $view.Items.Count) { $text.Text = "No Firefox profile was found for this Windows user." }
  $go.Enabled = $false
  $form.Cursor = "Default"
}
$view.Add_ItemCheck({ param($s, $e) if ($view.Items[$e.Index].Tag.state -ne "ready") { $e.NewValue = "Unchecked" } })
$view.Add_ItemChecked({ $go.Enabled = $view.CheckedItems.Count -gt 0 })
$again.Add_Click({ Update-View })
$go.Add_Click({
  $list = @($view.CheckedItems | ForEach-Object { $_.Tag })
  $bar.Enabled = $view.Enabled = $false
  $text.Text = "Copying $($list.Count) profile(s). This window answers again when it is done; big profiles take a few minutes."
  $form.Refresh()
  $lines = @(Copy-Profiles $list)
  [void][System.Windows.Forms.MessageBox]::Show($form, (($lines + $SYNC) -join "`r`n`r`n"), $form.Text)
  $text.Text = "Tick more profiles, or close this window."
  $bar.Enabled = $view.Enabled = $true
  Update-View
})
$form.Add_Shown({ Update-View; $form.Activate() })
[void]$form.ShowDialog()
exit [int]$failed
