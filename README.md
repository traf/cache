<p align="center">
  <img src="src/mac/Resources/cache-dark.png" width="88" height="88" alt="Cache">
</p>

<h1 align="center">Cache</h1>

<p align="center">Your Umbrel files, at home on your Mac.</p>

<p align="center">
  <a href="#use">Use</a> ·
  <a href="#build">Build</a> ·
  <a href="docs/development.md">Develop</a> ·
  <a href="SECURITY.md">Privacy</a>
</p>

Pick Umbrel folders and they live in `~/Cache`, right in Finder. Work offline. Changes sync both ways over [Syncthing](https://syncthing.net), with no cloud in between.

> **In development.** Not in the Umbrel App Store yet. [Release progress →](docs/release.md)

## Use

1. Install Cache on Umbrel and on your Mac, then approve your Mac with your Umbrel login.
2. Choose folders and select **Start syncing**.
3. Use your files.

| You do this on your Mac | Cache does this |
| --- | --- |
| Edit, add or delete files | Same change on Umbrel |
| Add a folder to `~/Cache` | Shares it with Umbrel |
| Rename a folder | Renames it on Umbrel |
| Move a folder out of `~/Cache` | Moves Umbrel's copy into `Home/.cache-removed` |
| Deselect a folder | Pauses it and keeps both copies |

Nothing transfers before you start, and existing folders are never merged. Cache never deletes a folder on its own.

**Keep a real backup.** Sync spreads deletions, and saved versions cover incoming changes only.

## Build

macOS 14+ (Apple silicon) or 26+ (Intel), Xcode 26+ and Python 3:

```sh
python3 scripts/cache run
```

This fetches the verified engine, builds an unsigned app and opens it. The [Umbrel companion](docs/umbrel.md) needs umbrelOS 2.0+.

## Docs

[Folders](docs/folders.md) · [Ignore rules](docs/ignores.md) · [Architecture](docs/architecture.md) · [Distribution](docs/distribution.md) · [Verification](docs/verification.md)

---

[MIT](LICENSE) · [Syncthing notices](src/sync/engine/NOTICE.md) · [Sparkle notices](src/mac/updates/NOTICE.md) · Third-party names and artwork belong to their owners
