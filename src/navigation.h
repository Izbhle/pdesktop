// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <QUrl>
#include <optional>

namespace pdesktop {
enum class Service { Mail, Calendar };
enum class Route { Block, Stay, Mail, Calendar };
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
