# Cache

A native Mac menu-bar app and Umbrel companion that keep Umbrel folders in `~/Cache`.

> **Users' files come first.** In every feature, fix, update, failure and recovery.

## Map

| Path | Owns |
| --- | --- |
| `src/mac` | Mac app and shared controls |
| `src/sync` | Sync, pairing and path safety |
| `src/umbrel` | Companion, browser UI and store package |
| `scripts` | Build, audit and developer tools |
| `tests` | Disposable fixtures |
| `docs` | How things work and how to release |

## Files

- **Fail closed.** When paths, identity, permissions or state are uncertain, stop and keep everything. See [file safety](docs/folders.md#file-safety).
- **Only the user removes files.** Deleting a file or moving a folder out of `~/Cache` is a user action. Missing storage, unmounted disks and errors never are.
- **Set aside, never delete.** A removed folder moves whole into `Home/.cache-removed` on Umbrel.
- **Follow folders by directory identity.** Keep IDs, indexes, markers, pause state and versions. Reject collisions and keep interrupted operations. See [folders](docs/folders.md).
- **Never merge populated folders automatically.** Transfer nothing before **Start syncing**.
- **Let Syncthing own `.stfolder`.** Install ignore defaults before transfers and keep user edits. See [ignores](docs/ignores.md).

## Boundaries

- Umbrel owns login, TLS, storage permissions and lifecycle.
- Syncthing owns identities, transport, indexes, conflicts and versions.
- Add no accounts, cloud services or transfer protocols. Pair through one Umbrel approval.

## Interface

- Every Mac screen lives in `MenuBarPanel`. Reuse `Theme`, `SwitchRow`, `RowText` and `cacheAction`. See [design](docs/design.md).
- Show real state and errors. Never imply sync without evidence or call it a backup.

## Code

- Keep it modular, named plainly and short. Usage goes in the README, rules here, details in `docs`.
- Never commit personal paths, device state, credentials or private test evidence.

## Workflow

- After Mac changes, run `cache run`.
- Sync, storage, update and recovery changes need disposable tests that prove files survive failure and restart. Never use real user files. See [verification](docs/verification.md).
- Developer installs use the existing scoped updater. Never widen sudo or add a daemon. See [private updates](docs/development.md#private-updates).
- Stay in this repository and keep unrelated work intact.
- Releases are `MAJOR.MINOR` (1.2, 1.3, 2.0). Bump once per release with `cache version minor` (the Release workflow does this), keeping Mac and Umbrel aligned. See [development](docs/development.md#versions).
- Pushing to `main` releases through the GitHub **Release** workflow; it bumps, checks, runs `cache release` and updates the Umbrel store. Push only what's ready to ship. `cache release` also works locally and refuses unpushed, failing or stale builds. See [distribution](docs/distribution.md#release).
- Commit, push, release or change visibility only when asked. See [release](docs/release.md).
