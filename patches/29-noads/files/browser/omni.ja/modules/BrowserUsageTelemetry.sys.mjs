/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

// Swiftlet (noads): Mozilla's browser usage counting is not kept. Firefox's
// BrowserUsageTelemetry counted tabs, windows, toolbar and menu use, searches
// and installation details for Mozilla's reports; it is not started in Swiftlet
// (changes lean and partner). This stand-in has the same exports and does
// nothing, so the toolbar, tab, session and add-on code that still calls it
// keeps working without loading the counting code.

const noop = () => {};
// "_inited" and "_initialized" say whether counting was started: it never is.
const NOT_STARTED = ["_inited", "_initialized"];
const nothing = {
  get: (_target, name) =>
    NOT_STARTED.includes(name)
      ? false
      : typeof name == "string" && name != "then"
        ? noop
        : undefined,
};

export const MINIMUM_TAB_COUNT_INTERVAL_MS = 5 * 60 * 1000;

export let URICountListener = new Proxy({}, nothing);

// Every method (recordWidgetChange, recordToolbarVisibility, ignoreEvent,
// reportInstallationTelemetry, ...) does nothing.
export let BrowserUsageTelemetry = new Proxy({}, nothing);

export function getUniqueDomainsVisitedInPast24Hours() {
  return 0;
}
