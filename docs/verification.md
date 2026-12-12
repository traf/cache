# Verification

Use disposable folders and identities. Never substitute an existing sync directory or paired device for a fixture.

## Local checks

| Command | Covers |
| --- | --- |
| `swift test` | State, pairing, folder safety, ignores and catalog rules |
| `python3 tests/companion.py` | Gateway trust, HTTP and HTTPS origins, approval and recovery |
| `python3 tests/folder-catalog.py` | Folder requests, collisions and interrupted operations |
| `python3 tests/macs.py` | Several Macs: sharing, private channels and single-Mac upgrades |
| `node tests/browser-handoff.cjs` | Browser handoff and recovery routing; no UI automation |
| `python3 tests/commands.py` | CLI dispatch, engine verification and update selection |
| `python3 tests/package-mac.py` | Bundle allowlist, architecture/OS requirements, staging and interrupted packaging preservation |
| `python3 tests/mac-release.py` | Changed candidates, failed notarization, private receipts and architecture feeds |
| `python3 tests/delivery.py` | Private install/update safeguards |
| `python3 tests/access.py` | Scoped developer-update input boundaries |
| `python3 tests/release.py` | Source export and privacy safeguards |
| `python3 tests/version.py` | Shared versions, numeric ordering and failed-edit preservation |
| `python3 scripts/release.py audit` | Source, private files and generic ignore defaults |

## Temporary engines

```sh
CACHE_RUN_SETUP_LAB=1 swift test --filter 'SetupEngineTests|SessionRestartTests'
python3 tests/pairing-lab.py
python3 tests/catalog-lab.py
python3 tests/connections-lab.py
python3 tests/macs-lab.py
python3 tests/reinstall-lab.py
python3 tests/restore-lab.py
python3 tests/sync-lab.py
```

These create disposable engines over loopback. The sync lab also runs the live Swift adapter test. Without their fixture environment, `swift test` skips the setup and live-adapter integration cases.

Session restart checks simulate changed device numbers and verify files, markers,
identities, pause state and saved versions. Legacy migration keeps exact recovery
copies; uncertain identities and failed recovery writes leave sync stopped.

Connection checks cover failed journal creation, disk-full state writes, restart,
revocation, explicit reapproval and a replacement Mac without resetting files,
identity, folder IDs, markers, pause state or versions. Container fixtures also
check authenticated revocation and restart on both architectures.

`swift test --filter InstallationTests` checks install locations, symlink escapes and repeated uninstalled launches without opening or changing a session. Packaging fixtures simulate signing and disk-image failures; the real DMG still needs signature/container inspection and clean-Mac testing before release.

Labs cover selected-only transfer, pause, restart, edits/deletes, conflicts, versions, ignored generated files, ordinary Git files, renames, collisions and interrupted operations. They do not prove native UI behavior or physical-device reliability.

## Release evidence

Record each candidate's revision, platform, architecture, commands, results and unresolved failures in ignored `.build` output. Do not commit device identifiers, folder listings, personal screenshots or installation transcripts.

Public release still requires Umbrel fresh-install/update testing, both Linux architectures, native setup, separate-network transport, recovery, revocation and signed Mac distribution. See [release gates](release.md).
