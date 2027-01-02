#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# One identical Ubuntu 24.04 source-builder tool contract for release and CI proof.
set -euo pipefail
sudo apt-get update
sudo apt-get install -y --no-install-recommends flatpak flatpak-builder ostree dbus-x11 appstream desktop-file-utils elfutils
command -v eu-strip >/dev/null
eu-strip --version
