// SPDX-License-Identifier: GPL-3.0-or-later
#include "navigation.h"
#include <QtTest>
using pdesktop::Service;
using pdesktop::Route;
class NavigationTest : public QObject {
    Q_OBJECT
private slots:
    void exactOrigins_data()
    {
        QTest::addColumn<QString>("url");
        QTest::addColumn<int>("route");
        auto row=[](const char *name,const char *url, Route route) {
            QTest::newRow(name) << QString::fromLatin1(url) << int(route);
        };
        row("mail","https://mail.proton.me/",Route::Stay);
        row("account","https://account.proton.me/login",Route::Stay);
        row("explicit HTTPS port","https://mail.proton.me:443/",Route::Stay);
        row("calendar","https://calendar.proton.me/deep?q=1#x",Route::Calendar);
        row("lumo","https://lumo.proton.me/chat?q=1#x",Route::Lumo);
        row("Lumo lookalike","https://lumo.proton.me.evil.invalid/",Route::Block);
        row("suffix spoof","https://mail.proton.me.evil.invalid/",Route::Block);
        row("prefix spoof","https://evil-mail.proton.me/",Route::Block);
        row("lookalike","https://calendar.proton.me./",Route::Block);
        row("userinfo spoof","https://mail.proton.me@evil.invalid/",Route::Block);
        row("userinfo target","https://evil.invalid@calendar.proton.me/",Route::Block);
        row("empty userinfo","https://@mail.proton.me/",Route::Block);
        row("wrong port","https://calendar.proton.me:8443/",Route::Block);
        row("http","http://mail.proton.me/",Route::Block);
        row("file","file:///etc/passwd",Route::Block);
        row("external protocol","mailto:test@example.invalid",Route::Block);
        row("data","data:text/html,test",Route::Block);
        row("relative","//mail.proton.me/",Route::Block);
        row("unsupported service","https://pass.proton.me/",Route::Block);
        row("malformed","https://[invalid/",Route::Block);
    }
    void exactOrigins()
    {
        QFETCH(QString,url); QFETCH(int,route);
        QCOMPARE(int(pdesktop::classify(Service::Mail,QUrl(url),false,true,true)),route);
    }
    void directionsAndFrames()
    {
        const QUrl mail("https://mail.proton.me/deep?q=1#x");
        const QUrl cal("https://calendar.proton.me/");
        QCOMPARE(pdesktop::classify(Service::Calendar,mail,false,true,true),Route::Mail);
        QCOMPARE(pdesktop::classify(Service::Calendar,cal,false,true,true),Route::Stay);
        QCOMPARE(pdesktop::classify(Service::Mail,cal,false,true,false),Route::Block);
        QCOMPARE(pdesktop::classify(Service::Mail,cal,false,false,true),Route::Stay);
        QCOMPARE(pdesktop::classify(Service::Calendar,QUrl("https://account.proton.me/login"),false,true,true),Route::Stay);
    }
    void supportedNotificationOrigins()
    {
        QCOMPARE(pdesktop::supportedOrigin(QUrl("https://mail.proton.me/"),false).value(),Service::Mail);
        QCOMPARE(pdesktop::supportedOrigin(QUrl("https://calendar.proton.me:443/"),false).value(),Service::Calendar);
        QVERIFY(!pdesktop::supportedOrigin(QUrl("https://account.proton.me/"),false));
        QVERIFY(!pdesktop::supportedOrigin(QUrl("https://mail.proton.me.evil.invalid/"),false));
        QVERIFY(!pdesktop::supportedOrigin(QUrl("https://mail.proton.me:444/"),false));
        QVERIFY(!pdesktop::supportedOrigin(QUrl("https://evil@calendar.proton.me/"),false));
        QVERIFY(!pdesktop::supportedOrigin(QUrl("pdesktop-fixture://local/index"),false));
        QVERIFY(!pdesktop::supportedOrigin(QUrl("https://mail.proton.me/"),true));
        QCOMPARE(pdesktop::supportedOrigin(QUrl("pdesktop-fixture://local/index"),true).value(),Service::Mail);
    }
    void lumoSeparation()
    {
        const QUrl lumo("https://lumo.proton.me/chat?q=1#x");
        QCOMPARE(pdesktop::classify(Service::Calendar,lumo,false,true,true),Route::Lumo);
        QCOMPARE(pdesktop::classify(Service::Mail,lumo,false,true,false),Route::Block);
        QCOMPARE(pdesktop::classify(Service::Mail,lumo,false,false,true),Route::Stay);
        QCOMPARE(pdesktop::classify(Service::Lumo,QUrl("https://mail.proton.me/"),false,true,true),Route::Mail);
        QCOMPARE(pdesktop::classify(Service::Lumo,QUrl("https://calendar.proton.me/"),false,true,true),Route::Calendar);
        QCOMPARE(pdesktop::classify(Service::Lumo,QUrl("https://account.proton.me/login"),false,true,true),Route::Stay);
        QCOMPARE(pdesktop::supportedOrigin(lumo,false).value(),Service::Lumo);
        QVERIFY(!pdesktop::hasTray(Service::Lumo));
        QVERIFY(!pdesktop::allowsNotifications(Service::Lumo));
        QVERIFY(pdesktop::serviceIndex(Service::Lumo)!=pdesktop::serviceIndex(Service::Mail));
        const auto local=pdesktop::home(Service::Lumo,true);
        QCOMPARE(pdesktop::classify(Service::Mail,local,true,true,true),Route::Lumo);
        QVERIFY(!pdesktop::supportedOrigin(local,false));
    }
    void fixtureIsolation()
    {
        const auto mail=pdesktop::home(Service::Mail,true), cal=pdesktop::home(Service::Calendar,true);
        QVERIFY(pdesktop::allowedFixtureNavigation(mail));
        QVERIFY(pdesktop::allowedFixtureNavigation(cal));
        QCOMPARE(pdesktop::classify(Service::Mail,cal,true,true,true),Route::Calendar);
        QCOMPARE(pdesktop::classify(Service::Calendar,mail,true,true,true),Route::Mail);
        QCOMPARE(pdesktop::classify(Service::Mail,cal,true,false,true),Route::Stay);
        QCOMPARE(pdesktop::classify(Service::Mail,cal,true,true,false),Route::Block);
        QCOMPARE(pdesktop::classify(Service::Mail,mail,false,true,true),Route::Block);
        QVERIFY(!pdesktop::allowedFixtureNavigation(QUrl("https://mail.proton.me/")));
        QVERIFY(!pdesktop::allowedFixtureNavigation(QUrl("pdesktop-fixture://local.evil/index")));
    }
};
QTEST_GUILESS_MAIN(NavigationTest)
#include "navigation_test.moc"
