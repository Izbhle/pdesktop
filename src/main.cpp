// SPDX-License-Identifier: GPL-3.0-or-later
#include "navigation.h"
#include <QApplication>
#include <QBuffer>
#include <QDir>
#include <QFile>
#include <QRegularExpression>
#include <QMessageBox>
#include <QStandardPaths>
#include <QTimer>
#include <QWebEngineDownloadRequest>
#include <QWebEnginePage>
#include <QWebEnginePermission>
#include <QWebEngineProfile>
#include <QWebEngineSettings>
#include <QWebEngineUrlRequestJob>
#include <QWebEngineUrlScheme>
#include <QWebEngineUrlSchemeHandler>
#include <QWebEngineView>
#include <unistd.h>
#include <cstdio>

namespace {
const QUrl mailUrl(QStringLiteral("https://mail.proton.me/"));
const QUrl fixtureUrl(QStringLiteral("pdesktop-fixture://local/index"));
enum class Mode { Normal, FixtureWrite, FixtureRead, MailSmoke };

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
        buffer->setData("<!doctype html><meta charset=utf-8><title>PDesktop fixture</title>"
                        "<p id=fixture>deterministic local fixture</p>");
        buffer->open(QIODevice::ReadOnly);
        job->reply("text/html", buffer);
    }
};

class RestrictedPage final : public QWebEnginePage {
public:
    RestrictedPage(QWebEngineProfile *profile, bool fixture, QObject *parent)
        : QWebEnginePage(profile, parent), fixture_(fixture) {}
protected:
    bool acceptNavigationRequest(const QUrl &url, NavigationType, bool mainFrame) override
    {
        if (fixture_)
            return pdesktop::allowedFixtureNavigation(url);
        return !mainFrame || pdesktop::allowedMailNavigation(url);
    }
    QWebEnginePage *createWindow(WebWindowType) override { return nullptr; }
private:
    bool fixture_;
};

// Require per-renderer corroboration, not merely the parent Flatpak's seccomp flag.
// This reads local process metadata only; no URLs, credentials or profile data.
bool rendererSandboxed(qint64 pid)
{
    if (pid <= 0)
        return false;
    const QString proc = QStringLiteral("/proc/%1/").arg(pid);
    QFile status(proc + QStringLiteral("status"));
    if (!status.open(QIODevice::ReadOnly))
        return false;
    const QByteArray fields = status.readAll();
    QFile cmdline(proc + QStringLiteral("cmdline"));
    if (!cmdline.open(QIODevice::ReadOnly)
        || !cmdline.readAll().split('\0').contains("--type=renderer"))
        return false;
    QFile browser(QStringLiteral("/proc/self/status"));
    if (!browser.open(QIODevice::ReadOnly))
        return false;
    const auto depth = [](const QByteArray &data) {
        const auto match = QRegularExpression(QStringLiteral("^NSpid:\\s+([^\\n]+)$"),
            QRegularExpression::MultilineOption).match(QString::fromLatin1(data));
        return match.hasMatch() ? match.captured(1).simplified().split(QLatin1Char(' ')).size() : 0;
    };
    const auto browserDepth = depth(browser.readAll());
    return fields.contains("Seccomp:\t2\n")
        && fields.contains("NoNewPrivs:\t1\n")
        && browserDepth > 0 && depth(fields) > browserDepth;
}

int run(QApplication &app, Mode mode)
{
    const bool fixture = mode == Mode::FixtureWrite || mode == Mode::FixtureRead;
    const bool smoke = mode != Mode::Normal;
    const QString profileName = fixture ? QStringLiteral("fixture")
        : (smoke ? QStringLiteral("mail-smoke") : QStringLiteral("mail"));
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
    if (fixture)
        profile.installUrlSchemeHandler("pdesktop-fixture", new FixtureHandler(&profile));

    QObject::connect(&profile, &QWebEngineProfile::downloadRequested,
                     &profile, [](QWebEngineDownloadRequest *request) { request->cancel(); });
    QWebEngineView view;
    auto *page = new RestrictedPage(&profile, fixture, &view);
    view.setPage(page);
    view.setContextMenuPolicy(Qt::NoContextMenu);
    QObject::connect(page, &QWebEnginePage::permissionRequested, page,
                     [](QWebEnginePermission permission) { permission.deny(); });
    // The default certificate-error behavior is rejection. No override/ignore.
    view.setWindowTitle(QStringLiteral("PDesktop Mail (development)"));
    view.resize(1050, 750);
    view.show();

    QObject::connect(page, &QWebEnginePage::renderProcessTerminated, &app,
                     [&app, smoke](QWebEnginePage::RenderProcessTerminationStatus, int) {
        if (smoke)
            app.exit(3);
        else
            QMessageBox::critical(nullptr, QStringLiteral("PDesktop"),
                                  QStringLiteral("Web renderer stopped. Reopen PDesktop to retry."));
    });

    if (smoke) {
        QTimer::singleShot(90000, &app, [&app] {
            std::fputs("Smoke test timed out.\n", stderr);
            app.exit(4);
        });
        auto *poll = new QTimer(page);
        poll->setInterval(500);
        QObject::connect(page, &QWebEnginePage::loadFinished, poll,
                         [poll](bool ok) { if (ok) poll->start(); });
        QObject::connect(page, &QWebEnginePage::loadStarted, poll, &QTimer::stop);
        QObject::connect(poll, &QTimer::timeout, &app,
                         [&, page, poll] {
            poll->stop();
            const auto pid = page->renderProcessPid();
            if (!rendererSandboxed(pid)) {
                std::fputs("Renderer sandbox evidence unavailable or failed.\n", stderr);
                app.exit(6);
                return;
            }
            QString script;
            if (mode == Mode::FixtureWrite)
                script = QStringLiteral("document.querySelector('#fixture') !== null && (localStorage.setItem('pdesktop-test','fixture-value'), localStorage.getItem('pdesktop-test') === 'fixture-value')");
            else if (mode == Mode::FixtureRead)
                script = QStringLiteral("document.querySelector('#fixture') !== null && localStorage.getItem('pdesktop-test') === 'fixture-value'");
            else {
                if (!pdesktop::allowedMailNavigation(page->url())) {
                    app.exit(7);
                    return;
                }
                script = QStringLiteral("location.protocol === 'https:' && document.body !== null && document.body.innerText.trim().length > 20 && document.title.trim().length > 0");
            }
            page->runJavaScript(script, [&, page, poll](const QVariant &result) {
                if (!result.toBool()) {
                    if (mode == Mode::MailSmoke) {
                        poll->start();
                        return;
                    }
                    std::fputs("Expected document or persisted fixture missing.\n", stderr);
                    app.exit(8);
                    return;
                }
                std::puts("Document loaded; isolated profile; renderer seccomp/no-new-privs and distinct PID namespace verified.");
                // Allow asynchronous WebEngine DOM storage writes to settle before
                // destroying the view and profile in normal reverse ownership order.
                QTimer::singleShot(mode == Mode::FixtureWrite ? 3000 : 0, page,
                                   [&app] { app.exit(0); });
            });
        });
    } else {
        QObject::connect(page, &QWebEnginePage::loadFinished, &view, [](bool ok) {
            if (!ok)
                QMessageBox::warning(nullptr, QStringLiteral("PDesktop"),
                                     QStringLiteral("Mail could not be loaded or a navigation was blocked."));
        });
    }
    view.load(fixture ? fixtureUrl : mailUrl);
    const int result = app.exec();
    return result;
}
}

int main(int argc, char **argv)
{
    Mode mode = Mode::Normal;
    if (argc == 2 && QByteArray(argv[1]) == "--fixture-write") mode = Mode::FixtureWrite;
    else if (argc == 2 && QByteArray(argv[1]) == "--fixture-read") mode = Mode::FixtureRead;
    else if (argc == 2 && QByteArray(argv[1]) == "--smoke-mail") mode = Mode::MailSmoke;
    else if (argc != 1) {
        std::fputs("Usage: pdesktop [--fixture-write | --fixture-read | --smoke-mail]\n", stderr);
        return 2;
    }
    if (geteuid() == 0 || !qgetenv("QTWEBENGINE_DISABLE_SANDBOX").isEmpty()
        || !qgetenv("QTWEBENGINE_CHROMIUM_FLAGS").isEmpty()
        || !qgetenv("QTWEBENGINE_REMOTE_DEBUGGING").isEmpty()) {
        std::fputs("Refusing root or externally overridden WebEngine security flags.\n", stderr);
        return 2;
    }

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
    return run(app, mode);
}
