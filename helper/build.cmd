@echo off
rem This Source Code Form is subject to the terms of the Mozilla Public
rem License, v. 2.0. If a copy of the MPL was not distributed with this
rem file, You can obtain one at http://mozilla.org/MPL/2.0/.
rem Builds the helper (swiftlet-agent.exe) offline, low priority.
rem Normally started by "python tools\ff.py helper", which writes .cargo\config.toml
rem from cargo-config.template.toml and sets RUSTUP_HOME, CARGO_HOME and PATH from config.json.
cd /d %~dp0
start "" /LOW /B /WAIT cargo %*
exit /b %ERRORLEVEL%
