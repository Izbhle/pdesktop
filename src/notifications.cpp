// SPDX-License-Identifier: GPL-3.0-or-later
#include "notifications.h"
#include <QDBusConnection>
#include <QDBusMessage>
#include <QDBusMetaType>
#include <QDBusArgument>
#include <QDBusVariant>
#include <QStringList>
#include <QDateTime>
#include <QUuid>
#include <QVariantMap>
#include <cstdio>

struct PortalThemedIcon {
    QString kind;
    QDBusVariant names;
};
Q_DECLARE_METATYPE(PortalThemedIcon)
QDBusArgument &operator<<(QDBusArgument &arg,const PortalThemedIcon &icon) {
    arg.beginStructure();arg<<icon.kind<<icon.names;arg.endStructure();return arg;
}
const QDBusArgument &operator>>(const QDBusArgument &arg,PortalThemedIcon &icon) {
    arg.beginStructure();arg>>icon.kind>>icon.names;arg.endStructure();return arg;
}

namespace {
const QString portal=QStringLiteral("org.freedesktop.portal.Desktop");
const QString path=QStringLiteral("/org/freedesktop/portal/desktop");
const QString iface=QStringLiteral("org.freedesktop.portal.Notification");
NotificationPresenter::Delivery delivery(const QString &method,const QVariantList &args) {
    auto message=QDBusMessage::createMethodCall(portal,path,iface,method);
    message.setArguments(args);
    const auto reply=QDBusConnection::sessionBus().call(message,QDBus::Block,1000);
    if(reply.type()==QDBusMessage::ReplyMessage)return NotificationPresenter::Delivery::Accepted;
    if(reply.errorName()==QStringLiteral("org.freedesktop.portal.Error.NotAllowed"))return NotificationPresenter::Delivery::Denied;
    return NotificationPresenter::Delivery::Unavailable;
}
bool call(const QString &method,const QVariantList &args){return delivery(method,args)==NotificationPresenter::Delivery::Accepted;}
QVariant iconFor(pdesktop::Service service){return QVariant::fromValue(PortalThemedIcon{QStringLiteral("themed"),QDBusVariant(QStringList{service==pdesktop::Service::Mail?QStringLiteral("io.github.izbhle.pdesktop.Dev.mail"):QStringLiteral("io.github.izbhle.pdesktop.Dev.calendar")})});}
}
NotificationPresenter::NotificationPresenter(Origin origin,std::function<bool(Service)> active,
    std::function<void(Service)> activate,std::function<void(Service)> accepted,std::function<void()> invalidated)
    :origin_(std::move(origin)),active_(std::move(active)),activate_(std::move(activate)),accepted_(std::move(accepted)),invalidated_(std::move(invalidated)),
      watcher_(portal,QDBusConnection::sessionBus(),QDBusServiceWatcher::WatchForOwnerChange,this)
{
    qDBusRegisterMetaType<QList<QVariantMap>>();
    qDBusRegisterMetaType<PortalThemedIcon>();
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
    if(!service||!pdesktop::allowsNotifications(*service)||!active_(*service)) {notice->close();return;}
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
        {QStringLiteral("icon"),iconFor(*service)},
        {QStringLiteral("default-action"),QStringLiteral("open")},
        {QStringLiteral("buttons"),QVariant::fromValue(QList<QVariantMap>{{
            {QStringLiteral("label"),QStringLiteral("Dismiss")},{QStringLiteral("action"),QStringLiteral("dismiss")}
        }})}
    };
    // A genuine consented web event is sufficient for the independent
    // Mail indication, even when the desktop refuses native delivery.
    accepted_(*service);
    const auto result=listening_?delivery(QStringLiteral("AddNotification"),{id,payload}):Delivery::Unavailable;
    if(result!=Delivery::Accepted || !active_(*service)) {
        // A timeout may have delivered the request. Best-effort withdrawal
        // is safe because the ID is locally generated and never reused.
        call(QStringLiteral("RemoveNotification"),{id});
        notice->close();
        std::fputs(result==Delivery::Denied?"Desktop notification permission denied.\n":"Private notification presenter unavailable.\n",stderr);
        return;
    }
    auto *object=notice.get();
    entries_.emplace(id,Entry{*service,std::move(notice),QDateTime::currentMSecsSinceEpoch()+120000});
    connect(object,&QWebEngineNotification::closed,this,[this,id]{
        QTimer::singleShot(0,this,[this,id]{remove(id,false);});
    });
    object->show();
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
NotificationPresenter::Delivery NotificationPresenter::testDesktop(Service service) {
    if(!listening_||!pdesktop::allowsNotifications(service))return Delivery::Unavailable;
    const auto id=QUuid::createUuid().toString(QUuid::WithoutBraces);
    const QVariantMap payload{{QStringLiteral("title"),QStringLiteral("PDesktop notification test")},
        {QStringLiteral("body"),QStringLiteral("Desktop notification test; no account data.")},
        {QStringLiteral("icon"),iconFor(service)}};
    const auto result=delivery(QStringLiteral("AddNotification"),{id,payload});
    if(result==Delivery::Accepted){
        tests_.emplace(id,service);
        QTimer::singleShot(10000,this,[this,id]{if(tests_.erase(id))call(QStringLiteral("RemoveNotification"),{id});});
    }
    else call(QStringLiteral("RemoveNotification"),{id});
    return result;
}
void NotificationPresenter::clear(Service service){
    for(auto it=tests_.begin();it!=tests_.end();){
        if(it->second==service){const auto id=it++->first;tests_.erase(id);call(QStringLiteral("RemoveNotification"),{id});}
        else ++it;
    }
    for(auto it=entries_.begin();it!=entries_.end();){
        if(it->second.service==service){const auto id=it++->first;remove(id,true);}else ++it;
    }
}
void NotificationPresenter::clearAll(){while(!entries_.empty())remove(entries_.begin()->first,true);while(!tests_.empty()){const auto id=tests_.begin()->first;tests_.erase(id);call(QStringLiteral("RemoveNotification"),{id});}}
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
