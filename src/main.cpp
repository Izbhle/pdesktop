// SPDX-License-Identifier: GPL-3.0-or-later
#include "navigation.h"
#include <QApplication>
#include <QBuffer>
#include <QDir>
#include <QFile>
#include <QRegularExpression>
#include <QMessageBox>
#include <QMainWindow>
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
#include <sys/stat.h>
#include <cstdio>

namespace {
using pdesktop::Service;
using pdesktop::Route;
const QUrl fixtureUrl = pdesktop::home(Service::Mail, true);
enum class Mode { Normal, FixtureWrite, FixtureRead, FixtureIsolated, FixtureRouter, MailSmoke, CalendarSmoke };

class FixtureHandler final : public QWebEngineUrlSchemeHandler {
public:
    using QWebEngineUrlSchemeHandler::QWebEngineUrlSchemeHandler;
    void requestStarted(QWebEngineUrlRequestJob *job) override
    {
        if (!pdesktop::allowedFixtureNavigation(job->requestUrl())) {
            job->fail(QWebEngineUrlRequestJob::UrlNotFound);
            return;
        }
        auto *buffer = new QBuffer(job);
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
};

class RestrictedPage final : public QWebEnginePage {
public:
    using Relay = std::function<void(Service, const QUrl &)>;
    RestrictedPage(QWebEngineProfile *profile, Service service, bool fixture, Relay relay, QObject *parent)
        : QWebEnginePage(profile, parent), service_(service), fixture_(fixture), relay_(std::move(relay))
    {
        connect(this, &QWebEnginePage::newWindowRequested, this,
                [this](QWebEngineNewWindowRequest &request) {
            const auto route = pdesktop::classify(service_, request.requestedUrl(), fixture_, true, request.isUserInitiated());
            // Only explicit user-directed supported cross-service requests are
            // relayed; no account or unknown popup is opened or passed to a browser.
            if (request.isUserInitiated() && (route == Route::Mail || route == Route::Calendar))
                relay_(pdesktop::target(route), request.requestedUrl());
            else
                ++rejectedMainFrames_;
        });
    }
    int rejectedMainFrames() const { return rejectedMainFrames_; }
protected:
    bool acceptNavigationRequest(const QUrl &url, NavigationType kind, bool mainFrame) override
    {
        const auto route = pdesktop::classify(service_, url, fixture_, mainFrame, kind == NavigationTypeLinkClicked);
        if (route == Route::Stay)
            return true;
        if (mainFrame) {
            ++rejectedMainFrames_;
            if (route == Route::Mail || route == Route::Calendar)
                relay_(pdesktop::target(route), url);
        }
        return false;
    }
    QWebEnginePage *createWindow(WebWindowType) override { return nullptr; }
    void javaScriptConsoleMessage(JavaScriptConsoleMessageLevel, const QString &, int,
                                  const QString &) override {}
private:
    Service service_;
    bool fixture_;
    Relay relay_;
    int rejectedMainFrames_ = 0;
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
    ServiceManager(QWebEngineProfile &profile, bool fixture, bool smoke, bool singleSmoke, QApplication &app)
        : profile_(profile), fixture_(fixture), smoke_(smoke), singleSmoke_(singleSmoke), app_(app) {}
    ~ServiceManager() override {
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
    int count() const { return (windows_[0] ? 1 : 0) + (windows_[1] ? 1 : 0); }
    RestrictedPage *open(Service service, const QUrl &url = {})
    {
        auto &slot = windows_[index(service)];
        if (slot) {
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
            auto &current = windows_[index(service)];
            if (current) {
                closing_.removeIf([](const auto &w) { return w.isNull(); });
                closing_.append(current);
                current.clear();
                ++epochs_[index(service)];
            }
            return true;
        });
        slot = window;
        window->setAttribute(Qt::WA_DeleteOnClose);
        const auto label = QString::fromLatin1(pdesktop::definition(service).label);
        window->setWindowTitle(QStringLiteral("PDesktop %1 (development)").arg(label));
        auto *v = new QWebEngineView(window);
        auto *p = new RestrictedPage(&profile_, service, fixture_,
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
            for (auto target : {Service::Mail, Service::Calendar}) {
                auto *action = menu->addAction(QString::fromLatin1(pdesktop::definition(target).label));
                connect(action, &QAction::triggered, this, [this, target] { open(target); });
            }
        }
        connect(p, &QWebEnginePage::permissionRequested, p,
                [](QWebEnginePermission permission) { permission.deny(); });
        connect(p, &QWebEnginePage::renderProcessTerminated, this,
                [this](QWebEnginePage::RenderProcessTerminationStatus, int) {
            if (smoke_) app_.exit(3);
            else QMessageBox::critical(nullptr, QStringLiteral("PDesktop"),
                                       QStringLiteral("Web renderer stopped. Reopen the service to retry."));
        });
        window->resize(1050, 750);
        window->show();
        schedule(service,p,url.isEmpty() ? pdesktop::home(service, fixture_) : url);
        return p;
    }
private:
    void schedule(Service service, RestrictedPage *page, const QUrl &destination) {
        const auto epoch = ++epochs_[index(service)];
        QTimer::singleShot(0, page, [this,service,page,destination,epoch] {
            if (epochs_[index(service)]==epoch && this->page(service)==page
                && (page->url()!=destination || (page->isLoading() && page->requestedUrl()!=destination)))
                page->load(destination);
        });
    }
    static size_t index(Service service) { return service == Service::Mail ? 0 : 1; }
    QWebEngineProfile &profile_;
    bool fixture_;
    bool smoke_;
    bool singleSmoke_;
    QApplication &app_;
    std::array<QPointer<QMainWindow>, 2> windows_{};
    std::array<unsigned long long, 2> epochs_{};
    QList<QPointer<QMainWindow>> closing_;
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

int run(QApplication &app, Mode mode, const QString &nonce)
{
    const bool fixture = mode == Mode::FixtureWrite || mode == Mode::FixtureRead
        || mode == Mode::FixtureIsolated || mode == Mode::FixtureRouter;
    const bool smoke = mode != Mode::Normal;
    const QString profileName = mode == Mode::FixtureIsolated ? QStringLiteral("fixture-isolated")
        : (fixture ? QStringLiteral("fixture")
                   : (mode == Mode::CalendarSmoke ? QStringLiteral("calendar-smoke")
                       : (smoke ? QStringLiteral("mail-smoke") : QStringLiteral("mail"))));
    app.setQuitOnLastWindowClosed(!smoke);
    const QString appData = QStandardPaths::writableLocation(QStandardPaths::AppDataLocation);
    const QString root = appData + QStringLiteral("/profiles/") + profileName;
    if (appData.isEmpty() || !QDir().mkpath(root + QStringLiteral("/storage"))
        || !QDir().mkpath(root + QStringLiteral("/cache"))) {
        std::fputs("Could not establish isolated profile.\n", stderr);
        return 2;
    }
    QWebEngineProfile profile(profileName);
    profile.setPersistentStoragePath(root + QStringLiteral("/storage"));
    profile.setCachePath(root + QStringLiteral("/cache"));
    profile.setPersistentCookiesPolicy(QWebEngineProfile::AllowPersistentCookies);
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
        profile.installUrlSchemeHandler("pdesktop-fixture", new FixtureHandler(&profile));

    QObject::connect(&profile, &QWebEngineProfile::downloadRequested,
                     &profile, [](QWebEngineDownloadRequest *request) { request->cancel(); });
    bool acceptingCallbacks = true;
    int generation = 0;
    ServiceManager manager(profile, fixture, smoke, smoke && mode != Mode::FixtureRouter, app);
    const auto service = mode == Mode::CalendarSmoke ? Service::Calendar : Service::Mail;
    auto *page = manager.open(service);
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
            if ((mode == Mode::MailSmoke || mode == Mode::CalendarSmoke)) {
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
                if (pdesktop::classify(service, page->url(), false, true, false) != Route::Stay) {
                    app.exit(7);
                    return;
                }
                // Identify a rendered, genuine Proton unauthenticated page instead
                // of accepting any successful HTML, error, or interstitial.
                script = QStringLiteral(R"JS((() => {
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
                    if ((mode == Mode::MailSmoke || mode == Mode::CalendarSmoke)) {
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
    else if (argc == 2 && QByteArray(argv[1]) == "--smoke-mail") mode = Mode::MailSmoke;
    else if (argc == 2 && QByteArray(argv[1]) == "--smoke-calendar") mode = Mode::CalendarSmoke;
    else if (argc != 1) {
        std::fputs("Usage: pdesktop [--fixture-write NONCE | --fixture-read NONCE | --fixture-isolated NONCE | --fixture-router NONCE | --smoke-mail | --smoke-calendar]\n", stderr);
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
    return run(app, mode, nonce);
}
