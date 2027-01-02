// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include "navigation.h"
#include <QIcon>
#include <QString>
namespace pdesktop {
inline QIcon suiteIcon(){return QIcon(QStringLiteral(":/assets/io.github.izbhle.pdesktop.Dev.svg"));}
inline QIcon serviceIcon(Service service){
    switch(service){
    case Service::Mail:return QIcon(QStringLiteral(":/assets/io.github.izbhle.pdesktop.Dev.mail.svg"));
    case Service::Calendar:return QIcon(QStringLiteral(":/assets/io.github.izbhle.pdesktop.Dev.calendar.svg"));
    case Service::Lumo:return QIcon(QStringLiteral(":/assets/io.github.izbhle.pdesktop.Dev.lumo.svg"));
    }
    return suiteIcon();
}
}
