# Ignored files

`~/Cache/.cacheignore` is the editable ignore file for selected Mac folders. Cache creates it from the [defaults](../src/mac/Resources/cacheignore) only when missing; upgrades never overwrite your changes. Each selected folder's `.stignore` includes `../.cacheignore` before the engine starts or the folder is added. Existing per-folder rules are kept before that include.

Rules use [Syncthing syntax](https://docs.syncthing.net/users/ignoring.html), not Git syntax:

```text
// Match this name at any depth, including everything inside it
node_modules

// Match this path from each selected folder's root
/my-project/build

// Exceptions must come before the exclusion they override
!/my-project/keep.txt
/my-project
```

Use `//` for comments. No trailing slash is needed to exclude a whole directory. The first matching rule wins. Included files use paths relative to the selected folder, not `~/Cache`; a rule `/my-project/build` matches `~/Cache/Code/my-project/build` when Code is selected. Nested `.cacheignore` files are not discovered automatically.

Defaults exclude known package dependencies, framework caches, Python environments, native build intermediates, package-manager logs and operating-system metadata. They do not blanket-exclude hidden files, environment files, lockfiles, editor/agent settings, source assets or generic names such as `build`, `dist`, `out`, `target`, `cache` and `vendor`. Add specific output paths when needed.

Syncthing reloads included rules on a folder scan. Reopen Cache after edits to apply them before its next sync session. Invalid syntax or a missing include is a Syncthing folder error; Cache does not silently replace your rules. Cache rejects linked or non-text ignore files during setup.

These rules affect this Mac's uploads and downloads. They are not automatically copied to Umbrel. Ignoring something leaves existing copies on either device in place. Removing a rule makes matching files eligible for sync again.

Ignore rules do not add Git backup handling or a file-count limit. Local folder discovery and renames are covered in [folder behavior](folders.md).
