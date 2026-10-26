# Cache

Native Mac menu-bar app with an Umbrel companion.

**Preserving users’ files comes first—in features, fixes, updates, failures and recovery.**

## Map

| Path | Owns |
| --- | --- |
| `src/mac` | Mac app and shared controls |
| `src/sync` | Sync, pairing and path safety |
| `src/umbrel` | Companion, browser UI and store package |
| `scripts` | Build, audit and developer tooling |
| `tests` | Disposable fixtures |
| `docs` | Implementation and release details |
| `.build` | Ignored local output |

## Rules

- Fail closed when paths, identity, permissions or state are uncertain. Preserve files and recoverable state; never risk them to make setup, sync or an update succeed. Follow [file safety](docs/folders.md#file-safety).
- Keep code modular, names descriptive and prose short. Put usage in README, rules here and details in docs.
- Keep changes in this repository. Preserve unrelated work. Never commit personal paths, device state, credentials, local ignore rules or private test evidence.
- Umbrel owns login, TLS, storage permissions and lifecycle. Syncthing owns identities, transport, indexes, conflicts and versions. Use supported interfaces; add no accounts, cloud service or transfer protocol.
- Pair through one Umbrel approval. Transfer nothing before **Start syncing**. Preserve selections; never merge populated destinations automatically.
- Follow folders by directory identity. Preserve IDs, indexes, markers, pause state and versions. Reject collisions and uncertain paths; retain interrupted operations. See [folders](docs/folders.md).
- Let Syncthing create `.stfolder`. Install generic ignore defaults before transfers and preserve user edits. No marker repair, blanket dotfile exclusions or legacy-file cleanup. See [ignores](docs/ignores.md).
- Keep every Mac screen inside `MenuBarPanel`. Reuse `Theme`, `SwitchRow`, `RowText` and `cacheAction`; keep controls stable across states. Follow [interface rules](docs/design.md).
- Show real state and errors. Never imply successful sync without evidence or describe sync/version history as backups.

## Workflow

- Routine builds and disposable tests are allowed. After Mac app changes, run `cache run` to rebuild and reopen it.
- Changes to sync, storage, updates or recovery need disposable tests that prove file preservation during failure and restart. Never use existing user files as test fixtures.
- Commit, push, deploy, publish or change repository visibility only when requested. Release preparation never authorizes release.
- Advance versions once per release through `cache version`; keep Mac and Umbrel aligned. See [versions](docs/development.md#versions).
- Use the existing scoped updater for authorized developer installs; never widen sudo or add a daemon. See [development](docs/development.md#private-updates).
- Verify with [tests](docs/verification.md) and the [release checks](docs/release.md). Distinguish code, local checks, real-device evidence and installed updates.
