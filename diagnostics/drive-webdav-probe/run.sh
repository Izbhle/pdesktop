#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail
test "$(id -u)" != 0
cd "$(dirname "${BASH_SOURCE[0]}")"
src="$PWD"
tmp="$(mktemp -d)"
app=io.github.izbhle.pdesktop.DriveBridgeProbe
trap 'flatpak kill "$app" >/dev/null 2>&1 || true; flatpak uninstall --user --noninteractive -y --delete-data "$app" >/dev/null 2>&1 || true; rm -rf "$tmp"' EXIT
export XDG_RUNTIME_DIR="$tmp/runtime" XDG_CONFIG_HOME="$tmp/config" XDG_CACHE_HOME="$tmp/cache" XDG_DATA_HOME="$tmp/data"
export QT_QPA_PLATFORM=offscreen QT_LOGGING_RULES="*.debug=false"
mkdir -m 700 "$XDG_RUNTIME_DIR" "$XDG_CONFIG_HOME" "$XDG_CACHE_HOME" "$XDG_DATA_HOME"
printf '[Wallet]\nEnabled=false\n' >"$XDG_CONFIG_HOME/kwalletrc"
dbus-update-activation-environment XDG_RUNTIME_DIR XDG_CONFIG_HOME XDG_CACHE_HOME XDG_DATA_HOME QT_QPA_PLATFORM QT_LOGGING_RULES
flatpak remote-add --user --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo
flatpak-builder --user --install --install-deps-from=flathub --force-clean "$tmp/build" "$src/manifest.json"
flatpak info --user "$app" --show-runtime
flatpak info --user "$app" --show-commit
flatpak info --user --show-permissions "$app" >"$tmp/permissions"
python3 - "$tmp/permissions" <<'PY2'
import configparser,sys
c=configparser.ConfigParser();c.read(sys.argv[1])
assert c.sections()==["Context"] and dict(c["Context"])=={"shared":"network;"}, "unexpected installed permissions"
print("PASS installed fixture grants shared network only")
PY2
cmake -S "$src" -B "$tmp/kio"
cmake --build "$tmp/kio" -j2
python3 "$src/probe.py" "$tmp/kio/kio-probe" "$tmp/copy.txt"
