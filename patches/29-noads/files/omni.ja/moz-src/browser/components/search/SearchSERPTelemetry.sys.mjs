/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

// Swiftlet (noads): Mozilla's search-ad counting is not kept. Firefox's
// SearchSERPTelemetry watched search result pages to count the ads on them and
// the clicks on those ads (for Mozilla's revenue reports). This stand-in has the
// same exports and does nothing, so the search code that still calls it keeps
// working without loading the counting code.

const noop = () => {};

export const ADLINK_CHECK_TIMEOUT_MS = 1000;
export const SPA_ADLINK_CHECK_TIMEOUT_MS = 2500;
export const TELEMETRY_SETTINGS_KEY = "search-telemetry-v2";

export const SEARCH_TELEMETRY_SHARED = Object.freeze({
  PROVIDER_INFO: "SearchTelemetry:ProviderInfo",
  LOAD_TIMEOUT: "SearchTelemetry:LoadTimeout",
  SPA_LOAD_TIMEOUT: "SearchTelemetry:SPALoadTimeout",
});

export const SearchSERPTelemetryUtils = Object.freeze({
  ACTIONS: {
    CLICKED: "clicked",
    CLICKED_ACCEPT: "clicked_accept",
    CLICKED_REJECT: "clicked_reject",
    CLICKED_MORE_OPTIONS: "clicked_more_options",
    EXPANDED: "expanded",
    SUBMITTED: "submitted",
  },
  COMPONENTS: {
    AD_BRAND_ZONE: "ad_brand_zone",
    AD_CAROUSEL: "ad_carousel",
    AD_IMAGE_ROW: "ad_image_row",
    AD_LINK: "ad_link",
    AD_SIDEBAR: "ad_sidebar",
    AD_SITELINK: "ad_sitelink",
    AD_UNCATEGORIZED: "ad_uncategorized",
    COOKIE_BANNER: "cookie_banner",
    INCONTENT_SEARCHBOX: "incontent_searchbox",
    NON_ADS_LINK: "non_ads_link",
    REFINED_SEARCH_BUTTONS: "refined_search_buttons",
    SHOPPING_TAB: "shopping_tab",
  },
  ABANDONMENTS: {
    NAVIGATION: "navigation",
    TAB_CLOSE: "tab_close",
    WINDOW_CLOSE: "window_close",
  },
  INCONTENT_SOURCES: {
    OPENED_IN_NEW_TAB: "opened_in_new_tab",
    REFINE_ON_SERP: "follow_on_from_refine_on_SERP",
    SEARCHBOX: "follow_on_from_refine_on_incontent_search",
  },
});

// Every method (recordBrowserSource, updateTrackingStatus, ...) does nothing.
export var SearchSERPTelemetry = new Proxy(
  {},
  {
    // "_initialized" says whether counting was started: it never is.
    get: (_target, name) =>
      name == "_initialized"
        ? false
        : typeof name == "string" && name != "then"
          ? noop
          : undefined,
  }
);
