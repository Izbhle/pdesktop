// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <QUrl>

namespace pdesktop {
bool allowedMailNavigation(const QUrl &url);
bool allowedFixtureNavigation(const QUrl &url);
}
