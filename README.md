<br>

<p align="center">
  <img src="src/mac/Resources/cache-dark.png" width="96" height="96" alt="Cache">
</p>

<h1 align="center">Cache</h1>

<p align="center">
  Your Umbrel files, at home on your Mac.
</p>

<p align="center">
  <a href="https://github.com/traf/cache/releases/latest"><b>Download for Mac</b></a>
  &nbsp;·&nbsp;
  <a href="#how-it-works">How it works</a>
  &nbsp;·&nbsp;
  <a href="SECURITY.md">Privacy</a>
</p>

<br>

Pick folders on your Umbrel and they live in `~/Cache`, right in Finder. Work offline. Every change syncs both ways, straight between your devices, with no cloud in between.

> [!NOTE]
> **Early release.** The Mac app is ready to download. The Umbrel app isn't in the Umbrel App Store yet. [Progress →](docs/release.md)

<br>

## Install

1. **Umbrel:** install the Cache app.
2. **Mac:** open the [DMG](https://github.com/traf/cache/releases/latest) and drag Cache to Applications.
3. **Pair:** open Cache, approve your Mac on Umbrel and check both show the same code.
4. **Sync:** choose your folders and select **Start syncing**.

Requires macOS 14+ on Apple silicon or macOS 26+ on Intel, and umbrelOS 2.0+.

<br>

## How it works

| On your Mac | On your Umbrel |
| :--- | :--- |
| Edit, add or delete files | The same change |
| Add a folder to `~/Cache` | Shares it |
| Rename a folder | Renames it |
| Move a folder out of `~/Cache` | Sets it aside in `Home/.cache-removed` |
| Deselect a folder | Pauses it and keeps both copies |

Nothing moves until you start syncing, and folders with files in them are never merged. Cache never deletes a folder on its own.

> [!IMPORTANT]
> **Keep a real backup.** Sync carries deletions too, and saved versions only cover incoming changes.

<br>

## Build from source

Needs Xcode 26+ and Python 3.

```sh
python3 scripts/cache run
```

This fetches the verified sync engine, builds the app and opens it. See [development](docs/development.md) for the Umbrel companion and releases.

<br>

## Built on

| | |
| :--- | :--- |
| [**Umbrel**](https://umbrel.com) | Home server, login and storage |
| [**Syncthing**](https://syncthing.net) | Encrypted, device-to-device sync |
| [**Sparkle**](https://sparkle-project.org) | Signed Mac updates |

Cache is an independent project. It isn't made, endorsed or supported by Umbrel, Syncthing or Sparkle.

<br>

## Disclaimer

Cache is free software provided **as is**, without warranty of any kind. You use it at your own risk. The authors aren't responsible for lost, damaged or exposed files, or anything else that comes from using it. See the [license](LICENSE).

<br>

---

<p align="center">
  <a href="docs/folders.md">Folders</a>
  &nbsp;·&nbsp;
  <a href="docs/ignores.md">Ignore rules</a>
  &nbsp;·&nbsp;
  <a href="docs/architecture.md">Architecture</a>
  &nbsp;·&nbsp;
  <a href="docs/distribution.md">Distribution</a>
  &nbsp;·&nbsp;
  <a href="docs/verification.md">Verification</a>
</p>

<p align="center">
  <sub>
    <a href="LICENSE">MIT license</a>
    &nbsp;·&nbsp;
    <a href="src/sync/engine/NOTICE.md">Syncthing notices</a>
    &nbsp;·&nbsp;
    <a href="src/mac/updates/NOTICE.md">Sparkle notices</a>
    <br>
    Third-party names and artwork belong to their owners.
  </sub>
</p>
