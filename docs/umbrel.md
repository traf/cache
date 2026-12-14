# Umbrel

The package in `src/umbrel/cache` targets **umbrelOS 2.0+**. It is a draft, not an installable App Store release. Public installation must work through Umbrel without SSH, manual secrets or Compose edits.

## Package

| File | Purpose |
| --- | --- |
| `umbrel-app.yml` | Store metadata and Home access |
| `docker-compose.yml` | Authenticated routing, storage and pinned image |
| `data/.gitkeep` | Empty persistent-data directory |

The image placeholder prevents installation until a reviewed public multi-architecture digest is supplied. `submission` stays empty until a real store PR exists. Official icons and gallery images are supplied through Umbrel's review process, not embedded in the manifest. Private developer installs embed `src/umbrel/web/icon.png`, since no store supplies one.

## Runtime

- Browser: Umbrel-authenticated page on port **3453**, forwarded to internal **8090**. Plain HTTP by default, like every Umbrel app; HTTPS also works. No `requiresHttps`, auth bypass or public API whitelist.
- Proxy: only the address supplied through `GATEWAY_IP` may assert forwarded host/protocol headers. Changes require an `Origin` that matches the scheme and host the gateway reports.
- State: `${APP_DATA_DIR}/data` mounts at `/data`; identity, index, settings and catalog survive container replacement.
- Files: the named Home grant mounts at `/umbrel-home`. It intentionally permits two-way changes within Home; it does not mount the host root or other apps' data.
- Sync: TCP/UDP **22001**; local discovery UDP **21027**. These need a store-wide conflict check. Engine administration stays on container loopback **8386**.
- Process: UID/GID `1000:1000`, read-only root, temporary `/tmp`, dropped capabilities and no Docker socket.

Opening the page creates no identity. Browser approval offers the Home catalog; the Mac selects downloads before file transfer. Source files remain outside app data. Removing the app does not own or remove those folders.

## Local images

```sh
python3 scripts/fetch-engine.py --licenses
docker build --platform linux/amd64 -f src/umbrel/Dockerfile -t cache-companion:review-amd64 .
python3 tests/container.py --platform linux/amd64 --image cache-companion:review-amd64
```

Repeat with `linux/arm64` and `review-arm64`. Fixtures use new Docker volumes with no network or published ports. The Docker context admits only required source and license files.

`CACHE_MAC_DOWNLOAD_URL` points at the latest release's `Cache.dmg`, so the browser page always offers the current Mac app.

Raw container checks do not prove Umbrel installation, gateway behavior or native setup. Follow the [release checklist](release.md) for lifecycle validation.

## Community store

Each release renders `src/umbrel/cache` into [traf/cache-umbrel](https://github.com/traf/cache-umbrel) with `scripts/umbrel-store.py`: app ID `traf-cache`, the release's `ghcr.io/traf/cache` image pinned by digest and the embedded icon. umbrelOS checks the store and offers the update in its App Store, so no SSH or Docker is needed. The workflow writes there with a deploy key limited to that repository and refuses to publish until the image is public.

Switching from a private install: update each Mac to Cache 1.4 or later, uninstall the private app on Umbrel (both use the same ports), install from the store, then choose **Reconnect this Mac**. The new install reuses the Mac's folder IDs, so folders resume without downloading again (see [folders](folders.md#reinstalling-cache-on-umbrel)).

## Store validation

Every check run renders the store package and lints it with Umbrel's own App Store linter, in a checkout of [umbrel-apps](https://github.com/getumbrel/umbrel-apps) pinned in `scripts/umbrel-lint.py`, so ports are checked against every official app. Only the empty `submission`, which community stores don't use, is allowed. To check a published image too:

```sh
python3 scripts/umbrel-lint.py --image ghcr.io/traf/cache:<version>@sha256:<digest> --check-images
```

Bump the pinned commit deliberately after reading what changed in Umbrel's packaging rules.

References: [packaging](https://github.com/getumbrel/umbrel-apps/blob/master/.agents/skills/umbrel-package-app/SKILL.md) · [verification](https://github.com/getumbrel/umbrel-apps/blob/master/.agents/skills/umbrel-test-app/SKILL.md)
