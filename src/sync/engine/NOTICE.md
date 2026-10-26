# Syncthing

Cache uses unmodified Syncthing 2.1.7, licensed under MPL-2.0.

- Source: https://github.com/syncthing/syncthing/tree/v2.1.7
- Release: https://github.com/syncthing/syncthing/releases/tag/v2.1.7
- Full license and author notices are copied from the verified archive into the app.
- Archive SHA-256 values in `release.json` were checked against the official GitHub release metadata and the signed checksum manifest on 2026-10-24. The manifest verified with the current official Syncthing release key, fingerprint `FBA2 E162 F2F4 4657 B38F 0309 E566 5F9B D597 0C47`. The additional legacy signature was not checked because its key is absent from the current published key file.
- The ARM64 release was inspected without starting sync: Go 1.27.3, `golang.org/x/net` 0.60.0 and `golang.org/x/crypto` 0.57.0 replace the affected versions bundled in 2.1.6.
- No upstream code has been modified. Before distribution, review all bundled dependency notices, preserve MPL notices, provide covered source and any modifications as required, and verify signing/notarization and updater behavior.

This is a local prototype, not a distribution license audit or a signed release.
