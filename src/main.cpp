// SPDX-License-Identifier: GPL-3.0-or-later
#include "navigation.h"
#include <QApplication>
#include <QBuffer>
#include <QDir>
#include <QFile>
#include <QRegularExpression>
#include <QMessageBox>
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
const QUrl mailUrl(QStringLiteral("https://mail.proton.me/"));
const QUrl fixtureUrl(QStringLiteral("pdesktop-fixture://local/index"));
enum class Mode { Normal, FixtureWrite, FixtureRead, FixtureIsolated, MailSmoke };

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
    int rejectedMainFrames() const { return rejectedMainFrames_; }
protected:
    bool acceptNavigationRequest(const QUrl &url, NavigationType, bool mainFrame) override
    {
        const bool allowed = fixture_ ? pdesktop::allowedFixtureNavigation(url)
            : (!mainFrame || pdesktop::allowedMailNavigation(url));
        if (mainFrame && !allowed)
            ++rejectedMainFrames_;
        return allowed;
    }
    QWebEnginePage *createWindow(WebWindowType) override { return nullptr; }
    // Remote page console text can contain sensitive URLs or user data.
    void javaScriptConsoleMessage(JavaScriptConsoleMessageLevel, const QString &, int,
                                  const QString &) override {}
private:
    bool fixture_;
    int rejectedMainFrames_ = 0;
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

int run(QApplication &app, Mode mode, const QString &nonce)
{
    const bool fixture = mode == Mode::FixtureWrite || mode == Mode::FixtureRead
        || mode == Mode::FixtureIsolated;
    const bool smoke = mode != Mode::Normal;
    const QString profileName = mode == Mode::FixtureIsolated ? QStringLiteral("fixture-isolated")
        : (fixture ? QStringLiteral("fixture")
                   : (smoke ? QStringLiteral("mail-smoke") : QStringLiteral("mail")));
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
        QObject::connect(page, &QWebEnginePage::loadingChanged, poll,
                         [&, poll](const QWebEngineLoadingInfo &info) {
            if (info.status() == QWebEngineLoadingInfo::LoadStartedStatus) {
                ++generation;
                poll->stop();
                return;
            }
            if (info.status() != QWebEngineLoadingInfo::LoadSucceededStatus || info.isErrorPage())
                return;
            if (mode == Mode::MailSmoke) {
                if (info.errorDomain() != QWebEngineLoadingInfo::HttpStatusCodeDomain
                    || info.errorCode() < 200 || info.errorCode() >= 300
                    || !pdesktop::allowedMailNavigation(info.url())) {
                    std::fputs("Mail did not return a successful HTTPS document.\n", stderr);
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
                if (!pdesktop::allowedMailNavigation(page->url())) {
                    app.exit(7);
                    return;
                }
                // Identify a rendered, genuine Proton unauthenticated page instead
                // of accepting any successful HTML, error, or interstitial.
                script = QStringLiteral(R"JS((() => {
                    const text = document.body?.innerText || '';
                    const title = document.title || '';
                    const identity = /\bproton\s+(?:mail|account)\b/i.test(title);
                    const blocked = /unsupported browser|browser (?:is )?not supported|access denied|too many requests|service unavailable|verify you are human|enable javascript|temporarily unavailable/i.test(text);
                    const signIn = /sign[- ]in|log[- ]in/i.test(text);
                    const form = document.querySelector('input[type="password"], input[autocomplete="username"], input[name="username"], input#username');
                    return location.protocol === 'https:' && identity && signIn && !!form && !blocked;
                })())JS");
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
                    if (mode == Mode::MailSmoke) {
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
    } else {
        QObject::connect(page, &QWebEnginePage::loadFinished, &view, [](bool ok) {
            if (!ok)
                QMessageBox::warning(nullptr, QStringLiteral("PDesktop"),
                                     QStringLiteral("Mail could not be loaded or a navigation was blocked."));
        });
    }
    view.load(fixture ? fixtureUrl : mailUrl);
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
    else if (argc == 2 && QByteArray(argv[1]) == "--smoke-mail") mode = Mode::MailSmoke;
    else if (argc != 1) {
        std::fputs("Usage: pdesktop [--fixture-write NONCE | --fixture-read NONCE | --fixture-isolated NONCE | --smoke-mail]\n", stderr);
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
