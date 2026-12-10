#!/bin/bash
# Run a command in a session of its own, so that the tests can run while
# "Ptyxis VTabs" is in use on the desktop:
#
#   * a private D-Bus session bus: nothing started here is handed over to
#     the running instance (which would open windows on the real desktop),
#   * a private home and runtime directory: the settings and the saved
#     session of the app are not the user's, and services activated on the
#     private bus keep their state away from the login session,
#   * the private X display of xsession.sh, on a display number of its own.
#
#   isolated.sh CMD...        e.g.  isolated.sh ./e2e_vtabs.py
#
# Environment:
#   VTABS_ISO       scratch directory        (default /tmp/ptyxis-vtabs-iso)
#   VTABS_DISPLAY   X display number to use  (default 98)

set -u

if [ "${1:-}" = --inner ]; then
  # Second stage, on the private bus. xsession.sh trusts this marker only
  # as long as it names the bus it is talking to.
  shift
  export VTABS_ISOLATED_BUS="$DBUS_SESSION_BUS_ADDRESS"
  exec "$@"
fi

if [ $# -eq 0 ]; then
  sed -n '2,16p' "$0" >&2
  exit 2
fi

ISO="${VTABS_ISO:-/tmp/ptyxis-vtabs-iso}"
NUM="${VTABS_DISPLAY:-98}"
WORK="${VTABS_WORK:-$ISO/work}"
# The installed app is still the user's; only its data moves.
USER_DIR="${FLATPAK_USER_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/flatpak}"

mkdir -p "$ISO/home" "$ISO/run" "$ISO/bin" "$WORK" || exit 1
chmod 700 "$ISO/run"

# The private bus has no systemd user manager, so the "systemd-run --user
# --scope" that ptyxis-agent wraps every shell in could only fail. The agent
# asks "systemd-run --version" first; an answer it does not know makes it
# start the shell directly.
printf '#!/bin/sh\nexit 1\n' >"$ISO/bin/systemd-run"
chmod +x "$ISO/bin/systemd-run"

# DISPLAY already names the test display: whatever gets activated on the
# private bus (portals, the accessibility bus) must not find the real one.
env -u WAYLAND_DISPLAY -u DBUS_SESSION_BUS_ADDRESS -u VTABS_ISOLATED_BUS \
    -u XDG_CONFIG_HOME -u XDG_DATA_HOME -u XDG_CACHE_HOME -u XDG_STATE_HOME \
    HOME="$ISO/home" XDG_RUNTIME_DIR="$ISO/run" FLATPAK_USER_DIR="$USER_DIR" \
    PATH="$ISO/bin:$PATH" \
    DISPLAY=":$NUM" XAUTHORITY="$WORK/Xauthority" \
    VTABS_DISPLAY="$NUM" VTABS_WORK="$WORK" \
    dbus-run-session -- "$0" --inner "$@"
status=$?

# The bus is gone and its services with it. Sweep what may be left: only
# processes of this private session carry its runtime directory.
for pid in $(pgrep -u "$(id -u)"); do
  if { tr '\0' '\n' <"/proc/$pid/environ"; } 2>/dev/null | grep -qxF "XDG_RUNTIME_DIR=$ISO/run"; then
    kill "$pid" 2>/dev/null
  fi
done
for mnt in "$ISO/run/doc" "$ISO/run/gvfs"; do
  if mountpoint -q "$mnt" 2>/dev/null; then
    fusermount -u -z "$mnt" 2>/dev/null
  fi
done

exit $status
