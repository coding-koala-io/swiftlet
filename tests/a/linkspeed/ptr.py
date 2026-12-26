# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Simulated person for linkspeed: real pointer events through Marionette actions."""
import time

EL = "element-6066-11e4-a52e-4f735466cecf"


def find(ff, css):
    return ff.protocol.call("WebDriver:FindElement", {"using": "css selector", "value": css})["value"]


def perform(ff, steps, timeout=30):
    ff.protocol.call("WebDriver:PerformActions", {"actions": [
        {"type": "pointer", "id": "mouse", "parameters": {"pointerType": "mouse"}, "actions": steps}]}, timeout=timeout)


def release(ff):
    try:
        ff.protocol.call("WebDriver:ReleaseActions", {})
    except Exception:  # noqa: BLE001
        pass


def move_to(el, dur=0):
    return {"type": "pointerMove", "duration": dur, "origin": el, "x": 0, "y": 0}


def move_xy(x, y, dur=0):
    return {"type": "pointerMove", "duration": dur, "origin": "viewport", "x": x, "y": y}


def pause(ms):
    return {"type": "pause", "duration": ms}


def down(button=0):
    return {"type": "pointerDown", "button": button}


def up(button=0):
    return {"type": "pointerUp", "button": button}


def person_click(ff, el, rest_ms, press_ms=80, approach_ms=150):
    """Pointer comes from the top-left corner (approach), rests on the link, presses, releases."""
    perform(ff, [move_xy(5, 5), move_to(el, approach_ms), pause(rest_ms), down(), pause(press_ms), up()])
