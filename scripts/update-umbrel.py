#!/usr/bin/env python3
"""Apply a reviewed private companion update through Umbrel, preserving app data."""
import hashlib
import http.client
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import shutil
import signal
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True

# The prepared bundle ships the shared delivery helpers as install.py.
helper = Path(__file__).with_name("install.py")
if not helper.exists():
    helper = Path(__file__).with_name("install-umbrel.py")
spec = importlib.util.spec_from_file_location("delivery", helper)
delivery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(delivery)
run, fail = delivery.run, delivery.fail


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def reviewed_package(record):
    """A store refresh may remove this private, untracked package, not its install."""
    source = delivery.APP
    if source.is_symlink():
        fail(f"Unexpected package location: {source}")
    if not source.exists():
        source = delivery.BUNDLE / "baseline"
    if not source.is_dir() or source.is_symlink():
        fail("The previous package is missing and no verified recovery copy is available.")
    for name, digest in record["update"]["packageFiles"].items():
        path = source / name
        if path.is_symlink() or not path.is_file() or sha256(path) != digest:
            fail(f"The installed package changed: {name}. Review before updating.")
    return source


def preflight(record):
    if os.geteuid() != 0 or platform.system() != "Linux" or platform.machine() != "x86_64":
        fail("Run with sudo on the amd64 Umbrel.")
    for command in ("docker", "umbreld", "ss"):
        if not shutil.which(command):
            fail(f"Missing command: {command}")
    baseline = record.get("update")
    if not baseline or baseline["fromVersion"] == baseline["toVersion"]:
        fail("Missing reviewed update baseline.")
    if any(not re.fullmatch(r"[0-9]+\.[0-9]+(\.[0-9]+)?", baseline[key])
           for key in ("fromVersion", "toVersion")):
        fail("Invalid update version.")
    if set(baseline["packageFiles"]) != {"umbrel-app.yml", "docker-compose.yml"}:
        fail("The update must contain exactly the reviewed manifest and Compose file.")
    app_data = delivery.UMBREL / "app-data/cache"
    for parent in (delivery.STORE, app_data):
        if not parent.is_dir() or parent.is_symlink():
            fail(f"Unexpected package location: {parent}")
    if baseline.get("requiresEmptyCatalog"):
        session = app_data / "data/session.json"
        if session.exists() and json.loads(session.read_text()).get("folders"):
            fail("Existing shared folders need migration before changing the source layout. No update applied.")
    reviewed_package(record)
    if sha256(app_data / "umbrel-app.yml") != baseline["packageFiles"]["umbrel-app.yml"]:
        fail("Installed version differs from the reviewed package.")
    if f'version: "{baseline["toVersion"]}"' not in (delivery.BUNDLE / "cache/umbrel-app.yml").read_text():
        fail("Update version mismatch.")
    if record["image"]["tag"] != f'cache-companion:{baseline["toVersion"]}-dev-amd64':
        fail("Update image/version mismatch.")
    backup = delivery.BUNDLE.with_name("cache-update-backup-" + baseline["fromVersion"])
    if backup.exists():
        fail(f"An earlier update backup exists: {backup}. Review before retrying.")
    if shutil.disk_usage(delivery.UMBREL).free < 1024 ** 3:
        fail("At least 1 GB of free space is required.")
    sockets = run("ss", "-H", "-lntu", capture=True)
    if any(line.split()[4].endswith(":50195") for line in sockets.splitlines()):
        fail("The temporary registry port is in use.")
    containers = run("docker", "ps", "--all", "--format", "{{.Names}}", capture=True).splitlines()
    if delivery.REGISTRY_NAME in containers:
        fail("An earlier delivery registry still exists.")
    tags = run("docker", "image", "ls", "--format", "{{.Repository}}:{{.Tag}}", capture=True).splitlines()
    for tag in (record["image"]["tag"], f'{delivery.REGISTRY_ADDRESS}/{record["image"]["tag"]}'):
        if tag in tags:
            existing = run("docker", "image", "inspect", "--format", "{{.Id}}", tag, capture=True)
            if existing not in (record["image"]["imageID"], record["image"]["configID"]):
                fail("A different update image already uses this tag.")
    ids = run("docker", "ps", "--filter", "label=com.docker.compose.project=cache",
              "--filter", "label=com.docker.compose.service=server", "--format", "{{.ID}}",
              capture=True).splitlines()
    if len(ids) != 1:
        fail("Expected one running Cache companion.")
    current_image = run("docker", "inspect", "--format", "{{.Image}}", ids[0], capture=True)
    if current_image != baseline["imageID"]:
        fail("The running image differs from the reviewed baseline.")
    return backup, current_image


def verify_transport():
    """Read-only checks from the actual Umbrel host gateway; no credentials needed."""
    container = run("docker", "ps", "--filter", "label=com.docker.compose.project=cache",
                    "--filter", "label=com.docker.compose.service=server", "--format", "{{.ID}}", capture=True)
    networks = json.loads(run("docker", "inspect", "--format", "{{json .NetworkSettings.Networks}}",
                             container, capture=True))
    addresses = [value["IPAddress"] for value in networks.values() if value.get("IPAddress")]
    if len(addresses) != 1:
        fail("Cannot identify the companion's single gateway network.")
    gateway = http.client.HTTPConnection("127.0.0.1", 3453, timeout=5)
    try:
        gateway.request("GET", "/api/status", headers={"Host": "umbrel.local:3453"})
        response = gateway.getresponse()
        if response.status not in (302, 303, 307, 401, 403):
            fail("Umbrel must require its existing login before exposing Cache.")
        response.read()
    finally:
        gateway.close()
    # Umbrel serves apps over plain HTTP by default and HTTPS on request; both work.
    # A request without the gateway's scheme header is refused.
    for path, protocol, expected in [("/", "http", 200), ("/api/status", "http", 200),
                                     ("/api/status", "https", 200), ("/api/status", None, 400)]:
        connection = http.client.HTTPConnection(addresses[0], 8090, timeout=5)
        headers = {"Host": "umbrel.local:3453", "X-Forwarded-Host": "umbrel.local:3453"}
        if protocol:
            headers["X-Forwarded-Proto"] = protocol
        try:
            connection.request("GET", path, headers=headers)
            response = connection.getresponse()
            if response.status != expected:
                fail(f"Gateway check failed: {path} over {protocol or 'no scheme'} ({response.status}).")
            if response.getheader("WWW-Authenticate"):
                fail("Cache must not ask for its own credentials; Umbrel owns login.")
            response.read()
        finally:
            connection.close()


def update(record, backup, current_image):
    previous = reviewed_package(record)
    with delivery.delivered_image(record) as (reference, loaded_image):
        # Keep the exact old package and image outside app data for manual recovery.
        # Never copy or modify source folders, identity files or saved settings.
        backup.mkdir(mode=0o700)
        for name in record["update"]["packageFiles"]:
            shutil.copy2(previous / name, backup / name)
        run("docker", "save", "--output", str(backup / "image.tar"), current_image)
        staged = Path(tempfile.mkdtemp(prefix=".cache-update-", dir=delivery.STORE))
        try:
            for name in record["update"]["packageFiles"]:
                content = (delivery.BUNDLE / "cache" / name).read_text()
                if name == "docker-compose.yml":
                    if content.count("__CACHE_PRIVATE_IMAGE__") != 1:
                        fail("Unexpected image placeholder.")
                    content = content.replace("__CACHE_PRIVATE_IMAGE__", reference)
                (staged / name).write_text(content)
                (staged / name).chmod(0o644)
            # Recheck after image loading; never overwrite an unreviewed new entry.
            if reviewed_package(record) == delivery.APP:
                for name in record["update"]["packageFiles"]:
                    (staged / name).replace(delivery.APP / name)
            else:
                staged.rename(delivery.APP)
                print("Recovered Cache’s private App Store entry.", flush=True)
            print("Updating Cache through Umbrel…", flush=True)
            run("umbreld", "client", "apps.update.mutate", "--appId", "cache", timeout=600)
            delivery.wait_companion(loaded_image)
            verify_transport()
            print("Cache updated. Plain HTTP and HTTPS through Umbrel verified; Umbrel owns login.", flush=True)
        finally:
            if staged.exists():
                shutil.rmtree(staged)
    print(f"Previous package and image saved at {backup}.", flush=True)


def main():
    if sys.argv[1:] not in (["--check"], ["--update"]):
        raise SystemExit("Usage: sudo python3 update.py --check | --update")
    record = delivery.verify_bundle()
    backup, current_image = preflight(record)
    if sys.argv[1] == "--check":
        print("Update bundle and existing install checked. Nothing changed.")
        return
    update(record, backup, current_image)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        main()
    except (RuntimeError, subprocess.SubprocessError, OSError, ValueError) as error:
        print(f"Cache update stopped: {error}", file=sys.stderr)
        print("Existing app data is preserved. Inspect the package and backup before retrying.", file=sys.stderr)
        sys.exit(1)
