# Architecture

```text
src/
  mac/               Native menu-bar app and shared components
  sync/              Syncthing adapter, identity and storage safety
  umbrel/            Companion, browser setup and Umbrel package
scripts/             Engine download and app build
tests/              Disposable fixtures and core tests
docs/               Design, architecture and verification
.build/              Generated artifacts only
```

## Native app

`CacheApp` owns the accessory-only AppKit lifecycle. `MenuBarController` retains one status item and borderless panel. `MenuBarPanel` routes every page through that panel; navigation persists while hidden. `Theme`, `PanelPage`, `SwitchRow` and `CacheMenu` provide shared glass, layout, full-row switches and native menus.

`AppModel` consumes real `SyncCoordinator` snapshots. Unknown, stale, paused, offline or failed state cannot imply a successful sync. Transfer rates use actual counters; folder selection is a draft until the configuration write succeeds.

`EngineSession` owns the bundled, checksum-verified Syncthing process and private state under `~/Library/Application Support/Cache/Sync`. Initial setup requires consent before generating an identity or opening connections. Config and session files are private to the user; secrets are not included in pairing files. Authorized sessions restore after configuration, peer and path checks. Quitting waits for the child to stop; closing the panel leaves it running. Login registration is a separate opt-in macOS action.

## Pairing and storage

1. The Mac opens Cache through Umbrel's authenticated gateway, over plain HTTP like Umbrel's dashboard. A one-time secret stays in the URL fragment and process memory.
2. One explicit browser approval creates or updates the authorized peer and returns its public identity and Home catalog in the same response. There is no separate credential or exchange endpoint.
3. The page returns the secret with the offer through the local `cache://` link; the Mac checks the secret and that the offer names this Mac. The five-minute, single-use binding prevents another callback from substituting a peer. No browser crypto is needed, so it works over plain HTTP. This small handoff is Cache-owned integration code, not Syncthing's pairing protocol.
4. The Mac presents one folder list, all checked initially as a draft. Start syncing requires a real pending offer from the approved Syncthing peer, safe destination names, distinct roots and disk headroom. Saved deselections persist.

Selected folders use complete local copies under `~/Cache`. New populated destinations are refused. Deselecting pauses the Syncthing folder, retaining its index, marker and both file copies. Reselecting verifies the marker and resumes the same configuration. An uncertain configuration-write outcome stops the engine and retains its state for recovery.

New folders use Syncthing's standard `.stfolder`, created and managed by Syncthing and automatically excluded from transfers. Cache writes no custom marker contents. Existing private installations keep their original `.cache-source-*` markers and checks; no migration, rename or cleanup runs automatically.

New folders enable two-way sync and five incoming versions. Existing settings are preserved. Version history covers incoming changes, not every local edit or drive failure. Recover files displays Syncthing's archive on each device and requests restoration through its native API; Cache never reads, copies or removes archived file contents. Umbrel backup setup remains a secondary link. An existing-folder merge workflow is not implemented.

## Companion

`server.py` serves setup and recovery behind Umbrel login, over the HTTP or HTTPS scheme Umbrel's gateway reports. Mutations are limited to `/api/connect`, `/api/recovery/restore` and `/api/recovery/restore-deleted`, with same-origin CSRF protection. Recovery accepts one authorized folder, archived relative path and exact version returned by Syncthing. It never proxies arbitrary engine requests. `engine.py` configures one Syncthing child through its supported API. The home page lists shared folders. `/recover` loads saved versions separately, groups files by location and offers a reversible system-file filter. Archives load on entering recovery, changing folders or restoring; the browser does not poll transfers. The Mac uses its existing loopback `EngineAdmin` client for local recovery.

The package mounts Umbrel Home at `/umbrel-home`. Visible immediate directories form the catalog, with IDs assigned when first shared and retained through coordinated renames. Syncthing markers protect unavailable roots. Hidden entries, symlinks and loose files are excluded. Each approved Mac gets the catalog and selects its own downloads into `~/Cache`. All are initially checked without activating sync. Saved deselections persist. Sources remain outside app data; there is no host networking, Docker socket or elevated capability.

After Home approval, the companion checks for new immediate folders every 15 seconds through the existing server maintenance loop. It offers additions to the same peer through Syncthing, preserving existing folder settings and pause state. The Mac checks local change stamps each second and refreshes the catalog when they change, while requests are pending or after five seconds. New remote entries remain unselected after the initial selection; new local folders opt in after Start syncing. Offline lists and in-progress choices are preserved. Selected-folder sizes follow the local index; unselected folders retain their last known size, or show size unavailable, because Syncthing does not provide their index before acceptance. Missing roots are followed only when the saved directory identity proves a local rename. Replaced or ambiguous roots are rejected.

Local additions and renames use two single-writer manifests in a private Syncthing share. New folders wait for Umbrel acknowledgement and local ignore setup; collisions never merge. See [folder coordination](folders.md).

Engine administration is authenticated literal loopback on both devices, with redirects and HTTP proxies disabled. Public discovery and encrypted relays are disclosed during setup; automatic router port mapping, usage reporting and crash reporting are off. Tailscale is not required by the protocol. Remote and relay operation still need verification on separate networks.

## Responsibility boundary

- **Umbrel:** browser authentication, TLS termination, container lifecycle, storage grants, backups, Rewind recovery and normal store updates. Cache has no account system, certificate issuer or public cloud service.
- **Syncthing:** device identities, TLS transport, discovery, relays, indexing, file transfer, conflicts and version history. Cache uses the upstream binary and REST API; it does not implement these protocols or resolve conflicts automatically.
- **Cache:** approval handoff, safe mapping of authorized folders, protection of local admin credentials, UI and dependency packaging. These integration responsibilities still require maintenance and security review.

Home is the companion's read/write permission scope. Mac selections control local copies; they are not per-folder server permissions. Do not claim otherwise. Admin APIs stay on literal loopback, and both configuration and status share one authenticated transport with redirects and proxies disabled.

Engine updates ship with reviewed Cache releases. Self-updating binaries would invalidate the bundle's checksum and future code signing. The Mac build rejects cached engines whose provenance or contents no longer match the pinned release. The companion pins its upstream image by digest. Release maintainers still need to track upstream security fixes; these checks are not an update service.

## Prototype limits

- Up to 8 Macs per Umbrel; up to 256 Home folders
- Reinstalling Cache on Umbrel is handled by reconnecting (see [folders](folders.md#reinstalling-cache-on-umbrel)); legacy empty approvals need one Home approval
- Basic real-device download has been observed; separate-network relays, conflicts, removal and recovery need broader verification
- No published image, store submission, Mac signing/notarization or independent security review
- Private SSH delivery is development tooling, not the distribution/update system for users

See [verification](verification.md) and [install gates](umbrel.md).
