/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

// Swiftlet (unused): Mozilla's AI window (Smart Window) is not shipped. It was
// off (browser.smartwindow.enabled false, Mozilla's AI features blocked) and
// its start lines were taken out (change noads); its files are left out of the
// archive now (change unused). About 30 kept places (window start, tabs,
// session restore, menus, the address bar) still ask this module whether a
// window is an AI window; this stand-in has the same exports and always
// answers "no", so they take their normal-window path without loading
// anything else.

export const AIWINDOW_URL = "chrome://browser/content/aiwindow/aiWindow.html";

const no = () => false;
const nothing = () => {};

export const AIWindow = {
  id: "smartWindow",
  hasDistinctEnabledState: true,
  isBlocked: true,
  isEnabled: false,
  isAvailable: false,
  isAllowed: false,
  canRunOnDevice: false,
  isManagedByPolicy: false,
  isDefaultWindow: false,
  AIWindowEnabledPref: false,
  newTabURL: AIWINDOW_URL,
  firstrunURL: AIWINDOW_URL,
  initialStartupURL: AIWINDOW_URL,
  immersiveViewURIs: [],
  chatStore: null,

  init: nothing,
  uninit: nothing,
  unloadWindow: nothing,
  onFirstWindowReady: nothing,
  appMenu: nothing,
  createAITab: nothing,
  recordOpenWindowTelemetry: nothing,
  recordLaunchCommandTelemetry: nothing,
  toggleAIWindow: nothing,
  restoreTabConversation: nothing,
  focusSidebar: nothing,
  openSidebarAndContinue: nothing,
  async moveConversationToSidebar() {},
  async performSearch() {},
  async launchWindow() {},
  async launchSignInFlow() {},
  async makeAvailable() {},
  async enable() {},
  async block() {},
  _onAIWindowEnabledPrefChange: nothing,
  _onAccountLogout: nothing,
  _startSchedulers: nothing,

  hasActiveAIWindows: no,
  hasActiveChatInBrowser: no,
  shouldOpenAsSmartWindow: no,
  isAIWindowActive: no,
  isAIWindowEnabled: no,
  isAIWindowActiveAndEnabled: no,
  isOpeningAIWindow: no,
  isAIWindowContentPage: no,
  isAIWindowNewTabPage: no,
  shouldUseImmersiveView: no,
  getChatTabConversationId: () => null,
  getActiveConversation: () => null,
  getSmartbarForWindow: () => null,

  // The window arguments are never changed: no window opens as an AI window.
  handleAIWindowOptions({ args } = {}) {
    return args;
  },

  // A normal window: what Mozilla's module did for a window that is not an
  // AI window, without its AI toolbar buttons.
  updateImmersiveView(currentURI, win) {
    if (!currentURI) {
      return;
    }
    const root = win.document.getElementById("main-window");
    root.removeAttribute("aiwindow-immersive-view");
    root.removeAttribute("aiwindow-first-run");
  },
};
