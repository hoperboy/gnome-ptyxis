#!/bin/bash
# A look at the parts of the vertical tab patch that the acceptance test
# (e2e_vtabs.py) does not operate: the preferences row, the tab overview and
# a clean exit. Everything happens on the private Xvfb display; the
# screenshots land in $OUT.
#
# Usage: smoke_ui.sh        (exit status 0 = every check passed)

set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
XS="$HERE/xsession.sh"
APP="${VTABS_APP_ID:-app.devsuite.Ptyxis.VTabs}"
WORK="${VTABS_WORK:-/tmp/ptyxis-vtabs-test}"
OUT="$WORK/smoke"
SCHEMA=org.gnome.Ptyxis

gs() { flatpak run --user --command=gsettings "$APP" "$@"; }
running() { flatpak ps --columns=application | grep -qx "$APP"; }
key() { "$XS" run xdotool key "$1"; sleep "${2:-1.5}"; }

mkdir -p "$OUT"
rm -f "$OUT"/*

# Never start while the user has the app open on the real desktop.
if "$XS" foreign; then
  exit 2
fi
"$XS" stop >/dev/null 2>&1

declare -A saved
for k in restore-session prompt-on-close tab-bar-position; do saved[$k]="$(gs get $SCHEMA $k)"; done
restore() {
  "$XS" stop >/dev/null 2>&1
  for k in "${!saved[@]}"; do gs set $SCHEMA "$k" "${saved[$k]}"; done
}
trap restore EXIT

gs set $SCHEMA restore-session false
gs set $SCHEMA prompt-on-close false
gs set $SCHEMA tab-bar-position "'left'"

status=0

"$XS" start >/dev/null
"$XS" app -T VT-ALPHA --new-window >"$OUT/app.log" 2>&1 &
sleep 4
"$XS" app --tab -T VT-BETA;  sleep 1.5
"$XS" app --tab -T VT-GAMMA; sleep 2
"$XS" shot "$OUT/left.png"

# Preferences: the "Tab Bar Position" row shows the setting and follows it.
key ctrl+comma 3
(cd "$HERE" && python3 prefs_check.py "$OUT") || status=1
key Escape 1.5
gs set $SCHEMA tab-bar-position "'left'"; sleep 1.5

key ctrl+shift+o 2.5                  # tab overview next to the sidebar
"$XS" shot "$OUT/overview.png"
key Escape 2
"$XS" shot "$OUT/after-overview.png"

if ! running; then
  echo "FAIL: application died during the tour"
  status=1
fi

key ctrl+shift+q 0.5                  # close the window, the app must go away
for _ in $(seq 1 30); do running || break; sleep 0.5; done
if running; then
  echo "FAIL: application still running after closing its window"
  status=1
else
  echo "ok: application exited after closing its window"
fi

# Same environment noise as in e2e_vtabs.py (see NOISE there).
bad="$(grep -E 'CRITICAL|WARNING|ERROR|assertion|Segmentation|core dumped' "$OUT/app.log" |
       grep -vE 'MESA|Vulkan|DRI3|libEGL|dbind|IBUS-WARNING|gdk_frame_timings_(submitted\(\) called on submitted frame|throttling_hint: runtime check failed)')"
if [ -n "$bad" ]; then
  echo "FAIL: application log has problems:"
  echo "$bad" | head -12
  status=1
else
  echo "ok: application log is clean"
fi

echo "screenshots: $OUT"
exit $status
