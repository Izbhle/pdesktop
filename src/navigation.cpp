// SPDX-License-Identifier: GPL-3.0-or-later
#include "navigation.h"
#include <array>

namespace pdesktop {
namespace {
constexpr std::array<ServiceDefinition, services.size()> registry{{
    {Service::Mail, "Mail", "mail.proton.me", "local"},
    {Service::Calendar, "Calendar", "calendar.proton.me", "calendar"},
    {Service::Lumo, "Lumo", "lumo.proton.me", "lumo"}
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
    return registry.at(serviceIndex(service));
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
        switch(entry.service){
        case Service::Mail:return Route::Mail;
        case Service::Calendar:return Route::Calendar;
        case Service::Lumo:return Route::Lumo;
        }
    }
    return Route::Block;
}
Service target(Route route) {
    switch(route){case Route::Mail:return Service::Mail;case Route::Calendar:return Service::Calendar;case Route::Lumo:return Service::Lumo;default: qFatal("Route has no service target");}
}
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
    return supportedOrigin(url,true).has_value();
}
}
