# Third-party notices and scope

PDesktop source is GPL-3.0-or-later. See [LICENSE](LICENSE). The source uses Qt Core, Widgets, WebEngineWidgets and Qt Test through the externally supplied Qt library modules in the KDE SDK/runtime. Qt provides GPL/LGPL licensing options; Qt WebEngine includes Chromium and numerous components licensed separately. See [Qt licensing](https://doc.qt.io/qt-6/licensing.html), [Qt WebEngine licensing](https://doc.qt.io/qt-6/qtwebengine-licensing.html) and the notices shipped with the actual installed runtime. No Qt or Chromium source is incorporated into this repository.

The source-first development manifest depends on existing org.kde.Platform and org.kde.Sdk refs; it does not redistribute those runtimes. Their license and notice files are not stripped by the manifest. No third-party artwork or web client source is bundled. Proton web services and marks are third-party property. The app loads genuine hosted content without repackaging it. No credential collection or proprietary Proton API is included.

Before any actual distribution, audit the exact selected runtime and any bundled dependencies, preserve their notices, and satisfy applicable corresponding-source/relink obligations. This development baseline has no distribution authority.
