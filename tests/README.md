# Tests

Run through the entry program (it sets every path and port):

    python -I -B tools/ff.py test                 # (a) and (b), headless, one round
    python -I -B tools/ff.py test b --rounds 3    # budgets three times
    python -I -B tools/ff.py test a --window      # (a) including the two that need a window
    python -I -B tools/ff.py test --only a.speed.settings,b.aiview
    python -I -B tools/ff.py test all --list

Prerequisites on the PC (not in the project): Python 3 with `psutil`, Node.js, Git for Windows,
Windows PowerShell, an official Firefox folder (`config.json` official), the helper build
(`config.json` helper_exe, hash pinned in helper/helper.json), the shared slot program
(`config.json` slots). Nothing in (a) and (b) uses the internet: every test page is local, and
the budget run sends every request of the browser to a local counting proxy.

Ports: only the ten of config.json "ports" (8840-8849 here; the first is the server, then proxy,
AI page server, two extra, five for Marionette; tests/runner.py ports() hands them to every test
as FFP_PORT_*; no test file names a port). The AI control's own connection port is chosen
by the browser itself, as in normal use. Every browser start goes through slot.py.

## (a) pass or fail - `tests/index.json`, kind "a"

| test | what it proves | change | red on official 162.0.2 (25 Dec 2026) | red on the build without the change (25 Dec 2026) |
|---|---|---|---|---|
| a.build.files | programs left out, add-ons removed, update off, no first-start page, pinned helper, ad list (>= 60,000 rules, >= 104 exceptions), every added pref packed (no browser start) | lean, adblock, sitefix, all prefs | yes (left-out programs, add-ons, helper, ad list) | yes without tab sleep, ad list, partner (their prefs); not without the AI view (adds no prefs) |
| a.speed.settings | tracker/ad scripts blocked in normal windows | speed | yes (4 prefs, script loaded) | not built |
| a.tuneset.pref | compiled scripts kept on first visit (pref) | tuneset | yes | not built |
| a.lean.smoke | everyday use works; light new tab (own page without a search box, the address bar has the cursor: pagetidy); no background update task and no messaging targeting snapshot (26 Dec 2026: red on the build before, module loaded and targeting.snapshot.json written) | lean, polish | yes, only the light-new-tab check (everyday use passes on official by design) | not built |
| a.lean.welcome | a real first start (welcome window not skipped): no pre-ticked usage-data box, no "sends data" sentence; after Continue usage reports and automatic crash reports stay off, no ping queued, no request to Mozilla's data servers in 60 s, new tab works, no window on the second start; Mozilla's crash program finds reports off in the Firefox folder (15 checks) | lean | not run | yes: 8 of 15 fail on the 0.1.0 build (26 Dec 2026), exit 8 |
| a.firsttext.preconnect | 1 connection while typing an address | firsttext | yes | not built |
| a.linkspeed.prefetch | one prefetch at mouse press, used by the click | linkspeed | yes | not built |
| a.partner.checks | 18 checks: no partner, revenue, push, region, captive-portal requests; security lists update; the exact search and suggestion address of every built-in engine (no channel, form or partner code, no Perplexity) and of a typed search (added 28 Dec 2026 with leftovers) | partner | yes, 6 of 16 | yes |
| a.polish.checks | new tab prepared, light page (no search box, address bar focused: pagetidy), no add-on errors | polish | yes | not built |
| a.adblock.checks | filter engine on, local ad script blocked, weather.com exception | adblock | yes | yes (without the ad list) |
| a.sitefix.checks | ad-script replacements left alone, pages finish, ads still blocked | sitefix | yes | yes (without the ad list) |
| a.ai.xpcshell, a.ai.setup, a.ai.e2e | AI control: off by default, only this PC, approval, stop at once, setup, tools | base | yes (module missing) | not built (the base cannot be left out: everything AI depends on it) |
| a.ai.menu | AI control menu, headless: each state says what happens and the next step (no apps, plain-word errors, done, another profile, acting, paused, a waiting question), Stop or Resume first, one click from menu and banner to the AI's tab and to a waiting question, keyboard (Enter on Connect lands on the result, Stop and Resume keep the focus, Escape closes), Stop contrast at least 4.5:1, what each state shows (no Connect, This page or switch while acting; Turn on only with a connected app), the bar calm unless an answer is needed, AI settings opens the settings page, no address-bar label in AI tabs (10 tasks) | aimenu, aitidy | not run | yes: 16 checks fail, all 8 tasks red, on the build without aimenu (27 Dec 2026) |
| a.ai.toolnames | every AI tool (browser and helper, 20) has a plain name in the AI menu and in the history; a new tool without one fails (14 checks, no browser) | aitidy | yes | yes: helper list with one more tool, 2 of 14 fail (28 Dec 2026) |
| a.ai.pageview, a.aidate.controls, a.aiblank.blank, a.aishop.fade | AI page tools | aipage, aidate, aiblank, aishop | yes | yes, all four without the AI view (aidate: 1 of 16, "page view shows type and format") |
| a.aigaps.held | AI page reading of text an undrawn AI tab holds back (opacity 0 until the first frame, many small fade-ins, gradient placeholders noted); an ordinary page is not drawn (8 checks) | aigaps | not run (needs the AI view) | yes: 6 of 8 fail on the 14-change build, exit 6 |
| a.brand.files | own name, about text, AI tool title, 65 pictures and the window icon packed; Mozilla's program files unchanged (136 checks, no browser) | brand | not run | yes: 77 of 136 fail on the 14-change build |
| a.brand.shortcuts | a first start writes no Start-menu shortcut: no automatic pin request (it writes Firefox.lnk), no "<name> Private Browsing.lnk", no automatic set-default request; decisions checked with the build's default prefs, side effects replaced by recording fakes (5 checks) | brand | not run | yes: 5 of 5 fail on the 15-change build, exit 5 |
| a.windows.install | Windows only: a real install of the release folder into a temporary folder and a throw-away registry key: Installed apps and Default apps entries, nothing made the default, every program of the running browser is swiftlet.exe, firefox.exe unchanged, links and files open in the running Swiftlet, anything but one plain address or file is refused, firefox.exe used where Windows does not run swiftlet.exe, Uninstall asks first and leaves nothing of ours (18 checks, about 45 s; the browser runs on a Windows desktop nobody sees) | installer | not run | not run: the 0.4.0 installer has neither the entries nor the test key |
| a.light.look | bars at least 12 px lower than at Standard size (Windows 72 and 84, Linux 73 and 85), no colour gradient, account, all-tabs, extensions and sidebar buttons not shown at start, all-tabs back when the tabs no longer fit, account button in Customize toolbar (9 checks) | light | yes: 7 of 9 fail (27 Dec 2026) | yes: 6 of 9 fail on 0.1.0 (27 Dec 2026) |
| a.memory.tabsleep, a.memory.restart | tab sleeping, coming back, after restart | memory, polish | yes | yes (without tab sleep) |
| a.memory.rules.headless | sleep rules, headless; picture-in-picture reported as skipped (official crashes there headless) | memory | yes, 16 of 62 | yes, 16 of 62 |
| a.memory.rules (window) | the same with picture-in-picture | memory | not run in phase 2 (no visible windows) | not run |
| a.ai.visible (window) | toolbar sign, panels, stop button | base | not run in phase 2 | not run |
| a.import.page | Import data > Firefox: everything by real clicks (Settings and Library windows); about:import lists made-up Firefox profiles, hostile, long and odd names as text, the open one with Copy and "open in Firefox now" (copied while Firefox writes history), copies one and all, then offers the profile used last as the main one; passwords, bookmark, history, cookie, setting and add-on arrive in the opened copy; main copy and undo through the start command; web pages cannot open, link, frame or fetch it; not installed says how (made-up Firefox folder through SWIFTLET_TEST_FIREFOX_DIR) | import, move.py, move.ps1, start commands | yes (no such choice, no page) | not run: blocked by this session's permission check (27 Dec 2026) |
| a.import.ai | the AI cannot open about:import, go there, follow a link to it, or reach the person's tab | import | NO: a guard (the AI's refusals hold on official too) | - |
| a.profiles.menu | main menu Profiles: the profiles of Firefox's own profile menu with their name, picture and colours (names.json; brought up to date once for copies made earlier; folder name when the Firefox profile is gone; no unfinished copy), the one in use marked, copies Firefox hides behind Show more; plain flat rows, corners at most 4 px, check-button roles, arrow keys; nothing loaded at start, no program started by the menu; a click starts that profile; Copy from Firefox… opens about:import; Open Swiftlet with this profile makes it main and undoes it; the empty first profile's new tab says "Your Firefox profiles are here" with one button (made-up profiles, headless) | profiles, move.py | not run | not run |
| a.tour.suggest | What's new suggestion: one small panel at the main menu button once per version, after idle; no focus taken, no tab, typing goes on; Take the tour and Not now; Esc ends it; not when already offered, under automation without the test pref, in kiosk mode, in a private window or while an AI app is in control; a new profile gets every step, an update the new ones first (temp profiles, headless) | tour | not run | yes (next9, 29 Dec 2026) |
| a.tour.steps | the tour: Help, What's new in the main menu and the menu bar; one card per step beside its real button or tab (or the panel it opened), not covering it, a visible line around it, "2 of 6", Back, Next, Done, X; Tab stays in the card, arrows move (mirrored right to left); light, dark, right to left, narrow window; the Windows button asks Windows only on a click; no setting changed, no request; tab change, closed window and removed button end or skip cleanly | tour | not run | yes (next9, 29 Dec 2026) |
| a.noads.check | left-out entries gone, stand-ins in place; no AI window start-up, no message system, no search-ad counting, no ad attribution loaded after start and everyday use (start page, search, private window, Settings, Add-ons, Bookmarks library, main menu), each working, no console error (18 checks) | noads | not run | yes: 8 of 18 fail on this copy's build without the change (27 Dec 2026), exit 1 |
| a.unused.check | left-out entries gone, stand-in in place; none of the AI window, AI chatbot, link preview, smart tab group or AI widget modules loaded after start and everyday use; every Settings pane, Add-ons with a local add-on's options page, private window, Library, sidebar, vertical tabs, a tab group, Reader view, a PDF, find bar, translations panel, developer tools, passwords, about:bookmarks, about:import, about:ai-control, AI menu, Customize, every main-menu entry and the page, link, image and tab context menus work; no console error (26 checks) | unused | not run | yes: 9 of 26 fail on this copy's build without the change (28 Dec 2026), exit 1 |
| a.leftovers.check | permissions file without tour and troubleshooting rights for Mozilla's sites; no Mozilla help or developer address in 10 changed parts; default theme without author; prefs (no Google Lens, no language list download, Sync help on the project page, 19 promotion addresses empty); no remote-troubleshooting channel; no help quick action; image menu without Google Lens; no About translations; Reset dialog without Learn more; sub-frame crash bar without buttons; about:mozilla blocked, moz:// leads to no Mozilla page; Settings and Languages ask no add-ons site, no Download more dictionaries; signed-in account menu without promotions, help links to the project page; a profile with Perplexity as default starts with Google; no console error (25 checks) | leftovers | not run | yes: 21 of 25 fail on the build before the change (next/work/build, 28 Dec 2026), exit 1 |
| a.devtools.tools | Site check and AI view as two developer tools tabs right after Network (own 16 px pictures), light and dark: nothing loaded at start or when F12 opens with the Console; the same two words after Inspect, in More tools, Browser Tools and the AI control menu, each opening the tab for the page's own tab; Site check by topic, problems first, a count per topic, "page changed" and Check again; AI view text and size, made again; plain sentence on pages that are not web pages; old about:sitecheck gone | devtools | yes (no such tabs) | yes (no such tabs) |
| a.keptpage.browser, a.ai.pageview, a.sitecheck.browser, a.import.page (pagetidy checks) | the shared page look (tests/lib/pagecheck.js: width, type, 32 px controls, 4 px corners, grey text at least 4.5:1, language, main area), nothing appears and disappears while loading and no button jumps; kept page names, Open page main, one switch, size once, empty state, narrow window; Apps on this computer / AI search sites, no token count, title from the start, view made again after a reload, not-kept message with Back; Broken / To improve / Good to know / Fine with counts, visible text before the code selector; Copy from Firefox, Choose a Firefox profile., day and month dates | pagetidy | not run | not run |
| a.starts | 10 starts with a new empty profile finish | all | NO: passes on official (a guard against start-up crashes, not an achievement) | - |
| a.faststart.startfile | the start command does no needless work: a normal Windows start runs no program but cmd (counted with a job object) and leaves the folder's permissions alone; write-open.txt (cut-off install or update) still closes write access; version message, -profile, main.txt, arguments; update and install write and remove write-open.txt in the right order; Linux: main copy opened with an empty PATH (12 checks on Windows, 2 on Linux, no browser) | start commands | not run (not a browser test) | yes: the start files before 28 Dec 2026, 7 of 12 fail, exit 7 |
| a.faststart.reopen | close and start again at once: a running browser takes a new start's command line, a closing one (quitting granted) refuses it; 4 rounds of quit and start at once come up with the same profile | faststart | not run | yes: check 2 fails on the build before (28 Dec 2026), exit 1 |

a.memory.tabsleep, fix3 (25 Dec 2026): `browser_tabsleep_time.js` has two tasks for tabs opened in the
background and never looked at (they sleep after the normal time, and sooner with many tabs); on
the polish2 build (2-hour rule) they fail, and with the 2-hour pref no longer set by head.js the
other files fail there too (9 of 11 files red).
a.ai.e2e (fix3): the "waiting for your answer" check waits (at most 5 s, while the question is still
open) for the page's once-a-second refresh instead of reading it once after the screenshot.

Timing-sensitive (seen 25 Dec 2026): `browser_tabsleep_time.js` and `browser_tabsleep_cost.js` of
a.memory.tabsleep failed once on our build while the PC was busy (two builds and an update run
at the same time: 5/1 and 3/2) and passed in the two quiet runs after; `browser_tabsleep_cost.js`
also failed once on the build without partner (all 200 "stay awake" tabs slept). Run them on a
quiet PC; a failure there needs a rerun before it is taken as a loss.

Start menu (25 Dec 2026): every test profile sets browser.bypassAutoTriggerActions, browser.privacySegmentation.createdShortcut and browser.shell.customIcon.perUserStartMenuShortcutCreated to true before its first start (tests/lib/harness/ffbench_browser.py START_MENU_GUARD for every Marionette test; the user.js lists of the AI rigs), so no test writes into the real Start menu, whatever the build.

## (b) budgets - kind "b", limits in `tests/b/limits.json`

`tests/b/budgets.py` (new, 24 Dec 2026) and `tests/b/aiview_size.mjs` (new). Metrics:
requests and hosts in the first 45 s, requests from 45 s to 165 s idle, partner and reporting
hosts contacted (`tests/b/partner-hosts.txt`, limit 0), processes, memory and loaded modules at
45 s, processor time to 165 s, requests / bytes / ad requests of a local page that carries 16
real ad and tracker addresses (answered by the local proxy), processes, memory and number
asleep with 1, 10 and 30 local tabs (sleep time set to 2 s by pref, as the tab-sleep tests do),
processor time of 30 local pages, and the characters of page_view and read_pages on 5 saved
local pages with every fact present (limit 0 missing).

Limits (set 25 Dec 2026 with `tests/b/set_limits.py`; the rule and, per entry, the values and
which browser breaks it are in limits.json): worst of three --exclusive rounds plus a margin,
the larger of the spread and a floor (counts +1, network request counts +15 %, process counts none, characters and bytes
+1 %, memory +5 %, processor time +10 %); asleep counts are a minimum. Broken by official
162.0.2: 17 of 23. Guards that no build breaks (they only keep ours from getting worse):
adpage.requests, adpage.bytes, idle.requests45to165, pages30.cpu_s, tabs1.memory_mib.
The tab metrics run the change's own sleep check every second (outside automation it runs
once a minute, and a 40 s wait saw 0 asleep on every build). The long AI-view page is cut on
purpose; its fact counts when the next part is offered and a search finds it.

## (c) information only - kind "c" (never decide; `--only` needed)

| test | needs |
|---|---|
| c.compare (tests/c/compare/compare.py) | real sites (internet), 4-5 hours, paired with official |
| c.ai-real (tests/c/ai-real/run.mjs) | a real AI client (`claude -p`), internet, about 0.08 USD a run |

Not copied, still in the change folders outside (real-site benchmarks, numbers only):
speed2 `s2.py` site runs, firsttext `ft.py`/`links.py`/`final.py`, linkspeed `bench.py`, tuneset
benchmarks, adblock `exp_sites.py`/`breakage.py`, sitefix `breadth.py`/`probe_page.py`,
ai-page2 `bench*.mjs`/`tasks2.mjs`, aiblank `tools/bench.mjs`, leftover `leftover.py`/`causes.py`/
`returns.py`, partner `rsnet.py`, polish `nt.py`/`pcmp.py` timings.

## Achievements without a deterministic test (gaps)

- Page load time, first text, start-up time, new-tab time, link-click time: times only, (c).
  Their causes are covered by counts: requests (b), the preconnect and prefetch counts (a).
- tuneset: only the pref is checked, not that the compiled script is really stored.
- The light new tab on a first start with an empty profile (product report: not shown there).
- The AI view's token saving on real sites: only the local answer sizes (b).
- `a.lean.smoke` and `a.starts` use a new empty profile; the used-profile variant needs
  `config.json` profile_template (outside the project).
- Every test profile skips the first-start welcome window (Terms of Use) except
  `a.lean.welcome`, which presses its Continue button as a person does. A crash itself is not
  tested: the crash program's view of the pref is checked from its pref files.

## Proving that the tests notice losses

Build without one change and run the tests of that change (UPDATE.md, "Taking one group
out"): copy `patches/series.json` without the entry, then
`tools/ff.py build --series FILE --out work/without-NAME` and
`tools/ff.py test --firefox work/without-NAME/firefox --only ...`.
