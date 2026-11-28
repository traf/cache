# Security

Cache is in development. It has not had an independent security audit and is not ready for public installation.

## Boundaries

- Umbrel authenticates the browser. Like Umbrel's own dashboard, Cache's page uses plain HTTP on your network by default and also works over Umbrel's HTTPS. Keep **Require Umbrel login** enabled; Cache has no second account system.
- Pairing requires one explicit approval. Umbrel and the Mac show the same code, so a forwarded link for someone else's device is recognizable, and the Mac names the Umbrel host it opens. The page returns the Mac's one-time secret with the approval through the local `cache://` link, so a website that never received the secret can't forge one. The secret works once, expires after five minutes and never reaches a server or persistent browser storage.
- Syncthing encrypts device-to-device traffic. Administration is authenticated on literal loopback; redirects and HTTP proxies are disabled.
- The companion runs without root, capabilities or Docker access. Its writable scope is app data, temporary storage and the Home folder granted in Umbrel.
- Every approved Mac can access the offered Home catalog. Mac selection controls downloads; it is not a server-side permission boundary against a compromised approved Mac. Each Mac's folder requests travel in its own private channel.

## Privacy

Cache operates without a hosted Cache service or analytics. Syncthing's public discovery and encrypted relays are enabled after setup: discovery can learn device IDs and network addresses; relays can observe connection metadata, not file contents. Local discovery announces the device on the local network. Usage reports, crash reports and automatic router port mapping are disabled.

The Mac checks GitHub's release infrastructure for updates once a day. Downloading and installing wait for the user's click. Feeds and archives require EdDSA signatures; distributed apps require Developer ID and notarization. Update keys remain in the publisher's Keychain. Updates wait for safe engine shutdown and never reset sync state.

Files are ordinary readable copies on each device. Cache does not add encryption at rest; use platform disk encryption and protect both devices. Git folders, environment files and other hidden files inside selected folders are eligible for sync unless excluded by the user's rules.

Private state stays in `~/Library/Application Support/Cache/Sync` on the Mac and `/data` inside the companion. Local `.cacheignore` rules stay local. Build outputs, diagnostics and deployment credentials must never enter a source release or container image.

## Limits

Up to 8 Macs per Umbrel. **Remove** next to a Mac on Umbrel revokes it alone, through authenticated, same-origin consent; the others keep syncing. Revocation keeps files and history; it cannot erase copies already held by a lost Mac. Reapproval is explicit. Interrupted changes retain a private journal and stop sync when state is uncertain.

A compromised Mac, Umbrel account or host OS is outside the transport boundary. Sync propagates deletions; version history is not a complete backup. Only the latest published release will receive security fixes during initial development.

## Reporting

Report vulnerabilities privately through [GitHub](https://github.com/traf/cache/security/advisories/new), not in public issues. Don't include credentials, device identities, filenames or private file contents.
