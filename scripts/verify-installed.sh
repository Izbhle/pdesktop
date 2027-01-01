#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail
test "$(id -u)" != 0
test -z "${QTWEBENGINE_DISABLE_SANDBOX:-}${QTWEBENGINE_CHROMIUM_FLAGS:-}${QTWEBENGINE_REMOTE_DEBUGGING:-}"
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo"
app=io.github.izbhle.pdesktop.Dev
tmp="$(mktemp -d)"
trap 'for pid in ${weston_pid:-} ${watcher_pid:-} ${tray_pid:-} ${portal_pid:-} ${lumo_pid:-}; do kill "$pid" 2>/dev/null || true; done; rm -rf "$tmp"' EXIT
export XDG_RUNTIME_DIR="$tmp/runtime"
mkdir -m 700 "$XDG_RUNTIME_DIR"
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
org.kde.StatusNotifierWatcher=talk
EOF
)"
normalize_permissions() { awk '/^\[/ { section=$0; next } NF {print section,$0}' | LC_ALL=C sort; }
if [[ "$(printf '%s\n' "$actual_permissions" | normalize_permissions)" != "$(printf '%s\n' "$expected_permissions" | normalize_permissions)" ]]; then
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
# Explicit persistence probes are used only by the signed update proof.
# The ordinary and signed candidate verification always invoke this script
# with no arguments, executing every case below.
if [[ $# != 0 ]]; then
  test "$#" = 2
  [[ "$1" == "--fixture-write" || "$1" == "--fixture-read" ]]
  [[ "$2" =~ ^[0-9a-f]{32}$ ]]
  flatpak run --user --env=QT_QPA_PLATFORM=wayland --unshare=network "$app" "$1" "$2"
  exit
fi
# CI runners are fresh. The Dev and dedicated fixture profiles keep app data
# separate; the nonce makes the fixture checks repeatable in an existing Dev install.
nonce="$(tr -d '-' </proc/sys/kernel/random/uuid)"
flatpak run --user --env=QT_QPA_PLATFORM=wayland --unshare=network "$app" --fixture-write "$nonce"
flatpak run --user --env=QT_QPA_PLATFORM=wayland --unshare=network "$app" --fixture-read "$nonce"
flatpak run --user --env=QT_QPA_PLATFORM=wayland --unshare=network "$app" --fixture-isolated "$nonce"
flatpak run --user --env=QT_QPA_PLATFORM=wayland "$app" --smoke-mail
flatpak run --user --env=QT_QPA_PLATFORM=wayland --unshare=network "$app" --fixture-router "$nonce"
flatpak run --user --env=QT_QPA_PLATFORM=wayland "$app" --smoke-calendar
flatpak run --user --env=QT_QPA_PLATFORM=wayland --unshare=network "$app" --fixture-no-tray
/usr/bin/python3 scripts/statusnotifier-fixture.py >"$tmp/watcher.log" 2>&1 &
watcher_pid=$!
for _ in $(seq 1 50); do
  grep -q 'watcher/host ready' "$tmp/watcher.log" && break
  sleep .2
done
grep -q 'watcher/host ready' "$tmp/watcher.log"
flatpak run --user --env=QT_QPA_PLATFORM=wayland --unshare=network "$app" --fixture-tray >"$tmp/tray.log" 2>&1 &
tray_pid=$!
for _ in $(seq 1 250); do
  grep -q 'awaiting second activation' "$tmp/tray.log" && break
  kill -0 "$tray_pid" 2>/dev/null || break
  sleep .2
done
if ! grep -q 'awaiting second activation' "$tmp/tray.log"; then
  cat "$tmp/tray.log" "$tmp/watcher.log"
  exit 1
fi
flatpak run --user --env=QT_QPA_PLATFORM=wayland --unshare=network "$app" --fixture-activate
if ! wait "$tray_pid"; then
  cat "$tmp/tray.log" "$tmp/watcher.log"
  exit 1
fi
tray_pid=
cat "$tmp/tray.log" "$tmp/watcher.log"
grep -q 'Tray fixture passed:' "$tmp/tray.log"
grep -q 'two distinct registered tray items and four service actions each' "$tmp/watcher.log"
grep -q 'independent removal and renewed registration' "$tmp/watcher.log"
/usr/bin/python3 scripts/notification-portal-fixture.py >"$tmp/portal.log" 2>&1 &
portal_pid=$!
for _ in $(seq 1 50); do
  grep -q 'notification portal ready' "$tmp/portal.log" && break
  sleep .2
done
grep -q 'notification portal ready' "$tmp/portal.log"
if ! flatpak run --user --env=QT_QPA_PLATFORM=wayland --unshare=network "$app" --fixture-notifications >"$tmp/notification.log" 2>&1; then
  cat "$tmp/notification.log" "$tmp/portal.log"
  exit 1
fi
cat "$tmp/notification.log" "$tmp/portal.log"
grep -q 'Notification fixture passed:' "$tmp/notification.log"
grep -q 'same-tag replacement and independent services' "$tmp/portal.log"
grep -q 'final withdrawal and no active notices' "$tmp/portal.log"
if grep -q 'PRIVATE_MARKER_NOT_FOR_NATIVE\|unexpected payload' "$tmp/portal.log" "$tmp/notification.log"; then exit 1; fi
flatpak run --user --env=QT_QPA_PLATFORM=wayland --unshare=network "$app" --fixture-lumo >"$tmp/lumo-fixture.log" 2>&1 &
lumo_pid=$!
for _ in $(seq 1 300); do
  grep -q 'awaiting second launcher activation' "$tmp/lumo-fixture.log" && break
  kill -0 "$lumo_pid" 2>/dev/null || break
  sleep .2
done
if ! grep -q 'awaiting second launcher activation' "$tmp/lumo-fixture.log"; then
  cat "$tmp/lumo-fixture.log" "$tmp/portal.log"
  exit 1
fi
flatpak run --user --env=QT_QPA_PLATFORM=wayland --unshare=network "$app" --fixture-lumo-activate
if ! wait "$lumo_pid"; then
  cat "$tmp/lumo-fixture.log" "$tmp/portal.log"
  exit 1
fi
lumo_pid=
cat "$tmp/lumo-fixture.log"
grep -q 'Three-service fixture passed:' "$tmp/lumo-fixture.log"
grep -q 'Fixture portal verified no Lumo AddNotification or RemoveNotification calls' "$tmp/portal.log"
flatpak run --user --env=QT_QPA_PLATFORM=wayland "$app" --smoke-lumo
