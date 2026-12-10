#!/usr/bin/env python3
"""Dump the accessibility tree of the running Ptyxis VTabs test instance.

Debug helper for the end-to-end test: shows which widgets exist, whether they
are on screen and where (window coordinates).
"""

import sys

import gi

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi  # noqa: E402


def states_of(acc):
    try:
        st = acc.get_state_set()
    except Exception:
        return ""
    flags = []
    for name, value in (("showing", Atspi.StateType.SHOWING),
                        ("visible", Atspi.StateType.VISIBLE),
                        ("selected", Atspi.StateType.SELECTED),
                        ("focused", Atspi.StateType.FOCUSED)):
        if st.contains(value):
            flags.append(name)
    return ",".join(flags)


def extents_of(acc):
    try:
        comp = acc.get_component_iface()
        if comp is None:
            return ""
        e = comp.get_extents(Atspi.CoordType.WINDOW)
        return "%d,%d %dx%d" % (e.x, e.y, e.width, e.height)
    except Exception:
        return ""


def dump(acc, depth, max_depth):
    try:
        role = acc.get_role_name()
        name = acc.get_name() or ""
        count = acc.get_child_count()
    except Exception as exc:
        print("%s<error %s>" % ("  " * depth, exc))
        return
    print("%s[%s] %r {%s} (%s)" % ("  " * depth, role, name, states_of(acc), extents_of(acc)))
    if depth >= max_depth:
        return
    for i in range(count):
        try:
            child = acc.get_child_at_index(i)
        except Exception:
            child = None
        if child is not None:
            dump(child, depth + 1, max_depth)


def main():
    needle = sys.argv[1].lower() if len(sys.argv) > 1 else "ptyxis"
    max_depth = int(sys.argv[2]) if len(sys.argv) > 2 else 40
    Atspi.init()
    Atspi.set_timeout(3000, 3000)
    desktop = Atspi.get_desktop(0)
    found = 0
    for i in range(desktop.get_child_count()):
        try:
            app = desktop.get_child_at_index(i)
            name = app.get_name() or ""
        except Exception:
            continue
        if needle in name.lower():
            found += 1
            dump(app, 0, max_depth)
    if not found:
        print("no accessible application matching %r" % needle)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
