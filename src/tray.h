// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include "navigation.h"
#include <QObject>
#include <QSystemTrayIcon>
#include <QMenu>
#include <QTimer>
#include <array>
#include <functional>

class TrayController final : public QObject {
public:
    using Service=pdesktop::Service;
    enum class Action { Show, Hide, Stop, Quit };
    using Handler=std::function<void(Service,Action)>;
    explicit TrayController(Handler handler, std::function<void()> changed);
    ~TrayController() override;
    void start(Service service);
    void stop(Service service);
    bool ready(Service service) const;
    bool invoke(Service service,Action action);
    void refresh();
    void setMailDot(bool value);
    bool mailDot() const {return mailDot_;}
private:
    struct Entry {
        bool started=false;
        bool ready=false;
        QSystemTrayIcon *icon=nullptr;
        QMenu *menu=nullptr;
        QString uniqueName;
        std::array<QAction*,4> actions{};
    };
    static size_t index(Service s){return pdesktop::serviceIndex(s);}
    void create(Service service);
    void destroy(Entry &entry);
    std::array<Entry,pdesktop::services.size()> entries_{};
    Handler handler_;
    std::function<void()> changed_;
    QTimer timer_;
    unsigned counter_=0;
    bool mailDot_=false;
};
