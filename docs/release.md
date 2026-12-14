# Release

**1.0.0 · Mac app published on GitHub Releases.** The Umbrel app isn't submitted to the Umbrel App Store yet.

1.0.0 adds folder removal that sets Umbrel copies aside, one-click Mac updates, matching pairing codes, standard Mac installation, safe connection revocation and reboot-stable folder identity. The Mac build is **6**. Versions advance once per release.

**Ship the Mac app** with `cache release` once `main` is pushed and its checks pass. It builds, notarizes and publishes in one step and keeps the tag on the released commit. See [distribution](distribution.md#release). **Update a developer Umbrel** with `cache update`. See [development](development.md#private-updates).

## Prepared

| Area | Evidence |
| --- | --- |
| Source | Generic ignores, MIT code license, fresh noreply history and source/history audits |
| Mac installation | Universal DMG, Applications guard, first-launch setup and private session lock |
| Mac signing | Developer ID; Apple accepted app and DMG; both stapled and locally verified |
| Updates | Sparkle integration, architecture-specific signed feeds; modified feeds and archives rejected |
| Connections | Authenticated revoke/reapprove/replacement flow; files, IDs, pause states and versions preserved |
| Failure recovery | Disposable reboot, lost access, disk-full state writes, collisions and interrupted-operation checks |
| Containers | Both Linux architectures built and tested with disposable volumes; amd64 emulated locally |
| Screenshots | Synthetic companion gallery; no personal files or device screenshots |
| Automation | Read-only CI for source, Mac fixtures and both container architectures; never publishes |

Local evidence is not clean-device or App Store approval. CI has been prepared locally; its hosted runs require a push. Exact artifact checksums and private command logs stay under ignored `.build/distribution` and `.build` output.

## Before public release

- [ ] Verify quarantined install, offline launch after eject, `cache://` callbacks, login and real Sparkle replacement on clean Macs. Include Apple silicon macOS 14 and Intel macOS 26.
- [ ] Complete native accessibility, small-screen, sleep/wake and duplicate-copy checks; verify the development-to-public login transition.
- [ ] Test fresh installation and update through Umbrel's actual lifecycle, Umbrel login and browser setup over plain HTTP. Raw containers do not establish this.
- [ ] On a real Umbrel, move a synced folder out of `~/Cache` and confirm it lands whole in `Home/.cache-removed` and that users can find it in Umbrel's Files app.
- [ ] Verify storage relocation/loss, coexistence with other apps, alternate hostnames/IPs and separate-network relay fallback using disposable data.
- [ ] Keep upstream engine and Sparkle notices; review their advisories again at release time.
- [ ] Review the final source snapshot, public commit metadata and exact Mac/container artifacts. Enable private vulnerability reporting when the repository becomes public.

## Official App Store

Umbrel's official store is closed to new projects for now; they ask new apps to ship through a community store and to [request](https://github.com/getumbrel/umbrel-apps/issues/new?template=app-request.yml) inclusion once people rely on them. Cache ships through [its community store](umbrel.md#community-store) until then.

When submissions reopen, follow Umbrel's `umbrel-package-app` skill: app ID `cache`, no `icon` field, `gallery: []`, the store PR URL in `submission`, and a short justification for `no-new-privileges`. Never invent URLs or image digests to clear lint errors.

## Final review

Review the exact source, artifacts, package diff, screenshots and outstanding device evidence together. Only then request approval to publish and submit. Preparation never authorizes a release.

[Mac distribution](distribution.md) · [Verification](verification.md) · [Umbrel standards](https://github.com/getumbrel/umbrel-apps)
