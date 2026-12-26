# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
# Run test files of src-ai in the ai-base copy (rig must be on) and print totals.
# -Folder xpcshell|browser|browser_ui|browser_setup ; -Tests a,b (default: all in the folder's toml)
param([string]$Folder = "xpcshell", [string]$Tests = "", [string]$Name = "x", [int]$Timeout = 900,
      [string]$Skip = "", [switch]$Headless, [switch]$Marionette, [hashtable]$More = @{}, [switch]$Keep, [string[]]$UserPrefs = @())
$free = [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory/1MB,1)
if ($free -lt 8) { "Only $free GB free; not starting"; return }
$root = Join-Path $env:FFP_TREE "browser\components\aicontrol\test\$Folder"
if (-not $Tests) {
  $toml = Get-ChildItem $root -Filter *.toml | Select-Object -First 1
  $Tests = (Get-Content $toml.FullName | Where-Object { $_ -match '^\["((test|browser)_.*\.js)"\]' } | ForEach-Object { $Matches[1] }) -join ","
}
$envs = @{AICONTROL_RIG_TESTS=$Tests; AICONTROL_RIG_SKIP=$Skip; AICONTROL_TEST_BASE="http://127.0.0.1:$($env:FFP_PORT_SERVER)/"; MOZ_CRASHREPORTER_NO_REPORT="1"; AICONTROL_RIG_TESTROOT="file:///$(($env:FFP_TREE) -replace '\\','/')/browser/components/aicontrol/test/"}
foreach ($k in $More.Keys) { $envs[$k] = $More[$k] }
if ($Folder -ne "xpcshell") { $envs["AICONTROL_RIG_FOLDER"] = $Folder }
$mode = if ($Folder -eq "xpcshell") { "xpcshell" } else { "browsertest" }
$extra = @()
if ($Headless) { $extra += "-headless" }
if ($Marionette) { $extra += "-marionette" }
$t0 = Get-Date
$r = & (Join-Path $PSScriptRoot "run.ps1") -Mode $mode -Name $Name -Automation -TimeoutSec $Timeout -ExtraArgs ($extra -join " ") -Env $envs -UserPrefs $UserPrefs -KeepProfile:$Keep | Out-String
"seconds=$([int]((Get-Date) - $t0).TotalSeconds)"
$i = $r.IndexOf('{')
if ($i -lt 0) { $r; return }
$r.Substring(0,$i).Trim()
$j = $r.Substring($i) | ConvertFrom-Json
if ($j.fatal) { "FATAL: $($j.fatal)" }
$tp = 0; $tf = 0; $ts = 0
foreach ($f in $j.files.PSObject.Properties) {
  $tp += $f.Value.passed; $tf += $f.Value.failed.Count; $ts += $f.Value.skipped.Count
  "$($f.Name) passed=$($f.Value.passed) failed=$($f.Value.failed.Count) skipped=$($f.Value.skipped.Count)"
  $f.Value.tasks | Where-Object { $_ -notmatch ': pass \(' }
  $f.Value.failed | ForEach-Object { "  - " + $_.Substring(0,[Math]::Min(700,$_.Length)) }
  $f.Value.skipped | ForEach-Object { "  ~ " + $_.Substring(0,[Math]::Min(300,$_.Length)) }
}
"TOTAL passed=$tp failed=$tf skipped=$ts"
