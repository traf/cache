# Verification

Use disposable folders and identities. Never substitute an existing sync directory or paired device for a fixture.

## Local checks

| Command | Covers |
| --- | --- |
| `swift test` | State, pairing, folder safety, ignores and catalog rules |
| `python3 tests/companion.py` | HTTPS, gateway trust, approval and recovery |
| `python3 tests/folder-catalog.py` | Folder requests, collisions and interrupted operations |
| `node tests/browser-handoff.cjs` | Browser handoff and recovery routing; no UI automation |
| `python3 tests/commands.py` | CLI dispatch, engine verification and update selection |
| `python3 tests/delivery.py` | Private install/update safeguards |
| `python3 tests/access.py` | Scoped developer-update input boundaries |
| `python3 tests/release.py` | Source export and privacy safeguards |
| `python3 tests/version.py` | Shared versions, numeric ordering and failed-edit preservation |
| `python3 scripts/release.py audit` | Source, private files and generic ignore defaults |

## Temporary engines

```sh
CACHE_RUN_SETUP_LAB=1 swift test --filter SetupEngineTests
python3 tests/pairing-lab.py
python3 tests/catalog-lab.py
python3 tests/sync-lab.py
```

These create disposable engines over loopback. The sync lab also runs the live Swift adapter test. Without their fixture environment, `swift test` skips the setup and live-adapter integration cases.

Labs cover selected-only transfer, pause, restart, edits/deletes, conflicts, versions, ignored generated files, ordinary Git files, renames, collisions and interrupted operations. They do not prove native UI behavior or physical-device reliability.

## Release evidence

Record each candidate's revision, platform, architecture, commands, results and unresolved failures in ignored `.build` output. Do not commit device identifiers, folder listings, personal screenshots or installation transcripts.

Public release still requires Umbrel fresh-install/update testing, both Linux architectures, native setup, separate-network transport, recovery, revocation and signed Mac distribution. See [release gates](release.md).
