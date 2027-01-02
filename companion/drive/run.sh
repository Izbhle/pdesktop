#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail
test "$(id -u)" != 0
test "${GITHUB_ACTIONS:-}" = true
cd "$(dirname "${BASH_SOURCE[0]}")"
src="$PWD"
tmp="$(mktemp -d)"
app=io.github.izbhle.pdesktop.DriveReadiness
other="$app.Other"
cleanup() {
  status=$?
  trap - EXIT
  if [[ -n "${weston_pid:-}" ]]; then kill "$weston_pid" 2>/dev/null || true; fi
  flatpak kill "$app" >/dev/null 2>&1 || true
  for id in "$app" "$other"; do
    flatpak uninstall --user --noninteractive -y --delete-data "$id" >/dev/null 2>&1 || true
  done
  # The private disposable session can create a document-portal FUSE mount.
  # Unmount only this exact temporary path before deleting the fixture tree.
  if mountpoint -q "$tmp/runtime/doc"; then
    fusermount3 -u "$tmp/runtime/doc" || status=1
  fi
  if ! mountpoint -q "$tmp/runtime/doc"; then
    rm -rf "$tmp" || status=1
  else
    printf '%s\n' 'Private document portal mount cleanup blocked; fixture remains on disposable runner.' >&2
    status=1
  fi
  exit "$status"
}
trap cleanup EXIT
export XDG_RUNTIME_DIR="$tmp/runtime" XDG_CONFIG_HOME="$tmp/config" XDG_CACHE_HOME="$tmp/cache" XDG_DATA_HOME="$tmp/data"
export QT_QPA_PLATFORM=offscreen QT_LOGGING_RULES="*.debug=false" XDG_CURRENT_DESKTOP=GNOME GDK_BACKEND=wayland
mkdir -m 700 "$XDG_RUNTIME_DIR" "$XDG_CONFIG_HOME" "$XDG_CACHE_HOME" "$XDG_DATA_HOME"
printf '[Wallet]\nEnabled=false\n' >"$XDG_CONFIG_HOME/kwalletrc"
mkdir -p "$XDG_CONFIG_HOME/xdg-desktop-portal"
printf '[preferred]\ndefault=gtk;\norg.freedesktop.impl.portal.Secret=gnome-keyring;\n' >"$XDG_CONFIG_HOME/xdg-desktop-portal/gnome-portals.conf"
# Supply a private Wayland display before any portal service activation.
weston --backend=headless-backend.so --socket=drive-readiness --idle-time=0 --log="$tmp/weston.log" &
weston_pid=$!
export WAYLAND_DISPLAY=drive-readiness
for _ in $(seq 1 50); do
  [[ -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY" ]] && break
  sleep .2
done
test -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY"
dbus-update-activation-environment XDG_RUNTIME_DIR XDG_CONFIG_HOME XDG_CACHE_HOME XDG_DATA_HOME QT_QPA_PLATFORM QT_LOGGING_RULES XDG_CURRENT_DESKTOP GDK_BACKEND WAYLAND_DISPLAY
# Fresh disposable runner keyring only. No user/Proton credentials touched.
# Keep startup diagnostics private; only distinguish success/failure categories.
if python3 -c 'import secrets; print(secrets.token_urlsafe(32))' | gnome-keyring-daemon --unlock --components=secrets >/dev/null 2>&1; then
  echo 'PASS disposable gnome-keyring unlock command completed'
else
  echo 'BLOCKED disposable gnome-keyring unlock command failed'
fi
# Interface presence is not proof of working storage. Observe both front and
# the selected backend before the independent synthetic application probe.
if timeout 20 gdbus call --session --dest org.freedesktop.portal.Desktop --object-path /org/freedesktop/portal/desktop --method org.freedesktop.DBus.Properties.Get org.freedesktop.portal.Secret version >"$tmp/portal-interface" 2>/dev/null && grep -Eq 'uint32 [1-9]' "$tmp/portal-interface"; then
  echo 'PASS actual Secret portal frontend interface available'
else
  echo 'BLOCKED Secret portal frontend interface unavailable'
fi
if timeout 20 gdbus introspect --session --dest org.freedesktop.impl.portal.Secret --object-path /org/freedesktop/portal/desktop >"$tmp/backend-interface" 2>/dev/null && grep -Fq 'org.freedesktop.impl.portal.Secret' "$tmp/backend-interface"; then
  echo 'PASS actual gnome-keyring Secret backend interface available'
else
  echo 'BLOCKED gnome-keyring Secret backend interface unavailable'
fi
python3 -B "$src/test_adapter.py"
mkdir "$tmp/fixture"
cp "$src/"{manifest.json,gateway.py,adapter.py,fake_cli.py,secret-probe.ts,libsecret-probe.c} "$tmp/fixture/"
curl --fail --silent --show-error --location --proto '=https' --max-time 120 'https://proton.me/download/drive/cli/0.9.0/linux-x64/proton-drive' -o "$tmp/fixture/proton-drive"
printf '%s  %s\n' '3533025ba69ae112b64e3e01fbcc1ad0688136a4043f6cf6a72886967d85fdcd9ec235479c2e113171614be5225bfba93427509a05ca5aa6071d924fa7e91ca8' "$tmp/fixture/proton-drive" | sha512sum -c
curl --fail --silent --show-error --location --proto '=https' --max-time 120 'https://github.com/oven-sh/bun/releases/download/bun-v1.4.5/bun-linux-x64.zip' -o "$tmp/bun.zip"
printf '%s  %s\n' '94559b3b528995a49452f9f2404cec74f2efd7d06e0a000a8cd214b02c3666eb' "$tmp/bun.zip" | sha256sum -c
unzip -p "$tmp/bun.zip" bun-linux-x64/bun >"$tmp/fixture/bun"
flatpak remote-add --user --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo
python3 - "$tmp/fixture/manifest.json" "$other" <<'PY2'
import json,sys,pathlib
p=pathlib.Path(sys.argv[1]);m=json.loads(p.read_text());m["app-id"]=sys.argv[2]
p.with_name("other.json").write_text(json.dumps(m))
PY2
for pair in "manifest.json:$app" "other.json:$other"; do
  manifest="${pair%:*}"; id="${pair#*:}"
  flatpak-builder --user --install --install-deps-from=flathub --force-clean "$tmp/build-$manifest" "$tmp/fixture/$manifest"
  actual="$(flatpak run --user --unshare=network --command=sha512sum "$id" /app/bin/proton-drive)"
  test "${actual%% *}" = 3533025ba69ae112b64e3e01fbcc1ad0688136a4043f6cf6a72886967d85fdcd9ec235479c2e113171614be5225bfba93427509a05ca5aa6071d924fa7e91ca8
  flatpak info --user "$id" --show-runtime
  flatpak info --user "$id" --show-commit
  flatpak info --user --show-permissions "$id" >"$tmp/permissions"
  python3 - "$tmp/permissions" <<'PY2'
import configparser,sys
c=configparser.ConfigParser();c.read(sys.argv[1])
assert c.sections()==["Context"] and dict(c["Context"])=={"shared":"network;"}, "unexpected installed permissions"
print("PASS installed fixture grants shared network only")
PY2
done
# No network or login; the actual binary help is the only exercised official CLI entrypoint.
for command in 'auth login' 'auth logout' 'filesystem list' 'filesystem info' 'filesystem download'; do
  read -ra args <<<"$command"
  flatpak run --user --unshare=network --command=proton-drive "$app" "${args[@]}" --help >"$tmp/help" 2>&1
  test -s "$tmp/help"
done
test "$(flatpak run --user --unshare=network --command=bun "$app" --version)" = 1.4.5
echo 'PASS official CLI pinned binary help and Bun 1.4.5 run inside installed fixture with network unshared'
flatpak run --user --unshare=network --command=sh "$app" -c 'command -v gdbus >/dev/null'
if timeout 15 flatpak run --user --unshare=network --command=gdbus "$app" call --session --dest org.freedesktop.secrets --object-path /org/freedesktop/secrets --method org.freedesktop.DBus.Peer.Ping >"$tmp/direct-peer" 2>&1; then
  printf '%s\n' 'Unexpected direct Secret Service accessibility; stop synthetic secret probe.' >&2
  exit 1
else
  echo 'OBSERVED direct Secret Service peer ping not successful (not proof of backend identity)'
fi
if timeout 15 flatpak run --user --unshare=network --command=gdbus "$app" call --session --dest org.freedesktop.portal.Desktop --object-path /org/freedesktop/portal/desktop --method org.freedesktop.DBus.Properties.Get org.freedesktop.portal.Secret version >"$tmp/sandbox-portal-interface" 2>/dev/null && grep -Eq 'uint32 [1-9]' "$tmp/sandbox-portal-interface"; then
  echo 'PASS Secret portal frontend version visible inside actual Flatpak'
else
  echo 'BLOCKED Secret portal frontend version unavailable inside actual Flatpak'
fi
python3 -B "$src/secret-harness.py"
cmake -S "$src" -B "$tmp/kio"
cmake --build "$tmp/kio" -j2
python3 -B "$src/probe.py" "$tmp/kio/kio-probe" "$tmp/copy.txt"
