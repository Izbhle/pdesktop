# Development change notes

## Unreleased — first baseline

- Opens the genuine Proton Mail web page in an independent Linux development window with its own local browser profile. Lumo, Pass, desktop integrations and sign-in compatibility testing are not included yet.

- Adds Calendar alongside Mail in its own development window. Choose either service from the Services menu; supported cross-service links open the corresponding window without replacing the originating page.

- Keeps Mail and Calendar running independently in the tray when available. Restore, hide or stop each service, or quit the suite; losing the tray restores reachable windows. Launching again restores the existing suite rather than opening a competing profile.

- Adds explicitly enabled, private Mail and Calendar desktop notifications. Notices contain generic service labels only and can restore or dismiss the active service. Mail may show a new-notification dot; it is not an unread count.

- Adds Lumo as an independent on-demand window alongside Mail and Calendar. Open it from the Services menu; supported service links preserve the originating window. Closing Lumo stops its page rather than keeping it in the tray. Real login or chat activity is not part of this development test.

- Prepares development-only checks for a future separate Drive companion. Drive sign-in, browsing of real files, writes, sync and offline access are not available in PDesktop yet.

- Corrects service-window, suite and tray icon artwork and native notification consent. Explicit per-service website consent persists in the isolated local profile and can be revoked. The desktop notification permission remains separate; an authorized Mail web event can set a new-notification indicator even when native delivery is denied, never an unread count.
