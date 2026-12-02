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

## Publication package

Before the Umbrel App Store submission:

- Public `traf/cache` source. The Mac DMG, both signed appcasts and checksums are on the 1.0.0 release.
- Public `linux/amd64` and `linux/arm64` images: run the **Companion image** workflow by hand, make the `ghcr.io/traf/cache` package public, then pin the tag and digest from its summary in Compose.
- Website, repository, support and Mac download URLs point at the public repository and its latest release.
- A real store PR URL in `submission`. Attach the logo (the 824 px tile of `cache-dark.png`); Umbrel makes the gallery.
- Passing current store lint with `--check-images`, using the complete store checkout.

The current store lint reports only the unset image digest and empty `submission`, with no cross-app port conflict. `no-new-privileges` needs a short justification in the store PR. Never invent URLs or image digests to clear preparation errors.

## Final review

Review the exact source, artifacts, package diff, screenshots and outstanding device evidence together. Only then request approval to publish and submit. Preparation never authorizes a release.

[Mac distribution](distribution.md) · [Verification](verification.md) · [Umbrel standards](https://github.com/getumbrel/umbrel-apps)
