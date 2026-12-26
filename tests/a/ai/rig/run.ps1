# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
# Launch the ai-base Firefox copy once, in a new temporary profile, at low
# priority, and wait for it to write its result. Only the process started here
# (and its own child tree) is ever stopped.
param(
  [Parameter(Mandatory)] [string] $Mode,
  [string] $Name = $Mode,
  [hashtable] $Env = @{},
  [string[]] $UserPrefs = @(),
  [switch] $Automation,
  [int] $TimeoutSec = 180,
  [string] $ExtraArgs = "",
  [switch] $NoWait,
  [switch] $KeepProfile
)
$ErrorActionPreference = "Stop"
$scratch = Join-Path $env:FFP_WORK "tests\run"
New-Item -ItemType Directory -Force $scratch | Out-Null
$profileDir = Join-Path $scratch "profile-$Name"
if ((Test-Path $profileDir) -and -not $KeepProfile) { Remove-Item -Recurse -Force $profileDir }
New-Item -ItemType Directory -Force $profileDir | Out-Null
$out = Join-Path $scratch "result-$Name.json"
foreach ($f in @($out, "$out.port", "$out.stop")) { if (Test-Path $f) { Remove-Item -Force $f } }

$prefs = @(
  'user_pref("browser.shell.checkDefaultBrowser", false);',
  'user_pref("browser.startup.homepage_override.mstone", "ignore");',
  'user_pref("browser.aboutwelcome.enabled", false);',
  'user_pref("startup.homepage_welcome_url", "about:blank");',
  'user_pref("browser.startup.page", 0);',
  'user_pref("datareporting.policy.dataSubmissionEnabled", false);',
  'user_pref("toolkit.telemetry.reportingpolicy.firstRun", false);',
  'user_pref("app.update.disabledForTesting", true);',
  'user_pref("browser.bypassAutoTriggerActions", true);',
  'user_pref("browser.privacySegmentation.createdShortcut", true);',
  'user_pref("browser.shell.customIcon.perUserStartMenuShortcutCreated", true);',
  'user_pref("browser.aicontrol.loglevel", "Debug");',
  'user_pref("devtools.console.stdout.chrome", true);',
  'user_pref("browser.dom.window.dump.enabled", true);'
)
if ($Automation) {
  # Mozilla's own test profile prefs, so browser services stay off the network.
  $testPrefs = @()
  foreach ($part in @("base", "common", "unittest-required", "unittest-features", "mochitest")) {
    $f = Join-Path $env:FFP_PROJECT "upstream\source\testing\profiles\$part\user.js"
    if (Test-Path $f) { $testPrefs += (Get-Content $f) -replace '\{server\}', '127.0.0.1:9' }
  }
  $prefs = $testPrefs + $prefs
  $prefs += 'user_pref("security.turn_off_all_security_so_that_viruses_can_take_over_this_computer", true);'
}
$prefs += $UserPrefs
Set-Content -Path (Join-Path $profileDir "user.js") -Value $prefs -Encoding ascii

$psi = New-Object System.Diagnostics.ProcessStartInfo
$psi.FileName = "$(if ($env:NEXT_FIREFOX) { $env:NEXT_FIREFOX } else { Join-Path $env:FFP_RIG_FIREFOX "firefox.exe" })"
$psi.Arguments = "-no-remote -wait-for-browser -profile `"$profileDir`" -purgecaches $ExtraArgs"
$psi.UseShellExecute = $false
$psi.RedirectStandardOutput = $true
$psi.RedirectStandardError = $true
$psi.Environment["AICONTROL_RIG_MODE"] = $Mode
$psi.Environment["AICONTROL_RIG_OUT"] = $out
$psi.Environment["MOZ_CRASHREPORTER_DISABLE"] = "1"
if ($Automation) { $psi.Environment["MOZ_DISABLE_NONLOCAL_CONNECTIONS"] = "1" }
foreach ($k in $Env.Keys) { $psi.Environment[$k] = [string]$Env[$k] }
$p = [System.Diagnostics.Process]::Start($psi)
try { $p.PriorityClass = "BelowNormal" } catch {}
$logFile = Join-Path $scratch "log-$Name.txt"
$stdout = $p.StandardOutput.ReadToEndAsync()
$stderr = $p.StandardError.ReadToEndAsync()
Set-Content -Path (Join-Path $scratch "pid-$Name.txt") -Value $p.Id
if ($NoWait) { "pid=$($p.Id) out=$out"; return }
if (-not $p.WaitForExit($TimeoutSec * 1000)) {
  $p.Kill()
  "TIMEOUT: killed own process $($p.Id)"
}
$p.WaitForExit()
Set-Content -Path $logFile -Value ($stdout.Result + "`n--- stderr ---`n" + $stderr.Result)
# Every run reports the browser's exit code (decimal and hex), also in the
# result file, so a crash at shutdown is never hidden by passing checks.
$code = $p.ExitCode
$hex = "0x{0:X8}" -f ([int64]$code -band [int64]4294967295)
"exit=$code ($hex)"
if (Test-Path $out) {
  $json = Get-Content $out -Raw | ConvertFrom-Json
  $json | Add-Member -NotePropertyName exitCode -NotePropertyValue $code -Force
  $json | Add-Member -NotePropertyName exitCodeHex -NotePropertyValue $hex -Force
  $json | ConvertTo-Json -Depth 20 | Set-Content -Path $out -Encoding utf8
  Get-Content $out -Raw
} else { "NO RESULT FILE" }
