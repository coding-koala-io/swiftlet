@echo off
rem This Source Code Form is subject to the terms of the Mozilla Public
rem License, v. 2.0. If a copy of the MPL was not distributed with this
rem file, You can obtain one at http://mozilla.org/MPL/2.0/.
rem Start Swiftlet (a browser built from Mozilla Firefox) with its own profile. The product name
rem is this file's name. Never uses the installed Firefox's profiles. Crash
rem reports are switched off so they do not mix with the installed Firefox's
rem reports in %APPDATA%.
rem An address or file given to this script (or dropped on the shortcut) is
rem passed on to the browser; give it in quotes when it has & or spaces.
rem "-profile <folder>" as the first two arguments uses that profile folder instead.
rem A profile copied from Firefox can be made the main one (see below).
rem The shortcuts start this file minimized: the window closes as soon as the
rem browser runs, and is shown only when there is a message to read.
rem Fast: when all is well it starts no program but the browser (files are
rem read by cmd itself; 28 Dec 2026: about 0.6 s sooner than before).
setlocal
rem Programs are started by their full path only, never found in this folder
rem or the current folder (a planted timeout.bat there must never run).
set "NoDefaultCurrentDirectoryInExePath=1"
set "NAME=%~n0"
set "SYS=%SystemRoot%\System32"
if not exist "%SYS%\timeout.exe" set "SYS=C:\Windows\System32"
set "TIMEOUT=%SYS%\timeout.exe"
set "ICACLS=%SYS%\icacls.exe"
set "POWERSHELL=%SYS%\WindowsPowerShell\v1.0\powershell.exe"
rem %~dp0 changes with shift, so keep the folder of this file first.
set "HERE=%~dp0"
set "PROFILE_DIR=%HERE%profile"
rem Installed by install.ps1: the profile lives in its own folder, named here.
if exist "%HERE%profile-folder.txt" set /p PROFILE_DIR=<"%HERE%profile-folder.txt"
rem A profile copied from Firefox that was made the main one (package\move.py main):
rem main.txt in "<profile folder> from Firefox" names its folder. Undo: delete main.txt.
set "MAIN_COPY="
if exist "%PROFILE_DIR% from Firefox\main.txt" set /p MAIN_COPY=<"%PROFILE_DIR% from Firefox\main.txt"
if defined MAIN_COPY if exist "%PROFILE_DIR% from Firefox\%MAIN_COPY%\prefs.js" set "PROFILE_DIR=%PROFILE_DIR% from Firefox\%MAIN_COPY%"
set "AI_SID="
if exist "%HERE%installed-by-install.ps1.txt" set /p AI_SID=<"%HERE%installed-by-install.ps1.txt"
rem Installed: write access is closed by install.ps1 and the update at their end. An
rem install or update that was cut off leaves write-open.txt (written while write
rem access is open), and only then is it closed here.
if defined AI_SID if exist "%HERE%write-open.txt" "%ICACLS%" "%HERE%." /grant:r "*%AI_SID%:(OI)(CI)RX" >nul 2>nul
if /i "%~1"=="-profile" (
  set "PROFILE_DIR=%~2"
  shift
  shift
)
set "OFFICIAL=C:\Program Files\Mozilla Firefox"
rem Installed: the official Firefox it was built from (install.ps1 -Firefox).
if exist "%HERE%firefox-folder.txt" set /p OFFICIAL=<"%HERE%firefox-folder.txt"
rem Installed (install.ps1): the installed Firefox only, never one named in the environment.
if defined AI_SID if defined AI_BASE_OFFICIAL (
  call :show
  echo AI_BASE_OFFICIAL is not used by an installed copy. Remove it and try again.
  "%TIMEOUT%" /t 30 >nul 2>nul
  exit /b 1
)
if defined AI_BASE_OFFICIAL set "OFFICIAL=%AI_BASE_OFFICIAL%"

rem This copy does not update itself. Say so when the installed Firefox has
rem another (newer) version, because then this copy lacks its security fixes.
set "COPY_VERSION="
set "OFFICIAL_VERSION="
rem Read by cmd itself (no findstr, no second cmd): the line Version=... of [App].
if exist "%HERE%firefox\application.ini" for /f "usebackq tokens=1,* delims==" %%a in ("%HERE%firefox\application.ini") do if "%%a"=="Version" set "COPY_VERSION=%%b"
if exist "%OFFICIAL%\application.ini" for /f "usebackq tokens=1,* delims==" %%a in ("%OFFICIAL%\application.ini") do if "%%a"=="Version" set "OFFICIAL_VERSION=%%b"
if not defined COPY_VERSION (
  call :show
  echo %NAME% is missing or broken in "%HERE%". Double-click "%NAME% update.cmd" to build it.
  pause
  exit /b 1
)
if defined OFFICIAL_VERSION if not "%COPY_VERSION%"=="%OFFICIAL_VERSION%" (
  call :show
  echo.
  echo   The installed Firefox is version %OFFICIAL_VERSION%, but %NAME% is still %COPY_VERSION%.
  echo   %NAME% does not update itself, so it lacks the security fixes of the new version.
  echo   To update it: close %NAME%, then double-click "%NAME% update.cmd".
  echo.
  echo   Starting the old %NAME% anyway in 20 seconds. Press any key to start now.
  "%TIMEOUT%" /t 20 >nul 2>nul
)

set MOZ_CRASHREPORTER_DISABLE=1
if not exist "%PROFILE_DIR%" mkdir "%PROFILE_DIR%"
set "ARGS="
:collect
if "%~1"=="" goto run
set ARGS=%ARGS% %1
shift
goto collect
:run
rem swiftlet.exe is Mozilla's firefox.exe with Swiftlet's name and picture. Where Windows
rem does not let it run (a policy for unsigned programs), Mozilla's own file is started.
if not exist "%HERE%firefox\swiftlet.exe" goto mozilla
start "" "%HERE%firefox\swiftlet.exe" -profile "%PROFILE_DIR%"%ARGS% && exit /b 0
:mozilla
start "" "%HERE%firefox\firefox.exe" -profile "%PROFILE_DIR%"%ARGS%
exit /b 0

rem Bring this window back when the shortcut started it minimized.
:show
rem A PowerShell 7 module path breaks Windows PowerShell's own modules.
set "PSModulePath="
"%POWERSHELL%" -NoProfile -NonInteractive -Command "Add-Type -Namespace S -Name W -MemberDefinition '[DllImport(\"kernel32.dll\")] public static extern System.IntPtr GetConsoleWindow(); [DllImport(\"user32.dll\")] public static extern bool ShowWindow(System.IntPtr h, int c);'; [void][S.W]::ShowWindow([S.W]::GetConsoleWindow(), 9)" >nul 2>nul
exit /b 0
