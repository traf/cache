<p align="center">
  <img src="src/mac/Resources/cache-dark.png" width="88" height="88" alt="Cache">
</p>

<h1 align="center">Cache</h1>

<p align="center">Your Umbrel files, at home on your Mac.</p>

<p align="center">
  <a href="https://github.com/traf/cache/releases/latest">Download</a> ·
  <a href="#use">Use</a> ·
  <a href="#build">Build</a> ·
  <a href="docs/development.md">Develop</a> ·
  <a href="SECURITY.md">Privacy</a>
</p>

Pick Umbrel folders and they live in `~/Cache`, right in Finder. Work offline. Changes sync both ways over [Syncthing](https://syncthing.net), with no cloud in between.

> **Early release.** The Mac app is on [Releases](https://github.com/traf/cache/releases/latest). The Umbrel app isn't in the Umbrel App Store yet. [Progress →](docs/release.md)

## Use

1. Install Cache on Umbrel. On your Mac, open the [DMG](https://github.com/traf/cache/releases/latest) and drag Cache to Applications.
2. Open Cache and approve your Mac on Umbrel. Check that both show the same code.
3. Choose folders and select **Start syncing**.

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

## Built on

- [Umbrel](https://umbrel.com) runs the home server, login and storage.
- [Syncthing](https://syncthing.net) moves your files, encrypted, device to device.
- [Sparkle](https://sparkle-project.org) delivers signed Mac updates.

Cache is an independent project. It isn't made, endorsed or supported by Umbrel, Syncthing or Sparkle.

## Disclaimer

Cache is free software provided **as is**, with no warranty of any kind. You use it at your own risk. The authors aren't responsible for lost, damaged or exposed files, or anything else that happens from using it. See the [license](LICENSE).

## Docs

[Folders](docs/folders.md) · [Ignore rules](docs/ignores.md) · [Architecture](docs/architecture.md) · [Distribution](docs/distribution.md) · [Verification](docs/verification.md)

---

[MIT](LICENSE) · [Syncthing notices](src/sync/engine/NOTICE.md) · [Sparkle notices](src/mac/updates/NOTICE.md) · Third-party names and artwork belong to their owners
