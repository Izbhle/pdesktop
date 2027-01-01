// SPDX-License-Identifier: GPL-3.0-or-later
#include "notifications.h"
#include <QDBusConnection>
#include <QDBusMessage>
#include <QDBusMetaType>
#include <QDateTime>
#include <QUuid>
#include <QVariantMap>
#include <cstdio>

namespace {
const QString portal=QStringLiteral("org.freedesktop.portal.Desktop");
const QString path=QStringLiteral("/org/freedesktop/portal/desktop");
const QString iface=QStringLiteral("org.freedesktop.portal.Notification");
bool call(const QString &method,const QVariantList &args) {
    auto message=QDBusMessage::createMethodCall(portal,path,iface,method);
    message.setArguments(args);
    const auto reply=QDBusConnection::sessionBus().call(message,QDBus::Block,1000);
    return reply.type()==QDBusMessage::ReplyMessage;
}
}
NotificationPresenter::NotificationPresenter(Origin origin,std::function<bool(Service)> active,
    std::function<void(Service)> activate,std::function<void(Service)> accepted,std::function<void()> invalidated)
    :origin_(std::move(origin)),active_(std::move(active)),activate_(std::move(activate)),accepted_(std::move(accepted)),invalidated_(std::move(invalidated)),
      watcher_(portal,QDBusConnection::sessionBus(),QDBusServiceWatcher::WatchForOwnerChange,this)
{
    qDBusRegisterMetaType<QList<QVariantMap>>();
    listening_=QDBusConnection::sessionBus().connect(portal,path,iface,QStringLiteral("ActionInvoked"),
        this,SLOT(action(QString,QString,QVariantList)));
    connect(&watcher_,&QDBusServiceWatcher::serviceOwnerChanged,this,[this](const QString &,const QString &oldOwner,const QString &){
        if(!oldOwner.isEmpty()){clearAll();invalidated_();}
    });
    expiry_.setInterval(1000);
    connect(&expiry_,&QTimer::timeout,this,[this]{expire();});
    expiry_.start();
}
NotificationPresenter::~NotificationPresenter(){expiry_.stop();clearAll();}
size_t NotificationPresenter::count(Service service)const {
    size_t n=0;for(const auto &[id,entry]:entries_) if(entry.service==service)++n;return n;
}
void NotificationPresenter::present(std::unique_ptr<QWebEngineNotification> notice) {
    if(!notice) return;
    const auto service=origin_(notice->origin());
    if(!listening_||!service||!pdesktop::allowsNotifications(*service)||!active_(*service)) {notice->close();return;}
    // Chromium supplies same-origin/tag matching; never export the tag.
    for(auto it=entries_.begin();it!=entries_.end();){
        if(it->second.service==*service && !notice->tag().isEmpty() && notice->matches(it->second.notice.get())) {
            // Chromium owns replacement of the tagged browser notification.
            // Its nonpersistent event dispatcher can reuse the browser ID;
            // dispatching close on the superseded controller may close the
            // newly registered listener. Withdraw only our old portal ID.
            const auto previous=it++->first;remove(previous,false);
        } else ++it;
    }
    if(entries_.size()>=16) {
        auto oldest=entries_.begin();
        for(auto it=entries_.begin();it!=entries_.end();++it) if(it->second.expiry<oldest->second.expiry) oldest=it;
        remove(oldest->first,true);
    }
    const auto id=QUuid::createUuid().toString(QUuid::WithoutBraces);
    const bool mail=*service==Service::Mail;
    // No reads of the site's title, body, icon, avatar, URL data or tag for
    // presentation. Only constant, original local icon and generic strings.
    const QVariantMap payload{
        {QStringLiteral("title"),mail?QStringLiteral("PDesktop Mail"):QStringLiteral("PDesktop Calendar")},
        {QStringLiteral("body"),mail?QStringLiteral("New mail notification"):QStringLiteral("Calendar notification")},
        {QStringLiteral("icon"),mail?QStringLiteral("io.github.izbhle.pdesktop.Dev.mail"):QStringLiteral("io.github.izbhle.pdesktop.Dev.calendar")},
        {QStringLiteral("default-action"),QStringLiteral("open")},
        {QStringLiteral("buttons"),QVariant::fromValue(QList<QVariantMap>{{
            {QStringLiteral("label"),QStringLiteral("Dismiss")},{QStringLiteral("action"),QStringLiteral("dismiss")}
        }})}
    };
    if(!call(QStringLiteral("AddNotification"),{id,payload}) || !active_(*service)) {
        // A timeout may have delivered the request. Best-effort withdrawal
        // is safe because the ID is locally generated and never reused.
        call(QStringLiteral("RemoveNotification"),{id});
        notice->close();
        std::fputs("Private notification presenter unavailable.\n",stderr);
        return;
    }
    auto *object=notice.get();
    entries_.emplace(id,Entry{*service,std::move(notice),QDateTime::currentMSecsSinceEpoch()+120000});
    connect(object,&QWebEngineNotification::closed,this,[this,id]{
        QTimer::singleShot(0,this,[this,id]{remove(id,false);});
    });
    object->show();
    accepted_(*service);
}
void NotificationPresenter::remove(QString id,bool notifyWeb) {
    auto it=entries_.find(id);
    if(it==entries_.end())return;
    auto notice=std::move(it->second.notice);
    entries_.erase(it);
    disconnect(notice.get(),nullptr,this,nullptr);
    call(QStringLiteral("RemoveNotification"),{id});
    if(notifyWeb)notice->close();
}
void NotificationPresenter::clear(Service service){
    for(auto it=entries_.begin();it!=entries_.end();){
        if(it->second.service==service){const auto id=it++->first;remove(id,true);}else ++it;
    }
}
void NotificationPresenter::clearAll(){while(!entries_.empty())remove(entries_.begin()->first,true);}
void NotificationPresenter::expire(){
    const auto now=QDateTime::currentMSecsSinceEpoch();
    for(auto it=entries_.begin();it!=entries_.end();){
        if(it->second.expiry<=now||!active_(it->second.service)){const auto id=it++->first;remove(id,true);}else ++it;
    }
}
void NotificationPresenter::action(const QString &id,const QString &name,const QVariantList &parameters) {
    Q_UNUSED(parameters); // Never follow a portal-supplied target or token.
    auto it=entries_.find(id);
    if(it==entries_.end()||(name!=QStringLiteral("open")&&name!=QStringLiteral("dismiss")))return;
    const auto service=it->second.service;
    if(!active_(service)){remove(id,true);return;}
    if(name==QStringLiteral("open")){
        activate_(service); // restores only an existing active service
        it=entries_.find(id);
        if(it!=entries_.end())it->second.notice->click();
    }
    remove(id,true);
}
