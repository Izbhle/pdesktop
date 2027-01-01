// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <QUrl>
#include <optional>
#include <array>
#include <cstddef>

namespace pdesktop {
enum class Service { Mail, Calendar, Lumo };
enum class Route { Block, Stay, Mail, Calendar, Lumo };
inline constexpr std::array<Service,3> services{Service::Mail,Service::Calendar,Service::Lumo};
constexpr size_t serviceIndex(Service service) {return static_cast<size_t>(service);}
constexpr bool hasTray(Service service){return service==Service::Mail||service==Service::Calendar;}
constexpr bool allowsNotifications(Service service){return hasTray(service);}
constexpr bool routesToService(Route route){return route==Route::Mail||route==Route::Calendar||route==Route::Lumo;}
struct ServiceDefinition {
    Service service;
    const char *label;
    const char *host;
    const char *fixtureHost;
};
const ServiceDefinition &definition(Service service);
QUrl home(Service service, bool fixture);
Route classify(Service source, const QUrl &url, bool fixture, bool mainFrame, bool userDirected);
Service target(Route route);
std::optional<Service> supportedOrigin(const QUrl &url,bool fixture);
bool allowedFixtureNavigation(const QUrl &url);
}
