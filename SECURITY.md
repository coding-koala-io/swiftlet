# Security

## Reporting a problem

Please report a security problem privately, not in a public issue:

Use 'Report a vulnerability' on the project's Security tab on GitHub.

Say what is affected (Swiftlet's changes, the AI control, the helper `swiftlet-agent`, the
installers), the Swiftlet release (for example `0.1.0`), and how to see the problem.

## What is ours and what is Mozilla's

- A problem in Firefox itself (the engine, Mozilla's code) belongs to Mozilla:
  https://www.mozilla.org/security/. Swiftlet gets Mozilla's fix only with the Swiftlet release
  made for the fixed Firefox version.
- Ours: the changes in `patches/`, the AI control and its helper, the build and install scripts.

## What to know

- Swiftlet does not update itself. Install each new Swiftlet release when Mozilla ships a new
  Firefox version, or you miss its security fixes.
- The programs and scripts in the release are not signed. Check a download against
  `SHA256SUMS`.
- The AI control is off by default, accepts connections only from this computer, and asks you to
  approve each app.
