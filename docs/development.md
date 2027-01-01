# Development baseline

This source builds C++20 Qt Widgets/WebEngine independent development windows for Mail and Calendar. No account login, external-browser routing, unsupported popups, downloads, Pass and Lumo or release distribution is part of this baseline.

## Local Flatpak (preferred)

Use a non-root Linux user with Flatpak, flatpak-builder, a running user D-Bus session and a Wayland compositor. The provisional development ID is `io.github.izbhle.pdesktop.Dev`. It is not a final product/store ID.

The manifest selects org.kde.Platform//6.12 and org.kde.Sdk//6.12. KDE's qt6.12 runtime incorporates WebEngine including Flatpak-specific Chromium sandbox patches; no separate BaseApp is included. The x86_64 runtime and SDK refs were queried on 2027-01-01. See [KDE runtime source](https://invent.kde.org/packaging/flatpak-kde-runtime/-/tree/qt6.12), [sandbox patch](https://invent.kde.org/packaging/flatpak-kde-runtime/-/blob/qt6.12/patch/chromium-flatpak-add-initial-sandbox-support.patch), and [Flatpak sandbox permissions](https://docs.flatpak.org/en/latest/sandbox-permissions.html). Runtime branches receive updates; review support/security status before future builds, and record exact resolved commits for evidence. The app module builds checked-out local source with no network fetches in the build commands.

From the checked-out revision:

```sh
flatpak remote-add --user --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo
flatpak-builder --user --install --install-deps-from=flathub --force-clean /tmp/pdesktop-dev-build io.github.izbhle.pdesktop.Dev.json
flatpak run --user io.github.izbhle.pdesktop.Dev
```

The development manifest explicitly requests network (genuine web page), Wayland (window), and DRI (rendering). KDE 6.12's runtime exports additional narrow defaults observed at local install: read-only `xdg-config/kdeglobals` and session-bus talk to `com.canonical.AppMenu.Registrar`, `org.kde.kconfig.notify`, and `org.kde.KGlobalSettings`. Verification prints actual installed permissions; no X11 fallback, unrestricted host/home filesystem mount, broad bus/device access, or sandbox-disabling flags. It uses no custom privileged native API or WebChannel. The profile uses exact HTTPS Mail, Calendar and genuine account origins for top-level pages (account stays in its originating window for legitimate unauthenticated redirects). Explicit user-directed cross-service links and target-blank requests relay to the destination window; unsolicited cross-service redirects, unknown navigation/popups, same-service popups (to retain their source page) and external protocols are blocked. The Services menu reopens or focuses each service independently. Chromium handles TLS, site isolation and subresources. Downloads and permission requests are denied for this baseline. Authentication is not tested or required; do not enter credentials during baseline verification.

Persistent development data is stored in the application's private app data location, with shared normal general-services profile (the existing historical mail storage name), separate Mail and Calendar smoke profiles and deterministic fixture profiles. The Flatpak ID is distinct and the fixture never accesses a real account.

## Repeatable checks

The CI workflow checks out the exact PR head (or main push), runs a source-first local Flatpak build invoking CTest, installs the resulting development app in the runner, and runs its real entry point under headless Weston Wayland. No artifact is uploaded or published.

To reproduce on a disposable development machine with Flatpak, flatpak-builder, elfutils, Weston and dbus-run-session:

```sh
dbus-run-session -- bash scripts/verify-local.sh
```

This opens the fixture three times (write and read a unique nonce in persisted local storage, verify a disallowed top-level navigation retained the originating document, then verify the nonce is absent in a distinct fixture profile, all with network explicitly disabled) and opens the real Mail and Calendar landing pages without signing in in a separate smoke profile, requiring successful HTTPS status and visible Proton sign-in page semantics, not an arbitrary or error document. The additional network-disabled router fixture verifies bidirectional links and target-blank native clicks and reuse, same-service popup blocking, latest queued and in-flight destination, same-service navigation, source DOM/history, blocked unknown and lookalike navigation, actual loaded subframe non-routing and independent window close/reopen. Each invocation must bind Qt’s typed page renderer PID to its exact kernel process record, recheck it after the document probe, and verify Seccomp filter mode, NoNewPrivs and a deeper PID namespace than the application. Chromium zygote child argv is not a reliable renderer identity; the typed Qt renderer API plus exact kernel PID binding is used instead. An inaccessible or ambiguous renderer is a failure, not a bypass. The genuine-page smoke has a bounded timeout. Do not log page contents, query strings, tokens or screenshots containing account information. No sandbox-disabling flags are allowed. The app refuses root and external Chromium/security overrides.

The CI Wayland compositor does not establish KDE Plasma-specific behavior or real GPU support. Record the actual platform and no-account rendering test outcome rather than claiming broad compatibility. The real page is externally hosted, so a failed network or unsupported browser check remains an explicit unresolved case until verified. User-facing release readiness, sign-in, SSO, portal file dialogs, Pass isolation, physical Plasma tray and real Proton notification delivery are not established by this task.

For a native development build (not supported distribution), use Qt 6.8+ with Widgets, WebEngine, Svg and Test, CMake and Ninja. Configure `cmake -S . -B build -G Ninja`, build with `cmake --build build`, and run `ctest --test-dir build --output-on-failure`. These native checks alone do not verify Flatpak permissions or its nested renderer sandbox.

## Tray and local activation

Each started Mail or Calendar window has its own native Qt tray menu (show, hide, stop, quit). Closing hides only when the corresponding registration is confirmed by the watcher; its page remains Active. Without a tray, normal close stops the service and remaining windows still offer service/quit controls. A lost host or registration makes affected hidden windows visible. Actual Wayland focus is best-effort. The only new Flatpak grant is talk to `org.kde.StatusNotifierWatcher`; Qt 6.12 registers unique bus connections, no unrestricted bus or KDE wildcard ownership. The implementation positively matches a single new process-local Qt 6.12 tray backend connection handle observed around creating the native item to watcher registrations and fails visible if not observable on a different backend. Native launcher repeat activation uses a user-only local Unix socket and kernel file lock before creating the shared development profile; no TCP listener or additional bus grant. Fixture and smoke storage remain separate.

The CI host installs python3-dbus and python3-gi to run a disposable StatusNotifier watcher/host on its own test session bus. It verifies actual distinct registered items and menu actions, while the actual installed app runs deterministic no-network lifecycle checks, watcher loss/recovery, separate process activation and verified hidden renderer/DOM/history. Headless Weston and this protocol fixture are not actual KDE Plasma tray/background delivery, notification, login or suspend/network acceptance.

## Private notifications (development only)

The native Services menu allows private notifications for the currently visible exact service origin; default is denied. Consent is session-local and resets on stop, renderer termination, revoke or leaving that service origin. Account/auth origins and all other permission types are denied. Notifications are forwarded via the standard scoped XDG Notification portal with fixed service title/body, original local icon (SVG source rendered to a standard 128×128 PNG inside the SDK), open/dismiss actions and opaque local IDs; no site sender, body, title, URL, tag or remote icon is sent or logged. A portal acknowledgment indicates accepted delivery request, not proof of actual display; the portal does not notify arbitrary native dismissals, so records are bounded to 16, expire after two minutes and are removed on web close, explicit dismiss, renderer loss, stop, revoke or quit. Same-origin nonempty tag withdraws the older portal notice without dispatching a redundant web close on Chromium’s replaced notification controller. No web push is enabled. Mail's optional new-notification dot is **not** an unread count; numeric count remains unknown, cleared on explicit activation or invalidation. The fixture uses actual secure-context WebEngine Notification API and a disposable local notification portal receiver, no network/credentials. Real Proton account delivery, physical Plasma integration, background wake/suspend and numeric count are not established by this development fixture.
