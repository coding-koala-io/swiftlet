# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
# Run tab-sleep test files (the browser tests of change 04-memory) in a test copy
# of the browser (rig must be on), headless, and print totals.
# Starts the local test server (rig\server.mjs) on 127.0.0.1:8823 and stops it
# again (only that process).
param([string]$Tests = "browser_tabsleep_restart1.js", [string]$Name = "rs",
      [int]$Timeout = 300, [int]$TaskMs = 60000, [switch]$KeepProfile, [string[]]$UserPrefs = @(), [switch]$Visible, [switch]$RestoreSession)
$free = [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory/1MB,1)
if ($free -lt 8) { "Only $free GB free; not starting"; return }
$mine = Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -like "$($env:FFP_RIG_FIREFOX)\*" }
if ($mine) { "restart test Firefox already running; not starting"; return }
$run = Join-Path $env:FFP_WORK "tests\run"
New-Item -ItemType Directory -Force $run | Out-Null
$srv = Start-Process -FilePath "node" -ArgumentList (Join-Path $PSScriptRoot "server.mjs"),$env:FFP_PORT_SERVER -PassThru -WindowStyle Hidden `
  -RedirectStandardOutput "$run\server-$Name.txt" -RedirectStandardError "$run\server-$Name-err.txt"
try {
  $ok = $false
  for ($i = 0; $i -lt 120 -and -not $ok; $i++) {
    Start-Sleep -Milliseconds 500
    try { $c = New-Object Net.Sockets.TcpClient; $c.Connect("127.0.0.1", [int]$env:FFP_PORT_SERVER); $c.Close(); $ok = $true } catch {}
  }
  if (-not $ok) { "server did not start"; return }
  $envs = @{AICONTROL_RIG_TESTS=$Tests; AICONTROL_RIG_FOLDER="browser"; AICONTROL_RIG_TASK_MS="$TaskMs";
            AICONTROL_RIG_TESTROOT="file:///$(($env:FFP_TREE) -replace '\\','/')/browser/components/tabsleep/test/";
            TABSLEEP_DOWNLOAD_DIR=$run; TABSLEEP_TEST_BASE="http://127.0.0.1:$($env:FFP_PORT_SERVER)/"; MOZ_CRASHREPORTER_NO_REPORT="1"}
  $hosts = @("site-a.test", "site-b.test", "ads1.test", "ads2.test") + (1..30 | ForEach-Object { "site{0:D3}.test" -f $_ })
  $prefs2 = @("user_pref(`"network.dns.localDomains`", `"$($hosts -join ',')`");",
              "user_pref(`"browser.urlbar.speculativeConnect.enabled`", false);",
              "user_pref(`"network.http.speculative-parallel-limit`", 0);",
              "user_pref(`"browser.newtabpage.activity-stream.improvesearch.handoffToAwesomebar`", false);") + $UserPrefs + $(if ($RestoreSession) { @('user_pref("browser.startup.page", 3);') } else { @() })
  $args2 = @{Mode="browsertest"; Name=$Name; Automation=$true; TimeoutSec=$Timeout; Env=$envs; UserPrefs=$prefs2; ExtraArgs=$(if ($Visible) { "" } else { "-headless" })}
  if ($KeepProfile) { $args2["KeepProfile"] = $true }
  $t0 = Get-Date
  $r = & (Join-Path $PSScriptRoot "..\ai\rig\run.ps1") @args2 | Out-String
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
    $f.Value.tasks | ForEach-Object { "  " + $_ }
    $f.Value.failed | ForEach-Object { "  - " + $_.Substring(0,[Math]::Min(500,$_.Length)) }
    $f.Value.skipped | ForEach-Object { "  ~ " + $_.Substring(0,[Math]::Min(300,$_.Length)) }
  }
  $j.events | Where-Object { $_ -match "tabs after restart" } | ForEach-Object { "  info: $_" }
  "TOTAL passed=$tp failed=$tf skipped=$ts exit=$($j.exitCode) ($($j.exitCodeHex))"
} finally {
  if ($srv -and -not $srv.HasExited) { Stop-Process -Id $srv.Id -Force }
}
