// SPDX-License-Identifier: GPL-3.0-or-later
#include "navigation.h"

namespace pdesktop {
bool allowedMailNavigation(const QUrl &url)
{
    if (!url.isValid() || url.isRelative() || url.scheme() != QStringLiteral("https")
        || url.authority(QUrl::FullyEncoded).contains(QLatin1Char('@'))
        || url.port(443) != 443)
        return false;
    const auto host = url.host(QUrl::FullyEncoded);
    return host == QStringLiteral("mail.proton.me")
        || host == QStringLiteral("account.proton.me");
}

bool allowedFixtureNavigation(const QUrl &url)
{
    return url == QUrl(QStringLiteral("pdesktop-fixture://local/index"));
}
}
