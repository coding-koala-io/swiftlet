// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at http://mozilla.org/MPL/2.0/.
// tuneset: save compiled scripts on the first visit instead of after 4 visits.
// Measured on Windows 11 (16 cores, 64 GB) against unchanged 162.0.2, 5 real sites x 7
// paired rounds: repeat visit load -8%, largest paint -12%; first visit not slower.
// (Measured with tests/c/compare.)
pref("dom.script_loader.bytecode_cache.strategy", -1);
