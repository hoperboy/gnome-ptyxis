#!/usr/bin/env python3
"""Check the "Tab Bar Position" row of the (already open) preferences window.

Part of smoke_ui.sh: finds the row with OCR on the private Xvfb display,
expects it to show "Left", switches the setting to right and expects the row
to follow. Screenshots go to the directory given as first argument.

Usage:  prefs_check.py SHOT_DIR
        prefs_check.py --read FILE.png     (only print what a screenshot shows)
"""

import difflib
import sys
import time
from pathlib import Path

import e2e_vtabs as t

VALUES = ("TOP", "LEFT", "RIGHT")


def closest_value(words):
    """The setting value the given OCR words most likely spell, or ""."""
    best, score = "", 0.0
    for word in words:
        for value in VALUES:
            ratio = difflib.SequenceMatcher(None, t.norm(word.text), value).ratio()
            if ratio > score:
                best, score = value, ratio
    return best if score >= 0.6 else ""


def row_value(png):
    """Value at the end of the "Tab Bar Position" row; None if no such row."""
    words = t.ocr(png)
    for bar in (w for w in words if t.norm(w.text) == "BAR"):
        if not any(t.norm(w.text) == "POSITION" and abs(w.cy - bar.cy) < 8 and
                   0 < w.x - bar.x < 120 for w in words):
            continue
        # The value sits at the far end of the row, vertically centred on
        # title plus subtitle, so a little lower than the title itself.
        return closest_value([w for w in words
                              if abs(w.cy - bar.cy) < 18 and w.x - bar.x > 380])
    return None


def open_page_with_row():
    """Bring the row on screen: try the pages, scrolling each one down."""
    for page in ("BEHAVIOR", "APPEARANCE"):
        tabs = [w for w in t.ocr(t.shot("prefs")) if t.norm(w.text).startswith(page[:6])]
        if not tabs:
            continue
        t.click(tabs[0].cx, tabs[0].cy)
        time.sleep(1.0)
        for _ in range(8):
            value = row_value(t.shot("prefs-" + page.lower()))
            if value is not None:
                return value
            t.pointer(tabs[0].cx, tabs[0].cy + 300)
            t.x("xdotool", "click", "--repeat", "3", "5")      # wheel down
            time.sleep(0.6)
    raise SystemExit("FAIL: no \"Tab Bar Position\" row in the preferences")


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--read":
        print(row_value(Path(sys.argv[2])))
        return 0
    if len(sys.argv) != 2:
        print(__doc__)
        return 2

    t.SHOTS = Path(sys.argv[1])
    value = open_page_with_row()
    if value != "LEFT":
        raise SystemExit("FAIL: row shows %r while the setting is left" % value)
    t.set_position("'right'")
    time.sleep(1.0)
    value = row_value(t.shot("prefs-row-right"))
    if value != "RIGHT":
        raise SystemExit("FAIL: row shows %r after the setting changed to right" % value)
    print("ok: preferences row \"Tab Bar Position\" follows the setting (Left -> Right)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
