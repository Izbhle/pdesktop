// SPDX-License-Identifier: GPL-3.0-or-later
#include "navigation.h"
#include <QtTest>

class NavigationTest : public QObject {
    Q_OBJECT
private slots:
    void exactOrigins_data()
    {
        QTest::addColumn<QString>("url");
        QTest::addColumn<bool>("allowed");
        QTest::newRow("mail") << QString("https://mail.proton.me/") << true;
        QTest::newRow("account") << QString("https://account.proton.me/login") << true;
        QTest::newRow("explicit HTTPS port") << QString("https://mail.proton.me:443/") << true;
        QTest::newRow("other service") << QString("https://calendar.proton.me/") << false;
        QTest::newRow("suffix spoof") << QString("https://mail.proton.me.evil.invalid/") << false;
        QTest::newRow("prefix spoof") << QString("https://evil-mail.proton.me/") << false;
        QTest::newRow("lookalike") << QString("https://mail.proton.me./") << false;
        QTest::newRow("userinfo spoof") << QString("https://mail.proton.me@evil.invalid/") << false;
        QTest::newRow("userinfo target") << QString("https://evil.invalid@mail.proton.me/") << false;
        QTest::newRow("empty userinfo") << QString("https://@mail.proton.me/") << false;
        QTest::newRow("wrong port") << QString("https://mail.proton.me:8443/") << false;
        QTest::newRow("http") << QString("http://mail.proton.me/") << false;
        QTest::newRow("file") << QString("file:///etc/passwd") << false;
        QTest::newRow("external protocol") << QString("mailto:test@example.invalid") << false;
        QTest::newRow("data") << QString("data:text/html,test") << false;
        QTest::newRow("relative") << QString("//mail.proton.me/") << false;
    }
    void exactOrigins()
    {
        QFETCH(QString, url);
        QFETCH(bool, allowed);
        QCOMPARE(pdesktop::allowedMailNavigation(QUrl(url)), allowed);
    }
    void fixtureIsolation()
    {
        const QUrl fixture("pdesktop-fixture://local/index");
        QVERIFY(pdesktop::allowedFixtureNavigation(fixture));
        QVERIFY(!pdesktop::allowedMailNavigation(fixture));
        QVERIFY(!pdesktop::allowedFixtureNavigation(QUrl("https://mail.proton.me/")));
        QVERIFY(!pdesktop::allowedFixtureNavigation(QUrl("pdesktop-fixture://other/index")));
    }
};
QTEST_GUILESS_MAIN(NavigationTest)
#include "navigation_test.moc"
