#!/usr/bin/env python3
"""Which toolkit warnings does the *test environment* itself produce?

Drives the application on the private Xvfb display and prints the GDK/GTK
warnings found in its log, per phase and grouped by message:

  tab-bar     stock: horizontal tab bar appearing/disappearing (2nd tab)
  tooltips    stock: tab tooltips, closing a hovered tab
  resize      stock: window resized from outside, fullscreen on/off
  position    patch: tab-bar-position cycled top/left/right
  sidebar     patch: row tooltips and the context menu of the tab list
              (both skipped when the build has no such key)

Run it against an unpatched build to learn which messages must not be
blamed on the vertical tab patch (see NOISE in e2e_vtabs.py).

Usage:  noise_probe.py [ROUNDS] [PHASE...]
"""

import collections
import re
import sys
import time

import e2e_vtabs as t

WARNING = re.compile(r"(Gdk|Gtk|Adwaita|GLib|GLib-GObject|GLib-GIO|Vte|Pango|ptyxis)-(WARNING|CRITICAL)")


def warnings():
    found = []
    for line in (t.WORK / "app.log").read_text(errors="replace").splitlines():
        if WARNING.search(line):
            found.append(re.sub(r"\*\*: [0-9:.]+: ", "**: ", line.split("): ", 1)[-1]))
    return found


def phase_tab_bar(rounds):
    # The tab bar shows with the second tab and hides with its removal;
    # stock Ptyxis resets the default window size on both occasions.
    for _ in range(rounds):
        t.add_tab(t.B)
        time.sleep(1.2)
        t.key("ctrl+shift+w")
        t.expect_title(t.A)
        time.sleep(1.2)


def phase_tooltips(rounds):
    t.add_tab(t.B)
    t.add_tab(t.C)
    boxes = t.eventually(lambda: t.top_tabs([t.A, t.B, t.C], "probe-top"))
    for _ in range(2):
        for box in boxes:
            t.pointer(box.cx, box.cy)
            time.sleep(1.5)
    t.click(boxes[2].cx, boxes[2].cy, button=2)
    t.expect_title(t.B)
    t.park_pointer()
    t.key("ctrl+shift+w")
    t.expect_title(t.A)


def phase_resize(rounds):
    t.add_tab(t.B)
    wid = t.window_id()
    wx, wy, ww, wh = t.window_geom()
    for _ in range(rounds):
        t.x("xdotool", "windowsize", "--sync", wid, str(ww + 180), str(wh - 60))
        time.sleep(1.0)
        t.x("xdotool", "windowsize", "--sync", wid, str(ww), str(wh))
        time.sleep(1.0)
    for _ in range(max(1, rounds // 2)):
        t.key("F11")
        time.sleep(1.5)
        t.key("F11")
        time.sleep(1.5)
    t.key("ctrl+shift+w")
    t.expect_title(t.A)


def phase_position(rounds):
    t.add_tab(t.B)
    for _ in range(rounds):
        for value in ("'left'", "'top'", "'right'", "'top'"):
            t.set_position(value)
    t.key("ctrl+shift+w")
    t.expect_title(t.A)


def phase_sidebar(rounds):
    # The popups of the tab list: row tooltips and the context menu.
    t.set_position("'left'")
    t.add_tab(t.B)
    t.add_tab(t.C)
    rows = t.eventually(lambda: t.sidebar_rows([t.A, t.B, t.C], "left", "probe-left"))
    for _ in range(rounds):
        for title in (t.A, t.B, t.C):
            t.pointer(rows[title].cx, rows[title].cy)
            time.sleep(1.2)
        t.click(rows[t.A].cx, rows[t.A].cy)
        t.expect_title(t.A)
        t.click(rows[t.B].cx, rows[t.B].cy, button=3)
        time.sleep(0.8)
        t.key("Escape")
        t.park_pointer()
    t.click(rows[t.C].cx, rows[t.C].cy)
    t.expect_title(t.C)
    t.park_pointer()
    t.key("ctrl+shift+w")
    t.expect_title(t.B)
    t.key("ctrl+shift+w")
    t.expect_title(t.A)
    t.set_position("'top'")


PHASES = [("tab-bar", phase_tab_bar), ("tooltips", phase_tooltips),
          ("resize", phase_resize), ("position", phase_position),
          ("sidebar", phase_sidebar)]


def main():
    args = sys.argv[1:]
    rounds = int(args.pop(0)) if args and args[0].isdigit() else 6
    wanted = args or [name for name, _ in PHASES]

    if t.subprocess.run([t.XS, "foreign"]).returncode == 0:
        return 2
    t.run([t.XS, "stop"], check=False)
    t.SHOTS.mkdir(parents=True, exist_ok=True)

    has_key = t.KEY in t.gsettings("list-keys", t.SCHEMA).split()
    saved = {k: t.gsettings("get", t.SCHEMA, k) for k in ("restore-session", "prompt-on-close")}
    if has_key:
        saved[t.KEY] = t.gsettings("get", t.SCHEMA, t.KEY)

    report = []
    proc = None
    try:
        t.gsettings("set", t.SCHEMA, "restore-session", "false")
        t.gsettings("set", t.SCHEMA, "prompt-on-close", "false")
        if has_key:
            t.gsettings("set", t.SCHEMA, t.KEY, "'top'")

        t.run([t.XS, "start"])
        proc = t.start_app(t.A)
        time.sleep(1.0)

        for name, fn in PHASES:
            if name not in wanted:
                continue
            if name in ("position", "sidebar") and not has_key:
                report.append((name, None))
                continue
            before = len(warnings())
            try:
                fn(rounds)
            except t.Fail as exc:
                report.append((name, "phase aborted: %s" % exc))
                break
            time.sleep(1.0)
            report.append((name, collections.Counter(warnings()[before:])))
    finally:
        t.run([t.XS, "stop"], check=False)
        if proc is not None:
            try:
                proc.wait(timeout=10)
            except Exception:
                proc.kill()
        for k, v in saved.items():
            t.gsettings("set", t.SCHEMA, k, v, check=False)

    print("toolkit warnings, %d rounds per phase (build %s the patch):"
          % (rounds, "with" if has_key else "WITHOUT"))
    for name, counts in report:
        if counts is None:
            print("  %-9s skipped (no %s key)" % (name, t.KEY))
        elif isinstance(counts, str):
            print("  %-9s %s" % (name, counts))
        elif not counts:
            print("  %-9s none" % name)
        else:
            for message, n in counts.most_common():
                print("  %-9s %3dx  %s" % (name, n, message))
    return 0


if __name__ == "__main__":
    sys.exit(main())
