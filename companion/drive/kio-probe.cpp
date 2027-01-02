// SPDX-License-Identifier: GPL-3.0-or-later
#include <QApplication>
#include <QFile>
#include <QUrl>
#include <KIO/AuthInfo>
#include <KIO/Job>
#include <KIO/UDSEntry>
#include <QStringList>
#include <KIO/ListJob>
#include <KIO/StatJob>
#include <KIO/FileCopyJob>
#include <KPasswdServerClient>
#include <iostream>
#include <string>

int main(int argc, char **argv) {
    QApplication app(argc, argv);
    if (argc != 3) return 2;
    const QUrl root(QString::fromUtf8(argv[1]));
    if (root.scheme() != QStringLiteral("webdav") || root.host() != QStringLiteral("127.0.0.1")
        || !root.userInfo().isEmpty() || root.port() <= 0 || root.path() != QStringLiteral("/")) return 2;
    std::string secret;
    if (!std::getline(std::cin, secret) || secret.size() < 32) return 2;
    KPasswdServerClient cache;
    // Ephemeral synthetic credential inside the runner's private D-Bus session.
    // No KWallet persistence. The username and token never occur in a URL.
    for (const auto &scheme : {QStringLiteral("webdav"), QStringLiteral("http")}) {
        KIO::AuthInfo info;
        info.url = root;
        info.url.setScheme(scheme);
        info.username = QStringLiteral("test");
        info.password = QString::fromStdString(secret);
        info.realmValue = QStringLiteral("Synthetic Drive");
        info.keepPassword = false;
        info.verifyPath = false;
        cache.addAuthInfo(info, 0);
    }
    int result = [&]() {
        QUrl nested = root;
        nested.setPath(QStringLiteral("/Nested/"));
        QStringList names;
        auto *list = KIO::listDir(nested, KIO::HideProgressInfo);
        list->setUiDelegate(nullptr);
        QObject::connect(list, &KIO::ListJob::entries, &app, [&](KIO::Job *, const KIO::UDSEntryList &entries) {
            for (const auto &entry : entries) names.append(entry.stringValue(KIO::UDSEntry::UDS_NAME));
        });
        if (!list->exec() || !names.contains(QStringLiteral("Grüße #1.txt"))) return 3;
        std::cout << "PASS authenticated host KIO list nested Unicode fixture\n";
        QUrl file = root;
        file.setPath(QStringLiteral("/Nested/Grüße #1.txt"));
        auto *stat = KIO::stat(file, KIO::HideProgressInfo);
        stat->setUiDelegate(nullptr);
        if (!stat->exec() || stat->statResult().numberValue(KIO::UDSEntry::UDS_SIZE) != 8) return 4;
        std::cout << "PASS authenticated host KIO stat exact size\n";
        auto *copy = KIO::file_copy(file, QUrl::fromLocalFile(QString::fromUtf8(argv[2])), -1, KIO::HideProgressInfo);
        copy->setUiDelegate(nullptr);
        if (!copy->exec()) return 5;
        QFile local(QString::fromUtf8(argv[2]));
        if (!local.open(QIODevice::ReadOnly) || local.readAll() != QByteArray("fixture\n")) return 6;
        std::cout << "PASS authenticated host KIO copy exact fixture bytes\n";
        return 0;
    }();
    for (const auto &scheme : {QStringLiteral("webdav"), QStringLiteral("http")})
        cache.removeAuthInfo(root.host(), scheme, QStringLiteral("test"));
    return result;
}
