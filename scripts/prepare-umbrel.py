#!/usr/bin/env python3
"""Prepare a private amd64 install bundle from the reviewed local image archive."""

import hashlib
import argparse
import base64
import json
from pathlib import Path
import shutil
import tarfile
from version import check

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / ".build/companion"
DEST = ROOT / ".build/private-install"
REGISTRY = "registry:3@sha256:ddf754342cfc8acc51a56d5d0ab6af06826461864460636d8bd5c546dab2a7b8"
PLACEHOLDER = "${APP_CACHE_IMAGE:?Set a reviewed Cache version and multi-arch sha256 digest before installation}"


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def add_icon(manifest):
    """Embed Cache's icon for a hand-installed Umbrel.

    The App Store package leaves `icon` out; Umbrel hosts official icons itself.
    A private install has no store to supply one, so without this Umbrel shows a
    blank grid.
    """
    icon = base64.b64encode((ROOT / "src/umbrel/web/icon.png").read_bytes()).decode()
    lines = manifest.read_text().splitlines(keepends=True)
    if any(line.startswith("icon:") for line in lines):
        raise SystemExit("The store manifest must not include an icon.")
    index = next(i for i, line in enumerate(lines) if line.startswith("name:"))
    lines.insert(index + 1, f'icon: "data:image/png;base64,{icon}"\n')
    manifest.write_text("".join(lines))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--build-dir", type=Path, default=BUILD)
    parser.add_argument("--update-baseline", type=Path, help="Reviewed current package/image metadata")
    parser.add_argument("--baseline-package", type=Path, help="Exact previous package for store-refresh recovery")
    parser.add_argument("--output", type=Path, help="New bundle output directory")
    args = parser.parse_args()
    version, _ = check(ROOT)
    if args.update_baseline:
        baseline = json.loads(args.update_baseline.read_text())
        if baseline.get("toVersion") != version:
            raise SystemExit("Update target differs from the shared release version.")
    if args.baseline_package:
        if not args.update_baseline:
            raise SystemExit("A recovery package requires an update baseline.")
        baseline = json.loads(args.update_baseline.read_text())
        if args.baseline_package.is_symlink():
            raise SystemExit("Recovery package must not be a symlink.")
        for name, digest in baseline["packageFiles"].items():
            if name not in ("umbrel-app.yml", "docker-compose.yml"):
                raise SystemExit("Unexpected recovery package file.")
            path = args.baseline_package / name
            if path.is_symlink() or not path.is_file() or sha256(path) != digest:
                raise SystemExit(f"Recovery package does not match the reviewed baseline: {name}")
    build_dir = args.build_dir
    dest = args.output or (ROOT / ".build/private-update" if args.update_baseline else DEST)
    build = json.loads((build_dir / "build.json").read_text())
    image = next(item for item in build["images"] if item["architecture"] == "amd64")
    if image["tag"] != f"cache-companion:{version}-dev-amd64":
        raise SystemExit("Image tag differs from the shared release version.")
    archive = build_dir / image["file"]
    if sha256(archive) != image["sha256"]:
        raise SystemExit("Image archive differs from its reviewed build record.")
    # Docker's classic and containerd image stores report different image IDs.
    # Both identities come from this same checksum-verified archive.
    with tarfile.open(archive) as tar:
        manifest = json.load(tar.extractfile("manifest.json"))
        if len(manifest) != 1 or manifest[0]["RepoTags"] != [image["tag"]]:
            raise SystemExit("Unexpected image archive contents.")
        config = tar.extractfile(manifest[0]["Config"]).read()
        image["configID"] = "sha256:" + hashlib.sha256(config).hexdigest()
    if dest.exists():
        raise SystemExit(f"Bundle already exists: {dest}")

    dest.mkdir(mode=0o700)
    shutil.copytree(ROOT / "src/umbrel/cache", dest / "cache")
    add_icon(dest / "cache/umbrel-app.yml")
    compose = dest / "cache/docker-compose.yml"
    content = compose.read_text()
    if content.count(PLACEHOLDER) != 1:
        raise SystemExit("Unexpected Compose image placeholder.")
    compose.write_text(content.replace(PLACEHOLDER, "__CACHE_PRIVATE_IMAGE__"))
    shutil.copyfile(ROOT / "scripts/install-umbrel.py", dest / "install.py")
    if args.update_baseline:
        shutil.copyfile(ROOT / "scripts/update-umbrel.py", dest / "update.py")
    shutil.copyfile(archive, dest / image["file"])
    (dest / image["file"]).chmod(0o600)

    if args.baseline_package:
        (dest / "baseline").mkdir()
        for name in baseline["packageFiles"]:
            shutil.copyfile(args.baseline_package / name, dest / "baseline" / name)

    metadata = {
        "version": 1,
        "image": image,
        "registry": REGISTRY,
        "files": {
            str(path.relative_to(dest)): sha256(path)
            for path in sorted(dest.rglob("*")) if path.is_file()
        },
    }
    if args.update_baseline:
        metadata["update"] = json.loads(args.update_baseline.read_text())
    (dest / "bundle.json").write_text(json.dumps(metadata, indent=2) + "\n")
    print(f"Prepared {dest}")
    print("Local preparation only. No copy, install, folder grant or pairing performed.")


if __name__ == "__main__":
    main()
