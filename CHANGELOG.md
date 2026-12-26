# Changes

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
