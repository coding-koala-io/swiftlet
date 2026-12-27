@echo off
rem This Source Code Form is subject to the terms of the Mozilla Public
rem License, v. 2.0. If a copy of the MPL was not distributed with this
rem file, You can obtain one at http://mozilla.org/MPL/2.0/.
rem Double-click to copy your Firefox profiles (passwords, bookmarks, history, sign-ins,
rem add-ons) into Swiftlet. Firefox keeps everything. See package\move.ps1.
setlocal
set "NoDefaultCurrentDirectoryInExePath=1"
set "SYS=%SystemRoot%\System32"
if not exist "%SYS%\findstr.exe" set "SYS=C:\Windows\System32"
rem A PowerShell 7 module path breaks Windows PowerShell's own modules.
set "PSModulePath="
"%SYS%\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -STA -ExecutionPolicy Bypass -File "%~dp0package\move.ps1" %*
set "RESULT=%errorlevel%"
if not "%RESULT%"=="0" pause
exit /b %RESULT%
