# Changes

## 0.6.0

Made for Mozilla Firefox 162.0.2 (Windows x64 and Linux x86_64), the same as 0.5.0.

- **The site panel** (the button at the left of the address bar) is one short list in plain words: how
  private the connection is (click it for the certificate), which trackers and ads were blocked and which
  were allowed, the AI services the page contacted and its AI marks, what the site keeps on your computer,
  and **Check this site**. The button itself shows a closed lock, an open red lock with "Not secure", a
  lock with a mark for problems, or a page for files. It asks nobody for anything.
- **Read later**: right-click a page or a link, or press Ctrl+Shift+L. The list is under Menu,
  Bookmarks, Read later: unread first, opens without the internet, Mark as read, Remove with Undo.
  Stored as ordinary bookmarks, so Sync carries the addresses; the kept copies stay on this computer.
- **Cookie pop-ups are hidden** on sites that use one of the common systems. Swiftlet never clicks
  Accept. The switch, and Not on this site, are in Quick settings.
- **Mouse gestures**, off until you switch them on in Quick settings: hold the right mouse button and
  draw to go back or forward, reload, close or reopen a tab, or switch tabs. Not on this site keeps a
  site's own right-drag. A plain right click opens the menu as before.
- Mark AI content reads the label that Instagram, Threads and Facebook write next to a post
  ("AI content", "AI-generated profile"): the post's pictures and videos get an orange mark with
  the site's own words.
- The Profiles button always shows a person, in the colours of the profile. Some profiles have a
  star as their picture, and that looked like the bookmark button beside it.
- **What's new**: a new version suggests a short tour once, in a small box at the main menu button
  (Take the tour or Not now). It does not take the keyboard, block anything or open a tab. The tour
  shows each new thing on its real button, one card at a time, with Back, Next and Done, and opens the
  button's own panel where that helps. A new profile is offered every step. Help > What's new shows it
  at any time. It changes no setting and sends nothing.
- New, simpler pictures for the buttons you use all day (back, forward, reload, home, new tab,
  downloads, bookmarks, extensions, account, AI control, Profiles, menu, sidebar): one thin, flat
  family. The AI control and the Profiles button no longer look like the bookmark star.
- Clearer pages when a page can't open: a small picture, what happened in plain words, at most
  three things to try, and the main button first. The technical code is small at the bottom.
  The "Go back" button on the deceptive-site page is readable again.

## 0.5.0

Made for Mozilla Firefox 162.0.2 (Windows x64 and Linux x86_64), the same as 0.4.0.

- The Profiles list has its own button beside AI control, with the picture of the profile you are in. Its row
  in the main menu is gone. A toolbar you arranged yourself gets the button once; take it off with a right-click.
- **Quick settings**, a new button beside it. Its first switch is **Mark AI content**, off until you switch it
  on: small marks on pictures, videos and text that say they are made with AI. Purple: the file itself says so.
  Orange: the site says so. No guesses, nothing is sent, and no mark means "not known".
- The **selected tab** is easy to see, above all in dark mode, where it was darker than the bar below it.
- Windows: Task Manager, the taskbar and file Properties say Swiftlet, with its picture, instead of Firefox.
- Windows: Swiftlet is under Settings > Apps > Installed apps, with Uninstall. Your profile stays when you remove it.
- Windows: you can choose Swiftlet as your default browser. Settings > General > Make default opens Windows' own
  page for it. Swiftlet never makes itself the default and never asks. Links open in the Swiftlet that is running.
- Linux: the names of the tabs can be read on a desktop with a dark title bar (they were white on light grey).

## 0.4.0

Made for Mozilla Firefox 162.0.2 (Windows x64 and Linux x86_64), the same as 0.3.0.

- **Site check** and **AI view** are now two tabs of the developer tools (F12), right after
  Network, with their own pictures, in light and dark. The same two words open that tab from the
  right-click menu (after Inspect), main menu > More tools, the menu bar's Browser Tools and the AI
  control menu. Site check groups its findings by topic (search engines, AI answers, speed,
  accessibility, security, built with) with a count per topic, and says when the page changed. The
  report tab and the kept "How AI sees this page" tab are gone; nothing of the two is loaded before
  one is opened.
- The AI control menu while paused no longer lists every AI app to connect when one is connected.
- Main menu, Profiles: shows the profiles that Firefox's own profile menu shows, with their names, pictures and
  colours from Firefox, and "In use" at the one you are in. Copies of profiles that Firefox hides (old ones, or ones
  kept by another program) are behind "Show more", and "Copy all" leaves them out. Copies made with an earlier
  Swiftlet get their names and pictures the first time the list opens.

## 0.3.0

Made for Mozilla Firefox 162.0.2 (Windows x64 and Linux x86_64), the same as 0.2.1.

- Swiftlet opens about half a second sooner on Windows. Its start file no longer resets the
  folder's permissions at every start (that took about 0.5 s on an installed copy); it does so only
  after an install or update that was cut off. It also reads the Firefox version itself instead of
  starting two small programs for it.
- Closing Swiftlet and clicking its icon again right away now always opens a window. Before, the click
  was sometimes handed to the closing browser and nothing opened (official Firefox does the same).
- Linux: the start command opens the main copy without starting any other program.
- Main menu **Profiles** lists the first Swiftlet profile and every profile copied from Firefox by
  name, the one in use ticked. One click opens a profile in its own window; **Open Swiftlet with this
  profile** makes it the one Swiftlet starts with (and back). The new tab of an empty first profile
  says where the copied profiles are.
- A Firefox profile that Firefox has open can be copied (it said "Close Firefox first"); **Copy all**
  includes it. After the last copy the page offers to make the profile used last the main one.
- Copying a big profile reads each small file once instead of up to three times.
- The About window shows Swiftlet and its own version ("Version 0.3.0 (64-bit)"), with one link to the
  open-source licences: no "Based on Mozilla Firefox" line, no trademark sentence, no Mozilla links.
  about:support calls the engine's number "Engine".
- No menu, panel, page or setting names Mozilla or Firefox any more: Mozilla's service names in
  switched-off panels are plain words (VPN, Relay, Monitor, Profiler), the first-start terms, onboarding,
  promotion and Nightly bookmark texts are gone, about:processes says "Privileged sites", the add-on badge
  says "Official extension", the Settings examples use example.com, the built-in themes name no author,
  and PDF files saved from the PDF viewer name Swiftlet as their producer.
- about:mozilla and about:buildconfig are not shipped (about:buildconfig is blocked).
- The Linux menu entry says "Fast, light web browser".
- New test a.names.check: every text of the browser, every about: page, Settings and its search, the
  menus and panels, the About and page-info windows, bookmarks and search engines; it fails on any
  "Mozilla" or "Firefox" outside a short list (licence page, Mozilla's crash program, importing from
  Firefox, Firefox for Android in remote debugging, web compatibility data).
- Menus and panels look the same everywhere: solid, flat, 4 px corners, no shadows, the same row height and
  the same colours in light and dark. Right-click menus are no longer see-through on Windows 11.
- The main menu has no "Sign in" box at the top, only a plain "Sync" row near Settings. No "Stay in sync"
  boxes in History and Bookmarks, no "Send to Mobile" while you are not signed in.
- Container rows only show once you use containers. Greyed-out rows are left out of right-click menus.
- Help has three rows: Get help, Troubleshooting, About. More Tools has four; the other developer tools are
  inside the developer tools.
- A plain http page says "This site doesn't use a secure connection" instead of "Be careful on this site".
  Real warnings are unchanged.
- One set of thin outline icons, square switches, no drawings in the menus or in Customize, no empty
  space beside the address bar.
- Private windows are dark grey instead of purple and say "Private".
- Settings open on General (it was called Home and startup). Account and sync is still there, lower
  down, and asks you to sign in only once, in the Account box.
- No promotions in Settings, Add-ons and Passwords: no "Good choice", no shield drawing, no "creepy ads",
  no "sign in to sync" boxes, no "few extensions go a long way". The add-on store is one plain link.
- The page you are on is shown with a light tint, not a loud solid colour. Links are easier to read.
- Plain words in sentence case on error pages, the restore page and in Add-ons. Error pages no longer
  link to Mozilla's help site.
- The About window has a smaller logo, no "Submit Feedback" and readable small print.
- The Library, Page info and the dialogs match the rest: tinted selection, text tabs, one heading size,
  readable descriptions when deleting browsing data.
- Linux: Organize, Views and Import in the Library can be read with a light desktop theme (they were white
  on white, as in official Firefox).
- Settings, About Swiftlet shows Swiftlet's own version, a working "Get help" row and no greyed-out update
  button. The empty Extensions panel only says that none is installed.
- The page of a new private window is plain: a heading, one sentence and the search field.
- In dark mode every main button is deep teal with white text; before, some had dark text.
- The find bar, download buttons and history rows have 4 px corners too, the open address list has a thin
  line instead of a coloured glow, and shortcut names in the menu bar are easier to read.

## 0.2.1

Made for Mozilla Firefox 162.0.2 (Windows x64 and Linux x86_64), the same as 0.2.0.

- Moving from Firefox is fast with big, old profiles: the list appears at once (it took minutes with
  hundreds of thousands of files, because it added up their sizes), copying runs 8 files at a time, and
  old website data that Firefox put aside and never reads again stays behind.
- `move.ps1 -Choose` (copying without a window) works; it always stopped with an error.
- Check this site no longer says that words need JavaScript when tags follow each other without a space.
- Google searches and suggestions no longer carry a code that tells Google where they come from. Bing
  suggestions neither.
- Perplexity is no longer a built-in search engine. If it was your default, Google is the default now.
- No "Search Image with Google Lens" in the image menu.
- No "help" action in the address bar, no "About translations" in the translations menus, no "Learn more"
  in the Reset window, the PDF alt-text boxes and three rare error pages.
- Settings, Downloads: when Swiftlet itself is the system's default for a file type, it says "Use system
  default" instead of "Use Firefox (default)".
- When part of a page crashes, the bar only says so: no "Learn more", no "Submit report".
- about:mozilla and moz:// addresses no longer open Mozilla pages.
- Settings no longer asks the add-ons site for its list of languages, and has no "Download more
  dictionaries" link (right-click in a text field, "Add Dictionaries", still works).
- Sync's help links ("Don't see your device?", send tab help) open the project page.
- The default theme no longer names Mozilla as its author.
- Mozilla's help site and tour have no special rights in the browser any more.
- Swiftlet's own pages look alike: the same width, type sizes, 32-pixel buttons and fields, readable
  grey text in light and dark, the page language set, and nothing appears and disappears while they load.
  Dates read like "28 Dec, 9:25" (the year only when it is not this year).
- The new tab page only lists your most visited sites: the "Search the web" box is gone; type in the
  address bar, which has the cursor as before.
- How AI sees this page: **Apps on this computer** and **AI search sites**, each with one plain sentence;
  no token count; the right title from the start; after a reload the view is made again while the page's
  tab is open, else a plain sentence and **Back to the page**; never raw error text.
- Check this site uses the same words in the summary and the headings, with all counts: Broken, To
  improve, Good to know, Fine. An element shows what a visitor sees first ("Picture photo.png",
  "Button “Send”"); the code selector is small after it and in the copied report.
- Bookmarks page: **Open page** is the main button, Picture | Text one switch, **Keep again** and
  **Remove kept page**; one name, "kept page", also in the star panel (**Keep page**); the size once;
  with no bookmarks only the message; no empty gap in a narrow window.
- about:import is called **Copy from Firefox** (title, tab and links), asks "Choose a Firefox profile.",
  and says in one sentence when this Swiftlet is not installed.
- The question before a risky AI action is shorter: "Codex wants to press “Pay now” on shop.example.",
  one plain reason ("This may spend money.") and "No answer within a minute means no." The answer
  buttons, the default and the time limit are the same.
- The AI control menu shows only what matters now. While an AI works: Stop, Show AI tab, the
  connected app and what it is doing in plain words ("Codex: Clicking"), and AI settings. "This page"
  and "Turn off AI control" come back when it is idle; Connect turns AI control on.
- The AI bar is calm (purple sign) and turns to a warning only when an answer is needed. "Details" is
  now "AI settings" and opens the settings page. The address bar no longer adds an "AI agent" label in
  AI tabs; the frame, its label and the tab mark stay.
- What the AI did: plain actions ("Clicked"), "Not done: you said no" or "Not done: no answer", the
  site's name (the full address on hover), and an App column only when there is more than one app.
- AI control settings page: the easiest way first ("Connect in the AI menu"), set-up by hand folded
  away, shorter sentences under "can and cannot" with every warning kept, the same width and type as
  the other pages, and no flicker while it loads.

## 0.2.0

Made for Mozilla Firefox 162.0.2 (Windows x64 and Linux x86_64), the same as 0.1.1.

- Move from Firefox: a small window lists your Firefox profiles; tick the ones you want and each
  becomes a Swiftlet profile with its own icon, with passwords, bookmarks, history, sign-ins, add-ons and
  open tabs. Firefox keeps everything. On Linux the same as a command.
- Import data: the first choice is "Firefox: everything" when this computer has Firefox. It opens a
  page that lists your Firefox profiles and copies one or all, with passwords, bookmarks, history,
  sign-ins, add-ons, settings and open tabs, then opens the copy. "Use it as my main Swiftlet" makes
  Swiftlet start with a copy, and can be undone; the former profile is kept. Web pages and AI apps
  cannot open the page.
- Check this site: in the AI control menu, and the tool `check_site` for AI apps. A report of what is broken or
  should be fixed on a page: search engines, AI search, accessibility, security headers and cookies,
  speed, and what the site is built with. Known security holes are looked up only on request.
- Bookmarks can keep the whole page: press the star, tick "Keep the whole page". The new Bookmarks page
  (menu, Bookmarks, Bookmarks page) shows it as a picture or as text, also when the site is gone, and
  searches the words inside it. Kept pages stay on this computer.
- A flat, simple look: one small corner everywhere instead of round pills, no shadows, one accent
  colour, bars 68 pixels high on Windows (official Firefox 84). Boxes that only advertised something and
  mascot pictures are gone.
- Five start-up jobs of features that are off no longer run.
- How AI sees this page: in the AI control menu. It shows the text an AI app gets of the page, how
  much that is, and, on a click, what an AI search service without JavaScript gets. The text view
  button in the address bar is gone; everything about AI is in this one menu.
- The AI control menu is plainer: Stop (or Resume) comes first, **Show AI tab** brings you to the
  tab the AI works in with one click, and when the AI waits for your answer (before paying or
  sending) the menu and the banner say so, with **Show the question**. Errors say what is wrong and
  what to do; an app set up for another Swiftlet profile offers **Connect here**. On
  about:ai-control the button that shows the setup text is called **Show setup**.
- Telemetry does not even start: no recording, no client or experiment number, no telemetry folder in
  the profile. 25 program parts fewer are loaded. Mozilla's report items, account offers and more
  links to Mozilla are gone. Protections and sync are unchanged.
- Mozilla's search-ad counting and ad measurement are taken out of the program, not just switched off,
  and its message and promotion system no longer starts.
- Settings: one short AI page. It links to AI control and keeps translation, speech recognition and
  picture descriptions for PDFs.
- Mozilla's AI window, AI chatbot sidebar, link previews, smart tab groups and AI widgets, all switched off,
  are now taken out: 3.97 MiB smaller, 23 fewer program parts loaded after normal use.
- Fixed: installing a new Swiftlet over an old one on Linux left the old compiled scripts in the
  profile.

## 0.1.1

Made for Mozilla Firefox 162.0.2 (Windows x64 and Linux x86_64), the same as 0.1.0.

- Connect an AI app with one click: the AI control button in the toolbar lists the AI apps on this
  computer (Claude Code, Claude Desktop, Codex, Antigravity), each with a Connect button. It adds
  Swiftlet to the app, approves the app and turns AI control on, also after a restart. Nothing has
  to be copied. Before sending a form or paying, the AI still has to ask.
- Fixed: Codex could not connect to AI control. Two fields that the newest version of the
  connection standard (MCP 2026-07-28) requires were missing from Swiftlet's first reply.
- Fixed: after Stop, a window could keep saying that an AI app is connected instead of "paused",
  when the older message arrived late. The AI was stopped in either case.
- A lighter look: lower, flat, neutral bars (on Windows 72 pixels high instead of 84, and no
  colour gradient; on Linux 73 instead of 85). The account, all-tabs and extensions buttons show only when they are needed, and new
  profiles have no sidebar button. The size and the sidebar
  button can be chosen in Customize Toolbar.
- No needless trace of Mozilla. Gone: the window with Mozilla's terms on first start, the "Firefox
  Suggest" label, Mozilla's bookmarks, newsletter, donation and help links, the settings rows for
  reports to Mozilla, the last pictures of Mozilla, Firefox and its fox, the choice of Firefox
  logos as the browser's icon, 14 of Mozilla's files that Swiftlet does not use, Mozilla's codes in
  search addresses, and test connections and backup addresses of Mozilla. Kept: sync, the safety
  lists, add-ons, the licence page and one "Based on Mozilla Firefox" line.
- Crash reports are also off when Swiftlet starts on Linux.
- Uninstalling on Windows also removes the entries that Mozilla's program wrote into your part of
  the registry for Swiftlet's folder.
- The AI helper no longer looks at the profile list of an installed Firefox.
- New guides with pictures: how Swiftlet is put together, how to take a new Firefox, and how to
  use it without a window.

## 0.1.0 (first public release, an early version)

Made for Mozilla Firefox 162.0.2 (Windows x64 and Linux x86_64): 0.1.0 needs Firefox 162.0.2.

- Swiftlet is built on your PC from your own official Firefox; the download holds no Mozilla
  program, no Mozilla logo and no ad list.
- Tabs you have not used for a while sleep (Windows: 10 news tabs use about 2.8x less
  memory after 12 minutes in our test).
- Fewer background jobs at start and when idle; no partner, push, region or plug-in checks at
  start.
- Ad blocking with Firefox's own filter engine, from a list made at install time from EasyList
  and the uBlock filters, plus our exceptions for sites that break.
- AI control: an AI app on this computer can read pages and use the browser after you turn it
  on and approve the app, with a visible sign and a stop button.
- Own name and icon; nothing is written into the Start menu on first start.
- The welcome window on first start (Mozilla's Terms of Use) no longer turns usage reports on:
  Mozilla's hidden, pre-ticked "interaction data" box is gone, and the window no longer says
  that the browser sends data. Its only box is "Automatically send crash reports", unticked.
  Mozilla's crash program also finds usage reports off, so it sends no crash ping by itself.
- Install, update and uninstall scripts for Windows and Linux.
- No background update task and no messaging targeting snapshot at start (updates are off by
  policy, so nothing read them): measured 35 fewer modules and 0.7 to 15 MiB less memory 10 s
  after start.
