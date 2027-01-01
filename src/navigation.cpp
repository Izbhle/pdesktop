// SPDX-License-Identifier: GPL-3.0-or-later
#include "navigation.h"
#include <array>

namespace pdesktop {
namespace {
constexpr std::array<ServiceDefinition, 2> registry{{
    {Service::Mail, "Mail", "mail.proton.me", "local"},
    {Service::Calendar, "Calendar", "calendar.proton.me", "calendar"}
}};
bool validOrigin(const QUrl &url, bool fixture)
{
    return url.isValid() && !url.isRelative() && !url.host().isEmpty()
        && !url.authority(QUrl::FullyEncoded).contains(QLatin1Char('@'))
        && (fixture ? (url.scheme() == QStringLiteral("pdesktop-fixture") && url.port() == -1)
                    : (url.scheme() == QStringLiteral("https") && url.port(443) == 443));
}
}
const ServiceDefinition &definition(Service service)
{
    return registry[service == Service::Mail ? 0 : 1];
}
QUrl home(Service service, bool fixture)
{
    const auto &entry = definition(service);
    return QUrl(fixture ? QStringLiteral("pdesktop-fixture://%1/index").arg(QString::fromLatin1(entry.fixtureHost))
                        : QStringLiteral("https://%1/").arg(QString::fromLatin1(entry.host)));
}
Route classify(Service source, const QUrl &url, bool fixture, bool mainFrame, bool userDirected)
{
    // Chromium handles real subframe/resource security. A subframe never
    // becomes a service-window routing request. Fixtures permit local origins only.
    if (!mainFrame && !fixture)
        return Route::Stay;
    if (!validOrigin(url, fixture))
        return Route::Block;
    const auto host = url.host(QUrl::FullyEncoded);
    if (!fixture && host == QStringLiteral("account.proton.me"))
        return Route::Stay;
    for (const auto &entry : registry) {
        if (host != QString::fromLatin1(fixture ? entry.fixtureHost : entry.host))
            continue;
        if (!mainFrame || entry.service == source)
            return Route::Stay;
        if (!userDirected)
            return Route::Block;
        return entry.service == Service::Mail ? Route::Mail : Route::Calendar;
    }
    return Route::Block;
}
Service target(Route route) { return route == Route::Calendar ? Service::Calendar : Service::Mail; }
std::optional<Service> supportedOrigin(const QUrl &url,bool fixture)
{
    if(!validOrigin(url,fixture))return std::nullopt;
    for(const auto &entry:registry)
        if(url.host(QUrl::FullyEncoded)==QString::fromLatin1(fixture?entry.fixtureHost:entry.host))
            return entry.service;
    return std::nullopt;
}
bool allowedFixtureNavigation(const QUrl &url)
{
    return validOrigin(url, true)
        && (url.host() == QStringLiteral("local") || url.host() == QStringLiteral("calendar"));
}
}
