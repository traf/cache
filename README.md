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

Keep selected Umbrel folders in Finder, inside `~/Cache`. Work offline. Changes sync both ways through [Syncthing](https://syncthing.net).

**In development** · Not yet available in the Umbrel App Store. [Release progress →](docs/release.md)

## Use

1. Open Cache on your Mac and approve it through your Umbrel login.
2. Choose your folders, then select **Start syncing**.
3. Use your files normally. Deselect a folder to pause it and keep both copies.

Nothing transfers before you start. After setup, new folders in `~/Cache` sync automatically; new Umbrel folders wait for selection. Existing populated folders are never merged automatically.

Edits and deletions travel both ways. **Keep an independent backup.** Saved versions cover incoming changes only.

## Build

Requires macOS 14+, Xcode 26+ and Python 3. From the source folder:

```sh
python3 scripts/cache run
```

Downloads the verified engine, builds an unsigned app and opens it. The [Umbrel companion](docs/umbrel.md) requires umbrelOS 2.0+ and a separately prepared package.

## Docs

[Folders & recovery](docs/folders.md) · [Ignore rules](docs/ignores.md) · [Architecture](docs/architecture.md) · [Verification](docs/verification.md)

---

[MIT](LICENSE) · Syncthing: [MPL-2.0 & notices](src/sync/engine/NOTICE.md). Third-party names and artwork retain their owners' rights.
