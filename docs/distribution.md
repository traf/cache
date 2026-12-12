# Mac distribution

## Install

1. Download the signed, notarized DMG from a published release.
2. Drag **Cache** onto **Applications**, eject the image and open Cache.
3. Approve the Mac through Umbrel, choose folders and select **Start syncing**.

Finder owns installation. A distribution copy outside `/Applications` or `~/Applications` shows **Install Cache** inside the menu-bar panel; it cannot restore sync, pair or register for login. First setup opens automatically. Configured launches restore quietly. **Launch at login** is opt-in.

| Location | Purpose |
| --- | --- |
| `Applications/Cache.app` | Replaceable app and bundled engine |
| `~/Library/Application Support/Cache/Sync` | Private identity, configuration, indexes and recovery |
| `~/Cache` | Users' files and existing markers |

Replacing or removing the app never resets the other two locations. Remove a lost Mac from the Macs list on Umbrel; uninstalling alone does not revoke access.

## Compatibility

The universal package requires **macOS 14+ on Apple silicon** or **macOS 26+ on Intel**. These are verified binary requirements, including Syncthing and Sparkle helpers. Clean-machine checks on the minimum versions remain required. Never lower a binary's declared minimum to claim support.

Public builds use `io.github.traf.cache`; development builds use `local.cache.mac`. Both retain the same private session directory. A kernel-held lock prevents simultaneous access. Public builds read only the old Umbrel hostname preference. For the first development-to-public transition, quit the development copy and turn off its login item before installing; opt into login again in the public app. Ordinary public updates keep the identifier unchanged.

## Release

Every push to `main` releases, unless it only changes docs or tests; **Actions → Release → Run workflow** also starts one from the web or the GitHub app. It bumps the version when the current one is already out, runs every check on that commit, then runs `cache release` on a GitHub Mac and publishes the Umbrel image and [community store](umbrel.md#community-store). Running it again after a failure retries the same version. Signing secrets live in the `release` environment, which only `main` can use. `cache setup-release` copies them from a Mac once without printing them: the Developer ID identity, an App Store Connect API key with the Developer role (it can only notarize, unlike an app-specific password), the update key and the store's deploy key. If any leak, revoke the certificate or API key with Apple and run setup again for new deploy and update keys.

The same command also works locally:

```sh
cache release
```

One command builds, signs, notarizes and publishes the Mac app to GitHub Releases. It stops unless the checkout is clean, pushed to `main` and its checks passed, and unless the build number beats the published one. The `v<version>` tag always points at the released commit. Pass `--identity` and `--profile` once; they're remembered in ignored `.build/mac-release.json`.

To ship locally: commit, run `cache version minor` (1.2 → 1.3), push, wait for checks, then `cache release`. On GitHub Actions the update key comes from `CACHE_UPDATE_KEY_FILE` and is checked against the app's public key before anything is signed.

## Prepare by hand

```sh
cache package
cache package --identity CERTIFICATE_SHA1 --output .build/distribution/candidate
cache notarize .build/distribution/candidate --output .build/distribution/notarized --profile PROFILE --identity CERTIFICATE_SHA1
cache appcast .build/distribution/notarized --output .build/distribution/release
```

Use `python3 scripts/cache` when the shortcut is not installed. Commands publish nothing. Every output directory must be new; interrupted work stays available. Without a signing identity, packaging creates an ad-hoc preview only.

| Tool | Responsibility |
| --- | --- |
| `scripts/mac/package.py` | Universal bundle, explicit file allowlist, dependency checks, nested signing and DMG |
| `scripts/mac/notarize.py` | Exact candidate checks, Apple submissions, app/DMG stapling and Gatekeeper checks |
| `scripts/mac/appcast.py` | Signed archive, separate architecture feeds and final checksums |
| `scripts/mac/tools.py` | Checksum-pinned upstream Sparkle tools |
| `scripts/mac/publish.py` | `cache release`: guards, the three steps above and GitHub publishing |
| `scripts/mac/dmg.py` | The dark drag-to-Applications window |

Builds use separate `.build/mac-universal` and `.build/engine-universal` output. Staging copies bytes without local filesystem metadata. `package.json` binds the exact app and image hashes. Notarization requires **Accepted** for both app and DMG; receipts remain private. A failed run never produces a completed release record. Retain its receipts for inspection, then use a fresh output directory to retry.

Keep the Developer ID certificate and notarization credentials in Keychain. Apple's signature exposes the certificate's publisher name. The `cache-updates` Keychain account holds the EdDSA private key; only its public key and HTTPS feed URL belong in `src/mac/updates/config.json`. macOS may ask to authorize Sparkle's signing tool. Never export keys into the repository. Keep an offline backup of the update key (`generate_keys --account cache-updates -x <file>`) in a password manager: without it, installed copies cannot auto-update and must install the next release by hand. The key was replaced in 1.2 for that reason.

## Updates

[Sparkle 2](https://sparkle-project.org/documentation/) verifies and replaces the app. Cache presents checks, progress and install actions inside its existing panel. Cache checks quietly once a day and shows **Update to x.y.z** in the panel when a signed update exists. One click downloads, stops sync safely, installs and reopens. Background checks never open the panel or report failures; automatic downloads and system profiling stay disabled. Checking contacts GitHub and its download infrastructure, which can observe request metadata.

Feeds and archives require EdDSA signatures; app releases also require Developer ID and notarization. Each architecture gets its own signed feed and minimum OS requirement. Publish both feeds beside the exact DMG and checksums in the approved GitHub release. Do not edit a signed feed or artifact afterward.

Setup, selection changes and restoration block update checks. Installation uses the normal quit path and waits for the engine to stop; a failed stop cancels termination. Replacement never owns user files or private sync state. Disposable tests cover the stop gate, retained state, signature tampering and interrupted packaging. Actual Sparkle replacement, quarantine, offline first launch and login still need clean-Mac verification before shipping.

References: [Apple distribution](https://developer.apple.com/documentation/xcode/packaging-mac-software-for-distribution) · [Notarization](https://developer.apple.com/documentation/security/customizing-the-notarization-workflow) · [Release checks](release.md)
