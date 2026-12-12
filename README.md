<br>

<p align="center">
  <img src="src/mac/Resources/cache-dark.png" width="96" height="96" alt="Cache">
</p>

<h1 align="center">Cache</h1>

<p align="center">
  Your Umbrel files, at home on your Mac.
</p>

<p align="center">
  <a href="https://github.com/traf/cache/releases/latest/download/Cache.dmg"><b>Download for Mac</b></a>
  &nbsp;·&nbsp;
  <a href="#how-it-works">How it works</a>
  &nbsp;·&nbsp;
  <a href="SECURITY.md">Privacy</a>
</p>

<br>

Pick folders on your Umbrel and they show up in `~/Cache`, right in Finder. Works offline. Changes sync both ways, straight between your devices. No cloud.

Early days: the Mac app is out, the Umbrel app isn't in the App Store yet.

<br>

## Install

1. On Umbrel, add `https://github.com/traf/cache-umbrel` under App Store → Community App Stores, then install Cache.
2. Open the [DMG](https://github.com/traf/cache/releases/latest/download/Cache.dmg) and drag Cache to Applications.
3. Open it, approve your Mac on Umbrel and check the codes match.
4. Pick your folders and hit **Start syncing**.

macOS 14+ on Apple silicon, macOS 26+ on Intel, umbrelOS 2.0+.

<br>

## How it works

| On your Mac | On your Umbrel |
| :--- | :--- |
| Edit, add or delete files | Same change |
| Add a folder to `~/Cache` | Shared |
| Rename a folder | Renamed |
| Move a folder out of `~/Cache` | Set aside in `Home/.cache-removed` |
| Deselect a folder | Paused, both copies kept |

Connect up to 8 Macs; changes on one reach the others. Nothing syncs until you start, and Cache never deletes a folder on its own. Still, keep a real backup: deletes sync too.

<br>

## Build it yourself

You'll need Xcode 26+ and Python 3.

```sh
python3 scripts/cache run
```

More in [development](docs/development.md).

<br>

## Built on

[Umbrel](https://umbrel.com) for the server, [Syncthing](https://syncthing.net) for the sync and [Sparkle](https://sparkle-project.org) for updates. Cache is an independent project, not affiliated with any of them.

<br>

## Disclaimer

Cache is free and comes as is, with no warranty. Use it at your own risk. We're not responsible for lost files or anything else. See the [license](LICENSE).

<br>

---

<p align="center">
  <sub>
    <a href="docs/folders.md">Folders</a>
    &nbsp;·&nbsp;
    <a href="docs/ignores.md">Ignore rules</a>
    &nbsp;·&nbsp;
    <a href="docs/architecture.md">Architecture</a>
    &nbsp;·&nbsp;
    <a href="LICENSE">MIT</a>
    &nbsp;·&nbsp;
    <a href="src/sync/engine/NOTICE.md">Syncthing notices</a>
    &nbsp;·&nbsp;
    <a href="src/mac/updates/NOTICE.md">Sparkle notices</a>
  </sub>
</p>
