# Development

## Mac

```sh
python3 scripts/cache run
```

Rebuilds and reopens the unsigned development app in `.build/Cache.app`. The engine download is version-pinned and checksum-verified. The app bundle is rebuilt from explicit inputs; private build paths and debug maps are excluded. Building does not create an identity or pair devices.

To use the shorter command from any directory:

```sh
mkdir -p "$HOME/.local/bin"
ln -s "$PWD/scripts/cache" "$HOME/.local/bin/cache"
```

Add `~/.local/bin` to `PATH` if needed. Refresh the link if the checkout moves.

`cache package` prepares a universal Mac DMG for local review, using separate build output. See [Mac distribution](distribution.md) for installation, signing, compatibility and updates.

## Companion

The [Umbrel guide](umbrel.md) owns the container and package contract. Keep build records and images under `.build`; never use a real Home directory for a disposable test.

## Versions

`VERSION` owns the shared release number. `cache version` checks it against the Mac plist and Umbrel manifest; `cache version patch`, `minor` or `major` advances all three. An explicit newer version also works. Use `python3 scripts/cache` if the shortcut is not installed.

Follow [Semantic Versioning](https://semver.org/):

| Change | Example |
| --- | --- |
| Compatible fix | `0.1.11` → `0.1.12` |
| New features; breaking changes during initial development | `0.1.11` → `0.2.0` |
| First stable compatibility contract | `0.x.y` → `1.0.0` |
| Breaking changes after stability | `1.x.y` → `2.0.0` |

Components are integers: `0.1.10` follows `0.1.9`. Advance once per release, not per edit or local build. Never downgrade or replace a distributed release with different contents. Reissued Mac artifacts need a higher `CFBundleVersion`; this separate build counter also advances with each release.

Builds reject mismatched metadata. Companion bundle preparation also checks the image tag and update target against `VERSION`. Changing a number never builds, deploys or publishes anything. File-preserving migrations remain required even before `1.0.0`.

## Checks

See [verification](verification.md) for unit, browser and temporary-engine checks. Run `python3 scripts/release.py audit` before preparing a source snapshot. The audit reports filenames and categories without printing matched secrets.

## Private updates

These are optional developer tools, not the public installation path. Store users install and update through Umbrel.

| Script | Purpose |
| --- | --- |
| `prepare-umbrel.py` | Prepare a checked local install/update bundle |
| `install-umbrel.py` | Install a reviewed development package through Umbrel |
| `update-umbrel.py` | Verify a baseline, back it up and update through Umbrel |
| `remote.py` | Deliver a prepared bundle using saved SSH settings |
| `access/` | Optional narrowly scoped developer update permission |

`cache update` requires a reviewed bundle and separately authorized access. Connection settings belong in ignored `.build` files; keys belong in the user's SSH configuration. No developer alias, device identity or live installation record belongs in source.

The scoped helper accepts only status, validation and a bounded update. It verifies the current package and image, retains recovery material and never executes uploaded scripts. Broader manifest, mount or permission changes require a newly reviewed install path. Do not expand its sudo permission or install additional services.

## Source layout

Keep the three product areas under `src`, developer commands under `scripts`, fixtures under `tests` and design/implementation notes under `docs`. Share behavior at its existing owner; avoid parallel implementations or generated files in the repository root.
