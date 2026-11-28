#!/usr/bin/env python3
"""Private, first-install-only Umbrel fixture. Run explicitly with sudo and --install."""

import hashlib
from contextlib import contextmanager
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
import time
import urllib.request

BUNDLE = Path(__file__).resolve().parent
UMBREL = Path("/home/umbrel/umbrel")
STORE = UMBREL / "app-stores/getumbrel-umbrel-apps-github-53f74447"
APP = STORE / "cache"
REGISTRY_ADDRESS = "127.0.0.1:50195"
REGISTRY_NAME = "cache-install-registry"


def run(*args, capture=False, timeout=300):
    result = subprocess.run(args, check=True, text=True, timeout=timeout,
                            stdout=subprocess.PIPE if capture else None)
    return result.stdout.strip() if capture else None


def fail(message):
    raise RuntimeError(message)


def verify_bundle():
    record = json.loads((BUNDLE / "bundle.json").read_text())
    if record["version"] != 1 or record["image"]["architecture"] != "amd64":
        fail("Unsupported bundle.")
    for key in ("imageID", "configID"):
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", record["image"][key]):
            fail("Invalid image ID.")
    if not re.fullmatch(r"cache-companion:[0-9]+\.[0-9]+(\.[0-9]+)?-dev-amd64", record["image"]["tag"]):
        fail("Unexpected image tag.")
    if not re.fullmatch(r"registry:3@sha256:[0-9a-f]{64}", record["registry"]):
        fail("Registry image must be digest-pinned.")
    expected = set(record["files"]) | {"bundle.json"}
    actual = {str(p.relative_to(BUNDLE)) for p in BUNDLE.rglob("*") if p.is_file()}
    if expected != actual or any(p.is_symlink() for p in BUNDLE.rglob("*")):
        fail("Bundle contains missing, extra or linked files.")
    for name, expected_hash in record["files"].items():
        path = BUNDLE / name
        if not path.resolve().is_relative_to(BUNDLE):
            fail("Unsafe bundle path.")
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != expected_hash:
            fail(f"Bundle checksum mismatch: {name}")
    image = record["image"]
    if record["files"].get(image["file"]) != image["sha256"]:
        fail("Image archive differs from the build record.")
    return record


def preflight(record):
    if os.geteuid() != 0 or platform.system() != "Linux" or platform.machine() != "x86_64":
        fail("Run with sudo on the amd64 Umbrel.")
    for command in ("docker", "umbreld", "ss"):
        if not shutil.which(command):
            fail(f"Missing command: {command}")
    if not STORE.is_dir() or STORE.is_symlink():
        fail("The verified Umbrel app store is unavailable.")
    for path in (APP, UMBREL / "app-data/cache"):
        if path.exists() or path.is_symlink():
            fail(f"Refusing to overwrite {path}. Review the existing installation first.")
    if shutil.disk_usage(UMBREL).free < 1024 ** 3:
        fail("At least 1 GB of free space is required.")
    sockets = run("ss", "-H", "-lntu", capture=True)
    for port in (3453, 22001, 21027, 50195):
        if any(line.split()[4].endswith(f":{port}") for line in sockets.splitlines()):
            fail(f"Port {port} is already in use.")
    containers = run("docker", "ps", "--all", "--format", "{{.Names}}", capture=True).splitlines()
    if REGISTRY_NAME in containers:
        fail("A previous Cache install registry exists. Review it before retrying.")
    tags = run("docker", "image", "ls", "--format", "{{.Repository}}:{{.Tag}}", capture=True).splitlines()
    if f'{REGISTRY_ADDRESS}/{record["image"]["tag"]}' in tags:
        fail("A previous Cache install image tag exists. Review it before retrying.")
    image = record["image"]
    if image["tag"] in tags:
        existing = run("docker", "image", "inspect", "--format", "{{.Id}}", image["tag"], capture=True)
        if existing not in (image["imageID"], image["configID"]):
            fail("Refusing to replace a different existing Cache image.")


def wait_registry():
    # Never inherit an HTTP proxy for this loopback-only registry.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(30):
        try:
            with opener.open(f"http://{REGISTRY_ADDRESS}/v2/", timeout=1) as response:
                if response.status == 200:
                    return
        except OSError:
            pass
        time.sleep(0.5)
    fail("Temporary registry did not become ready.")


def wait_companion(expected_image):
    for _ in range(90):
        ids = run("docker", "ps", "--filter", "label=com.docker.compose.project=cache",
                  "--filter", "label=com.docker.compose.service=server", "--format", "{{.ID}}",
                  capture=True).splitlines()
        if len(ids) == 1:
            state = run("docker", "inspect", "--format", "{{.Image}} {{.State.Health.Status}}",
                        ids[0], capture=True)
            if state == f"{expected_image} healthy":
                return
        time.sleep(1)
    fail("Umbrel installation returned, but the reviewed companion is not healthy yet.")


@contextmanager
def delivered_image(record):
    """Keep the local registry alive only while Umbrel pulls the pinned image."""
    registry_id = None
    try:
        image = record["image"]
        print("Loading the verified Cache image…", flush=True)
        run("docker", "load", "--input", str(BUNDLE / image["file"]))
        inspected = run("docker", "image", "inspect", "--format", "{{.Id}} {{.Os}}/{{.Architecture}}",
                        image["tag"], capture=True).split()
        if len(inspected) != 2 or inspected[0] not in (image["imageID"], image["configID"]) or inspected[1] != "linux/amd64":
            fail("Loaded image identity or architecture does not match.")
        loaded_image = inspected[0]

        run("docker", "pull", record["registry"])
        registry_id = run(
            "docker", "run", "--detach", "--rm", "--name", REGISTRY_NAME,
            "--publish", f"{REGISTRY_ADDRESS}:5000", "--read-only", "--user", "1000:1000",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
            "--tmpfs", "/var/lib/registry:rw,noexec,nosuid,size=128m,mode=0700,uid=1000,gid=1000",
            "--env", "OTEL_TRACES_EXPORTER=none", record["registry"], capture=True)
        wait_registry()
        image_tag = f'{REGISTRY_ADDRESS}/{image["tag"]}'
        run("docker", "tag", loaded_image, image_tag)
        run("docker", "push", image_tag)
        digests = json.loads(run("docker", "image", "inspect", "--format", "{{json .RepoDigests}}",
                                 image_tag, capture=True))
        matching = [d for d in digests if re.fullmatch(
            re.escape(f"{REGISTRY_ADDRESS}/cache-companion@sha256:") + r"[0-9a-f]{64}", d)]
        if len(matching) != 1:
            fail("Could not verify the registry manifest digest.")
        reference = f"{image_tag}@{matching[0].split('@')[1]}"
        yield reference, loaded_image
    finally:
        if registry_id:
            subprocess.run(["docker", "rm", "--force", "--volumes", registry_id],
                           stdout=subprocess.DEVNULL, timeout=30)
        # Keep the local tag and RepoDigest for restarts without the registry.


def install(record):
    staged = None
    try:
        with delivered_image(record) as (reference, loaded_image):
            staged = Path(tempfile.mkdtemp(prefix=".cache-install-", dir=STORE))
            shutil.copytree(BUNDLE / "cache", staged, dirs_exist_ok=True)
            staged.chmod(0o755)
            compose = staged / "docker-compose.yml"
            content = compose.read_text()
            if content.count("__CACHE_PRIVATE_IMAGE__") != 1:
                fail("Unexpected Compose image placeholder.")
            compose.write_text(content.replace("__CACHE_PRIVATE_IMAGE__", reference))
            # Umbrel preserves template ownership when it copies app data. Only our new
            # empty data directory is writable by the container's unprivileged UID.
            os.chown(staged / "data", 1000, 1000)
            (staged / "data").chmod(0o700)
            if APP.exists():
                fail("Cache appeared in the store during preparation. Stopping.")
            staged.rename(APP)
            staged = None

            print("Installing through Umbrel. Home folders become available for selection on your Mac…", flush=True)
            run("umbreld", "client", "apps.install.mutate", "--appId", "cache", timeout=600)
            wait_companion(loaded_image)
            print("Cache is installed and healthy. File sync starts only after approval and selection on your Mac.", flush=True)
            print("Open Cache in Umbrel to continue setup. This private build has no online updates.")
    finally:
        if staged:
            shutil.rmtree(staged)


def main():
    if sys.argv[1:] not in (["--check"], ["--install"]):
        raise SystemExit("Usage: sudo python3 install.py --check | --install")
    record = verify_bundle()
    preflight(record)
    if sys.argv[1] == "--check":
        print("Bundle and install prerequisites checked. Nothing changed.")
        return
    install(record)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        main()
    except (RuntimeError, subprocess.SubprocessError, OSError, ValueError) as error:
        print(f"Cache installation stopped: {error}", file=sys.stderr)
        print("Any partial Cache install is kept for review; do not retry blindly. No Mac pairing was performed by this installer.",
              file=sys.stderr)
        sys.exit(1)
