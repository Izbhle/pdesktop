#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail
test "$(id -u)" != 0
export LC_ALL=C
git rev-parse HEAD
flatpak --version
flatpak-builder --version
data="$(mktemp -d)"
trap 'rm -rf "$data"' EXIT
export XDG_DATA_HOME="$data"
flatpak remote-add --user flathub https://flathub.org/repo/flathub.flatpakrepo
# Use the official signed remote, never disable verification.
python3 - <<'PY'
import configparser
import os
from pathlib import Path
config = configparser.ConfigParser(interpolation=None)
path = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))) / "flatpak/repo/config"
assert config.read(path), "Missing Flatpak OSTree remote config"
assert config.getboolean('remote "flathub"', "gpg-verify"), "Unsigned remote not accepted"
print("Official Flathub commit signature verification enabled.")
PY
declare -A commits
for name in org.kde.Platform org.kde.Sdk; do
  ref="runtime/$name/x86_64/6.12"
  info="$(flatpak remote-info --user flathub "$ref")"
  printf '%s\n' "$info"
  if grep -qiE "End-of-life:|End of life:|EOL:" <<<"$info"; then exit 1; fi
  test "$(awk '/^[[:space:]]*Ref:/ {print $2}' <<<"$info")" = "$ref"
  commit="$(awk '/^[[:space:]]*Commit:/ {print $2}' <<<"$info")"
  [[ "$commit" =~ ^[0-9a-f]{64}$ ]]
  commits["$ref"]="$commit"
done
flatpak install --user --noninteractive -y flathub runtime/org.kde.Platform/x86_64/6.12 runtime/org.kde.Sdk/x86_64/6.12
for ref in runtime/org.kde.Platform/x86_64/6.12 runtime/org.kde.Sdk/x86_64/6.12; do
  info="$(flatpak info --user "$ref")"
  printf '%s\n' "$info"
  test "$(flatpak info --user --show-ref "$ref")" = "$ref"
  test "$(flatpak info --user --show-origin "$ref")" = flathub
  test "$(flatpak info --user --show-commit "$ref")" = "${commits[$ref]}"
  printf 'Exact signed remote and installed receipt matched: %s %s\n' "$ref" "${commits[$ref]}"
  if grep -qiE "End-of-life:|End of life:|EOL:" <<<"$info"; then exit 1; fi
done
# Compile and run a version-only probe in the installed SDK; no renderer,
# user profile, network access, service launch, or changes to the app.
flatpak run --user --unshare=network --command=sh org.kde.Sdk//6.12 -c '
set -eu
cmake --version
ninja --version
c++ --version
tmp="$(mktemp -d)"
trap "rm -rf \"$tmp\"" EXIT
cd "$tmp"
cat > CMakeLists.txt <<EOF
cmake_minimum_required(VERSION 3.22)
project(VersionProbe LANGUAGES CXX)
find_package(Qt6 REQUIRED COMPONENTS Core WebEngineCore)
add_executable(version-probe probe.cpp)
target_link_libraries(version-probe PRIVATE Qt6::Core Qt6::WebEngineCore)
EOF
cat > probe.cpp <<EOF
#include <QtCore/qglobal.h>
#include <QtWebEngineCore/qtwebenginecoreglobal.h>
#include <cstdio>
int main() {
    std::printf("Qt: %s\\nWebEngine: %s\\nChromium: %s\\nChromium merged security level: %s\\n",
       qVersion(), qWebEngineVersion(), qWebEngineChromiumVersion(), qWebEngineChromiumSecurityPatchVersion());
}
EOF
cmake -S . -B build -G Ninja
cmake --build build
./build/version-probe
'
