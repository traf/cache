# Release

**Preparation only. Nothing is published or submitted.** Passing local checks is not approval to release.

## Source and privacy

- [x] Generic shipped ignore defaults; local additions never enter source.
- [x] MIT license for original Cache code; retain upstream engine notices.
- [x] Run the source audit and inspect the exact source snapshot; repeat after changes.
- [ ] Initialize public history from the audited source snapshot using a GitHub noreply email. Never import private development history.
- [ ] Review all public commits and author metadata before publication; cleaning current files does not clean earlier commits.
- [ ] Enable private vulnerability reporting and document the supported security-update policy.
- [ ] Confirm redistribution rights for third-party artwork and bundled dependencies.

```sh
python3 scripts/release.py audit
python3 scripts/release.py audit --history
python3 scripts/release.py source
```

The source command works with or without Git and creates a local snapshot without `.git`, runtime state, local rules, credentials or build output. It never creates commits, changes visibility or publishes anything. Automated scanning supplements manual review; it is not a security certification.

## Distribution

- [ ] Advance the shared [release version](development.md#versions); run `cache version` and align image tags.
- [ ] Select a permanent Mac bundle identifier; sign/notarize the app, verify its callback scheme and test installation on a clean Mac.
- [ ] Build and test companion images for `linux/amd64` and `linux/arm64` from the reviewed snapshot.
- [ ] Audit final Mac and container artifacts for private paths, credentials and unintended files.
- [ ] After publishing is authorized, make images publicly pullable and pin the manifest-list digest plus version in Compose.
- [ ] Supply real website, repository, support and store submission URLs. Keep these fields empty until publication is authorized.
- [ ] Run Umbrel's current linter with `--check-images` against the full store, including port-conflict checks.
- [ ] Supply synthetic-data screenshots and the logo through the store PR; do not commit official gallery assets or an embedded manifest icon.

## Product and safety

- [ ] Prove file preservation with disposable tests for external app changes, lost access/storage, full disks and interrupted updates/recovery. Unresolved data-loss risks block release.
- [ ] Provide a supported disconnect/revoke/re-pair flow for a replaced or lost Mac.
- [ ] Verify fresh install, authenticated HTTPS setup, explicit folder selection and two-way transfer through Umbrel's lifecycle.
- [ ] Verify update, restart, storage relocation/loss and removal preserve identities, selections and source files.
- [ ] Test different hostnames/IPs, coexistence with other apps, direct LAN transport and separate-network relay fallback.
- [ ] Test pause, offline use, collisions, interrupted transfers/renames, conflicts and saved-version restoration.
- [ ] Verify native accessibility, small screens, sleep/wake and login behavior.
- [ ] Recheck Syncthing advisories and pinned dependencies immediately before release.

The approved Mac can access the Home catalog; selection is not a separate server permission. Document this scope and discovery/relay privacy tradeoffs clearly. Keep tests isolated from real user files.

## Approval

Review the exact source snapshot, Mac artifact, multi-architecture image digest, package diff, screenshots and test evidence together. Only then request explicit approval to publish and submit.

Standards: [Umbrel App Store](https://github.com/getumbrel/umbrel-apps) · [Packaging](https://github.com/getumbrel/umbrel-apps/blob/master/.agents/skills/umbrel-package-app/SKILL.md) · [Verification](https://github.com/getumbrel/umbrel-apps/blob/master/.agents/skills/umbrel-test-app/SKILL.md)
