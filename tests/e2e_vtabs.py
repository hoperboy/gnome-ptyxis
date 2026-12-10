#!/usr/bin/env python3
"""End-to-end acceptance test for the vertical tab bar of "Ptyxis VTabs".

The real Flatpak application is driven on a private Xvfb display, so the
desktop session is never touched:

  * tab titles are located on screen with OCR (what a user actually sees),
  * tabs are operated with real pointer/keyboard events (xdotool),
  * the active tab is read back from the X window title,
  * widget structure and keyboard focus are cross-checked through AT-SPI.

Usage:  e2e_vtabs.py [--keep]        (exit status 0 = every check passed)
"""

import argparse
import difflib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
XS = str(HERE / "xsession.sh")
APP_ID = os.environ.get("VTABS_APP_ID", "app.devsuite.Ptyxis.VTabs")
WORK = Path(os.environ.get("VTABS_WORK", "/tmp/ptyxis-vtabs-test"))
SHOTS = WORK / "shots"
SCHEMA = "org.gnome.Ptyxis"
KEY = "tab-bar-position"

SCREEN_W, SCREEN_H = 1280, 800
SIDEBAR_MAX = 300     # a sidebar row title must start within this many px of the edge
HEADER_H = 50         # rows live below the header bar
TITLE_PREFIX = "VT-"

A, B, C, D, E = "VT-ALPHA", "VT-BETA", "VT-GAMMA", "VT-DELTA", "VT-KAPPA"


class Fail(Exception):
    """A check did not hold."""


# --------------------------------------------------------------------------
# small process helpers
# --------------------------------------------------------------------------

def run(cmd, timeout=60, check=True):
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, timeout=timeout)
    if check and proc.returncode != 0:
        raise Fail("command failed (%d): %s\n%s" % (
            proc.returncode, " ".join(map(str, cmd)), proc.stderr.strip()[-400:]))
    return proc.stdout


def x(*args, **kw):
    return run([XS, "run", *args], **kw)


def gsettings(*args, check=True):
    return run(["flatpak", "run", "--user", "--command=gsettings", APP_ID, *args],
               check=check).strip()


def eventually(fn, timeout=8.0, interval=0.4):
    """Call fn until it stops raising Fail; re-raise the last Fail on timeout."""
    deadline = time.monotonic() + timeout
    while True:
        try:
            return fn()
        except Fail:
            if time.monotonic() >= deadline:
                raise
        time.sleep(interval)


# --------------------------------------------------------------------------
# X11: window, input, screenshots
# --------------------------------------------------------------------------

def window_id():
    best, best_area = None, 0
    for wid in x("xdotool", "search", "--onlyvisible", "--class", "ptyxis", check=False).split():
        geom = dict(line.split("=", 1) for line in
                    x("xdotool", "getwindowgeometry", "--shell", wid, check=False).splitlines()
                    if "=" in line)
        area = int(geom.get("WIDTH", 0)) * int(geom.get("HEIGHT", 0))
        if area > best_area:
            best, best_area = wid, area
    if best is None:
        raise Fail("no visible Ptyxis window on the test display")
    return best


def window_title():
    return x("xdotool", "getwindowname", window_id(), check=False).strip()


def window_geom():
    geom = dict(line.split("=", 1) for line in
                x("xdotool", "getwindowgeometry", "--shell", window_id()).splitlines()
                if "=" in line)
    return int(geom["X"]), int(geom["Y"]), int(geom["WIDTH"]), int(geom["HEIGHT"])


def expect_title(title, timeout=6.0):
    def check():
        got = window_title()
        if got != title:
            raise Fail("active tab is %r, expected %r" % (got, title))
    eventually(check, timeout)


def pointer(px, py):
    x("xdotool", "mousemove", "--sync", str(int(px)), str(int(py)))
    time.sleep(0.25)


def click(px, py, button=1):
    pointer(px, py)
    x("xdotool", "click", str(button))
    time.sleep(0.4)


def park_pointer():
    """Move the pointer onto the terminal so hover effects do not linger."""
    wx, wy, ww, wh = window_geom()
    pointer(wx + ww // 2, wy + wh - 60)


def key(combo):
    x("xdotool", "key", combo)
    time.sleep(0.4)


_shot_no = 0


def shot(name):
    global _shot_no
    _shot_no += 1
    path = SHOTS / ("%02d-%s.png" % (_shot_no, name))
    x("import", "-window", "root", str(path))
    return path


# --------------------------------------------------------------------------
# OCR
# --------------------------------------------------------------------------

class Box:
    def __init__(self, text, conf, bx, by, bw, bh):
        self.text, self.conf = text, conf
        self.x, self.y, self.w, self.h = bx, by, bw, bh

    @property
    def cx(self):
        return self.x + self.w / 2.0

    @property
    def cy(self):
        return self.y + self.h / 2.0

    def __repr__(self):
        return "%s@(%d,%d %dx%d)" % (self.text, self.x, self.y, self.w, self.h)


# Tesseract's own binarisation loses the thin UI font on the dark theme (it
# then reads nothing at all), so it gets black-on-white images made with a
# fixed threshold. Two thresholds cover bright and dimmed text; the passes
# without -negate are for a light theme.
OCR_PASSES = ((True, 70), (True, 50), (False, 30), (False, 50))


def ocr(png):
    """All words tesseract can read on the screenshot, in screen pixels."""
    words = []
    for n, (negate, threshold) in enumerate(OCR_PASSES):
        pre = png.with_name("%s.ocr%d.tmp.png" % (png.stem, n))
        run(["convert", str(png), "-colorspace", "Gray", *(["-negate"] if negate else []),
             "-threshold", "%d%%" % threshold, "-resize", "300%", str(pre)])
        tsv = run(["tesseract", str(pre), "-", "--psm", "11", "-l", "eng", "tsv"], check=False)
        pre.unlink(missing_ok=True)
        for line in tsv.splitlines()[1:]:
            f = line.split("\t")
            if len(f) < 12 or not f[11].strip():
                continue
            try:
                conf = float(f[10])
                bx, by, bw, bh = (int(v) // 3 for v in f[6:10])
            except ValueError:
                continue
            if conf >= 20:
                words.append(Box(f[11].strip(), conf, bx, by, bw, bh))
    return words


def norm(text):
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def matches(word, title):
    a, b = norm(word), norm(title)
    if not a:
        return False
    return a == b or difflib.SequenceMatcher(None, a, b).ratio() >= 0.86


def find_title(words, title, region):
    """Best OCR box for `title` whose centre lies inside region (x0, y0, x1, y1)."""
    x0, y0, x1, y1 = region
    cands = [w for w in words
             if matches(w.text, title) and x0 <= w.cx <= x1 and y0 <= w.cy <= y1]
    return max(cands, key=lambda w: w.conf) if cands else None


def side_region(side):
    wx, wy, ww, wh = window_geom()
    top, bottom = wy + HEADER_H, wy + wh
    if side == "left":
        return wx, top, wx + SIDEBAR_MAX, bottom
    if side == "right":
        return wx + ww - SIDEBAR_MAX, top, wx + ww, bottom
    raise ValueError(side)


def sidebar_rows(titles, side, name):
    """Locate one stacked, horizontally written row per title on `side`."""
    park_pointer()                            # no tooltip may cover the rows
    words = ocr(shot(name))
    region = side_region(side)
    rows = {}
    for title in titles:
        box = find_title(words, title, region)
        if box is None:
            raise Fail("no row for %r in the %s sidebar area" % (title, side))
        if box.w <= box.h:
            raise Fail("title %r is not written horizontally: %r" % (title, box))
        rows[title] = box
    ordered = [rows[t] for t in titles]
    for upper, lower in zip(ordered, ordered[1:]):
        if lower.cy - upper.cy < 18:
            raise Fail("rows are not stacked top to bottom: %r" % ordered)
    lefts = [b.x for b in ordered]
    if max(lefts) - min(lefts) > 10:
        raise Fail("row titles are not aligned in one column: %r" % ordered)
    return rows


def no_sidebar_rows(titles, side, name):
    park_pointer()
    words = ocr(shot(name))
    region = side_region(side)
    stacked = [t for t in titles if find_title(words, t, region) is not None]
    # In "top" mode the first horizontal tab may sit inside the region, so only
    # more than one hit (or a hit far below the tab bar) means a sidebar.
    wy = window_geom()[1]
    low = [t for t in stacked if find_title(words, t, region).cy > wy + 110]
    if len(stacked) > 1 or low:
        raise Fail("unexpected %s sidebar rows: %r" % (side, stacked))


def top_tabs(titles, name):
    """Titles laid out left to right in the horizontal tab bar."""
    park_pointer()
    words = ocr(shot(name))
    wx, wy, ww, wh = window_geom()
    region = (wx, wy + 45, wx + ww, wy + 105)
    boxes = []
    for title in titles:
        box = find_title(words, title, region)
        if box is None:
            raise Fail("no horizontal tab for %r below the header" % title)
        boxes.append(box)
    for left, right in zip(boxes, boxes[1:]):
        if right.cx - left.cx < 40 or abs(right.cy - left.cy) > 6:
            raise Fail("tabs are not in one horizontal row: %r" % boxes)
    return boxes


# --------------------------------------------------------------------------
# AT-SPI (queried in a child process so nothing is ever served from a cache)
# --------------------------------------------------------------------------

def atspi_snapshot():
    import gi
    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi

    Atspi.init()
    Atspi.set_timeout(3000, 3000)
    R, S = Atspi.Role, Atspi.StateType
    # Newer at-spi releases renamed PUSH_BUTTON to BUTTON.
    button_roles = {getattr(R, n) for n in ("PUSH_BUTTON", "BUTTON") if hasattr(R, n)}

    def has(acc, state):
        try:
            return acc.get_state_set().contains(state)
        except Exception:
            return False

    def extents(acc):
        try:
            e = acc.get_component_iface().get_extents(Atspi.CoordType.WINDOW)
            return [e.x, e.y, e.width, e.height]
        except Exception:
            return None

    def children(acc):
        try:
            count = acc.get_child_count()
        except Exception:
            return
        for i in range(count):
            try:
                child = acc.get_child_at_index(i)
            except Exception:
                child = None
            if child is not None:
                yield child

    def descend(acc, depth=0):
        yield acc
        if depth < 80:
            for child in children(acc):
                yield from descend(child, depth + 1)

    frame = None
    desktop = Atspi.get_desktop(0)
    for app in children(desktop):
        try:
            if (app.get_name() or "").lower() != "ptyxis":
                continue
        except Exception:
            continue
        for win in children(app):
            try:
                if (win.get_name() or "").startswith(TITLE_PREFIX):
                    frame = win
            except Exception:
                pass
    result = {"found": frame is not None, "rows": [], "terminal_focused": False,
              "page_tabs": []}
    if frame is None:
        return result

    for acc in descend(frame):
        try:
            role = acc.get_role()
        except Exception:
            continue
        if not has(acc, S.SHOWING):
            continue
        if role == R.TERMINAL and has(acc, S.FOCUSED):
            result["terminal_focused"] = True
        elif role == R.PAGE_TAB:
            result["page_tabs"].append(acc.get_name() or "")
        elif role == R.LIST_ITEM:
            row = {"title": None, "selected": has(acc, S.SELECTED),
                   "label": None, "close": None}
            for sub in descend(acc):
                if sub is acc or not has(sub, S.SHOWING):
                    continue
                sub_role = sub.get_role()
                if sub_role == R.LABEL and row["title"] is None:
                    row["title"] = sub.get_name() or ""
                    row["label"] = extents(sub)
                elif sub_role in button_roles and row["close"] is None:
                    row["close"] = extents(sub)
            if row["title"] is not None:
                result["rows"].append(row)
    return result


def atspi():
    out = run([sys.executable, str(Path(__file__).resolve()), "--atspi-json"],
              timeout=60, check=False)
    try:
        return json.loads(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise Fail("AT-SPI query produced no data")


def expect_atspi_rows(titles, selected):
    def check():
        snap = atspi()
        got = [r["title"] for r in snap["rows"]]
        if got != list(titles):
            raise Fail("accessible sidebar rows are %r, expected %r" % (got, list(titles)))
        sel = [r["title"] for r in snap["rows"] if r["selected"]]
        if selected is not None and sel != [selected]:
            raise Fail("selected sidebar row is %r, expected %r" % (sel, selected))
        return snap
    return eventually(check, 8.0)


# --------------------------------------------------------------------------
# application lifecycle
# --------------------------------------------------------------------------

def app_running(settle=0.0):
    """Is an instance of the application alive?

    Short-lived helper instances (flatpak run --command=gsettings) stay
    listed for a moment after they exit; `settle` seconds are granted for
    them to go away before the answer is yes.
    """
    deadline = time.monotonic() + settle
    while True:
        out = run(["flatpak", "ps", "--columns=application"], check=False)
        if APP_ID not in out.split():
            return False
        if time.monotonic() >= deadline:
            return True
        time.sleep(0.3)


def add_tab(title):
    run([XS, "app", "--tab", "-T", title], timeout=30)
    expect_title(title)


def start_app(first_title):
    log = open(WORK / "app.log", "w")
    proc = subprocess.Popen([XS, "app", "-T", first_title, "--new-window"],
                            stdout=log, stderr=subprocess.STDOUT,
                            start_new_session=True)
    expect_title(first_title, timeout=25.0)
    return proc


def set_position(value):
    gsettings("set", SCHEMA, KEY, value)
    time.sleep(1.0)


# --------------------------------------------------------------------------
# the checks
# --------------------------------------------------------------------------

def t_setting_key():
    keys = gsettings("list-keys", SCHEMA).split()
    if KEY not in keys:
        raise Fail("GSettings key %r does not exist" % KEY)
    rng = gsettings("range", SCHEMA, KEY)
    for nick in ("top", "left", "right"):
        if "'%s'" % nick not in rng:
            raise Fail("%s does not accept %r: %s" % (KEY, nick, rng.replace("\n", " ")))
    gsettings("reset", SCHEMA, KEY)
    if gsettings("get", SCHEMA, KEY) != "'top'":
        raise Fail("default of %s is not 'top'" % KEY)


def t_left_layout():
    eventually(lambda: sidebar_rows([A, B, C], "left", "left-3tabs"))
    expect_title(C)
    snap = expect_atspi_rows([A, B, C], C)
    if snap["page_tabs"]:
        raise Fail("horizontal tab bar still showing in left mode: %r" % snap["page_tabs"])
    wx, wy, ww, wh = window_geom()
    if ww < 700:
        raise Fail("window unexpectedly narrow: %d" % ww)


def t_click_switches_tab():
    rows = eventually(lambda: sidebar_rows([A, B, C], "left", "before-click"))
    click(rows[B].cx, rows[B].cy)
    expect_title(B)
    snap = expect_atspi_rows([A, B, C], B)
    if not snap["terminal_focused"]:
        raise Fail("terminal lost keyboard focus after clicking a sidebar row")
    click(rows[A].cx, rows[A].cy)
    expect_title(A)
    expect_atspi_rows([A, B, C], A)


def t_keyboard_navigation_updates_sidebar():
    park_pointer()
    key("ctrl+Next")
    expect_title(B)
    expect_atspi_rows([A, B, C], B)


def t_middle_click_closes():
    rows = eventually(lambda: sidebar_rows([A, B, C], "left", "before-middle-click"))
    click(rows[C].cx, rows[C].cy, button=2)
    park_pointer()
    eventually(lambda: sidebar_rows([A, B], "left", "after-middle-click"))
    expect_atspi_rows([A, B], B)
    expect_title(B)


def t_new_tab_gets_a_row():
    add_tab(D)
    eventually(lambda: sidebar_rows([A, B, D], "left", "new-tab"))
    expect_atspi_rows([A, B, D], D)


def t_close_button():
    rows = eventually(lambda: sidebar_rows([A, B, D], "left", "before-close-button"))
    pointer(rows[A].cx, rows[A].cy)          # hovering reveals the button
    time.sleep(0.5)
    snap = atspi()
    row = next((r for r in snap["rows"] if r["title"] == A), None)
    if row is None or row["label"] is None or row["close"] is None:
        raise Fail("row %r exposes no close button" % A)
    lx, ly, lw, lh = row["label"]
    bx, by, bw, bh = row["close"]
    # AT-SPI offsets are only consistent between siblings, so anchor the
    # button on the title that OCR located on screen.
    dx = rows[A].x - lx
    dy = rows[A].cy - (ly + lh / 2.0)
    click(bx + bw / 2.0 + dx, by + bh / 2.0 + dy)
    park_pointer()
    eventually(lambda: sidebar_rows([B, D], "left", "after-close-button"))
    expect_atspi_rows([B, D], D)
    expect_title(D)


def t_context_menu():
    rows = eventually(lambda: sidebar_rows([B, D], "left", "before-menu"))
    click(rows[B].cx, rows[B].cy, button=3)
    expect_title(B)                           # the menu acts on the clicked tab

    def menu_item():
        words = ocr(shot("context-menu"))
        closes = [w for w in words if norm(w.text) == "CLOSE"]
        tabs = [w for w in words if norm(w.text) in ("TAB", "TABS")]
        hits = [c for c in closes
                if any(abs(t.cy - c.cy) < 8 and 0 < t.x - c.x < 160 for t in tabs)]
        if not hits:
            raise Fail("context menu with a Close Tab item did not appear")
        return max(hits, key=lambda w: w.cy)  # "Close Tab" is the last entry
    item = eventually(menu_item, 6.0)
    click(item.cx, item.cy)
    expect_title(D)


def t_single_tab_hides_sidebar():
    park_pointer()
    eventually(lambda: no_sidebar_rows([B, D], "left", "single-tab"))
    snap = atspi()
    if snap["rows"]:
        raise Fail("sidebar rows still accessible with one tab: %r" % snap["rows"])


def t_right_layout():
    add_tab(E)
    eventually(lambda: sidebar_rows([D, E], "left", "two-tabs-again"))
    set_position("'right'")
    eventually(lambda: sidebar_rows([D, E], "right", "right-2tabs"))
    no_sidebar_rows([D, E], "left", "right-not-left")
    expect_atspi_rows([D, E], E)


def t_top_layout():
    set_position("'top'")
    eventually(lambda: top_tabs([D, E], "top-2tabs"))
    def check():
        snap = atspi()
        if snap["rows"]:
            raise Fail("sidebar rows showing in top mode")
        if sorted(snap["page_tabs"]) != sorted([D, E]):
            raise Fail("horizontal tabs are %r" % snap["page_tabs"])
    eventually(check)


def t_back_to_left_live():
    set_position("'left'")
    eventually(lambda: sidebar_rows([D, E], "left", "left-again"))


def t_fullscreen():
    park_pointer()
    key("F11")

    def is_full():
        wx, wy, ww, wh = window_geom()
        if (ww, wh) != (SCREEN_W, SCREEN_H):
            raise Fail("window did not go fullscreen: %dx%d" % (ww, wh))
    eventually(is_full, 8.0)
    time.sleep(1.0)
    eventually(lambda: no_sidebar_rows([D, E], "left", "fullscreen"))
    if atspi()["rows"]:
        raise Fail("sidebar rows showing in fullscreen")
    key("F11")

    def is_normal():
        wx, wy, ww, wh = window_geom()
        if (ww, wh) == (SCREEN_W, SCREEN_H):
            raise Fail("window is still fullscreen")
    eventually(is_normal, 8.0)
    eventually(lambda: sidebar_rows([D, E], "left", "after-fullscreen"))


# Messages of the headless environment itself (no GPU, no input method
# session), unrelated to the application. The two gdk_frame_timings self
# checks of GDK 4.24 fire now and then when a window is resized on Xvfb;
# noise_probe.py reproduces both with an unpatched Ptyxis 50.1.
NOISE = re.compile(r"MESA|Vulkan|DRI3|libEGL|dbind|IBUS-WARNING|Gdk-WARNING.*(vulkan|egl|GL)"
                   r"|gdk_frame_timings_submitted\(\) called on submitted frame"
                   r"|gdk_frame_timings_throttling_hint: runtime check failed", re.I)


def t_log_is_clean():
    log = (WORK / "app.log").read_text(errors="replace")
    bad = [line for line in log.splitlines()
           if re.search(r"CRITICAL|WARNING|ERROR|assertion|Segmentation|core dumped", line)
           and not NOISE.search(line)]
    if bad:
        raise Fail("application log has problems:\n    " + "\n    ".join(bad[:12]))
    if not app_running():
        raise Fail("application is no longer running (crashed?)")


TESTS = [
    t_setting_key,
    t_left_layout,
    t_click_switches_tab,
    t_keyboard_navigation_updates_sidebar,
    t_middle_click_closes,
    t_new_tab_gets_a_row,
    t_close_button,
    t_context_menu,
    t_single_tab_hides_sidebar,
    t_right_layout,
    t_top_layout,
    t_back_to_left_live,
    t_fullscreen,
    t_log_is_clean,
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--atspi-json", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--keep", action="store_true",
                        help="leave the app and Xvfb running afterwards")
    args = parser.parse_args()

    if args.atspi_json:
        print(json.dumps(atspi_snapshot()))
        return 0

    for tool in ("flatpak", "Xvfb", "xdotool", "import", "convert", "tesseract", "xauth"):
        if subprocess.run(["which", tool], stdout=subprocess.DEVNULL).returncode != 0:
            print("missing tool: %s" % tool)
            return 2

    # Never start while the user has the app open on the real desktop: test
    # launches would be forwarded to that instance and show up there.
    if subprocess.run([XS, "foreign"]).returncode == 0:
        return 2
    run([XS, "stop"], check=False)

    SHOTS.mkdir(parents=True, exist_ok=True)
    for old in SHOTS.glob("*.png"):
        old.unlink()

    has_key = KEY in gsettings("list-keys", SCHEMA).split()
    saved = {k: gsettings("get", SCHEMA, k) for k in ("restore-session", "prompt-on-close")}
    if has_key:
        saved[KEY] = gsettings("get", SCHEMA, KEY)

    results = []
    proc = None
    try:
        gsettings("set", SCHEMA, "restore-session", "false")
        gsettings("set", SCHEMA, "prompt-on-close", "false")

        # The setting is checked before the app starts, then put to "left".
        first = TESTS[0]
        try:
            first()
            results.append((first.__name__, None))
        except Fail as exc:
            results.append((first.__name__, str(exc)))
        if has_key:
            gsettings("set", SCHEMA, KEY, "'left'")

        run([XS, "start"])
        proc = start_app(A)
        add_tab(B)
        add_tab(C)
        time.sleep(1.0)

        for test in TESTS[1:]:
            try:
                test()
                results.append((test.__name__, None))
            except Fail as exc:
                results.append((test.__name__, str(exc)))
                try:
                    shot("FAILED-" + test.__name__)
                except Fail:
                    pass
    except Fail as exc:
        results.append(("setup", str(exc)))
    finally:
        if not args.keep:
            run([XS, "stop"], check=False)
            if proc is not None:
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
        for k, v in saved.items():
            gsettings("set", SCHEMA, k, v, check=False)

    failed = 0
    for name, err in results:
        if err is None:
            print("PASS  %s" % name)
        else:
            failed += 1
            print("FAIL  %s: %s" % (name, err))
    print("%d passed, %d failed (screenshots: %s)" % (len(results) - failed, failed, SHOTS))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
