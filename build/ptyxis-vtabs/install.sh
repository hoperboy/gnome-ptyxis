#!/bin/bash
# Install "Ptyxis VTabs" for the current user from the single-file bundle
# next to this script and put its tabs at the given side.
# The stock Ptyxis (app.devsuite.Ptyxis) is not touched.
#
#   install.sh [left|right|top]        (default: left)
#
# Uninstall:  flatpak uninstall --user app.devsuite.Ptyxis.VTabs
#             flatpak override --user --reset app.devsuite.Ptyxis.VTabs
#             rm -rf ~/.var/app/app.devsuite.Ptyxis.VTabs      (its settings)

set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
APP=app.devsuite.Ptyxis.VTabs
STOCK=app.devsuite.Ptyxis
BUNDLE="$HERE/ptyxis-vtabs-50.1.flatpak"
POSITION="${1:-left}"

case "$POSITION" in
  left|right|top) ;;
  *) echo "usage: $0 [left|right|top]" >&2; exit 2 ;;
esac

if [ ! -f "$BUNDLE" ]; then
  echo "missing $BUNDLE (build.sh creates it)" >&2
  exit 1
fi

# Helper instances (flatpak run --command=gsettings) stay listed for a moment
# after they exit, so give the list a few seconds to settle.
for _ in $(seq 1 20); do
  flatpak ps --columns=application | grep -qx "$APP" || break
  sleep 0.5
done
if flatpak ps --columns=application | grep -qx "$APP"; then
  echo "$APP is running; close it first." >&2
  exit 1
fi

# The GNOME runtime of the bundle comes from Flathub when it is not there yet.
flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo

# flatpak cannot --reinstall from a bundle, so make room first. The settings
# in ~/.var/app survive this.
if flatpak info --user "$APP" >/dev/null 2>&1; then
  flatpak uninstall --user -y --noninteractive "$APP"
fi

# A development install (build.sh) comes from a remote that points into the
# build directory. Drop it before the bundle brings its own origin, so that
# nothing refers to the build directory afterwards.
flatpak uninstall --user -y --noninteractive "$APP.Locale" >/dev/null 2>&1 || true
if flatpak remotes --user --columns=name,url | grep -Eq '^vtabs-origin[[:space:]]+file://'; then
  flatpak remote-delete --user vtabs-origin
fi

flatpak install --user -y --noninteractive --bundle "$BUNDLE"

# Without a GPU render node everything is drawn in software, and GTK then
# picks Mesa's software Vulkan (lavapipe). That crashed here within minutes
# (segfaults in libvulkan_lvp.so), so use the plain cairo renderer instead.
# Undo:  flatpak override --user --unset-env=GSK_RENDERER app.devsuite.Ptyxis.VTabs
if ! ls /dev/dri/renderD* >/dev/null 2>&1; then
  flatpak override --user --env=GSK_RENDERER=cairo "$APP"
  echo "no GPU render node: using the cairo renderer (GSK_RENDERER=cairo)"
fi

# First install: start from the settings of the stock Ptyxis (profiles,
# palette, shortcuts). Both use the same schema, each in its own key file.
src="$HOME/.var/app/$STOCK/config/glib-2.0/settings/keyfile"
dst="$HOME/.var/app/$APP/config/glib-2.0/settings/keyfile"
if [ ! -e "$dst" ] && [ -f "$src" ]; then
  mkdir -p "$(dirname "$dst")"
  cp "$src" "$dst"
  echo "copied the settings of $STOCK"
fi

flatpak run --user --command=gsettings "$APP" set org.gnome.Ptyxis tab-bar-position "$POSITION"
echo "tab-bar-position = $(flatpak run --user --command=gsettings "$APP" get org.gnome.Ptyxis tab-bar-position)"
echo "start it with:  flatpak run $APP    (or \"Ptyxis VTabs\" in the application menu)"
