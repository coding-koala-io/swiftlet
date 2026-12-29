# Swiftlet

**Based on Mozilla Firefox source code. Not made by, affiliated with or endorsed by Mozilla.**
"Firefox" is Mozilla's trademark and is used here only to say what Swiftlet is built from.

**Version 0.5.0, an early version.** 0.5.0 needs Firefox 162.0.2. Expect rough edges; please
report problems (see "Report a problem" below).

Swiftlet is a web browser built from Mozilla Firefox. It uses less memory and less processor
time, blocks ads, and has a built-in AI control that an AI app on your own computer can use, but
only when you turn it on.

![Swiftlet with its slim bars on a shop page](docs/images/hero.png)

Download: the [Releases page](https://github.com/coding-koala-io/swiftlet/releases) has
`swiftlet-0.5.0-windows-x64.zip`, `swiftlet-0.5.0-linux-x86_64.tar.xz` and `SHA256SUMS`.

## The main features in pictures

The shop in these pictures is made up. The AI app "Demo AI app" is our test program; it uses Swiftlet
the same way Claude Code or Codex does. Window pictures leave out open menus, so the menu and the
question were placed back where they were open.

### See a page the way an AI sees it: AI view

On the left the page as you see it, on the right the text an AI app gets: headings, prices and links
instead of a picture, and how long it is. Press F12 and choose **AI view**, or right-click the page.

![AI view beside a shop page: the same page as plain text, 81 words, 6 links, 564 bytes](docs/images/ai-view.png)

### See what is made with AI

Small marks on pictures, videos and text that say they are made with AI. Off until you switch it on
under **Quick settings**, beside the Profiles button.

![A page with small AI marks on pictures and a video, a thin line beside text written with AI, and the Quick settings panel with the switch and the numbers](docs/images/ai-marks.png)

### Check a site: Site check

What is broken, what to improve and how, by topic: search engines, AI answers, speed, accessibility,
security and what the site is built with. Press F12 and choose **Site check**, or right-click the page.

![Site check in the developer tools: 5 to improve, 8 good to know, 6 fine, grouped by topic](docs/images/site-check.png)

### An AI app can use the browser, and you see everything it does

**1. Connect it with one click.** The AI control button lists the AI apps on your computer. It is off
until you turn it on.

![The AI control menu: a Connect button for each AI app, Site check, AI view, AI settings](docs/images/ai-menu.png)

**2. It works in its own tab.** Here it filled in a checkout form. The purple frame and the bar at the
top show that an AI is at work; **Stop** ends it at once. AI tabs have their own cookies, so
the AI is not signed in to your accounts.

![An AI app filling in a checkout form in its own tab, with a purple frame, a Stop button and Show AI tab](docs/images/ai-working.png)

**3. It asks before it pays or sends.** The AI pressed "Pay now", and Swiftlet asks you first. No
answer means no.

![Swiftlet asks: Demo AI app wants to press Pay now, which may spend money. Don't allow, or Allow once](docs/images/ai-asks.png)

**4. You can look back at every step.** The list shows each action and its result; here nobody
answered the question, so the payment was not done. What the AI typed is not stored.

![The list What the AI did, with the payment marked Not done: no answer](docs/images/ai-activity.png)

### On the phone: a first test app for Android

It has Swiftlet's name and look, blocks ads, and has no usage reports and no sponsored tiles or stories.
It is tested in a phone emulator only and **is not in the downloads yet**. AI control, AI view and
Site check are on the computer only.

![Swiftlet on Android: the start page, a shop page, and the same page in dark mode](docs/images/phone.png)

The same made-up news page in both apps. The three ads come from another address, as most ads do;
Swiftlet does not load them.

![A news page on Android: three ads in Firefox, none in Swiftlet](docs/images/phone-ads.png)

### Bring everything from Firefox

Passwords, bookmarks, history, website sign-ins, add-ons and open tabs, for each of your profiles.

![The page that lists your Firefox profiles, each with a Copy button](docs/images/import.png)

### Your profiles, one click away

The button beside AI control shows the profile you are in. Its list has the same profiles as in
Firefox, with their names, pictures and colours.

![The Profiles button beside AI control and its list, with a picture for each profile](docs/images/profiles.png)

### Keep a whole page with a bookmark

The page stays readable when the site is gone.

![The Bookmarks page showing a kept page](docs/images/kept-pages.png)

### Dark mode

![A shop page and the AI control menu in dark mode](docs/images/dark.png)

## What it is, and what it is not

- **It is** your own copy of the official Firefox, changed on your own PC. The installer takes
  the Firefox you already have, makes a copy, and applies our changes to the JavaScript, CSS and
  settings inside that copy. Mozilla's program files stay byte for byte as Mozilla made them.
  This download holds no Mozilla program.
- **It is not** a separate engine or a fork compiled from source. Pages render exactly as in
  Firefox of the same version.
- It lives in its own folder with its own profile. Your normal Firefox and its profile are never
  touched.
- What changes (details in `patches/README.md`):
  - tabs you have not used for a while go to sleep;
  - fewer background jobs and no partner or reporting services at start;
  - an ad list, made on your PC from public lists;
  - the AI control (off until you turn it on);
  - a lighter look: lower, flat bars and fewer buttons;
  - its own name and icon.

The same page in Firefox and in Swiftlet:

![The top bars of Firefox and Swiftlet compared](docs/images/bars-compared.png)

Firefox's size and the sidebar button are one choice away: right-click the toolbar, Customize
Toolbar.

## Measured numbers

These come from our own test runs against official Firefox 162.0.2 on the same PC. Settings:
alternating pairs, a new temporary profile for each run, local and public test sites. Ratios are
"official divided by Swiftlet", so above 1 means Swiftlet uses less or is faster. The 95 % range is
in brackets.

Windows, with visible windows (Windows 11, 25 Dec 2026):

| measure | result |
|---|---|
| start with a used profile: memory | 1.30x less [1.29, 1.31] |
| start with a used profile: processor time | 1.36x less [1.31, 1.41] |
| start with a used profile: start-up jobs done | 1.15x sooner [1.11, 1.19] |
| start: window painted, start page shown | no difference shown |
| first visit to a set of public sites: processor time | 1.35x less [1.12, 1.62] |
| first visit to a set of public sites: memory | 1.22x less [1.14, 1.29] |
| first visit to a set of public sites: requests | 84 fewer [32, 137] |
| 10 news tabs, after 12 minutes at normal settings: memory | 2.78x to 2.80x less (9 of 10 tabs asleep; 3 pairs, headless, 26 Dec 2026) |
| 30 news tabs, once 29 of them sleep: memory | 5.52x less [4.93, 6.18] (sleep time shortened for this test) |
| new tab opens | 2.29x faster [1.33, 3.95] |
| idle for 15 minutes after start: processor time | 34 % less [27, 40] (headless run) |
| idle for 15 minutes: internet requests | 0 (official: 5) (headless run) |
| tab switch | 1 to 3 ms slower in our first runs; no difference shown in a later one (12 pairs, 1.06x [0.95, 1.17]) |

Linux (x86_64, headless and Xvfb in WSL, 26 Dec 2026):

| measure | result |
|---|---|
| 10 tabs, after 12 minutes: memory (USS) | 1.73x to 1.89x less (6 pairs) |
| 30 tabs, after 12 minutes: memory (USS) | 3.00x to 3.06x less (3 pairs) |
| first window painted, each browser with its own used profile | 1.18x sooner [1.17, 1.19] |

The memory savings come mostly from sleeping tabs. An unused tab goes to sleep after about 10
minutes, sooner with many tabs or little free memory; before that the saving is much smaller (10
news tabs, 9 minutes on Windows: 1.13x less). A sleeping tab reloads when you show it again.
In our tests this took about 0.1 to 0.2 s for local pages and 0.2 to 2.3 s for public sites.

## What you need

- **Windows 10 or 11, 64-bit**, or **Linux x86_64**.
- **Mozilla Firefox, the exact version this release is made for.** Swiftlet 0.5.0 needs
  Firefox 162.0.2. Each release says its Firefox version in its release notes and in
  `CHANGELOG.md`; the file name holds only Swiftlet's own version.
  - Windows: the normal installed Firefox (`C:\Program Files\Mozilla Firefox`).
  - Linux: Mozilla's `firefox-<version>.tar.xz` from mozilla.org, unpacked. A Firefox from your
    distribution's packages is a different build and is not supported.
  If you have another version, the installer stops and tells you so in one sentence.
- **Python 3.12 or newer.** Swiftlet uses it to build itself and to update.
  - Windows: from python.org ("Install for this user" is enough).
  - Linux: `python3` from your distribution's packages.
  If Python is missing, the installer says so in one sentence. Swiftlet does not include or
  download Python.
- **The internet, once, at install.** The installer downloads the public ad lists (EasyList and
  the uBlock filters). Each update downloads them again.

## Check the download

`SHA256SUMS` (on the Releases page) holds the SHA-256 of each release file. Put it in the same
folder as the file you downloaded, then:

- Windows (PowerShell): `Get-FileHash .\swiftlet-0.5.0-windows-x64.zip -Algorithm SHA256`
  and compare the result with the line for that file in `SHA256SUMS` (the case of the letters
  does not matter).
- Linux: `sha256sum -c --ignore-missing SHA256SUMS` must print `OK` for your file.

## Install on Windows

1. Unpack `swiftlet-<version>-windows-x64.zip` into any folder.
2. Open your own PowerShell window: Start menu, type "PowerShell", open Windows PowerShell.
   (Do not run it from inside an app installed from the Microsoft Store: Windows then hides the
   Start menu shortcut.)
3. Run this (put in the folder you unpacked to):

       powershell -NoProfile -ExecutionPolicy Bypass -File "<unpacked folder>\install.ps1"

4. Wait about two minutes. It checks your Firefox and Python, downloads the ad lists, builds
   Swiftlet, and starts it once without a window to check it.

Swiftlet now has:

- the browser in `%LOCALAPPDATA%\Swiftlet` (you can run it but not change it; only the update
  changes it);
- your profile (bookmarks, history, settings, passwords) in `%LOCALAPPDATA%\Swiftlet profile`.
  Only you, SYSTEM and Administrators can open it;
- a "Swiftlet" shortcut on your desktop and in your Start menu;
- its entry under Settings > Apps > Installed apps, with Uninstall.

No administrator rights. It does not make itself your default browser. To choose it: Swiftlet's
Settings > General > Make default opens Windows' own page, where you pick Swiftlet.
The entries for this are in your own part of the Windows registry, where Mozilla's program also
notes a few start times for its folder; uninstalling removes them all.
Options: `-Target "<folder>"` for another folder, `-Firefox "<folder>"` if Firefox is elsewhere,
`-Python "<folder of python.exe>"`, `-NoShortcuts`. `-Help` lists them all. Installing again
keeps your profile.

**Windows may warn** that the scripts, `swiftlet.exe` or `swiftlet-agent.exe` (the AI helper) are
from an unknown publisher. They are not signed. Mozilla's own files keep Mozilla's signature.

## Install on Linux

1. Unpack Mozilla's Firefox: `tar -xJf firefox-<version>.tar.xz` (gives a folder `firefox`).
2. Unpack Swiftlet: `tar -xJf swiftlet-<version>-linux-x86_64.tar.xz`.
3. Run:

       swiftlet-<version>-linux-x86_64/install.sh --official firefox

4. Wait about two minutes. It checks the Firefox version and Python, downloads the ad lists,
   builds Swiftlet and starts it once without a window to check it.

Swiftlet is now in `~/.local/opt/swiftlet`, with its profile in `~/.local/share/swiftlet/profile`,
a start command `~/.local/bin/swiftlet`, and a "Swiftlet" entry in your desktop's menu. No root.
Options: `--prefix`, `--profile`, `--python` (`--help` lists them).

## Move from Firefox

Copies your Firefox profiles into Swiftlet: passwords, bookmarks, history, website sign-ins, site
permissions, containers, add-ons, search engine choice, open tabs and your own settings.

1. In Swiftlet: **Settings > Import Data** (or **File > Import From Another Browser**, or
   **Bookmarks > Manage Bookmarks > Import Data from Another Browser**, or the **Profiles button >
   Copy from Firefox…**). The first choice is **Firefox: everything**. Click **Import**.
2. A page, **Copy from Firefox**, lists your Firefox profiles with the day of last use. Click **Copy** (or **Copy all**),
   then **Open it**. Firefox may stay open.
3. Later: the **Profiles** button beside AI control lists the same profiles as Firefox's own profile menu, with their
   names and pictures; the one you are in says **In use**. One click opens a profile in its own
   window. **Show more** lists copies of profiles that Firefox itself hides (old ones, or ones kept
   by another program); **Copy all** leaves those out.

The same without Swiftlet open: Windows, double-click `Swiftlet move from Firefox.cmd` in
`%LOCALAPPDATA%\Swiftlet`; Linux, run `~/.local/opt/swiftlet/move-from-firefox.sh`.

**Use it as my main Swiftlet** (or, in the copy itself, the **Profiles button > Open Swiftlet with
this profile**) makes Swiftlet start with that copy from the next start, also from links in other
programs. After the last copy the page offers this for the profile you used last. Your former
profile is kept as it is; **Use the former profile again** (or **Profiles > Open Swiftlet with the
first profile**) undoes it. Connect AI apps again in AI control after the switch. Profile names with letters other
than A-Z, digits, space, dot, dash and underscore cannot be made main; open them with their own icon.

Each copy is a Swiftlet profile of its own with its own icon, for example "Swiftlet Work". Your
present Swiftlet profile stays as it is, and Firefox keeps everything: its profiles are only read.
Nothing is sent anywhere.

- The copies are in `%LOCALAPPDATA%\Swiftlet profile from Firefox` (Linux:
  `~/.local/share/swiftlet/profile from Firefox`). They hold your passwords; only you, SYSTEM and
  Administrators can open them. Uninstalling keeps them; delete that folder if you do not need them.
- Left behind: caches, old website data that Firefox put aside and never reads again, Firefox's usage and crash reports and their ids, and the few settings that
  Swiftlet sets itself for speed.
- If you use Sync, sign in to it once in each copy. A primary password stays the same.
- AI apps stay connected to the profile they were connected with.
- A Firefox profile that Firefox has open is copied as it is at that moment (the page says "open in
  Firefox now" beside its Copy button): every database with its newest entries, checked. What Firefox
  does after that moment stays in Firefox.
- Other browsers (Chrome, Edge and others) stay in Mozilla's import window. Bookmarks, history and
  passwords come along. For Chrome on Windows the window asks for a passwords file that you save in
  Chrome first. Payment cards come along on Linux only (Mozilla stopped this for Chrome and Edge on
  Windows). Add-ons only from Chrome, and only those that Mozilla's add-on store matches; this asks
  the store.
- A profile that was last used by a newer Firefox than your Swiftlet is made for is not copied.

## Update

Swiftlet does not update itself. Mozilla's updates for your normal Firefox do not reach it.

- **Ad list and a new Firefox of the same version line:** close Swiftlet, then
  - Windows: double-click `Swiftlet update.cmd` in `%LOCALAPPDATA%\Swiftlet`;
  - Linux: `~/.local/opt/swiftlet/update.sh` (add `--official <folder>` for a newly unpacked
    Firefox).
  It downloads the ad lists again (at most once in 20 hours; the old list stays if a download
  fails). It rebuilds Swiftlet if Firefox or the list is new. If our changes do not fit the new
  Firefox, the old Swiftlet stays, and one sentence says what to do.
- **A new Firefox version:** each Swiftlet release is made for one Firefox version. When Mozilla
  releases a new one, wait for the Swiftlet release made for it, then install that one over the
  old one. Your profile stays. Security fixes arrive only this way, so check for new releases.

## Uninstall

- Windows: Settings > Apps > Installed apps > Swiftlet > Uninstall, or from your own PowerShell window:

      powershell -NoProfile -ExecutionPolicy Bypass -File "%LOCALAPPDATA%\Swiftlet\uninstall.ps1"

- Linux: `~/.local/opt/swiftlet/uninstall.sh`

This removes the browser, the shortcuts or menu entry, and keeps your profile. Add
`-RemoveProfile` (Windows) or `--remove-profile` (Linux) to delete the profile too. This cannot
be undone. Swiftlet must be closed first.

## Connect an AI app

1. In Swiftlet, click the "AI control" button in the toolbar.
2. Click **Connect** next to your app.
3. Restart the AI app, or start a new session in it.

That is all, and it stays that way after a restart. Connect adds Swiftlet to the settings of that
app, approves it and turns AI control on. The list shows the AI apps found on this computer.

To do it by hand, or for another app:

1. In that panel click "AI settings" (or open `about:ai-control`) and turn AI control on.
2. Open "Set up an app by hand" and click **Show setup** next to your app. The page shows the exact command or settings block, with your folders filled in.
   Copy it from there. It never contains a key.
3. With the default folders it looks like this:
   - Claude Code, Windows:

         claude mcp add --transport stdio --scope user swiftlet -- "%LOCALAPPDATA%\Swiftlet\firefox\swiftlet-agent.exe" --client claude-code --profile "%LOCALAPPDATA%\Swiftlet profile"

   - Codex, Windows:

         codex mcp add swiftlet -- "%LOCALAPPDATA%\Swiftlet\firefox\swiftlet-agent.exe" --client codex --profile "%LOCALAPPDATA%\Swiftlet profile"

   - On Linux the helper is `~/.local/opt/swiftlet/firefox/swiftlet-agent` and the profile
     `~/.local/share/swiftlet/profile`.
4. Restart the AI app. An app connected by hand must be approved once in Swiftlet.

While the AI is connected, Swiftlet shows a visible sign, a stop button and **Show AI tab**, which
brings you to the tab the AI works in. Before paying or sending anything, the AI must ask you; if
that question is in a tab you are not looking at, the banner says so and **Show the question**
takes you there. The AI cannot open addresses on your own PC (localhost and
the like) unless you list them in the hidden setting `browser.aicontrol.allowedLocalAddresses`
(about:config, for example `127.0.0.1:3000,localhost:3000`).

Tested with the real apps (27 Dec 2026, Windows): Claude Code and Codex each read a table, filled
in and sent a form, read a public site, and were refused a payment, after one click on Connect
and a restart of Swiftlet. Claude Desktop and Antigravity are not tested with the real apps yet. Codex needs Swiftlet 0.1.1 or newer.

![The AI control page](docs/images/ai-control.png)

Without a window: `docs/HEADLESS.md`.

## Keep a whole page with a bookmark

Press the star in the address bar and tick **Keep page**. Swiftlet stores a picture of the
whole page and its text next to the bookmark, in your profile on this computer. Menu, **Bookmarks**,
**Bookmarks page** lists all bookmarks, shows the kept page (picture or text) also when the site is gone, and
finds words inside kept pages. Older bookmarks: **Keep page**; **Remove kept page** keeps the
bookmark. Removing the bookmark removes the kept page. A page takes about 0.3 to 3 MB. Not kept: videos, and what a page only loads while you scroll;
of a very long page the picture has the first 40,000 pixels.

## Site check and AI view (developer tools)

Both are tabs of the developer tools, right after **Network**, and work on the tab the tools belong
to. Open them with F12 and the tab, or with the same two words in four places, which all open that
tab for the page in front:

- right-click on the page, after **Inspect**;
- main menu > **More tools**, after **Web Developer Tools** (and the menu bar's **Tools > Browser Tools**);
- the AI control menu, under **This page**.

Nothing of them is loaded before one of the two tabs is opened. On a page that is not a web page
(http or https) they say so. When the page changes, AI view is made again; Site check keeps its
report, says the page changed and offers **Check again**. Both work with AI control turned off.

### AI view

**AI view** shows the page in front as **Apps on this computer** (AI apps you connect to Swiftlet)
get it: text with links and the buttons they can press, not a picture, how many words that is and
its size. **AI search sites (without scripts)** asks the site for the page once more, without your
cookies, and shows what is left for AI search sites, which read the page without running its scripts.

### Site check

**Site check** checks the page in front: what is broken, what to improve and how, grouped by topic
with a count per topic and problems first, and what the site is built with. **Copy report** copies it
as text. It looks at:

- **Search engines (SEO)**: title, description, headings, robots.txt, structured data;
- **AI answers (GEO, AEO)**: is the text there without JavaScript, may the AI search readers in;
- **Speed**: largest part drawn, first answer, weight;
- **Accessibility**, with axe-core, the checker Lighthouse uses too;
- **Security (headers, known holes)**: security headers, cookies (names only), certificate and
  unencrypted parts;
- **Built with**: the technology and versions it found.

An AI app has the same check as the tool `check_site`. Nothing of it is loaded before the first
check. It asks only the site itself (the page again without your cookies, robots.txt, sitemap.xml,
llms.txt and the http address). **Look up known security holes** is a separate button: it sends the
names and versions of the JavaScript libraries it found to osv.dev, and nothing else.

It gives no score, it does not attack the site, and "nothing found" does not prove that a site is
safe or accessible. It is not Lighthouse, which needs Chrome; layout shifts are not measured.

## Mark AI content

Switch it on under **Quick settings** (the button with the two sliders). It then marks:

- **Purple: the file says so.** The picture or video carries a label: Content Credentials (C2PA),
  the IPTC "digital source type", or the settings some picture generators write into their files.
  "Edited with AI" means that only a part was made with AI.
- **Orange: the site says so.** The page declares it (`ai-disclosure`, or `digitalSourceType` in its
  schema.org data), or the picture belongs to a site known for AI pictures. Text gets a thin line at
  its side.

**No mark means "not known", not "made by a person".** Labels get lost in screenshots, conversions
and on many social sites, some generators write none, and few sites declare AI text today. Swiftlet
reads the label but does not check its signature, so a label can also be wrong. It does not guess
from how something looks or reads: such guesses are too often wrong.

Everything happens on your computer. Files are read from the copy the browser has already loaded;
nothing is sent and nothing is loaded again. The page cannot see the marks. Switched off, nothing of
it is loaded. Pictures smaller than 64 pixels are skipped, and so are streamed videos (most video sites).

## What it still contacts

Swiftlet keeps Firefox's protections and some of its services. From the settings in the built
copy and our network tests (in a 15-minute idle test with one local page and a used profile it
made no internet request we could see; official Firefox made 5):

- **Your search engine** (Google unless you change it), when you search and while you type in the
  address bar, as in official Firefox.
- **Google Safe Browsing**, to warn about dangerous sites and downloads, through the key built
  into Mozilla's Firefox (`safebrowsing.googleapis.com`, `sb-ssl.google.com`). It stays on.
- **Crash reports to Mozilla**: not from the Swiftlet shortcut, which switches Mozilla's crash
  program off. If you start `firefox.exe` directly and it crashes, Mozilla's crash window can
  appear; its box to send the report is ticked, so untick it if you do not want to send.
- **The add-ons site** (`addons.mozilla.org` and its update check) when you look for, install
  or update add-ons, and Firefox's add-on block list.
- **Mozilla account and sync** (`accounts.firefox.com`), only if you sign in.
- **DRM**: when a site needs protected video, Firefox's plug-in check (`aus5.mozilla.org`) and
  the Widevine download from Google (Windows; DRM is off on Linux).
- **Mozilla's settings server** (`firefox.settings.services.mozilla.com` and its two helpers,
  `firefox-settings-attachments.cdn.mozilla.net` and `content-signature-2.cdn.mozilla.net`) for
  the safety lists: harmful add-ons, cancelled website certificates, tracker lists, leaked
  passwords. A new profile fetches them at once; after that from 2 minutes after start, at an idle
  moment. Without them these protections would stop being updated, so they stay.
- **Translations** fetch their language models from Mozilla's settings server (the same server as
  above) when you translate a page or a selection, once per language.
- **Mozilla's push server** (`push.services.mozilla.com`), only if you allow a website to send
  notifications or sign in to sync.
- **Encrypted name lookup** (Cloudflare or another provider Firefox chooses), only when Firefox
  turns it on for your country, as in official Firefox.
- **osv.dev** (`api.osv.dev`), only when you press "Look up known security holes" in a site report
  or your AI app asks for it.
- **The ad lists**, from their publishers, at install and at each update.

Where the name still shows: the About window shows only Swiftlet and its own version; the
licence page keeps Mozilla's notices (its licence asks for that), and websites are told
"Firefox/162.0", because many sites refuse browsers they do not know. "Learn more" links to
Mozilla's help pages are gone; "Get help" and "Feedback" open this project. The tools for web
developers still link to Mozilla's documentation.

Turned off: telemetry upload (also for Mozilla's crash program: no crash ping), studies and
experiments, partner and sponsored suggestions, region lookup, captive-portal and connectivity
checks, and Firefox's own app update (Swiftlet updates by hand, see Update).

## Limits

- **Not made by, affiliated with or endorsed by Mozilla.**
- **No automatic updates.** You update by hand (see Update). Until you install the Swiftlet
  release for a new Firefox version, you do not get that version's security fixes.
- **Unsigned programs.** The scripts, the AI helper and `swiftlet.exe` are not signed, so Windows may warn.
- **Video on Linux:** H.264 video (most video sites) plays only if your system has the ffmpeg
  libraries. Swiftlet does not fetch Mozilla's OpenH264 plug-in by itself. DRM video (some
  streaming sites) is off on Linux, as in official Firefox of the same build.
- **Windows: `swiftlet.exe` is a copy of Mozilla's `firefox.exe`** with Swiftlet's name and picture, so that
  Task Manager and the taskbar say Swiftlet. The installer makes it on your PC; the program code in it is
  unchanged. The copy cannot carry Mozilla's signature. Mozilla's own signed file stays beside it, and
  Swiftlet uses that one (with the name Firefox) where Windows does not let the copy run.
- **Folders and registry entries named `Mozilla\Firefox`** are still made by Mozilla's program.
- **Tabs sleep.** A sleeping tab reloads when shown; a form you had half filled in may be lost if
  the site does not keep it.

## Report a problem

- A bug: open an issue on GitHub (the "Bug report" form asks for what is needed).
- A security problem: see `SECURITY.md` (use "Report a vulnerability" on the project's
  Security tab on GitHub; not a public issue).

## For developers

This folder is the source project. `CONTRIBUTING.md` says how to build and test it, `docs/ARCHITECTURE.md`
how the parts fit together, `docs/MERGE-FROM-FIREFOX.md` and `UPDATE.md` how to move it to a new
Firefox version, `THIRD-PARTY.md` lists the parts made by others, and
`SECURITY.md` says how to report a security problem, `RELEASING.md` how a release is made.

## Licence

Mozilla Public License 2.0 (`LICENSE`). Parts made by others keep their own licences
(`THIRD-PARTY.md`).
