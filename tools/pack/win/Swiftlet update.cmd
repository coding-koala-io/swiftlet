@echo off
rem This Source Code Form is subject to the terms of the Mozilla Public
rem License, v. 2.0. If a copy of the MPL was not distributed with this
rem file, You can obtain one at http://mozilla.org/MPL/2.0/.
rem Double-click to update Swiftlet (a browser built from Mozilla Firefox). The product name is
rem this file's name without " update".
rem  1. Refreshes the ad list from the public lists (at most once in 20 hours;
rem     "force" downloads again). The old list is kept if a download fails or
rem     the new list has less than 80% or more than 150% of the old rule count.
rem  2. Rebuilds the copy when the installed Firefox has another version, or
rem     when the ad list is new. The new copy is built in firefox.new and
rem     switched in only when every check passes. If anything does not fit,
rem     the old copy is left as it was and one sentence says what to do.
rem  3. When the browser files changed, removes the folder startupCache (old
rem     compiled scripts) from this copy's own profile, only while the browser
rem     is closed (package\clear-startup-cache.ps1).
rem "force" as first argument rebuilds even when nothing changed.
rem
rem Every program is started by its full path: nothing is looked up in this
rem folder or in the current folder (a planted findstr.bat or python.exe
rem there must never run), and the current folder is not changed.
rem
rem Installed with install.ps1 (installed-by-install.ps1.txt holds this
rem Windows user's id): the folder is read-only for this user. Write access
rem is opened for this user only while the update runs and closed again at the
rem end, also when the update fails. It does not protect against programs
rem running as this user (see install.ps1). While write access is open,
rem write-open.txt says so: if this window is closed before the end, the next
rem start of Swiftlet.cmd closes write access (the start does nothing else then).
setlocal
set "NoDefaultCurrentDirectoryInExePath=1"
set "RESULT=0"
set "NAME=%~n0"
set "NAME=%NAME: update=%"
set "HERE=%~dp0"
set "PKG=%HERE%package"
set "SYS=%SystemRoot%\System32"
if not exist "%SYS%\findstr.exe" set "SYS=C:\Windows\System32"
set "FINDSTR=%SYS%\findstr.exe"
set "ICACLS=%SYS%\icacls.exe"
set "POWERSHELL=%SYS%\WindowsPowerShell\v1.0\powershell.exe"
rem Python: the copy install.ps1 put beside this file, else the one fixed
rem Python install of this user (no search on PATH).
set "PYTHON=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if exist "%HERE%python\python.exe" set "PYTHON=%HERE%python\python.exe"
set "AI_SID="
if exist "%HERE%installed-by-install.ps1.txt" set /p AI_SID=<"%HERE%installed-by-install.ps1.txt"
set "PROFILE_DIR=%HERE%profile"
if exist "%HERE%profile-folder.txt" set /p PROFILE_DIR=<"%HERE%profile-folder.txt"
set "OFFICIAL=C:\Program Files\Mozilla Firefox"
rem Installed: the official Firefox it was built from (install.ps1 -Firefox).
if exist "%HERE%firefox-folder.txt" set /p OFFICIAL=<"%HERE%firefox-folder.txt"
rem The installed copy (install.ps1) always uses its own Python, the
rem installed Firefox and the public lists: another one named in the
rem environment is refused.
if defined AI_SID if defined AI_BASE_PYTHON goto refuse_env
if defined AI_SID if defined AI_BASE_OFFICIAL goto refuse_env
if defined AI_SID if defined AI_BASE_ADLIST_FROM goto refuse_env
if defined AI_BASE_PYTHON set "PYTHON=%AI_BASE_PYTHON%"
if defined AI_BASE_OFFICIAL set "OFFICIAL=%AI_BASE_OFFICIAL%"
rem make.py gets it as --official (it refuses the variable itself).
set "AI_BASE_OFFICIAL="
goto env_ok
:refuse_env
echo AI_BASE_PYTHON, AI_BASE_OFFICIAL and AI_BASE_ADLIST_FROM are not used by an installed copy. Remove them and try again. Nothing was changed.
set "AI_SID="
set "RESULT=1"
goto done
:env_ok
set "COPY_VERSION="
set "OFFICIAL_VERSION="
for /f "tokens=1,* delims==" %%a in ('2^>nul "%FINDSTR%" /b /c:"Version=" "%HERE%firefox\application.ini"') do set "COPY_VERSION=%%b"
for /f "tokens=1,* delims==" %%a in ('2^>nul "%FINDSTR%" /b /c:"Version=" "%OFFICIAL%\application.ini"') do set "OFFICIAL_VERSION=%%b"
if not defined OFFICIAL_VERSION (
  echo No installed Firefox found in "%OFFICIAL%". Nothing was changed.
  goto done
)
echo Installed Firefox: %OFFICIAL_VERSION%
if defined COPY_VERSION (echo %NAME%:          %COPY_VERSION%) else (echo %NAME%:          none yet)
if not exist "%PYTHON%" (
  echo Python was not found at "%PYTHON%". Nothing was changed.
  set "RESULT=1"
  goto done
)
if defined AI_SID (
  "%ICACLS%" "%HERE%." /grant "*%AI_SID%:(OI)(CI)M" >nul
  if errorlevel 1 (
    echo Could not open write access to "%HERE%". Nothing was changed.
    set "RESULT=1"
    goto done
  )
  echo open>"%HERE%write-open.txt"
)

rem ---- 1. ad list
set "ADARGS="
if /i "%~1"=="force" set "ADARGS=--force"
if defined AI_BASE_ADLIST_FROM set ADARGS=--from-dir "%AI_BASE_ADLIST_FROM%"
set "LIST_NEW="
"%PYTHON%" -I -B "%PKG%\adlist.py" %ADARGS%
set "AD=%errorlevel%"
if "%AD%"=="0" set "LIST_NEW=1"
if not "%AD%"=="0" if not "%AD%"=="10" if not "%AD%"=="11" echo Ad list: the check did not run ^(code %AD%^); the old list is kept.

rem ---- 2. rebuild
if /i "%~1"=="force" goto build
if defined LIST_NEW goto build
if not "%COPY_VERSION%"=="%OFFICIAL_VERSION%" goto build
echo.
echo %NAME% is up to date. Nothing to rebuild.
goto cache
:build
echo.
echo Building %NAME% for Firefox %OFFICIAL_VERSION%. This takes about a minute...
echo.
"%PYTHON%" -I -B "%PKG%\make.py" --official "%OFFICIAL%" --base "%HERE%."
if errorlevel 1 (
  echo.
  echo The update did not finish. Read the STOPPED line above.
  if defined COPY_VERSION echo You can keep using the old %NAME% ^(Firefox %COPY_VERSION%^) with %NAME%.cmd or its shortcut.
  set "RESULT=1"
  goto cache
)
echo.
echo Done: %NAME% is now Firefox %OFFICIAL_VERSION%. Start it with %NAME%.cmd or its shortcut.

rem ---- 3. old compiled scripts in this copy's profile
:cache
rem A PowerShell 7 module path breaks Windows PowerShell's own modules.
set "PSModulePath="
if exist "%HERE%firefox\application.ini" "%POWERSHELL%" -NoProfile -ExecutionPolicy Bypass -File "%PKG%\clear-startup-cache.ps1" -Firefox "%HERE%firefox" -ProfileDir "%PROFILE_DIR%" -Stamp "%HERE%cache-cleared-for.txt"
:done
rem Close write access again, whatever happened above.
if defined AI_SID (
  if exist "%HERE%write-open.txt" del "%HERE%write-open.txt" >nul 2>nul
  "%ICACLS%" "%HERE%." /grant:r "*%AI_SID%:(OI)(CI)RX" >nul
  if errorlevel 1 (
    echo open>"%HERE%write-open.txt"
    echo WARNING: could not close write access to "%HERE%". Run this file again.
    set "RESULT=1"
  )
)
if not defined AI_BASE_NO_PAUSE pause
exit /b %RESULT%
