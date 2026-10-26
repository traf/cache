# Local folders

## File safety

Preserving users’ files takes priority over availability, speed and release timing.

- External app installs, permission changes, unavailable mounts, replaced roots,
  full disks and interrupted writes are faults—not permission to delete, merge,
  overwrite or take ownership of existing files.
- Validate changes before saving configuration. Isolate an invalid new folder
  only when existing mappings remain provably safe; otherwise stop sync and
  retain the state needed for recovery.
- Never recreate markers, reset indexes, discard conflicts or versions, or run
  automatic cleanup to make a broken configuration appear valid.
- Before recovery changes private configuration, preserve exact rollback copies
  and verify the current state. Retain interrupted-operation journals. Recovery
  must not change user files or other apps’ permissions to make Cache work.
- Exercise failures and restarts with disposable fixtures. Check file contents,
  folder identity, permissions, selections and history—not just a successful
  command. Unresolved risks of unintended data loss block release.

Normal two-way sync still carries user edits and deletions between selected
folders. Missing storage or failed access must never be treated as a user deletion.

## Behavior

Cache checks local root/reply metadata each second, uses a one-second watcher delay
only for private catalog messages, and handles changed requests on Umbrel each
second. Full Home discovery stays on its 15-second interval. File-transfer
settings are unchanged. Mac folder rows remain visible while status refreshes.

After Start syncing, ordinary folders added directly to `~/Cache` are offered to
the paired Umbrel automatically. Existing Umbrel folders still use the picker;
deselecting pauses their native share and keeps both copies. Hidden folders and
symlink roots are not discovered. Loose files at the Cache root are not shared.

New Home folders need read, write and search access before entering the shared
catalog. A failed preflight leaves existing mappings and transfers running.
Cache reports the affected folder; it never changes ownership or permissions.
Previously shared folders still stop sync if their access or marker cannot be
verified. Cache never creates or repairs Syncthing markers.

Renaming a selected or retained local folder keeps its Syncthing folder ID,
index, marker, pause state and version history. Cache follows its filesystem
identity and asks Umbrel to rename the matching Home folder. A destination that
already exists is refused, including case-insensitive name collisions. Cache
does not merge or delete folders to resolve a collision.

Both apps need the folder-catalog update. The Mac can follow a local rename with
an older companion, but Activity reports that Umbrel needs updating. No new
local share starts until Umbrel acknowledges its empty destination and the Mac
has installed `.cacheignore` through the native `.stignore` include.

## Configuration

- `src/mac/EngineFolders.swift` discovers and follows local directory identities
- `src/sync/FolderCatalog.swift` defines bounded configuration messages
- `src/umbrel/catalog.py` validates requests and journals directory changes

Two single-writer JSON files travel in one private native Syncthing share beside
the engine directory. Only the already approved peer participates. The share
excludes every other filename and never contains credentials or user files.
It creates no new network endpoint, account or transfer mechanism. Syncthing
still owns encrypted transfers, indexing, conflicts, versions and `.stfolder`.

Requests carry a stable folder ID, desired name, previous name and operation
token. Umbrel checks the current name and Home mount before changing anything.
Linux's atomic no-replace rename protects existing destinations. Interrupted
moves retain a journal and directory identity for recovery; ambiguous changes
stop rather than guessing. Renaming or deleting a source outside Cache is not
interpreted as permission to move or delete another folder.

## Verification

Disposable checks:

```sh
swift test --filter FolderCatalogTests
python3 tests/folder-catalog.py
python3 tests/companion.py
python3 tests/catalog-lab.py
```

The catalog lab checks new-folder transfer, renames, offline use, collisions,
ignored generated files and recovery after an interrupted rename. The pairing
lab checks deselection and restart. Both use disposable identities and files.
Native UI automation and long-running large-library checks remain separate.
