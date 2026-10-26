# Security

Cache is in development. It has not had an independent security audit and is not ready for public installation.

## Boundaries

- Umbrel authenticates the browser and terminates HTTPS. Keep **Require Umbrel login** enabled; Cache has no second account system.
- Pairing requires one explicit approval and a five-minute, single-use encrypted return to the requesting Mac. The handoff secret stays in browser memory and a URL fragment, never a server request or persistent browser storage.
- Syncthing encrypts device-to-device traffic. Administration is authenticated on literal loopback; redirects and HTTP proxies are disabled.
- The companion runs without root, capabilities or Docker access. Its writable scope is app data, temporary storage and the Home folder granted in Umbrel.
- The approved Mac can access the offered Home catalog. Mac selection controls downloads; it is not a server-side permission boundary against a compromised paired Mac.

## Privacy

Cache operates without a hosted Cache service or analytics. Syncthing's public discovery and encrypted relays are enabled after setup: discovery can learn device IDs and network addresses; relays can observe connection metadata, not file contents. Local discovery announces the device on the local network. Usage reports, crash reports and automatic router port mapping are disabled.

Files are ordinary readable copies on each device. Cache does not add encryption at rest; use platform disk encryption and protect both devices. Git folders, environment files and other hidden files inside selected folders are eligible for sync unless excluded by the user's rules.

Private state stays in `~/Library/Application Support/Cache/Sync` on the Mac and `/data` inside the companion. Local `.cacheignore` rules stay local. Build outputs, diagnostics and deployment credentials must never enter a source release or container image.

## Limits

One Mac per companion. A supported disconnect/revoke flow is still required before public release. A compromised Mac, Umbrel account or host OS is outside the transport boundary. Sync propagates deletions; version history is not a complete backup.

## Reporting

Do not put credentials, identities, filenames or private file contents in public issues. Private vulnerability reporting must be enabled on the GitHub repository before release; until then, no public reporting channel is advertised. See the [release gates](docs/release.md).
