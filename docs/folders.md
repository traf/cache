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

Moving or deleting a synced folder out of `~/Cache` removes it from Cache, like
Dropbox. Cache acts only when the original `~/Cache` directory is still in place,
the folder is gone under every name, and it stays gone for 10 seconds. A missing,
replaced or remounted `~/Cache` stops sync instead. The Mac stops sharing the
folder first, then Umbrel moves its copy whole into `Home/.cache-removed`.
Nothing is deleted; move it back into Home to restore it. An unselected copy
leaving the Mac changes nothing on Umbrel.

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

Mac folder identity uses the volume's persistent UUID and the directory's file
ID. Temporary device numbers can change after a reboot and are not used for
new identity comparisons. Missing persistent IDs, replaced directories and
different volumes fail closed; the generic `.stfolder` marker alone is not proof
that a folder is the original.

Older records upgrade only while their saved device number and file ID still
match. Cache saves the exact previous session in its private recovery directory
before migration. If a reboot has already invalidated that older identity,
recovery requires a separate review of the original folders and saved state;
Cache never guesses a replacement or resets pairing to bypass the check.

## Disconnect and recovery

Select **Remove** next to a Mac in Cache on Umbrel to revoke it. This removes its
engine sharing permissions while retaining folders, indexes, markers, pause state,
versions and files on every device; the other Macs keep syncing. A lost Mac keeps
any copies it already has. **Reconnect this Mac** in Cache requests a new Umbrel
approval; each new Mac is explicitly approved and selects its downloads.

## Reinstalling Cache on Umbrel

Uninstalling Cache on Umbrel removes only its app data (identity, index, pairings);
Home folders stay. After reinstalling, **Reconnect this Mac** sends what the Mac
remembers: the installation ID and each folder's ID and name. A brand-new Umbrel
identity reuses those IDs for Home folders still under the same name
(`earlier_session` in `src/umbrel/engine.py`), and the Mac moves its folders to the
new identity without changing IDs, indexes, markers, selections or versions
(`moveToReinstalledUmbrel`). Nothing downloads again. Edits made on either side while
Cache was gone sync; identical files don't conflict; a file deleted during the gap may
come back rather than be lost. A folder Umbrel no longer has stops syncing on the Mac
and keeps its files. Any other Umbrel identity is refused. `tests/reinstall-lab.py`
proves this with disposable engines.

## Changes made on Umbrel

Umbrel remembers each shared folder's directory identity. A folder renamed in Umbrel's
Files app, still holding its `.stfolder`, keeps its ID and is renamed on every Mac. A
folder whose name and directory have both been gone from an available Home for a minute
was removed by the user: Umbrel stops sharing it and Macs set their copies aside. A
removal is never inferred while Home is unavailable, while the folder's identity is
unknown, or while another unshared Home folder holds a `.stfolder`. A missing folder
stops only itself; a Home folder with an unsupported name is skipped with a note.

## Removed on another Mac

When another Mac removes a folder, this Mac first asks its engine whether Umbrel
received every change. If not, the copy is renamed in place to "Name (this Mac’s
changes)" and syncs back as a new folder, like a Dropbox conflicted copy. Otherwise it
goes to the Trash.

## Mass deletions

When 100 or more files are deleted from one folder on a Mac within five minutes, the
menu shows a notice for an hour. Deletions still sync, as in Dropbox. **Recover files**
on Umbrel can restore every file deleted from a folder in the last day in one step;
files that still exist are never replaced. `tests/restore-lab.py` proves this.

## Version history and conflicts

Umbrel keeps staggered versions of every change it receives for 30 days (`HISTORY` in
`src/umbrel/engine.py`); folders still on the original five-version default move to it on
restart, and custom settings are left alone. Macs keep five versions. Every conflict copy
is kept on all devices (`maxConflicts` -1). Home folder IDs never repeat, and each Mac
request applies once, so a folder recreated under a removed or renamed folder's name is
never mistaken for it. A Mac folder replaced at its path (for example restored from a
backup with its `.stfolder`) stops syncing until the user turns it back on, and a rename
to a name Cache can't sync is never treated as a removal.

## Several Macs

Up to 8 Macs can sync with one Umbrel. Each picks its own folders. Every shared
folder reaches every Mac that selected it, through Umbrel; Macs never connect to
each other. Each Mac has its own private request channel (`<install>-catalog-<id>`;
a Mac from a single-Mac install keeps `<install>-catalog`).

Changes made on one Mac follow to the others, like Dropbox:

| On one Mac | On your other Macs |
| --- | --- |
| Add a folder to `~/Cache` | It appears and syncs, unless you turned it off there |
| Rename a folder | The local folder is renamed; an existing name is never replaced |
| Move a folder out of `~/Cache` | The local copy goes to the Trash, where it can be recovered |

Each Mac journals a removal before changing its engine, so an interruption finishes
on restart instead of stranding or re-adding the folder.

Connection changes write a private journal before changing engine permissions.
Interrupted changes resume with transfers paused, verify the before/after
configuration, and retain an immutable recovery copy. Uncertain state stops
sync. Recovery remains available on Umbrel even without a paired Mac.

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
