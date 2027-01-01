// SPDX-License-Identifier: GPL-3.0-or-later
#include "tray.h"
#include <QAction>
#include <QCoreApplication>
#include <QDBusConnection>
#include <QDBusInterface>
#include <QDBusReply>
#include <QDBusVariant>
#include <QPainter>
#include <QPixmap>
#include <QSet>
#include <cstdio>

namespace {
const QString watcher=QStringLiteral("org.kde.StatusNotifierWatcher");
QString connectionName(unsigned index) {
    // Qt 6.12's Linux dbustray backend uses separate named connections,
    // registering their unique bus names with the watcher (not owning
    // org.kde.StatusNotifierItem-*). If this changes, fail visible/safe.
    return QStringLiteral("org.kde.StatusNotifierItem-%1-%2")
        .arg(QCoreApplication::applicationPid()).arg(index);
}
QIcon iconFor(pdesktop::Service service) {
    QPixmap pix(48,48); pix.fill(Qt::transparent);
    QPainter p(&pix); p.setRenderHint(QPainter::Antialiasing);
    p.setPen(QPen(Qt::white,3,Qt::SolidLine,Qt::RoundCap,Qt::RoundJoin));
    if(service==pdesktop::Service::Mail) {
        p.drawRoundedRect(QRectF(6,12,36,24),3,3);
        p.drawLine(QPointF(7,14),QPointF(24,27)); p.drawLine(QPointF(24,27),QPointF(41,14));
    } else {
        p.drawRoundedRect(QRectF(8,10,32,30),3,3);
        p.drawLine(QPointF(8,19),QPointF(40,19));
        p.drawLine(QPointF(17,7),QPointF(17,14)); p.drawLine(QPointF(31,7),QPointF(31,14));
        p.drawRect(QRectF(15,25,5,5)); p.drawRect(QRectF(27,25,5,5));
    }
    return QIcon(pix);
}
}
TrayController::TrayController(Handler handler,std::function<void()> changed)
    :handler_(std::move(handler)),changed_(std::move(changed))
{
    timer_.setInterval(400);
    connect(&timer_,&QTimer::timeout,this,[this]{refresh();});
    timer_.start();
}
TrayController::~TrayController(){timer_.stop();for(auto &entry:entries_) destroy(entry);}
void TrayController::destroy(Entry &entry) {
    if(entry.icon){entry.icon->hide();delete entry.icon;entry.icon=nullptr;}
    delete entry.menu;entry.menu=nullptr;entry.uniqueName.clear();entry.ready=false;entry.actions.fill(nullptr);
}
void TrayController::start(Service service){entries_[index(service)].started=true;refresh();}
void TrayController::stop(Service service){auto &entry=entries_[index(service)];entry.started=false;destroy(entry);}
bool TrayController::ready(Service service)const{return entries_[index(service)].ready;}
bool TrayController::invoke(Service service,Action action){
    auto *item=entries_[index(service)].actions[static_cast<size_t>(action)];
    if(!item) return false;
    item->trigger();return true;
}
void TrayController::create(Service service) {
    auto &entry=entries_[index(service)];
    auto label=QString::fromLatin1(pdesktop::definition(service).label);
    entry.menu=new QMenu;
    for(auto action:{Action::Show,Action::Hide,Action::Stop,Action::Quit}) {
        const auto text=action==Action::Show?QStringLiteral("Show %1").arg(label)
            :action==Action::Hide?QStringLiteral("Hide %1").arg(label)
            :action==Action::Stop?QStringLiteral("Stop %1").arg(label):QStringLiteral("Quit suite");
        auto *item=entry.menu->addAction(text);
        entry.actions[static_cast<size_t>(action)]=item;
        connect(item,&QAction::triggered,this,[this,service,action]{
            // A Stop/Quit can destroy this menu; never delete from its own callback.
            QTimer::singleShot(0,this,[this,service,action]{handler_(service,action);});
        });
    }
    entry.icon=new QSystemTrayIcon(iconFor(service),this);
    entry.icon->setToolTip(QStringLiteral("PDesktop %1").arg(label));
    entry.icon->setContextMenu(entry.menu);
    connect(entry.icon,&QSystemTrayIcon::activated,this,[this,service](QSystemTrayIcon::ActivationReason reason){
        if(reason==QSystemTrayIcon::Trigger || reason==QSystemTrayIcon::DoubleClick) handler_(service,Action::Show);
    });
    entry.icon->show();
    // Native Qt instances are created in a single sequence here. Verify the
    // named connection and its actual unique bus name, not merely isVisible().
    const auto connection=QDBusConnection(connectionName(++counter_));
    if(connection.isConnected()) entry.uniqueName=connection.baseService();
    std::fprintf(stderr,"Tray native item created; unique connection observed=%d\n",!entry.uniqueName.isEmpty());
}
void TrayController::refresh() {
    QDBusInterface properties(watcher,QStringLiteral("/StatusNotifierWatcher"),
                             QStringLiteral("org.freedesktop.DBus.Properties"));
    properties.setTimeout(500);
    QDBusReply<QDBusVariant> host=properties.call(QStringLiteral("Get"),watcher,QStringLiteral("IsStatusNotifierHostRegistered"));
    const bool present=host.isValid() && host.value().variant().toBool() && QSystemTrayIcon::isSystemTrayAvailable();
    if(present) for(auto service:{Service::Mail,Service::Calendar}) {
        auto &entry=entries_[index(service)];
        if(entry.started && !entry.icon) create(service);
    }
    QDBusReply<QDBusVariant> items=properties.call(QStringLiteral("Get"),watcher,QStringLiteral("RegisteredStatusNotifierItems"));
    QStringList names;
    if(items.isValid()) names=items.value().variant().toStringList();
    bool changed=false;
    for(auto &entry:entries_) {
        const bool current=present && entry.started && entry.icon && !entry.uniqueName.isEmpty()
            && (names.contains(entry.uniqueName) || names.contains(entry.uniqueName+QStringLiteral("/StatusNotifierItem")));
        changed |= current!=entry.ready;
        entry.ready=current;
    }
    if(changed) changed_();
}
