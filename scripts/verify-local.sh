#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail
test "$(id -u)" != 0
test -z "${QTWEBENGINE_DISABLE_SANDBOX:-}${QTWEBENGINE_CHROMIUM_FLAGS:-}${QTWEBENGINE_REMOTE_DEBUGGING:-}"
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo"
app=io.github.izbhle.pdesktop.Dev
tmp="$(mktemp -d)"
trap 'if [[ -n ${weston_pid:-} ]]; then kill "$weston_pid" 2>/dev/null || true; fi; rm -rf "$tmp"' EXIT
export XDG_RUNTIME_DIR="$tmp/runtime"
mkdir -m 700 "$XDG_RUNTIME_DIR"
flatpak remote-add --user --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo
flatpak remote-info --user flathub org.kde.Platform//6.12
flatpak remote-info --user flathub org.kde.Sdk//6.12
flatpak-builder --user --install --install-deps-from=flathub --force-clean "$tmp/build" "$app.json"
# The runtime contributes four narrow defaults; compare the installed metadata
# exactly rather than assuming manifest finish-args describe the entire sandbox.
actual_permissions="$(flatpak info --user --show-permissions "$app")"
printf '%s\n' "$actual_permissions"
expected_permissions="$(cat <<'EOF'
[Context]
shared=network;
sockets=wayland;
devices=dri;
filesystems=xdg-config/kdeglobals:ro;

[Session Bus Policy]
com.canonical.AppMenu.Registrar=talk
org.kde.kconfig.notify=talk
org.kde.KGlobalSettings=talk
EOF
)"
if [[ "$actual_permissions" != "$expected_permissions" ]]; then
  printf '%s\n' 'Unexpected installed Flatpak permissions; review runtime and manifest before testing.' >&2
  exit 1
fi
weston --backend=headless-backend.so --socket=pdesktop-ci --idle-time=0 --log="$tmp/weston.log" &
weston_pid=$!
export WAYLAND_DISPLAY=pdesktop-ci
for _ in $(seq 1 50); do
  [[ -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY" ]] && break
  sleep .2
done
test -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY"
dbus-update-activation-environment XDG_RUNTIME_DIR WAYLAND_DISPLAY
# CI runners are fresh. The Dev and dedicated fixture profiles keep app data
# separate; the nonce makes the fixture checks repeatable in an existing Dev install.
nonce="$(tr -d '-' </proc/sys/kernel/random/uuid)"
flatpak run --user --env=QT_QPA_PLATFORM=wayland --unshare=network "$app" --fixture-write "$nonce"
flatpak run --user --env=QT_QPA_PLATFORM=wayland --unshare=network "$app" --fixture-read "$nonce"
flatpak run --user --env=QT_QPA_PLATFORM=wayland --unshare=network "$app" --fixture-isolated "$nonce"
flatpak run --user --env=QT_QPA_PLATFORM=wayland "$app" --smoke-mail
flatpak run --user --env=QT_QPA_PLATFORM=wayland --unshare=network "$app" --fixture-router "$nonce"
flatpak run --user --env=QT_QPA_PLATFORM=wayland "$app" --smoke-calendar
