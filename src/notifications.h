// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include "navigation.h"
#include <QObject>
#include <QDBusServiceWatcher>
#include <QWebEngineNotification>
#include <QTimer>
#include <map>
#include <functional>
#include <memory>
#include <optional>

class NotificationPresenter final : public QObject {
    Q_OBJECT
public:
    using Service=pdesktop::Service;
    using Origin=std::function<std::optional<Service>(const QUrl&)>;
    NotificationPresenter(Origin origin,std::function<bool(Service)> active,
                          std::function<void(Service)> activate,std::function<void(Service)> accepted,std::function<void()> invalidated);
    ~NotificationPresenter() override;
    void present(std::unique_ptr<QWebEngineNotification> notice);
    enum class Delivery { Accepted, Denied, Unavailable };
    Delivery testDesktop(Service service);
    void clear(Service service);
    void clearAll();
    size_t count(Service service) const;
private slots:
    void action(const QString &id,const QString &name,const QVariantList &parameters);
private:
    struct Entry {
        Service service;
        std::unique_ptr<QWebEngineNotification> notice;
        qint64 expiry;
    };
    void remove(QString id,bool notifyWeb);
    void expire();
    Origin origin_;
    std::function<bool(Service)> active_;
    std::function<void(Service)> activate_,accepted_;
    std::function<void()> invalidated_;
    std::map<QString,Entry> entries_;
    std::map<QString,Service> tests_;
    QTimer expiry_;
    QDBusServiceWatcher watcher_;
    bool listening_=false;
};
