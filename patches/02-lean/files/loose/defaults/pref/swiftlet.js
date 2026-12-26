/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

// Swiftlet (lean change): usage reports are off. The same pref is in firefox.js inside
// browser/omni.ja, but Mozilla's crash program cannot read that archive: it reads only
// the pref files in this folder and the profile, and sends a crash ping to Mozilla when it
// finds no value. This file gives it the value.
pref("datareporting.healthreport.uploadEnabled", false);
