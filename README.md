# Cache

Your Umbrel files, at home on your Mac.

Keep selected folders in `~/Cache`. Work offline. Changes sync automatically in both directions through [Syncthing](https://syncthing.net).

**In development.** Cache is not yet available in the Umbrel App Store. See the [release checklist](docs/release.md).

## How it works

1. Open Cache on your Mac and approve it through your Umbrel login.
2. Choose your folders, then select **Start syncing**.
3. Use your files normally. Deselect a folder to pause it and keep both copies.

Nothing transfers before you start. New folders added directly to `~/Cache` then opt in automatically; new Umbrel folders wait for selection. Existing populated folders are never merged automatically.

**Sync is not a backup.** Edits and deletions travel both ways. Keep an independent backup; saved versions only cover incoming changes.

## Build

Requires macOS 14+, Xcode 26+ and Python 3. From the source folder:

```sh
python3 scripts/cache run
```

This downloads a checksum-verified engine, builds an unsigned development app and opens it. The companion requires umbrelOS 2.0 or later and a separately prepared [Umbrel package](docs/umbrel.md).

## Guide

| Use Cache | Develop Cache |
| --- | --- |
| [Folders and recovery](docs/folders.md) | [Development](docs/development.md) |
| [Ignore rules](docs/ignores.md) | [Architecture](docs/architecture.md) |
| [Privacy and security](SECURITY.md) | [Release checklist](docs/release.md) |

## License

Cache's original code is [MIT licensed](LICENSE). Syncthing remains MPL-2.0; its [license and notices](src/sync/engine/NOTICE.md) ship with the engine. Third-party names and artwork retain their owners' rights.
