#!/bin/bash
# Build "Ptyxis VTabs" (Ptyxis 50.1 + vertical-tabs.patch) and install it
# for the current user next to the stock Ptyxis.
#
#   build.sh            build from vertical-tabs.patch as it is
#   build.sh --refresh  first regenerate the patch from ~/Desktop/ptyxis-src
#
# Environment:
#   VTABS_SRC    patched git checkout (default ~/Desktop/ptyxis-src, base tag 50.1)
#   VTABS_BUILD  flatpak-builder scratch directory (default /tmp/ptyxis-vtabs-build)

set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="${VTABS_SRC:-$HOME/Desktop/ptyxis-src}"
BUILD="${VTABS_BUILD:-/tmp/ptyxis-vtabs-build}"
MANIFEST="$HERE/app.devsuite.Ptyxis.VTabs.json"

if [ "${1:-}" = "--refresh" ]; then
  # New files only show up in a diff once git knows about them.
  git -C "$SRC" add --intent-to-add src/ptyxis-tab-sidebar.c src/ptyxis-tab-sidebar.h
  git -C "$SRC" diff 50.1 -- . >"$HERE/vertical-tabs.patch"
  echo "patch refreshed: $(wc -l <"$HERE/vertical-tabs.patch") lines"
fi

python3 -c 'import json,sys; json.load(open(sys.argv[1]))' "$MANIFEST"

mkdir -p "$BUILD"
cd "$BUILD"
flatpak-builder --user --force-clean --ccache \
  --state-dir="$BUILD/state" --repo="$BUILD/repo" --install \
  "$BUILD/appdir" "$MANIFEST"

# Single file with everything in it; install.sh installs from this one so
# that the installed app does not depend on the build directory.
flatpak build-bundle --runtime-repo=https://dl.flathub.org/repo/flathub.flatpakrepo \
  "$BUILD/repo" "$HERE/ptyxis-vtabs-50.1.flatpak" app.devsuite.Ptyxis.VTabs master
echo "bundle: $HERE/ptyxis-vtabs-50.1.flatpak"
