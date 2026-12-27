# Using Swiftlet without a window (headless)

Swiftlet can run without showing a window, as Firefox can. The examples use the default install
folders on Windows. On Linux the program is `~/.local/opt/swiftlet/firefox/firefox`.

Use a **separate profile folder**, not the one you browse with: one profile can be open only once.
Make the folder first.

These commands start the browser program directly, so switch Mozilla's crash reports off first, in
the same terminal (the Swiftlet shortcut does this for you):

    $env:MOZ_CRASHREPORTER_DISABLE = 1          # Windows PowerShell
    export MOZ_CRASHREPORTER_DISABLE=1          # Linux

## Save a page as a picture

    & "$env:LOCALAPPDATA\Swiftlet\firefox\firefox.exe" -no-remote -headless -profile "C:\my\headless-profile" --window-size=1280,800 --screenshot "C:\my\page.png" https://example.com/

## Let an AI app browse without a window

An app needs your yes once, and that question needs a window. So:

1. Start Swiftlet **with** a window on the profile you want to use:

       & "$env:LOCALAPPDATA\Swiftlet\firefox\firefox.exe" -no-remote -profile "C:\my\headless-profile"

2. Click the "AI control" button in the toolbar, then **Connect** next to your app. That also
   approves the app and keeps AI control on. Close Swiftlet.
3. From now on, start the same profile without a window:

       & "$env:LOCALAPPDATA\Swiftlet\firefox\firefox.exe" -no-remote -headless -profile "C:\my\headless-profile"

The app now connects by itself.

**Good to know**

- Nobody can answer a question while there is no window. Anything the AI must ask you about
  (paying, sending a form that needs your yes) is refused after 60 seconds. This is on purpose.
- There is no visible sign and no stop button either. Stop the AI by closing Swiftlet or the app.
- Picture-in-picture video does not work headless.

## Automatic tests

Swiftlet speaks the same remote-control languages as the Firefox it is made from
(`-marionette`, `--remote-debugging-port`). The project's own tests run headless this way.

## What was checked

27 Dec 2026, Windows, version 0.1.1: a picture of a page; Claude Code and Codex each doing a full
task (read a table, fill in and send a form, read a public site, be refused a payment); and an
approved app connecting again after a plain headless start. On Linux the project's tests run
headless.
