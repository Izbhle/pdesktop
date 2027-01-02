// SPDX-License-Identifier: GPL-3.0-or-later
#include "navigation.h"
#include "activation.h"
#include "tray.h"
#include "notifications.h"
#include "icons.h"
#include <QSettings>
#include <QPixmap>
#include <QImage>
#include <QDBusInterface>
#include <QDBusConnection>
#include <QDBusMessage>
#include <QDBusReply>
#include <QDBusVariant>
#include <QApplication>
#include <QBuffer>
#include <QDir>
#include <QFile>
#include <QRegularExpression>
#include <QMessageBox>
#include <QMainWindow>
#include <QSignalBlocker>
#include <QCloseEvent>
#include <QList>
#include <QMenuBar>
#include <QMenu>
#include <QPointer>
#include <QMouseEvent>
#include <QWebEngineHistory>
#include <QWebEngineNewWindowRequest>
#include <array>
#include <functional>
#include <memory>
#include <QStandardPaths>
#include <QStringList>
#include <QTimer>
#include <QWebEngineDownloadRequest>
#include <QWebEngineLoadingInfo>
#include <QWebEnginePage>
#include <QWebEnginePermission>
#include <QWebEngineProfile>
#include <QWebEngineSettings>
#include <QWebEngineUrlRequestJob>
#include <QWebEngineUrlScheme>
#include <QWebEngineUrlSchemeHandler>
#include <QWebEngineView>
#include <unistd.h>
#include <signal.h>
#include <sys/stat.h>
#include <cstdio>

namespace {
using pdesktop::Service;
using pdesktop::Route;
const QUrl fixtureUrl = pdesktop::home(Service::Mail, true);
enum class Mode { Normal, FixtureWrite, FixtureRead, FixtureIsolated, FixtureRouter, FixtureTray, FixtureNoTray, FixtureActivate, FixtureNotifications, FixtureNotificationConsent, FixtureLumo, FixtureLumoActivate, MailSmoke, CalendarSmoke, LumoSmoke };

class FixtureHandler final : public QWebEngineUrlSchemeHandler {
public:
    explicit FixtureHandler(bool permissionFixture,QObject *parent):QWebEngineUrlSchemeHandler(parent),permissionFixture_(permissionFixture){}
    void requestStarted(QWebEngineUrlRequestJob *job) override
    {
        const bool wrongOrigin=permissionFixture_ && job->requestUrl()==QUrl(QStringLiteral("pdesktop-fixture://unrecognized/permission-test"));
        if (!wrongOrigin && !pdesktop::allowedFixtureNavigation(job->requestUrl())) {
            job->fail(QWebEngineUrlRequestJob::UrlNotFound);
            return;
        }
        auto *buffer = new QBuffer(job);
        if (wrongOrigin) {
            buffer->setData(R"HTML(<!doctype html><meta charset=utf-8><title>unrecognized fixture</title><script>
                (async()=>{if(!isSecureContext||typeof Notification==='undefined'){parent.postMessage('wrong-origin-api-unavailable','*');return;}
                const permission=await Notification.requestPermission();
                if(permission!=='denied'){parent.postMessage('wrong-origin-not-denied','*');return;}
                let shown=false;try{const n=new Notification('PRIVATE_MARKER_NOT_FOR_NATIVE_WRONG');n.onshow=()=>shown=true;}catch(e){}
                setTimeout(()=>parent.postMessage(shown?'wrong-origin-not-denied':'wrong-origin-denied','*'),350);
                })();
                </script>)HTML");
            buffer->open(QIODevice::ReadOnly);
            job->reply("text/html",buffer);
            return;
        }
        if (job->requestUrl().path() == QStringLiteral("/frame")) {
            buffer->setData("<!doctype html><title>fixture frame</title><p>frame</p>"
                            "<script>parent.postMessage('pdesktop-frame-ready','*')</script>");
            buffer->open(QIODevice::ReadOnly);
            job->reply("text/html", buffer);
            return;
        }
        const bool mail = job->requestUrl().host() == QStringLiteral("local");
        const auto other = mail ? "calendar" : "local";
        buffer->setData(QByteArray("<!doctype html><meta charset=utf-8><title>PDesktop fixture</title>"
                        "<p id=fixture>deterministic local fixture</p>"
                        "<a id=same href='/same'>same</a> "
                        "<a id=cross href='pdesktop-fixture://") + other
                        + "/deep?item=1#anchor'>cross</a> "
                        "<a id=popup target='_blank' href='pdesktop-fixture://" + other
                        + "/popup?item=2#anchor'>popup</a> "
                        "<a id=samePopup target='_blank' href='/same-popup'>same popup</a> "
                        "<a id=lumo href='pdesktop-fixture://lumo/chat?item=3#draft'>Lumo</a> "
                        "<a id=lumoPopup target='_blank' href='pdesktop-fixture://lumo/chat?item=4#draft'>Lumo popup</a> "
                        "<a id=mailLink href='pdesktop-fixture://local/from-lumo?q=1#draft'>Mail</a> "
                        "<a id=calendarPopup target='_blank' href='pdesktop-fixture://calendar/from-lumo?q=2#draft'>Calendar popup</a> "
                        "<input id=draft aria-label='Fixture draft'> "
                        "<a id=unknown href='https://example.invalid/blocked'>unknown</a> "
                        "<a id=unknownPopup target='_blank' href='https://example.invalid/blocked'>unknown popup</a> "
                        "<script>addEventListener('message',e=>{const f=document.querySelector('#frame');"
                        "if(f&&e.source===f.contentWindow&&e.origin==='pdesktop-fixture://" + other
                        + "'&&e.data==='pdesktop-frame-ready')f.dataset.loaded='yes'})</script>"
                        "<iframe id=frame src='pdesktop-fixture://" + other + "/frame'></iframe>");
        buffer->open(QIODevice::ReadOnly);
        if (job->requestUrl().path()==QStringLiteral("/slow")) {
            QTimer::singleShot(1000,job,[job,buffer]{ job->reply("text/html",buffer); });
            return;
        }
        job->reply("text/html", buffer);
    }
private:
    bool permissionFixture_;
};

class RestrictedPage final : public QWebEnginePage {
public:
    using Relay = std::function<void(Service, const QUrl &)>;
    RestrictedPage(QWebEngineProfile *profile, Service service, bool fixture, bool permissionFixture, Relay relay, QObject *parent)
        : QWebEnginePage(profile, parent), service_(service), fixture_(fixture), permissionFixture_(permissionFixture), relay_(std::move(relay))
    {
        connect(this, &QWebEnginePage::newWindowRequested, this,
                [this](QWebEngineNewWindowRequest &request) {
            const auto route = pdesktop::classify(service_, request.requestedUrl(), fixture_, true, request.isUserInitiated());
            // Only explicit user-directed supported cross-service requests are
            // relayed; no account or unknown popup is opened or passed to a browser.
            if (request.isUserInitiated() && pdesktop::routesToService(route))
                relay_(pdesktop::target(route), request.requestedUrl());
            else
                ++rejectedMainFrames_;
        });
    }
    int rejectedMainFrames() const { return rejectedMainFrames_; }
    void requestNativeClose(std::function<void()> rejected) {
        closeRejected_=std::move(rejected);
        triggerAction(QWebEnginePage::RequestClose);
    }
    void clearCloseRequest(){closeRejected_={};}
    void setFixtureConfirm(bool accept){if(fixture_)fixtureConfirm_=accept;}
    int fixtureConfirms() const{return fixtureConfirms_;}
protected:
    bool acceptNavigationRequest(const QUrl &url, NavigationType kind, bool mainFrame) override
    {
        if(permissionFixture_ && !mainFrame && url==QUrl(QStringLiteral("pdesktop-fixture://unrecognized/permission-test")))return true;
        const auto route = pdesktop::classify(service_, url, fixture_, mainFrame, kind == NavigationTypeLinkClicked);
        if (route == Route::Stay)
            return true;
        if (mainFrame) {
            ++rejectedMainFrames_;
            if (pdesktop::routesToService(route))
                relay_(pdesktop::target(route), url);
        }
        return false;
    }
    QWebEnginePage *createWindow(WebWindowType) override { return nullptr; }
    bool javaScriptConfirm(const QUrl &origin,const QString &message) override {
        const bool accepted=fixture_&&fixtureConfirm_.has_value()
            ? (++fixtureConfirms_,*fixtureConfirm_)
            : QWebEnginePage::javaScriptConfirm(origin,message);
        if(!accepted && closeRejected_) {
            auto callback=std::move(closeRejected_);
            callback();
        }
        return accepted;
    }
    void javaScriptConsoleMessage(JavaScriptConsoleMessageLevel, const QString &, int,
                                  const QString &) override {}
private:
    Service service_;
    bool fixture_;
    bool permissionFixture_;
    Relay relay_;
    int rejectedMainFrames_ = 0;
    int fixtureConfirms_=0;
    std::optional<bool> fixtureConfirm_;
    std::function<void()> closeRejected_;
};

class ServiceWindow final : public QMainWindow {
public:
    explicit ServiceWindow(std::function<bool()> closeRequested)
        : closeRequested_(std::move(closeRequested)) {}
protected:
    void closeEvent(QCloseEvent *event) override {
        if (!closeRequested_()) { event->ignore(); return; }
        QMainWindow::closeEvent(event);
    }
private:
    std::function<bool()> closeRequested_;
};

class ServiceManager final : public QObject {
public:
    ServiceManager(QWebEngineProfile &profile, bool fixture, bool smoke, bool singleSmoke, bool trayEnabled, bool notificationEnabled, QApplication &app)
        : profile_(profile), fixture_(fixture), smoke_(smoke), singleSmoke_(singleSmoke), app_(app), consentSettings_(profile.persistentStoragePath()+QStringLiteral("/../notification-consent.ini"),QSettings::IniFormat)
    {
        if(trayEnabled) tray_=std::make_unique<TrayController>(
            [this](Service service,TrayController::Action action) {
                switch(action) {
                case TrayController::Action::Show: open(service); break;
                case TrayController::Action::Hide: hide(service); break;
                case TrayController::Action::Stop: stop(service); break;
                case TrayController::Action::Quit: quit(); break;
                }
            }, [this]{ensureReachable();});
        if(notificationEnabled) {
            presenter_=std::make_unique<NotificationPresenter>(
                [this](const QUrl &origin){return pdesktop::supportedOrigin(origin,fixture_);},
                [this](Service service){return notificationActive(service);},
                [this](Service service){if(notificationActive(service))open(service);},
                [this](Service service){if(service==Service::Mail&&tray_)tray_->setMailDot(true);},
                []{/* Native portal loss does not erase an independent genuine web-event marker. */});
            profile_.setNotificationPresenter([this](std::unique_ptr<QWebEngineNotification> notice){
                presenter_->present(std::move(notice));
            });
        } else {
            profile_.setNotificationPresenter([](std::unique_ptr<QWebEngineNotification> notice){if(notice)notice->close();});
        }
    }
    ~ServiceManager() override {
        profile_.setNotificationPresenter([](std::unique_ptr<QWebEngineNotification> notice){if(notice)notice->close();});
        presenter_.reset();
        tray_.reset();
        for (auto &window : windows_) delete window.data();
        for (auto &window : closing_) delete window.data();
    }
    QMainWindow *window(Service service) const { return windows_[index(service)]; }
    QWebEngineView *view(Service service) const {
        auto *w = window(service);
        return w ? qobject_cast<QWebEngineView *>(w->centralWidget()) : nullptr;
    }
    RestrictedPage *page(Service service) const {
        auto *v = view(service);
        return v ? static_cast<RestrictedPage *>(v->page()) : nullptr;
    }
    int count() const {int n=0;for(auto service:pdesktop::services)if(window(service))++n;return n;}
    bool notificationActive(Service service) const {
        auto *p=page(service);
        return pdesktop::allowsNotifications(service) && presenter_ && p && p->renderProcessPid()>0 && consent_[index(service)]
            && pdesktop::supportedOrigin(p->url(),fixture_)==service;
    }
    bool mailDot() const { return tray_&&tray_->mailDot(); }
    bool invokeDesktopTest(Service service){if(!fixture_||!window(service))return false;for(auto *m:window(service)->menuBar()->actions())if(m->menu())for(auto *a:m->menu()->actions())if(a->text()==QStringLiteral("Test desktop notification")){a->trigger();return true;}return false;}
    size_t noticeCount(Service service) const { return presenter_?presenter_->count(service):0; }
    bool invokeConsent(Service service,bool enabled) {
        auto *action=consentActions_[index(service)].data();
        if(!action)return false;
        if(action->isChecked()!=enabled)action->trigger();
        return action->isChecked()==enabled;
    }
    QString consentKey(Service service) const {
        return QStringLiteral("notification/%1").arg(QString::fromLatin1(pdesktop::definition(service).label));
    }
    bool savedConsent(Service service) const {
        return pdesktop::allowsNotifications(service) && consentSettings_.status()==QSettings::NoError && consentSettings_.isWritable()
            && consentSettings_.value(consentKey(service)).toString()==pdesktop::home(service,fixture_).toString();
    }
    void applyConsent(Service service,bool enabled) {
        if(!pdesktop::allowsNotifications(service))return;
        auto permission=profile_.queryPermission(pdesktop::home(service,fixture_),QWebEnginePermission::PermissionType::Notifications);
        enabled=enabled&&presenter_&&permission.isValid();
        if(enabled) permission.grant(); else permission.deny();
        consent_[index(service)]=enabled;
        if(auto *action=consentActions_[index(service)].data()) {
            const QSignalBlocker blocker(action);
            const bool saved=savedConsent(service);
            action->setChecked(saved);
            action->setText(QStringLiteral("Allow private %1 notifications%2").arg(QString::fromLatin1(pdesktop::definition(service).label),saved&&!enabled?QStringLiteral(" (saved; temporarily suspended)"):QString()));
        }
        if(!enabled) {
            if(presenter_)presenter_->clear(service);
            if(service==Service::Mail&&tray_)tray_->setMailDot(false);
        }
    }
    void consent(Service service,bool enabled) {
        if(!pdesktop::allowsNotifications(service))return;
        auto *w=window(service);
        if(enabled && (!presenter_||!w||!w->isVisible()||!page(service)
            || page(service)->renderProcessPid()<=0 || pdesktop::supportedOrigin(page(service)->url(),fixture_)!=service)) {
            applyConsent(service,false);
            return;
        }
        if(enabled) consentSettings_.setValue(consentKey(service),pdesktop::home(service,fixture_).toString());
        else consentSettings_.remove(consentKey(service));
        consentSettings_.sync();
        if(consentSettings_.status()!=QSettings::NoError) {
            // Fail closed now. If the dedicated preference cannot be
            // saved, remove it rather than silently retain an old grant.
            consentSettings_.clear();
            consentSettings_.sync();
            const auto file=consentSettings_.fileName();
            const bool removed=!QFile::exists(file)||QFile::remove(file);
            for(auto target:{Service::Mail,Service::Calendar}) applyConsent(target,false);
            std::fputs("Could not save notification preference; active grants disabled.\n",stderr);
            QMessageBox::warning(w,QStringLiteral("Notification preference not saved"),
                removed?QStringLiteral("Notification preferences could not be saved. Both services are disabled; the dedicated saved preferences were cleared.")
                        :QStringLiteral("Notification preferences could not be saved. Both services are disabled for this session, but the previous saved preference could not be removed. Do not assume revocation will persist after restarting PDesktop."));
            return;
        }
        applyConsent(service,enabled);
    }
    void expectFixtureRendererLoss(Service service) {if(fixture_&&presenter_)expectedLoss_[index(service)]=true;}
    bool observedFixtureRendererLoss(Service service) const{return observedLoss_[index(service)];}
    bool trayReady(Service service) const { return tray_ && tray_->ready(service); }
    bool invokeTray(Service service,TrayController::Action action) { return tray_ && tray_->invoke(service,action); }
    void restore() {
        ++activations_;
        if(count()==0) { open(Service::Mail); return; }
        for(auto service:pdesktop::services) if(window(service)) open(service);
    }
    int activations() const { return activations_; }
    void hide(Service service) {
        if(auto *p=page(service);pdesktop::hasTray(service) && p && trayReady(service)) {
            p->setLifecycleState(QWebEnginePage::LifecycleState::Active);
            window(service)->hide();
        }
    }
    void ensureReachable() {
        for(auto service:pdesktop::services)
            if(window(service) && !window(service)->isVisible() && !trayReady(service)) open(service);
    }
    void stop(Service service) {
        if(auto *w=window(service)) {
            stopping_[index(service)]=true;
            w->close();
            stopping_[index(service)]=false;
        }
    }
    void quit() {
        if(page(Service::Lumo)&&page(Service::Lumo)->renderProcessPid()>0&&!lumoCloseApproved_) {
            requestLumoClose(true);
            return;
        }
        quitting_=true;
        for(auto service:pdesktop::services) stop(service);
        app_.exit(0);
    }
    RestrictedPage *open(Service service, const QUrl &url = {})
    {
        auto &slot = windows_[index(service)];
        if (slot) {
            if(service==Service::Mail&&tray_)tray_->setMailDot(false);
            slot->showNormal();
            slot->raise();
            slot->activateWindow();
            auto *p = page(service);
            if (!url.isEmpty()) schedule(service,p,url);
            return p;
        }
        auto *window = new ServiceWindow([this,service] {
            if (singleSmoke_) {
                app_.exit(11);
                return false; // orderly test teardown before deleting page
            }
            if(service==Service::Lumo && !lumoCloseApproved_ && page(service) && page(service)->renderProcessPid()>0) {
                requestLumoClose(false);
                return false;
            }
            if(tray_ && !stopping_[index(service)] && !quitting_ && trayReady(service)) {
                hide(service);
                return false;
            }
            if(presenter_&&pdesktop::allowsNotifications(service))applyConsent(service,false);
            consentActions_[index(service)].clear();
            if(tray_) tray_->stop(service);
            auto &current = windows_[index(service)];
            if (current) {
                closing_.removeIf([](const auto &w) { return w.isNull(); });
                closing_.append(current);
                current.clear();
                ++epochs_[index(service)];
            }
            if(tray_ && !quitting_) {
                ensureReachable();
                if(count()==0) app_.exit(0);
            }
            return true;
        });
        slot = window;
        window->setAttribute(Qt::WA_DeleteOnClose);
        const auto label = QString::fromLatin1(pdesktop::definition(service).label);
        window->setWindowTitle(QStringLiteral("PDesktop %1 (development)").arg(label));
        window->setWindowIcon(pdesktop::serviceIcon(service));
        auto *v = new QWebEngineView(window);
        auto *p = new RestrictedPage(&profile_, service, fixture_,fixture_&&presenter_,
            [this, service](Service target, const QUrl &destination) {
                if (singleSmoke_) return; // each genuine smoke validates exactly one service
                QPointer<RestrictedPage> originating = page(service);
                QTimer::singleShot(0, this, [this, originating, service, target, destination] {
                    if (originating && page(service)==originating) open(target, destination);
                });
            }, v);
        v->setPage(p);
        v->setContextMenuPolicy(Qt::NoContextMenu);
        window->setCentralWidget(v);
        if (!singleSmoke_) {
            auto *menu = window->menuBar()->addMenu(QStringLiteral("Services"));
            for (auto target : pdesktop::services) {
                auto *action = menu->addAction(QString::fromLatin1(pdesktop::definition(target).label));
                connect(action, &QAction::triggered, this, [this, target] { open(target); });
            }
            if(presenter_&&pdesktop::allowsNotifications(service)) {
                menu->addSeparator();
                auto *action=menu->addAction(QStringLiteral("Allow private %1 notifications").arg(label));
                action->setCheckable(true);action->setChecked(false);
                consentActions_[index(service)]=action;
                connect(action,&QAction::toggled,this,[this,service](bool enabled){consent(service,enabled);});
                auto *testAction=menu->addAction(QStringLiteral("Test desktop notification"));
                connect(testAction,&QAction::triggered,this,[this,service]{
                    const auto result=presenter_->testDesktop(service);
                    if(result!=NotificationPresenter::Delivery::Accepted)
                        QMessageBox::information(this->window(service),QStringLiteral("Desktop notifications"),result==NotificationPresenter::Delivery::Denied
                            ?QStringLiteral("The desktop has denied notifications for PDesktop. Desktop permission and website permission are separate. PDesktop cannot change desktop permission.")
                            :QStringLiteral("The desktop notification portal is unavailable. No native notification was accepted."));
                });
            }
            if(tray_) {
                menu->addSeparator();
                if(pdesktop::hasTray(service)) {
                    auto *hideAction=menu->addAction(QStringLiteral("Hide this service"));
                    connect(hideAction,&QAction::triggered,this,[this,service]{hide(service);});
                }
                auto *stopAction=menu->addAction(QStringLiteral("Stop this service"));
                connect(stopAction,&QAction::triggered,this,[this,service]{QTimer::singleShot(0,this,[this,service]{stop(service);});});
                auto *quitAction=menu->addAction(QStringLiteral("Quit suite"));
                connect(quitAction,&QAction::triggered,this,[this]{QTimer::singleShot(0,this,[this]{quit();});});
            }
        }
        if(service==Service::Lumo)connect(p,&QWebEnginePage::windowCloseRequested,p,[this,p] {
            if(page(Service::Lumo)!=p||!lumoClosePending_)return;
            const bool quitAfter=lumoQuitAfter_;
            lumoClosePending_=false;lumoQuitAfter_=false;
            p->clearCloseRequest();
            lumoCloseApproved_=true;
            if(quitAfter)quit();else stop(Service::Lumo);
            lumoCloseApproved_=false;
        });
        connect(p, &QWebEnginePage::permissionRequested, p,
                [this,service,p](QWebEnginePermission permission) {
            const bool exact=permission.permissionType()==QWebEnginePermission::PermissionType::Notifications
                && pdesktop::supportedOrigin(permission.origin(),fixture_)==service
                && page(service)==p && this->window(service) && this->window(service)->isVisible()
                && notificationActive(service);
            if(exact) permission.grant(); else permission.deny();
        });
        connect(p,&QWebEnginePage::urlChanged,p,[this,service,p](const QUrl &url){
            if(!presenter_||page(service)!=p||!pdesktop::allowsNotifications(service))return;
            if(pdesktop::supportedOrigin(url,fixture_)!=service) applyConsent(service,false);
            else if(savedConsent(service)) applyConsent(service,true);
        });
        connect(p, &QWebEnginePage::renderProcessTerminated, this,
                [this,service,p](QWebEnginePage::RenderProcessTerminationStatus, int) {
            if(page(service)!=p)return;
            if(presenter_&&pdesktop::allowsNotifications(service))applyConsent(service,false);
            if(service==Service::Lumo){lumoClosePending_=false;lumoQuitAfter_=false;p->clearCloseRequest();}
            if(fixture_&&presenter_&&expectedLoss_[index(service)]) {
                expectedLoss_[index(service)]=false;
                observedLoss_[index(service)]=true;
                return;
            }
            if (smoke_) app_.exit(3);
            else QMessageBox::critical(nullptr, QStringLiteral("PDesktop"),
                                       QStringLiteral("Web renderer stopped. Reopen the service to retry."));
        });
        window->resize(1050, 750);
        window->show();
        if(tray_&&pdesktop::hasTray(service)) tray_->start(service);
        if(presenter_&&pdesktop::allowsNotifications(service)) applyConsent(service,savedConsent(service));
        schedule(service,p,url.isEmpty() ? pdesktop::home(service, fixture_) : url);
        return p;
    }
private:
    void requestLumoClose(bool suite) {
        auto *p=page(Service::Lumo);
        if(!p||lumoClosePending_)return;
        lumoClosePending_=true;lumoQuitAfter_=suite;
        // Queue the browser request out of the native close event; the actual
        // beforeunload dialog is handled by Qt, not by inspecting inputs.
        QPointer<RestrictedPage> guard(p);
        QTimer::singleShot(0,this,[this,guard]{
            if(!guard||page(Service::Lumo)!=guard||!lumoClosePending_)return;
            guard->requestNativeClose([this]{lumoClosePending_=false;lumoQuitAfter_=false;});
        });
    }
    void schedule(Service service, RestrictedPage *page, const QUrl &destination) {
        const auto epoch = ++epochs_[index(service)];
        QTimer::singleShot(0, page, [this,service,page,destination,epoch] {
            if (epochs_[index(service)]==epoch && this->page(service)==page
                && (page->url()!=destination || (page->isLoading() && page->requestedUrl()!=destination)))
                page->load(destination);
        });
    }
    static size_t index(Service service) {return pdesktop::serviceIndex(service);}
    QWebEngineProfile &profile_;
    bool fixture_;
    bool smoke_;
    bool singleSmoke_;
    QApplication &app_;
    QSettings consentSettings_;
    std::array<QPointer<QMainWindow>,pdesktop::services.size()> windows_{};
    std::array<unsigned long long,pdesktop::services.size()> epochs_{};
    QList<QPointer<QMainWindow>> closing_;
    std::unique_ptr<TrayController> tray_;
    std::unique_ptr<NotificationPresenter> presenter_;
    std::array<bool,pdesktop::services.size()> consent_{};
    std::array<bool,pdesktop::services.size()> expectedLoss_{},observedLoss_{};
    std::array<QPointer<QAction>,pdesktop::services.size()> consentActions_{};
    std::array<bool,pdesktop::services.size()> stopping_{};
    bool quitting_=false;
    bool lumoClosePending_=false,lumoQuitAfter_=false,lumoCloseApproved_=false;
    int activations_=0;
};

// Require per-renderer corroboration, not merely the parent Flatpak's seccomp flag.
// This reads local process metadata only; no URLs, credentials or profile data.
bool rendererSandboxed(const QWebEnginePage *page)
{
    // Qt's typed renderer API supplies the PID for this particular page. A
    // Chromium zygote child can inherit/rewrite argv, so command-line flags
    // are not reliable renderer identity. Bind the typed PID to the kernel
    // process record, then re-read the page PID to reject a renderer switch.
    const auto pid = page->renderProcessPid();
    if (pid <= 0) {
        std::fputs("Renderer sandbox evidence: no renderer PID.\n", stderr);
        return false;
    }
    const QString proc = QStringLiteral("/proc/%1/").arg(pid);
    QFile status(proc + QStringLiteral("status"));
    const bool statusReadable = status.open(QIODevice::ReadOnly);
    const QByteArray fields = statusReadable ? status.readAll() : QByteArray();
    QFile browser(QStringLiteral("/proc/self/status"));
    const bool browserReadable = browser.open(QIODevice::ReadOnly);
    const auto pids = [](const QByteArray &data) {
        const auto match = QRegularExpression(QStringLiteral("^NSpid:\\s+([^\\n]+)$"),
            QRegularExpression::MultilineOption).match(QString::fromLatin1(data));
        return match.hasMatch() ? match.captured(1).simplified().split(QLatin1Char(' ')) : QStringList();
    };
    const auto browserPids = pids(browserReadable ? browser.readAll() : QByteArray());
    const auto rendererPids = pids(fields);
    const bool pidBound = !rendererPids.isEmpty() && rendererPids.first().toLongLong() == pid
        && fields.contains("\nPid:\t" + QByteArray::number(pid) + "\n")
        && page->renderProcessPid() == pid;
    const bool seccomp = fields.contains("Seccomp:\t2\n");
    const bool noNewPrivs = fields.contains("NoNewPrivs:\t1\n");
    std::fprintf(stderr,
                 "Renderer sandbox evidence: page-pid=%lld bound=%d seccomp=%d no-new-privs=%d browser-depth=%lld renderer-depth=%lld\n",
                 static_cast<long long>(pid), pidBound, seccomp, noNewPrivs,
                 static_cast<long long>(browserPids.size()), static_cast<long long>(rendererPids.size()));
    return pidBound && seccomp && noNewPrivs && !browserPids.isEmpty()
        && rendererPids.size() > browserPids.size();
}

// Real entry-point exercise: every transition waits for its expected URL and
// probes the actual rendered DOM. No network or genuine-service content.
class RouterFixture final : public QObject {
public:
    RouterFixture(ServiceManager &manager, QApplication &app, const QString &nonce)
        : manager_(manager), app_(app), nonce_(nonce) {
        timer_.setInterval(200);
        connect(&timer_, &QTimer::timeout, this, [this] { tick(); });
        timer_.start();
        QTimer::singleShot(90000, this, [this] { fail(); });
    }
private:
    static QUrl url(Service service, const QString &path) {
        return QUrl(QStringLiteral("pdesktop-fixture://%1%2")
                    .arg(QString::fromLatin1(pdesktop::definition(service).fixtureHost), path));
    }
    void fail() {
        std::fprintf(stderr, "Router fixture failed at stage %d.\n", stage_);
        app_.exit(10);
    }
    void advance() {
        ++stage_;
        busy_ = false;
    }
    void probe(Service service, const QUrl &expected, const QString &script,
               std::function<void()> passed) {
        auto *page = manager_.page(service);
        if (!page || page->url() != expected || page->isLoading())
            return;
        if (!rendererSandboxed(page)) { fail(); return; }
        const auto pid = page->renderProcessPid();
        busy_ = true;
        QPointer<RouterFixture> self(this);
        QPointer<RestrictedPage> guard(page);
        page->runJavaScript(script, [self, guard, pid, passed = std::move(passed)](const QVariant &result) {
            if (!self || !guard) return;
            if (guard->renderProcessPid() != pid || !rendererSandboxed(guard)) { self->fail(); return; }
            if (!result.toBool()) { self->busy_ = false; return; }
            passed();
        });
    }
    void click(Service service, const QString &id) {
        auto *view = manager_.view(service);
        auto *page = manager_.page(service);
        // Actual native mouse events for target-blank user initiation. The
        // fixture reports only the deterministic link coordinates.
        QPointer<RouterFixture> self(this);
        QPointer<QWebEngineView> guard(view);
        page->runJavaScript(QStringLiteral("(()=>{const r=document.getElementById('%1').getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()").arg(id),
            [self, guard](const QVariant &result) {
                if (!self || !guard) return;
                const auto point = result.toList();
                auto *widget = guard->focusProxy();
                if (point.size() != 2 || !widget) { self->fail(); return; }
                const QPointF global = guard->mapToGlobal(QPoint(point[0].toInt(), point[1].toInt()));
                const QPointF local = widget->mapFromGlobal(global.toPoint());
                QMouseEvent press(QEvent::MouseButtonPress, local, global, Qt::LeftButton, Qt::LeftButton, Qt::NoModifier);
                QMouseEvent release(QEvent::MouseButtonRelease, local, global, Qt::LeftButton, Qt::NoButton, Qt::NoModifier);
                QApplication::sendEvent(widget, &press);
                QApplication::sendEvent(widget, &release);
                self->advance();
            });
    }
    void tick() {
        if (busy_) return;
        const auto mail = Service::Mail, calendar = Service::Calendar;
        const auto deep = QStringLiteral("/deep?item=1#anchor");
        const auto popup = QStringLiteral("/popup?item=2#anchor");
        const auto root = QStringLiteral("/index");
        const auto same = QStringLiteral("/same");
        const auto marker = QStringLiteral("document.querySelector('#fixture') !== null && document.body.dataset.marker === 'retained'");
        const auto mark = QStringLiteral("document.querySelector('#fixture') !== null && (document.body.dataset.marker='retained',true)");
        switch (stage_) {
        case 0:
            probe(mail, url(mail, root), QStringLiteral("document.querySelector('#frame')?.dataset.loaded==='yes' && document.readyState==='complete' && localStorage.getItem('pdesktop-test') === '%1'").arg(nonce_), [this, mail] {
                if (manager_.count() != 1) { fail(); return; }
                mailWindow_ = manager_.window(mail);
                click(mail, QStringLiteral("same"));
            });
            break;
        case 1:
            probe(mail, url(mail, same), mark, [this, mail] {
                mailHistory_ = manager_.page(mail)->history()->count();
                click(mail, QStringLiteral("cross"));
            });
            break;
        case 2:
            probe(calendar, url(calendar, deep), QStringLiteral("localStorage.getItem('pdesktop-test') !== '%1' && (document.body.dataset.marker='retained',true)").arg(nonce_), [this, calendar] {
                if (manager_.count()!=2) { fail(); return; }
                calendarWindow_ = manager_.window(calendar);
                calendarHistory_ = manager_.page(calendar)->history()->count();
                advance();
            });
            break;
        case 3:
            probe(mail, url(mail, same), marker, [this, mail, calendar] {
                if (manager_.window(mail)!=mailWindow_ || manager_.page(mail)->history()->count()!=mailHistory_) { fail(); return; }
                click(calendar, QStringLiteral("cross"));
            });
            break;
        case 4:
            probe(mail, url(mail, deep), mark, [this, mail] {
                if (manager_.count()!=2 || manager_.window(mail)!=mailWindow_) { fail(); return; }
                mailHistory_ = manager_.page(mail)->history()->count();
                advance();
            });
            break;
        case 5:
            probe(calendar, url(calendar, deep), marker, [this, mail, calendar] {
                if (manager_.window(calendar)!=calendarWindow_ || manager_.page(calendar)->history()->count()!=calendarHistory_) { fail(); return; }
                click(mail, QStringLiteral("popup"));
            });
            break;
        case 6:
            probe(calendar, url(calendar, popup), mark, [this, calendar] {
                if (manager_.count()!=2 || manager_.window(calendar)!=calendarWindow_) { fail(); return; }
                advance();
            });
            break;
        case 7:
            probe(mail, url(mail, deep), marker, [this, mail, calendar] {
                if (manager_.page(mail)->history()->count()!=mailHistory_) { fail(); return; }
                calendarHistory_ = manager_.page(calendar)->history()->count();
                click(calendar, QStringLiteral("popup"));
            });
            break;
        case 8:
            probe(mail, url(mail, popup), mark, [this, mail] {
                if (manager_.count()!=2 || manager_.window(mail)!=mailWindow_) { fail(); return; }
                mailHistory_ = manager_.page(mail)->history()->count();
                advance();
            });
            break;
        case 9:
            probe(calendar, url(calendar, popup), marker, [this, mail, calendar] {
                if (manager_.window(calendar)!=calendarWindow_ || manager_.page(calendar)->history()->count()!=calendarHistory_) { fail(); return; }
                rejected_ = manager_.page(mail)->rejectedMainFrames();
                click(mail, QStringLiteral("samePopup"));
            });
            break;
        case 10:
            if (manager_.page(mail)->rejectedMainFrames() <= rejected_) return;
            probe(mail, url(mail, popup), marker, [this, mail] {
                if (manager_.count()!=2 || manager_.page(mail)->history()->count()!=mailHistory_) { fail(); return; }
                advance();
            });
            break;
        case 11:
            probe(mail, url(mail, popup), marker, [this, mail] {
                if (manager_.page(mail)->history()->count()!=mailHistory_) { fail(); return; }
                rejected_ = manager_.page(mail)->rejectedMainFrames();
                click(mail, QStringLiteral("unknown"));
            });
            break;
        case 12:
            if (manager_.page(mail)->rejectedMainFrames() <= rejected_) return;
            probe(mail, url(mail, popup), marker, [this, mail] {
                rejected_ = manager_.page(mail)->rejectedMainFrames();
                click(mail, QStringLiteral("unknownPopup"));
            });
            break;
        case 13:
            if (manager_.page(mail)->rejectedMainFrames() <= rejected_) return;
            probe(mail, url(mail, popup), marker, [this, mail] {
                if (manager_.count()!=2 || manager_.page(mail)->history()->count()!=mailHistory_) { fail(); return; }
                rejected_ = manager_.page(mail)->rejectedMainFrames();
                manager_.page(mail)->load(QUrl(QStringLiteral("pdesktop-fixture://local.evil/index")));
                advance();
            });
            break;
        case 14:
            if (manager_.page(mail)->rejectedMainFrames() <= rejected_) return;
            probe(mail, url(mail, popup), marker, [this, mail] {
                if (manager_.count()!=2 || manager_.page(mail)->history()->count()!=mailHistory_) { fail(); return; }
                manager_.window(mail)->close();
                advance();
            });
            break;
        case 15:
            if (manager_.window(mail)) return;
            probe(calendar, url(calendar, popup), marker, [this, mail] {
                if (manager_.count()!=1) { fail(); return; }
                manager_.open(mail, url(mail,QStringLiteral("/first")));
                manager_.open(mail, url(mail,QStringLiteral("/latest?q=2#new")));
                advance();
            });
            break;
        case 16:
            probe(mail, url(mail,QStringLiteral("/latest?q=2#new")), QStringLiteral("document.querySelector('#fixture') !== null"), [this,mail] {
                manager_.open(mail,url(mail,QStringLiteral("/slow")));
                advance();
            });
            break;
        case 17:
            if (!manager_.page(mail)->isLoading() || manager_.page(mail)->requestedUrl()!=url(mail,QStringLiteral("/slow"))) return;
            manager_.open(mail,url(mail,QStringLiteral("/latest?q=2#new")));
            busy_ = true;
            QTimer::singleShot(1300,this,[this]{advance();});
            break;
        case 18:
            probe(mail, url(mail, QStringLiteral("/latest?q=2#new")), QStringLiteral("document.querySelector('#fixture') !== null"), [this, calendar] {
                if (manager_.count()!=2) { fail(); return; }
                manager_.window(calendar)->close();
                advance();
            });
            break;
        case 19:
            if (manager_.window(calendar)) return;
            probe(mail, url(mail, QStringLiteral("/latest?q=2#new")), QStringLiteral("document.querySelector('#fixture') !== null"), [this, mail] {
                if (manager_.count()!=1) { fail(); return; }
                manager_.window(mail)->close();
                advance();
            });
            break;
        case 20:
            if (manager_.count()!=0) return;
            std::puts("Router fixture passed: same and dual-direction targets, bidirectional popup reuse, same-service popup block, source DOM/history, blocked unknown navigation, loaded subframe isolation, latest queued/in-flight target and independent closure.");
            app_.exit(0);
            break;
        }
    }
    ServiceManager &manager_;
    QApplication &app_;
    QString nonce_;
    QTimer timer_;
    int stage_=0, mailHistory_=0, calendarHistory_=0, rejected_=0;
    bool busy_=false;
    QPointer<QMainWindow> mailWindow_, calendarWindow_;
};

class TrayFixture final : public QObject {
public:
    TrayFixture(ServiceManager &manager,QApplication &app,bool expectTray)
        :manager_(manager),app_(app),expectTray_(expectTray) {
        manager_.open(Service::Calendar);
        timer_.setInterval(200);
        connect(&timer_,&QTimer::timeout,this,[this]{tick();});
        timer_.start();
        QTimer::singleShot(10000,this,[this]{if(stage_<4)std::fprintf(stderr,"Tray fixture startup stage=%d mail-ready=%d calendar-ready=%d busy=%d.\n",stage_,manager_.trayReady(Service::Mail),manager_.trayReady(Service::Calendar),busy_);});
        QTimer::singleShot(90000,this,[this]{fail();});
    }
private:
    void fail(){std::fprintf(stderr,"Tray fixture failed stage %d.\n",stage_);app_.exit(13);}
    void advance(){++stage_;busy_=false;}
    void probe(Service service,bool mark,std::function<void()> passed) {
        auto *page=manager_.page(service);
        if(!page || page->isLoading() || page->url()!=pdesktop::home(service,true)) return;
        if(!rendererSandboxed(page)){fail();return;}
        const auto pid=page->renderProcessPid();
        busy_=true;
        QPointer<TrayFixture> self(this);
        QPointer<RestrictedPage> guard(page);
        page->runJavaScript(mark?QStringLiteral("document.querySelector('#fixture')&&(document.body.dataset.tray='retained',true)")
                               :QStringLiteral("document.querySelector('#fixture')&&document.body.dataset.tray==='retained'"),
            [self,guard,pid,passed=std::move(passed)](const QVariant &result){
                if(!self||!guard)return;
                if(guard->renderProcessPid()!=pid||!rendererSandboxed(guard)){self->fail();return;}
                if(!result.toBool()){self->busy_=false;return;}
                passed();
            });
    }
    bool retained(Service service) {
        auto *p=manager_.page(service);
        const auto index=service==Service::Mail?0:1;
        return p && p==pages_[index] && p->renderProcessPid()==pids_[index]
            && p->history()->count()==histories_[index]
            && p->lifecycleState()==QWebEnginePage::LifecycleState::Active;
    }
    bool action(Service s,TrayController::Action a) {
        if(!manager_.invokeTray(s,a)){fail();return false;}return true;
    }
    void tick(){
        if(busy_)return;
        const auto mail=Service::Mail,calendar=Service::Calendar;
        auto visible=[this](Service s){return manager_.window(s)&&manager_.window(s)->isVisible();};
        if(!expectTray_) {
            switch(stage_){
            case 0:
                probe(mail,true,[this,mail,calendar]{
                    if(manager_.trayReady(mail)||manager_.trayReady(calendar)){fail();return;}
                    manager_.hide(mail);
                    if(!manager_.window(mail)->isVisible()){fail();return;}
                    manager_.window(mail)->close();advance();
                });break;
            case 1:
                if(manager_.window(mail))return;
                probe(calendar,true,[this,calendar]{
                    if(manager_.count()!=1||!manager_.window(calendar)->isVisible()){fail();return;}
                    std::puts("No-tray fixture passed: hide refused, ordinary close stopped one, remaining window reachable, explicit quit.");
                    manager_.quit();
                });break;
            }return;
        }
        switch(stage_) {
        case 0:
            if(!manager_.trayReady(mail)||!manager_.trayReady(calendar))return;
            {
                QDBusInterface watcher(QStringLiteral("org.kde.StatusNotifierWatcher"),QStringLiteral("/StatusNotifierWatcher"),
                                       QStringLiteral("org.kde.StatusNotifierWatcher"));
                watcher.setTimeout(1000);
                QDBusReply<bool> verified=watcher.call(QStringLiteral("FixtureVerified"));
                if(!verified.isValid()||!verified.value())return;
            }
            probe(mail,true,[this,mail]{
                pages_[0]=manager_.page(mail);pids_[0]=pages_[0]->renderProcessPid();
                histories_[0]=pages_[0]->history()->count();advance();
            });break;
        case 1:
            probe(calendar,true,[this,calendar,mail]{
                pages_[1]=manager_.page(calendar);pids_[1]=pages_[1]->renderProcessPid();
                histories_[1]=pages_[1]->history()->count();
                manager_.window(mail)->close();
                if(action(calendar,TrayController::Action::Hide))advance();
            });break;
        case 2:
            if(visible(mail)||visible(calendar))return;
            probe(mail,false,[this,mail,calendar]{
                if(!retained(mail)||!retained(calendar)){fail();return;}advance();
            });break;
        case 3:
            probe(calendar,false,[this,mail,calendar]{
                if(!retained(mail)||!retained(calendar)){fail();return;}
                std::puts("Tray fixture hidden both; awaiting second activation.");std::fflush(stdout);
                advance();
            });break;
        case 4:
            if(manager_.activations()!=1||!visible(mail)||!visible(calendar))return;
            if(!retained(mail)||!retained(calendar)){fail();return;}
            if(action(mail,TrayController::Action::Hide)&&action(calendar,TrayController::Action::Hide))advance();
            break;
        case 5:
            if(visible(mail)||visible(calendar))return;
            {
                QDBusInterface watcher(QStringLiteral("org.kde.StatusNotifierWatcher"),QStringLiteral("/StatusNotifierWatcher"),
                                       QStringLiteral("org.kde.StatusNotifierWatcher"));
                watcher.setTimeout(1000);
                QDBusReply<bool> result=watcher.call(QStringLiteral("FixtureCycle"));
                if(!result.isValid()||!result.value()){fail();return;}
                advance();
            }break;
        case 6:
            if(manager_.trayReady(mail)||manager_.trayReady(calendar)||!visible(mail)||!visible(calendar))return;
            if(!retained(mail)||!retained(calendar)){fail();return;}
            advance();break;
        case 7:
            if(!manager_.trayReady(mail)||!manager_.trayReady(calendar))return;
            if(action(mail,TrayController::Action::Hide))advance();
            break;
        case 8:
            if(visible(mail))return;
            if(action(mail,TrayController::Action::Show))advance();
            break;
        case 9:
            if(!visible(mail))return;
            probe(mail,false,[this,mail,calendar]{
                if(!retained(mail)||!retained(calendar)){fail();return;}
                if(action(mail,TrayController::Action::Stop))advance();
            });break;
        case 10:
            if(manager_.window(mail)||manager_.trayReady(mail))return;
            probe(calendar,false,[this,calendar,mail]{
                if(!retained(calendar)||manager_.count()!=1){fail();return;}
                manager_.open(mail);advance();
            });break;
        case 11:
            if(!manager_.trayReady(mail)||!manager_.trayReady(calendar))return;
            if(!manager_.page(mail)||manager_.page(mail)==pages_[0]||manager_.page(mail)->isLoading())return;
            {
                auto *p=manager_.page(mail);
                if(!rendererSandboxed(p)){fail();return;}
                busy_=true;QPointer<TrayFixture> self(this);QPointer<RestrictedPage> guard(p);
                p->runJavaScript(QStringLiteral("document.querySelector('#fixture')&&document.body.dataset.tray!=='retained'"),
                  [self,guard,mail,calendar](const QVariant &r){
                    if(!self||!guard)return;
                    if(!r.toBool()){self->busy_=false;return;}
                    if(!rendererSandboxed(guard)||!self->retained(calendar)){self->fail();return;}
                    std::puts("Tray fixture passed: distinct registered services, hidden Active DOM/history/PID retention, secondary restoration, watcher loss/recovery, show/hide/stop/reopen and quit.");
                    self->action(mail,TrayController::Action::Quit);
                  });
            }break;
        }
    }
    ServiceManager &manager_;QApplication &app_;bool expectTray_;
    QTimer timer_;int stage_=0;bool busy_=false;
    std::array<QPointer<RestrictedPage>,2> pages_{};
    std::array<qint64,2> pids_{};
    std::array<int,2> histories_{};
};

class NotificationFixture final : public QObject {
public:
    NotificationFixture(ServiceManager &manager,QApplication &app):manager_(manager),app_(app){
        manager_.open(Service::Calendar);
        timer_.setInterval(200);connect(&timer_,&QTimer::timeout,this,[this]{tick();});timer_.start();
        QTimer::singleShot(90000,this,[this]{fail();});
    }
private:
    void fail(){std::fprintf(stderr,"Notification fixture failed stage %d.\n",stage_);app_.exit(14);}
    void advance(){++stage_;busy_=false;}
    bool control(const QString &method,const QVariantList &args={}) {
        auto msg=QDBusMessage::createMethodCall(QStringLiteral("org.freedesktop.portal.Desktop"),
            QStringLiteral("/org/freedesktop/portal/desktop"),QStringLiteral("org.freedesktop.portal.Notification"),method);
        msg.setArguments(args);
        QDBusReply<bool> result=QDBusConnection::sessionBus().call(msg,QDBus::Block,1000);
        if(!result.isValid()||!result.value()){fail();return false;}return true;
    }
    void probe(Service service,const QString &script,std::function<void()> passed) {
        auto *page=manager_.page(service);
        if(!page||page->isLoading()||page->url()!=pdesktop::home(service,true))return;
        if(!rendererSandboxed(page)){fail();return;}
        const auto pid=page->renderProcessPid();
        busy_=true;QPointer<NotificationFixture> self(this);QPointer<RestrictedPage> guard(page);
        page->runJavaScript(script,[self,guard,pid,passed=std::move(passed)](const QVariant &result){
            if(!self||!guard)return;
            if(guard->renderProcessPid()!=pid||!rendererSandboxed(guard)){self->fail();return;}
            if(!result.toBool()){self->busy_=false;return;}
            passed();
        });
    }
    void execute(Service service,const QString &script){probe(service,script,[this]{advance();});}
    bool consent(Service service,bool allowed){if(!manager_.invokeConsent(service,allowed)){fail();return false;}return true;}
    const QString request=QStringLiteral("if(typeof Notification==='undefined'||!isSecureContext) false; else {document.body.dataset.perm='pending';Notification.requestPermission().then(x=>document.body.dataset.perm=x);true}");
    const QString granted=QStringLiteral("document.body.dataset.perm==='granted'");
    const QString denied=QStringLiteral("document.body.dataset.perm==='denied'");
    QString send(const QString &slot,const QString &tag) {
        return QStringLiteral(R"JS((()=>{window.%1=new Notification('PRIVATE_MARKER_NOT_FOR_NATIVE',{body:'PRIVATE_MARKER_NOT_FOR_NATIVE_BODY',tag:'%2'});window.%1.onshow=()=>document.body.dataset.%1Shown='yes';window.%1.onclick=()=>document.body.dataset.%1Clicked='yes';window.%1.onclose=()=>document.body.dataset.%1Closed='yes';return true})())JS").arg(slot,tag);
    }
    void tick(){
        if(busy_)return;
        const auto mail=Service::Mail,calendar=Service::Calendar;
        auto visible=[this](Service s){return manager_.window(s)&&manager_.window(s)->isVisible();};
        switch(stage_){
        case 0:
            if(!manager_.trayReady(mail)||!manager_.trayReady(calendar))return;
            if(app_.windowIcon().pixmap(48,48).isNull()||manager_.window(mail)->windowIcon().pixmap(48,48).isNull()||manager_.window(calendar)->windowIcon().pixmap(48,48).isNull()||manager_.window(mail)->windowIcon().pixmap(48,48).toImage()==manager_.window(calendar)->windowIcon().pixmap(48,48).toImage()){fail();return;}
            std::puts("Actual suite and distinct Mail/Calendar window icons rendered.");
            execute(mail,request);break;
        case 1:
            probe(mail,denied,[this,mail]{
                if(manager_.mailDot()||manager_.noticeCount(mail)!=0||!consent(mail,true))return;
                advance();
            });break;
        case 2:execute(mail,QStringLiteral("Notification.permission===\'granted\'"));break;
        case 3:
            probe(mail,QStringLiteral("Notification.permission===\'granted\'"),[this,mail,calendar]{
                if(!consent(calendar,true))return;
                mailPage_=manager_.page(mail);mailPid_=mailPage_->renderProcessPid();
                mailHistory_=mailPage_->history()->count();
                advance();
            });break;
        case 4:
            execute(mail,QStringLiteral(R"JS((()=>{const f=document.createElement('iframe');f.id='wrongOrigin';addEventListener('message',e=>{if(e.source===f.contentWindow&&e.origin==='pdesktop-fixture://unrecognized')document.body.dataset.wrong=e.data});f.src='pdesktop-fixture://unrecognized/permission-test';document.body.appendChild(f);return true})())JS"));
            break;
        case 5:
            probe(mail,QStringLiteral("document.body.dataset.wrong==='wrong-origin-denied'"),[this,mail]{
                if(manager_.noticeCount(mail)!=0||manager_.mailDot()){fail();return;}
                std::puts("Actual secure wrong-origin web permission and notification denied.");
                manager_.hide(mail);
                advance();
            });break;
        case 6:execute(calendar,request);break;
        case 7:
            probe(calendar,granted,[this,calendar]{
                manager_.hide(calendar);advance();
            });break;
        case 8:execute(mail,send(QStringLiteral("noticeA"),QStringLiteral("replace-tag")));break;
        case 9:
            if(manager_.noticeCount(mail)!=1||!manager_.mailDot())return;
            probe(mail,QStringLiteral("document.body.dataset.noticeAShown==='yes'"),[this,mail]{
                execute(mail,send(QStringLiteral("noticeB"),QStringLiteral("replace-tag")));
            });break;
        case 10:
            if(manager_.noticeCount(mail)!=1||!manager_.mailDot())return;
            probe(mail,QStringLiteral("document.body.dataset.noticeBShown==='yes'"),[this,calendar]{
                execute(calendar,send(QStringLiteral("noticeC"),QStringLiteral("replace-tag")));
            });break;
        case 11:
            if(manager_.noticeCount(mail)!=1||manager_.noticeCount(calendar)!=1||!manager_.mailDot())return;
            if(!control(QStringLiteral("FixtureCheckReplacement")))return;
            if(!control(QStringLiteral("FixtureUntrusted"),{QStringLiteral("Mail")}))return;
            busy_=true;QTimer::singleShot(400,this,[this,mail]{
                if(manager_.window(mail)->isVisible()||!manager_.mailDot()){fail();return;}advance();
            });break;
        case 12:
            if(!control(QStringLiteral("FixtureAction"),{QStringLiteral("Mail"),QStringLiteral("open"),false}))return;
            advance();break;
        case 13:
            if(!visible(mail)||visible(calendar)||manager_.noticeCount(mail)!=0||manager_.mailDot())return;
            probe(mail,QStringLiteral("document.body.dataset.noticeBClicked==='yes'"),[this,mail]{
                if(manager_.page(mail)!=mailPage_||mailPage_->renderProcessPid()!=mailPid_||mailPage_->history()->count()!=mailHistory_){fail();return;}
                advance();
            });break;
        case 14:
            if(!control(QStringLiteral("FixtureAction"),{QStringLiteral("Calendar"),QStringLiteral("dismiss"),false}))return;
            advance();break;
        case 15:
            if(manager_.noticeCount(calendar)!=0||manager_.mailDot()||visible(calendar))return;
            execute(mail,send(QStringLiteral("webClose"),QStringLiteral("close-tag")));break;
        case 16:
            if(manager_.noticeCount(mail)!=1)return;
            execute(mail,QStringLiteral("window.webClose.close();true"));break;
        case 17:
            if(manager_.noticeCount(mail)!=0)return;
            manager_.open(calendar);
            if(!consent(calendar,false))return;
            advance();break;
        case 18:execute(calendar,request);break;
        case 19:
            probe(calendar,denied,[this,calendar]{
                if(manager_.noticeCount(calendar)!=0||!consent(calendar,true))return;advance();
            });break;
        case 20:execute(calendar,request);break;
        case 21:
            probe(calendar,granted,[this]{
                if(!control(QStringLiteral("FixtureFailNext")))return;
                advance();
            });break;
        case 22:execute(calendar,send(QStringLiteral("unavailable"),QStringLiteral("failure-tag")));break;
        case 23:
            if(!control(QStringLiteral("FixtureFailureObserved")))return;
            if(manager_.noticeCount(calendar)!=0){fail();return;}
            manager_.open(mail);
            if(!control(QStringLiteral("FixtureDenyNext")))return;
            execute(mail,send(QStringLiteral("deniedNotice"),QStringLiteral("denied-tag")));break;
        case 24:
            if(!control(QStringLiteral("FixtureDenialObserved")))return;
            if(manager_.noticeCount(mail)!=0||!manager_.mailDot()){fail();return;}
            {
                QDBusInterface watcher(QStringLiteral("org.kde.StatusNotifierWatcher"),QStringLiteral("/StatusNotifierWatcher"),QStringLiteral("org.kde.StatusNotifierWatcher"));
                watcher.setTimeout(500);QDBusReply<bool> marker=watcher.call(QStringLiteral("FixtureMailMark"));
                if(!marker.isValid()||!marker.value())return;
            }
            std::puts("Authorized Mail web event retained independent tray dot despite desktop portal NotAllowed; real StatusNotifier pixmap changed.");
            manager_.open(mail);advance();break;
        case 25:
            if(manager_.mailDot()){fail();return;}
            execute(mail,send(QStringLiteral("stopNotice"),QStringLiteral("stop-tag")));break;
        case 26:
            if(manager_.noticeCount(mail)!=1)return;
            {
                auto *p=manager_.page(mail),*other=manager_.page(calendar);
                if(!p||!other||p->renderProcessPid()==other->renderProcessPid()||!rendererSandboxed(p)){fail();return;}
                manager_.hide(mail);
                manager_.expectFixtureRendererLoss(mail);
                const auto pid=p->renderProcessPid();
                if(::kill(static_cast<pid_t>(pid),SIGKILL)!=0){fail();return;}
                advance();
            }break;
        case 27:
            if(!manager_.observedFixtureRendererLoss(mail)||manager_.noticeCount(mail)!=0||manager_.mailDot())return;
            if(!control(QStringLiteral("FixtureAction"),{QStringLiteral("Mail"),QStringLiteral("open"),true}))return;
            busy_=true;QTimer::singleShot(400,this,[this,mail]{
                if(!manager_.window(mail)||manager_.window(mail)->isVisible()){fail();return;}
                std::puts("Renderer termination invalidated active consent, notice and dot; stale action did not restore it.");
                if(!consent(mail,false)){fail();return;}
                manager_.stop(mail);
                advance();
            });break;
        case 28:
            if(manager_.window(mail)||manager_.noticeCount(mail)!=0||manager_.mailDot())return;
            manager_.open(mail);advance();break;
        case 29:
            probe(mail,QStringLiteral("document.querySelector('#fixture')!==null && Notification.permission==='denied'"),[this,mail]{
                std::puts("Explicit revoke while active grant suspended persisted on fresh service page.");
                if(!consent(mail,true))return;
                advance();
            });break;
        case 30:execute(mail,request);break;
        case 31:
            probe(mail,granted,[this]{advance();});break;
        case 32:execute(mail,send(QStringLiteral("independentStop"),QStringLiteral("independent-stop-tag")));break;
        case 33:
            if(manager_.noticeCount(mail)!=1||!manager_.mailDot())return;
            manager_.stop(mail);advance();break;
        case 34:
            if(manager_.window(mail)||manager_.noticeCount(mail)!=0||manager_.mailDot())return;
            if(!control(QStringLiteral("FixtureAction"),{QStringLiteral("Mail"),QStringLiteral("open"),true}))return;
            busy_=true;QTimer::singleShot(400,this,[this,mail]{
                if(manager_.window(mail)){fail();return;}
                std::puts("Stop with outstanding notice withdrew it; stale action did not reopen service.");
                advance();
            });break;
        case 35:
            if(manager_.window(mail)||manager_.noticeCount(mail)!=0||manager_.mailDot())return;
            execute(calendar,QStringLiteral("document.body.dataset.geo='pending';navigator.geolocation.getCurrentPosition(()=>document.body.dataset.geo='unexpected',()=>document.body.dataset.geo='denied');true"));break;
        case 36:
            probe(calendar,QStringLiteral("document.body.dataset.geo==='denied'"),[this]{advance();});break;
        case 37:
            execute(calendar,send(QStringLiteral("quitNotice"),QStringLiteral("quit-tag")));break;
        case 38:
            if(manager_.noticeCount(calendar)!=1||manager_.mailDot())return;
            if(!manager_.invokeDesktopTest(calendar)){fail();return;}advance();break;
        case 39:
            if(!control(QStringLiteral("FixtureTestObserved"))||manager_.mailDot())return;
            std::puts("Notification fixture passed: actual secure web permission/request/notification, generic portal presentation, replacement, independent notices, untrusted/stale action block, restoration/indicator, dismissal, web close, revoke, denied wrong origin/other type, presenter failure, renderer-loss invalidation, stop and quit cleanup.");
            manager_.quit();break;
        }
    }
    ServiceManager &manager_;QApplication &app_;QTimer timer_;
    bool busy_=false;int stage_=0;
    QPointer<RestrictedPage> mailPage_;qint64 mailPid_=0;int mailHistory_=0;
};

class NotificationConsentFixture final : public QObject {
public:
    NotificationConsentFixture(ServiceManager &manager,QApplication &app):manager_(manager),app_(app){
        manager_.open(Service::Calendar);
        timer_.setInterval(200);connect(&timer_,&QTimer::timeout,this,[this]{tick();});timer_.start();
        QTimer::singleShot(30000,this,[this]{app_.exit(16);});
    }
private:
    void tick(){
        if(busy_)return;
        const auto service=stage_==1?Service::Calendar:Service::Mail;
        auto *page=manager_.page(service);
        if(!page||page->isLoading()||page->url()!=pdesktop::home(service,true))return;
        if(!rendererSandboxed(page)){app_.exit(16);return;}
        const auto expected=stage_<2?QStringLiteral("granted"):QStringLiteral("denied");
        busy_=true;
        QPointer<NotificationConsentFixture> self(this);QPointer<RestrictedPage> guard(page);
        page->runJavaScript(QStringLiteral("Notification.permission==='%1'").arg(expected),[self,guard](const QVariant &ok){
            if(!self||!guard)return;
            if(!ok.toBool()){self->busy_=false;return;}
            if(self->stage_==1){
                if(!self->manager_.invokeConsent(Service::Mail,false)){self->app_.exit(16);return;}
                self->manager_.stop(Service::Mail);self->manager_.open(Service::Mail);
            }
            if(self->stage_==2){
                if(!self->manager_.invokeConsent(Service::Calendar,false)){self->app_.exit(16);return;}
                std::puts("Notification consent persisted across process restart; explicit revoke survived fresh service reopen.");
                self->manager_.quit();return;
            }
            ++self->stage_;self->busy_=false;
        });
    }
    ServiceManager &manager_;QApplication &app_;QTimer timer_;int stage_=0;bool busy_=false;
};

class LumoFixture final : public QObject {
public:
    LumoFixture(ServiceManager &manager,QApplication &app):manager_(manager),app_(app){
        timer_.setInterval(200);connect(&timer_,&QTimer::timeout,this,[this]{tick();});timer_.start();
        QTimer::singleShot(90000,this,[this]{fail();});
    }
private:
    static QUrl url(Service service,const QString &path){return QUrl(QStringLiteral("pdesktop-fixture://%1%2").arg(QString::fromLatin1(pdesktop::definition(service).fixtureHost),path));}
    void fail(){std::fprintf(stderr,"Lumo fixture failed stage %d.\n",stage_);app_.exit(15);}
    void advance(){++stage_;busy_=false;}
    void probe(Service service,const QUrl &expected,const QString &script,std::function<void()> passed){
        auto *p=manager_.page(service);
        if(!p||p->isLoading()||p->url()!=expected)return;
        if(!rendererSandboxed(p)){fail();return;}
        const auto pid=p->renderProcessPid();
        busy_=true;QPointer<LumoFixture> self(this);QPointer<RestrictedPage> guard(p);
        p->runJavaScript(script,[self,guard,pid,passed=std::move(passed)](const QVariant &result){
            if(!self||!guard)return;
            if(guard->renderProcessPid()!=pid||!rendererSandboxed(guard)){self->fail();return;}
            if(!result.toBool()){self->busy_=false;return;}
            passed();
        });
    }
    QAction *menuAction(Service source,Service target) {
        auto *w=manager_.window(source);
        if(!w)return nullptr;
        const auto label=QString::fromLatin1(pdesktop::definition(target).label);
        for(auto *a:w->menuBar()->actions())if(a->menu())
            for(auto *item:a->menu()->actions())if(item->text()==label)return item;
        return nullptr;
    }
    void click(Service service,const QString &id){
        auto *v=manager_.view(service);auto *p=manager_.page(service);
        QPointer<LumoFixture> self(this);QPointer<QWebEngineView> guard(v);
        p->runJavaScript(QStringLiteral("(()=>{const r=document.getElementById('%1').getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()").arg(id),
            [self,guard](const QVariant &result){
                if(!self||!guard)return;
                auto point=result.toList();auto *widget=guard->focusProxy();
                if(point.size()!=2||!widget){self->fail();return;}
                const QPointF global=guard->mapToGlobal(QPoint(point[0].toInt(),point[1].toInt()));
                const QPointF local=widget->mapFromGlobal(global.toPoint());
                QMouseEvent press(QEvent::MouseButtonPress,local,global,Qt::LeftButton,Qt::LeftButton,Qt::NoModifier);
                QMouseEvent release(QEvent::MouseButtonRelease,local,global,Qt::LeftButton,Qt::NoButton,Qt::NoModifier);
                QApplication::sendEvent(widget,&press);QApplication::sendEvent(widget,&release);
                self->advance();
            });
    }
    bool portal(const QString &method){
        auto msg=QDBusMessage::createMethodCall(QStringLiteral("org.freedesktop.portal.Desktop"),
            QStringLiteral("/org/freedesktop/portal/desktop"),QStringLiteral("org.freedesktop.portal.Notification"),method);
        QDBusReply<bool> result=QDBusConnection::sessionBus().call(msg,QDBus::Block,1000);
        if(!result.isValid()||!result.value()){fail();return false;}return true;
    }
    bool twoTrayItems(){
        QDBusInterface props(QStringLiteral("org.kde.StatusNotifierWatcher"),QStringLiteral("/StatusNotifierWatcher"),
                             QStringLiteral("org.freedesktop.DBus.Properties"));
        props.setTimeout(500);
        QDBusReply<QDBusVariant> list=props.call(QStringLiteral("Get"),QStringLiteral("org.kde.StatusNotifierWatcher"),QStringLiteral("RegisteredStatusNotifierItems"));
        return list.isValid()&&list.value().variant().toStringList().size()==2;
    }
    void capture(Service service){
        const auto i=pdesktop::serviceIndex(service);pages_[i]=manager_.page(service);
        histories_[i]=pages_[i]->history()->count();
    }
    bool same(Service service,bool history=true){
        const auto i=pdesktop::serviceIndex(service);auto *p=manager_.page(service);
        return p&&p==pages_[i]&&(!history||p->history()->count()==histories_[i]);
    }
    void tick(){
        if(busy_)return;
        const auto mail=Service::Mail,cal=Service::Calendar,lumo=Service::Lumo;
        const auto root=QStringLiteral("/index"),deep=QStringLiteral("/chat?item=3#draft"),popup=QStringLiteral("/chat?item=4#draft");
        const auto mark=QStringLiteral("document.querySelector('#fixture')&&(document.querySelector('#draft').value='fixture-draft',true)");
        const auto retained=QStringLiteral("document.querySelector('#draft').value==='fixture-draft'");
        switch(stage_){
        case 0:
            probe(mail,url(mail,root),mark,[this,mail,cal,lumo]{
                if(manager_.count()!=1||manager_.window(lumo)||!menuAction(mail,lumo)||!menuAction(mail,cal)){fail();return;}
                capture(mail);menuAction(mail,cal)->trigger();advance();
            });break;
        case 1:
            if(!manager_.trayReady(mail)||!manager_.trayReady(cal)||!twoTrayItems())return;
            probe(cal,url(cal,root),mark,[this,mail,cal,lumo]{
                if(manager_.count()!=2||manager_.window(lumo)||!menuAction(cal,lumo)||!portal(QStringLiteral("FixtureLumoBegin"))){fail();return;}
                capture(cal);click(mail,QStringLiteral("lumo"));
            });break;
        case 2:
            probe(lumo,url(lumo,deep),mark,[this,lumo]{
                if(manager_.count()!=3||manager_.trayReady(lumo)||!twoTrayItems()){fail();return;}
                capture(lumo);advance();
            });break;
        case 3:
            probe(mail,url(mail,root),retained,[this,mail,cal]{
                if(!same(mail)){fail();return;}
                click(cal,QStringLiteral("lumoPopup"));
            });break;
        case 4:
            probe(lumo,url(lumo,popup),mark,[this,lumo]{
                if(!same(lumo,false)||manager_.count()!=3){fail();return;}capture(lumo);advance();
            });break;
        case 5:
            probe(cal,url(cal,root),retained,[this,cal,lumo]{
                if(!same(cal)){fail();return;}
                click(lumo,QStringLiteral("mailLink"));
            });break;
        case 6:
            probe(mail,url(mail,QStringLiteral("/from-lumo?q=1#draft")),QStringLiteral("document.querySelector('#fixture')!==null"),[this,mail]{
                if(!same(mail,false)){fail();return;}advance();
            });break;
        case 7:
            probe(lumo,url(lumo,popup),retained,[this,lumo]{
                if(!same(lumo)){fail();return;}click(lumo,QStringLiteral("calendarPopup"));
            });break;
        case 8:
            probe(cal,url(cal,QStringLiteral("/from-lumo?q=2#draft")),QStringLiteral("document.querySelector('#fixture')!==null"),[this,cal]{
                if(!same(cal,false)){fail();return;}advance();
            });break;
        case 9:
            probe(lumo,url(lumo,popup),retained,[this,lumo]{
                if(!same(lumo)||manager_.count()!=3||manager_.trayReady(lumo)||!twoTrayItems()){fail();return;}
                rejected_=manager_.page(lumo)->rejectedMainFrames();click(lumo,QStringLiteral("unknown"));
            });break;
        case 10:
            if(manager_.page(lumo)->rejectedMainFrames()<=rejected_)return;
            probe(lumo,url(lumo,popup),retained,[this,lumo]{
                rejected_=manager_.page(lumo)->rejectedMainFrames();
                manager_.page(lumo)->load(QUrl(QStringLiteral("pdesktop-fixture://lumo.evil/index")));advance();
            });break;
        case 11:
            if(manager_.page(lumo)->rejectedMainFrames()<=rejected_)return;
            probe(lumo,url(lumo,popup),retained,[this,lumo,mail,root]{
                rejected_=manager_.page(lumo)->rejectedMainFrames();
                manager_.page(lumo)->load(url(mail,root));advance();
            });break;
        case 12:
            if(manager_.page(lumo)->rejectedMainFrames()<=rejected_)return;
            probe(lumo,url(lumo,popup),QStringLiteral("document.querySelector('#frame')?.dataset.loaded==='yes'&&document.querySelector('#draft').value==='fixture-draft'"),[this,lumo]{
                if(!same(lumo)||manager_.count()!=3||manager_.invokeConsent(lumo,true)){fail();return;}
                manager_.hide(lumo);
                if(!manager_.window(lumo)->isVisible()){fail();return;}advance();
            });break;
        case 13:
            probe(lumo,url(lumo,popup),QStringLiteral("if(!isSecureContext||typeof Notification==='undefined')false;else{Notification.requestPermission().then(x=>{document.body.dataset.lumoPermission=x;try{const n=new Notification('Lumo fixture must not deliver');n.onshow=()=>document.body.dataset.lumoPermission='unexpected'}catch(e){}});true}"),[this]{advance();});break;
        case 14:
            probe(lumo,url(lumo,popup),QStringLiteral("document.body.dataset.lumoPermission==='denied'"),[this,lumo]{
                if(++quietTicks_<10){busy_=false;return;}
                if(manager_.noticeCount(lumo)||manager_.mailDot()||!portal(QStringLiteral("FixtureLumoCheck"))||!twoTrayItems()){fail();return;}
                std::puts("Three-service fixture awaiting second launcher activation.");std::fflush(stdout);advance();
            });break;
        case 15:
            if(manager_.activations()!=1)return;
            if(manager_.count()!=3||!same(lumo)||!same(mail,false)||!same(cal,false)){fail();return;}
            probe(lumo,url(lumo,popup),QStringLiteral("window.onbeforeunload=e=>{e.preventDefault();e.returnValue='';};document.querySelector('#draft').value==='fixture-draft'"),[this,lumo]{
                manager_.page(lumo)->setFixtureConfirm(false);click(lumo,QStringLiteral("draft"));
            });break;
        case 16:
            manager_.window(lumo)->close();advance();break;
        case 17:
            if(!manager_.window(lumo)||manager_.page(lumo)->fixtureConfirms()<1)return;
            probe(lumo,url(lumo,popup),retained,[this,lumo]{
                if(!same(lumo)||manager_.count()!=3){fail();return;}
                manager_.page(lumo)->setFixtureConfirm(true);manager_.window(lumo)->close();advance();
            });break;
        case 18:
            if(manager_.window(lumo))return;
            if(manager_.count()!=2||!same(mail,false)||!same(cal,false)||!twoTrayItems()||!menuAction(cal,lumo)){fail();return;}
            menuAction(cal,lumo)->trigger();advance();break;
        case 19:
            probe(lumo,url(lumo,root),QStringLiteral("document.querySelector('#draft').value===''"),[this,lumo]{
                if(same(lumo,false)||manager_.count()!=3||manager_.trayReady(lumo)||!twoTrayItems()){fail();return;}
                capture(lumo);
                advance();
            });break;
        case 20:
            probe(lumo,url(lumo,root),QStringLiteral("window.onbeforeunload=e=>{e.preventDefault();e.returnValue='';};document.querySelector('#draft').value='quit-fixture';true"),[this,lumo]{
                manager_.page(lumo)->setFixtureConfirm(false);click(lumo,QStringLiteral("draft"));
            });break;
        case 21:
            manager_.quit();advance();break;
        case 22:
            if(!manager_.window(lumo)||manager_.page(lumo)->fixtureConfirms()<1)return;
            probe(lumo,url(lumo,root),QStringLiteral("document.querySelector('#draft').value==='quit-fixture'"),[this,mail,cal,lumo]{
                if(!same(lumo)||!same(mail,false)||!same(cal,false)||manager_.count()!=3||!twoTrayItems()||manager_.noticeCount(lumo)||manager_.mailDot()||!portal(QStringLiteral("FixtureLumoCheck"))){fail();return;}
                manager_.page(lumo)->setFixtureConfirm(true);
                std::puts("Three-service fixture passed: native menu lazy open, independent routing/popup reuse and draft/history retention, blocked unknown/unsolicited/frame routing, Lumo notification denied/no tray, repeat activation, genuine beforeunload cancel/confirm and independent fresh reopen; suite quit cancellation preserved all windows.");
                manager_.quit();advance();
            });break;
        case 23:
            // Successful suite quit exits the event loop; the deadline catches failure.
            break;
        }
    }
    ServiceManager &manager_;QApplication &app_;QTimer timer_;
    bool busy_=false;int stage_=0,rejected_=0,quietTicks_=0;
    std::array<QPointer<RestrictedPage>,pdesktop::services.size()> pages_{};
    std::array<int,pdesktop::services.size()> histories_{};
};

int run(QApplication &app, Mode mode, const QString &nonce)
{
    const bool fixture = mode == Mode::FixtureWrite || mode == Mode::FixtureRead
        || mode == Mode::FixtureIsolated || mode == Mode::FixtureRouter || mode == Mode::FixtureTray || mode == Mode::FixtureNoTray || mode == Mode::FixtureActivate || mode == Mode::FixtureNotifications || mode == Mode::FixtureNotificationConsent || mode == Mode::FixtureLumo || mode==Mode::FixtureLumoActivate;
    const bool smoke = mode != Mode::Normal;
    const QString profileName = mode==Mode::LumoSmoke ? QStringLiteral("lumo-smoke")
        : ((mode==Mode::FixtureLumo || mode==Mode::FixtureLumoActivate) ? QStringLiteral("lumo-fixture")
        : ((mode==Mode::FixtureNotifications || mode==Mode::FixtureNotificationConsent) ? QStringLiteral("notification-fixture")
        : (mode == Mode::FixtureTray || mode == Mode::FixtureActivate) ? QStringLiteral("tray-fixture")
        : (mode == Mode::FixtureNoTray ? QStringLiteral("no-tray-fixture")
        : (mode == Mode::FixtureIsolated ? QStringLiteral("fixture-isolated")
        : (fixture ? QStringLiteral("fixture")
                   : (mode == Mode::CalendarSmoke ? QStringLiteral("calendar-smoke")
                       : (smoke ? QStringLiteral("mail-smoke") : QStringLiteral("mail"))))))));
    const bool trayEnabled = mode == Mode::Normal || mode == Mode::FixtureTray || mode == Mode::FixtureNoTray || mode == Mode::FixtureNotifications || mode==Mode::FixtureNotificationConsent || mode==Mode::FixtureLumo;
    app.setQuitOnLastWindowClosed(!smoke && !trayEnabled);
    const QString appData = QStandardPaths::writableLocation(QStandardPaths::AppDataLocation);
    const QString root = appData + QStringLiteral("/profiles/") + profileName;
    if (appData.isEmpty() || !QDir().mkpath(root + QStringLiteral("/storage"))
        || !QDir().mkpath(root + QStringLiteral("/cache"))) {
        std::fputs("Could not establish isolated profile.\n", stderr);
        return 2;
    }
    std::unique_ptr<Activation> activation;
    if(mode==Mode::Normal || mode==Mode::FixtureTray || mode==Mode::FixtureActivate || mode==Mode::FixtureLumo || mode==Mode::FixtureLumoActivate) {
        const auto runtime=QStandardPaths::writableLocation(QStandardPaths::RuntimeLocation);
        const auto socketDir=runtime+QStringLiteral("/app/io.github.izbhle.pdesktop.Dev");
        if(runtime.isEmpty() || !QDir().mkpath(socketDir)) return 12;
        activation=std::make_unique<Activation>(socketDir+QStringLiteral("/")+profileName,root+QStringLiteral("/activate.lock"));
        const auto result=activation->start();
        if(result==Activation::Result::Relayed) {
            std::puts("Existing suite activation acknowledged.");
            return 0;
        }
        if(result==Activation::Result::Failed || mode==Mode::FixtureActivate || mode==Mode::FixtureLumoActivate) {
            std::fputs("Could not activate existing suite exclusively.\n",stderr);
            return 12;
        }
    }
    QWebEngineProfile profile(profileName);
    profile.setPersistentStoragePath(root + QStringLiteral("/storage"));
    profile.setCachePath(root + QStringLiteral("/cache"));
    profile.setPersistentCookiesPolicy(QWebEngineProfile::AllowPersistentCookies);
    profile.setPersistentPermissionsPolicy(QWebEngineProfile::PersistentPermissionsPolicy::StoreInMemory);
    if (profile.isOffTheRecord())
        return 2;

    auto *settings = profile.settings();
    settings->setAttribute(QWebEngineSettings::JavascriptCanOpenWindows, false);
    settings->setAttribute(QWebEngineSettings::LocalContentCanAccessRemoteUrls, false);
    settings->setAttribute(QWebEngineSettings::LocalContentCanAccessFileUrls, false);
    settings->setAttribute(QWebEngineSettings::AllowRunningInsecureContent, false);
    settings->setAttribute(QWebEngineSettings::DnsPrefetchEnabled, false);
    settings->setUnknownUrlSchemePolicy(QWebEngineSettings::DisallowUnknownUrlSchemes);
    if (fixture)
        profile.installUrlSchemeHandler("pdesktop-fixture", new FixtureHandler(mode==Mode::FixtureNotifications,&profile));

    QObject::connect(&profile, &QWebEngineProfile::downloadRequested,
                     &profile, [](QWebEngineDownloadRequest *request) { request->cancel(); });
    bool acceptingCallbacks = true;
    int generation = 0;
    ServiceManager manager(profile, fixture, smoke, smoke && mode != Mode::FixtureRouter && !trayEnabled, trayEnabled, mode==Mode::Normal || mode==Mode::FixtureNotifications || mode==Mode::FixtureNotificationConsent || mode==Mode::FixtureLumo, app);
    if(activation) activation->onRestore([&manager]{manager.restore();});
    const auto service = mode==Mode::LumoSmoke?Service::Lumo:(mode == Mode::CalendarSmoke ? Service::Calendar : Service::Mail);
    auto *page = manager.open(service);
    if(mode==Mode::FixtureLumo) {
        LumoFixture fixtureTest(manager,app);
        const int result=app.exec();
        if(activation)activation->onRestore({});
        return result;
    }
    if(mode==Mode::FixtureNotificationConsent) {
        NotificationConsentFixture consentFixture(manager,app);
        return app.exec();
    }
    if(mode==Mode::FixtureNotifications) {
        NotificationFixture notifications(manager,app);
        return app.exec();
    }
    if(mode==Mode::FixtureTray || mode==Mode::FixtureNoTray) {
        TrayFixture lifecycle(manager,app,mode==Mode::FixtureTray);
        const int result=app.exec();
        if(activation) activation->onRestore({});
        return result;
    }
    if (mode == Mode::FixtureRouter) {
        RouterFixture router(manager, app, nonce);
        return app.exec();
    }
    if (smoke) {
        QTimer::singleShot(90000, &app, [&app] {
            std::fputs("Smoke test timed out.\n", stderr);
            app.exit(4);
        });
        auto *poll = new QTimer(page);
        poll->setInterval(500);
        QObject::connect(page, &QWebEnginePage::loadingChanged, poll,
                         [&, poll](const QWebEngineLoadingInfo &info) {
            if (info.status() == QWebEngineLoadingInfo::LoadStartedStatus) {
                ++generation;
                poll->stop();
                return;
            }
            if (info.status() != QWebEngineLoadingInfo::LoadSucceededStatus || info.isErrorPage())
                return;
            if ((mode == Mode::MailSmoke || mode == Mode::CalendarSmoke || mode == Mode::LumoSmoke)) {
                if (info.errorDomain() != QWebEngineLoadingInfo::HttpStatusCodeDomain
                    || info.errorCode() < 200 || info.errorCode() >= 300
                    || pdesktop::classify(service, info.url(), false, true, false) != Route::Stay) {
                    std::fputs("Requested Proton service did not return a successful HTTPS document.\n", stderr);
                    app.exit(5);
                    return;
                }
            }
            poll->start();
        });
        QObject::connect(poll, &QTimer::timeout, &app,
                         [&, page, poll] {
            poll->stop();
            const auto pid = page->renderProcessPid();
            if (!rendererSandboxed(page)) {
                std::fputs("Renderer sandbox evidence unavailable or failed.\n", stderr);
                app.exit(6);
                return;
            }
            QString script;
            // nonce is constrained to 32 ASCII hex characters before Qt starts.
            if (mode == Mode::FixtureWrite)
                script = QStringLiteral("document.querySelector('#fixture') !== null && (localStorage.setItem('pdesktop-test','%1'), localStorage.getItem('pdesktop-test') === '%1')").arg(nonce);
            else if (mode == Mode::FixtureRead)
                script = QStringLiteral("document.querySelector('#fixture') !== null && localStorage.getItem('pdesktop-test') === '%1'").arg(nonce);
            else if (mode == Mode::FixtureIsolated)
                script = QStringLiteral("document.querySelector('#fixture') !== null && localStorage.getItem('pdesktop-test') !== '%1'").arg(nonce);
            else {
                if (pdesktop::classify(service, page->url(), false, true, false) != Route::Stay
                    || (mode==Mode::LumoSmoke&&pdesktop::supportedOrigin(page->url(),false)!=Service::Lumo)) {
                    app.exit(7);
                    return;
                }
                // Identify a rendered, genuine Proton unauthenticated page instead
                // of accepting any successful HTML, error, or interstitial.
                if(mode==Mode::LumoSmoke) script=QStringLiteral(R"JS((()=>{
                    const text=document.body?.innerText||'';
                    const composer=[...document.querySelectorAll('textarea[placeholder]')].find(e=>{
                        const r=e.getBoundingClientRect();
                        return r.width>0&&r.height>0&&!e.disabled&&!e.readOnly&&/ask anything|ask lumo|message lumo/i.test(e.placeholder);
                    });
                    const blocked=/unsupported browser|browser (?:is )?not supported|access denied|too many requests|service unavailable|verify you are human|enable javascript|temporarily unavailable/i.test(text);
                    return location.protocol==='https:'&&location.hostname==='lumo.proton.me'&&/\blumo\b/i.test(document.title)&&/\blumo\b/i.test(text)&&!!composer&&!blocked;
                })())JS");
                else script = QStringLiteral(R"JS((() => {
                    const text = document.body?.innerText || '';
                    const title = document.title || '';
                    const identity = /\bproton\s+(?:%1|account)\b/i.test(title);
                    const blocked = /unsupported browser|browser (?:is )?not supported|access denied|too many requests|service unavailable|verify you are human|enable javascript|temporarily unavailable/i.test(text);
                    const signIn = /sign[- ]in|log[- ]in/i.test(text);
                    const form = document.querySelector('input[type="password"], input[autocomplete="username"], input[name="username"], input#username');
                    return location.protocol === 'https:' && identity && signIn && !!form && !blocked;
                })())JS").arg(service == Service::Mail ? QStringLiteral("mail") : QStringLiteral("calendar"));
            }
            const int requestGeneration = generation;
            page->runJavaScript(script, [&, page, poll, requestGeneration, pid](const QVariant &result) {
                // Qt may invoke callbacks while the page is being destroyed.
                if (!acceptingCallbacks || requestGeneration != generation)
                    return;
                if (page->renderProcessPid() != pid || !rendererSandboxed(page)) {
                    std::fputs("Renderer changed or sandbox evidence no longer valid.\n", stderr);
                    app.exit(6);
                    return;
                }
                if (!result.toBool()) {
                    if ((mode == Mode::MailSmoke || mode == Mode::CalendarSmoke || mode == Mode::LumoSmoke)) {
                        poll->start();
                        return;
                    }
                    std::fputs("Expected document or persisted fixture missing.\n", stderr);
                    app.exit(8);
                    return;
                }
                const auto finish = [&app] {
                    std::puts("Document loaded; isolated profile; renderer seccomp/no-new-privs and distinct PID namespace verified.");
                    app.exit(0);
                };
                if (mode == Mode::FixtureRead) {
                    const int previousRejected = page->rejectedMainFrames();
                    // Exercise the actual page's navigation override, not just
                    // the URL classifier. The fixture launch has no network.
                    page->load(QUrl(QStringLiteral("https://example.invalid/blocked")));
                    QTimer::singleShot(500, page, [&, page, previousRejected, finish] {
                        if (page->rejectedMainFrames() <= previousRejected || page->url() != fixtureUrl) {
                            std::fputs("Blocked navigation did not retain the fixture.\n", stderr);
                            app.exit(9);
                            return;
                        }
                        page->runJavaScript(QStringLiteral("document.querySelector('#fixture') !== null"),
                                            [&, finish](const QVariant &retained) {
                            if (!acceptingCallbacks)
                                return;
                            if (!retained.toBool()) {
                                app.exit(9);
                                return;
                            }
                            std::puts("Disallowed top-level navigation rejected; originating document retained.");
                            finish();
                        });
                    });
                    return;
                }
                // Allow asynchronous WebEngine DOM storage writes to settle
                // before destroying view and profile in reverse ownership order.
                QTimer::singleShot(mode == Mode::FixtureWrite ? 3000 : 0, page, finish);
            });
        });
    }
    const int result = app.exec();
    acceptingCallbacks = false;
    if(activation) activation->onRestore({});
    return result;
}
}

int main(int argc, char **argv)
{
    Mode mode = Mode::Normal;
    QString nonce;
    if (argc == 3 && QByteArray(argv[1]) == "--fixture-write") mode = Mode::FixtureWrite;
    else if (argc == 3 && QByteArray(argv[1]) == "--fixture-read") mode = Mode::FixtureRead;
    else if (argc == 3 && QByteArray(argv[1]) == "--fixture-isolated") mode = Mode::FixtureIsolated;
    else if (argc == 3 && QByteArray(argv[1]) == "--fixture-router") mode = Mode::FixtureRouter;
    else if (argc == 2 && QByteArray(argv[1]) == "--fixture-tray") mode = Mode::FixtureTray;
    else if (argc == 2 && QByteArray(argv[1]) == "--fixture-no-tray") mode = Mode::FixtureNoTray;
    else if (argc == 2 && QByteArray(argv[1]) == "--fixture-activate") mode = Mode::FixtureActivate;
    else if (argc == 2 && QByteArray(argv[1]) == "--fixture-notifications") mode = Mode::FixtureNotifications;
    else if (argc == 2 && QByteArray(argv[1]) == "--fixture-notification-consent") mode = Mode::FixtureNotificationConsent;
    else if (argc == 2 && QByteArray(argv[1]) == "--fixture-lumo") mode = Mode::FixtureLumo;
    else if (argc == 2 && QByteArray(argv[1]) == "--fixture-lumo-activate") mode = Mode::FixtureLumoActivate;
    else if (argc == 2 && QByteArray(argv[1]) == "--smoke-lumo") mode = Mode::LumoSmoke;
    else if (argc == 2 && QByteArray(argv[1]) == "--smoke-mail") mode = Mode::MailSmoke;
    else if (argc == 2 && QByteArray(argv[1]) == "--smoke-calendar") mode = Mode::CalendarSmoke;
    else if (argc != 1) {
        std::fputs("Usage: pdesktop [--fixture-write NONCE | --fixture-read NONCE | --fixture-isolated NONCE | --fixture-router NONCE | --fixture-tray | --fixture-no-tray | --fixture-activate | --fixture-notifications | --fixture-notification-consent | --fixture-lumo | --fixture-lumo-activate | --smoke-mail | --smoke-calendar | --smoke-lumo]\n", stderr);
        return 2;
    }
    if (argc == 3) {
        nonce = QString::fromLatin1(argv[2]);
        if (nonce.size() != 32 || !QRegularExpression(QStringLiteral("^[a-f0-9]{32}$")).match(nonce).hasMatch()) {
            std::fputs("Fixture nonce must be 32 lowercase hex characters.\n", stderr);
            return 2;
        }
    }
    if (geteuid() == 0 || !qgetenv("QTWEBENGINE_DISABLE_SANDBOX").isEmpty()
        || !qgetenv("QTWEBENGINE_CHROMIUM_FLAGS").isEmpty()
        || !qgetenv("QTWEBENGINE_REMOTE_DEBUGGING").isEmpty()) {
        std::fputs("Refusing root or externally overridden WebEngine security flags.\n", stderr);
        return 2;
    }

    // Keep newly created profile files private on native development runs too.
    umask(0077);
    QWebEngineUrlScheme scheme("pdesktop-fixture");
    scheme.setSyntax(QWebEngineUrlScheme::Syntax::Host);
    scheme.setFlags(QWebEngineUrlScheme::SecureScheme);
    QWebEngineUrlScheme::registerScheme(scheme);
    // Keep application test flags out of Chromium and Qt's option parser.
    int qtArgc = 1;
    char *qtArgv[] = {argv[0], nullptr};
    QApplication app(qtArgc, qtArgv);
    app.setOrganizationName(QStringLiteral("PDesktopDevelopment"));
    app.setApplicationName(QStringLiteral("PDesktopDev"));
    app.setDesktopFileName(QStringLiteral("io.github.izbhle.pdesktop.Dev"));
    app.setWindowIcon(pdesktop::suiteIcon());
    return run(app, mode, nonce);
}
