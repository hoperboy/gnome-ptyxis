#!/bin/bash
# Headless X session helper for testing "Ptyxis VTabs" without touching the
# real desktop.  Everything runs on a private Xvfb display with its own
# Xauthority cookie.
#
#   xsession.sh start          start Xvfb (and xfwm4 when available)
#   xsession.sh stop           kill the test app, the window manager and Xvfb
#   xsession.sh run CMD...     run CMD on the test display
#   xsession.sh app ARGS...    run the Flatpak app on the test display
#   xsession.sh shot FILE.png  screenshot of the whole test display
#   xsession.sh foreign        succeed if the app runs outside the test session
#   xsession.sh procs          the app's processes and whose they are
#
# start and app refuse to work while the app runs outside the test session
# (the user's own terminal); stop never touches such an instance. To test
# while the app is in use, run the tests through isolated.sh.
#
# Environment:
#   VTABS_DISPLAY   X display number to use           (default 99)
#   VTABS_SCREEN    screen geometry                   (default 1280x800x24)
#   VTABS_WORK      scratch directory for logs/cookie (default /tmp/ptyxis-vtabs-test)
#   VTABS_APP_ID    Flatpak application id            (default app.devsuite.Ptyxis.VTabs)
#   VTABS_RENDERER  GSK_RENDERER of the app: cairo, gl, vulkan, "default" for
#                   GTK's own choice, "installed" for what a start from the
#                   menu gets (overrides included)    (default cairo)
#   VTABS_FLATPAK_ARGS  extra options for "flatpak run", e.g. --env=GSK_DEBUG=renderer
#   VTABS_NO_WM     set to 1 to skip the window manager

set -u

NUM="${VTABS_DISPLAY:-99}"
SCREEN="${VTABS_SCREEN:-1280x800x24}"
WORK="${VTABS_WORK:-/tmp/ptyxis-vtabs-test}"
APP_ID="${VTABS_APP_ID:-app.devsuite.Ptyxis.VTabs}"
RENDERER="${VTABS_RENDERER:-cairo}"
AUTH="$WORK/Xauthority"

mkdir -p "$WORK"

xrun() {
  # Never inherit the real session's display: force the private one and make
  # sure no Wayland socket is picked up instead.  An English UI keeps the
  # screenshots (and the OCR done on them) deterministic.
  env -u WAYLAND_DISPLAY DISPLAY=":$NUM" XAUTHORITY="$AUTH" GDK_BACKEND=x11 \
    LANGUAGE=en "$@"
}

# The renderer is handed to flatpak itself: that also wins over an override
# of the installed app (install.sh sets one on machines without a GPU).
renderer_args() {
  case "$RENDERER" in
    installed) ;;
    default) echo "--unset-env=GSK_RENDERER" ;;
    *) echo "--env=GSK_RENDERER=$RENDERER" ;;
  esac
}

# A session bus of our own (isolated.sh): nothing launched on it can be
# handed over to an instance the user runs on the login session's bus.
private_bus() {
  [ -n "${VTABS_ISOLATED_BUS:-}" ] &&
    [ "$VTABS_ISOLATED_BUS" = "${DBUS_SESSION_BUS_ADDRESS:-}" ]
}

is_up() {
  xrun xdpyinfo >/dev/null 2>&1
}

# Every app process started here carries this variable (see "app"). The
# display cannot tell them apart: flatpak may renumber it in the sandbox.
MARK="VTABS_TEST_SESSION=$WORK"

# The running "ptyxis" processes of this user as "PID OWNER" lines: "ours"
# for the test session, "foreign" for any other instance of $APP_ID (the
# user's terminal: never to be killed or talked to), "unknown" when the
# process cannot be inspected. Other applications are left out.
app_procs() {
  local pid env
  for pid in $(pgrep -u "$(id -u)" -x ptyxis); do
    if ! env="$({ tr '\0' '\n' <"/proc/$pid/environ"; } 2>/dev/null)" || [ -z "$env" ]; then
      [ -d "/proc/$pid" ] && echo "$pid unknown"
    elif ! grep -qxF "FLATPAK_ID=$APP_ID" <<<"$env"; then
      continue
    elif grep -qxF "$MARK" <<<"$env"; then
      echo "$pid ours"
    else
      echo "$pid foreign"
    fi
  done
}

# Succeeds (and says why) when $APP_ID runs outside the test session. A new
# launch would be handed over to that instance and open on the real desktop.
foreign_app() {
  local pid owner
  private_bus && return 1
  while read -r pid owner; do
    case "$owner" in
      foreign)
        echo "$APP_ID is running outside the test session (pid $pid); close it first," \
             "or run the tests through isolated.sh." >&2
        return 0
        ;;
      unknown)
        if flatpak ps --columns=application 2>/dev/null | grep -qxF "$APP_ID"; then
          echo "$APP_ID is running and pid $pid cannot be inspected; not taking the risk." >&2
          return 0
        fi
        ;;
    esac
  done < <(app_procs)
  return 1
}

case "${1:-}" in
  start)
    if foreign_app; then
      exit 1
    fi
    if is_up; then
      echo "Xvfb :$NUM already running"
      exit 0
    fi
    if [ -e "/tmp/.X11-unix/X$NUM" ] || [ -e "/tmp/.X$NUM-lock" ]; then
      echo "display :$NUM is in use by something else" >&2
      exit 1
    fi
    rm -f "$AUTH"
    touch "$AUTH"
    chmod 600 "$AUTH"
    xauth -q -f "$AUTH" add ":$NUM" . "$(mcookie)" || exit 1
    setsid nohup Xvfb ":$NUM" -screen 0 "$SCREEN" -nolisten tcp -auth "$AUTH" \
      >"$WORK/xvfb.log" 2>&1 &
    echo $! >"$WORK/xvfb.pid"
    for _ in $(seq 1 50); do
      is_up && break
      sleep 0.1
    done
    if ! is_up; then
      echo "Xvfb did not come up, see $WORK/xvfb.log" >&2
      exit 1
    fi
    if [ "${VTABS_NO_WM:-0}" != 1 ] && command -v xfwm4 >/dev/null 2>&1; then
      xrun setsid nohup xfwm4 --compositor=off --sm-client-disable \
        >"$WORK/wm.log" 2>&1 &
      echo $! >"$WORK/wm.pid"
      sleep 1
    fi
    echo "Xvfb :$NUM ready"
    ;;

  stop)
    # Only what this session started; "flatpak kill $APP_ID" would also
    # take down a terminal the user has open on the real desktop.
    while read -r pid owner; do
      [ "$owner" = ours ] && kill -9 "$pid" 2>/dev/null
    done < <(app_procs)
    for name in wm xvfb; do
      if [ -s "$WORK/$name.pid" ]; then
        pid="$(cat "$WORK/$name.pid")"
        kill "$pid" 2>/dev/null
        for _ in $(seq 1 30); do
          kill -0 "$pid" 2>/dev/null || break
          sleep 0.1
        done
        kill -9 "$pid" 2>/dev/null
        rm -f "$WORK/$name.pid"
      fi
    done
    rm -f "$AUTH"
    echo "stopped"
    ;;

  run)
    shift
    xrun "$@"
    ;;

  app)
    shift
    if foreign_app; then
      exit 1
    fi
    # shellcheck disable=SC2086  # VTABS_FLATPAK_ARGS is a list of options
    xrun flatpak run --user "--env=$MARK" $(renderer_args) ${VTABS_FLATPAK_ARGS:-} "$APP_ID" "$@"
    ;;

  shot)
    xrun import -window root "${2:?usage: xsession.sh shot FILE.png}"
    ;;

  foreign)
    # Exit status 0 when the app runs outside the test session.
    foreign_app
    ;;

  procs)
    app_procs
    ;;

  *)
    sed -n '2,/^$/p' "$0" >&2
    exit 2
    ;;
esac
