#!/usr/bin/env python3
"""Fetch a pinned upstream release. Does not launch it or create credentials."""
import hashlib
import argparse
import io
import json
import platform
from pathlib import Path
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--check", action="store_true", help="Verify the cached engine without downloading or starting it")
parser.add_argument("--universal", action="store_true", help="Use the separate Intel + Apple silicon engine cache")
parser.add_argument("--licenses", action="store_true", help="Fetch only pinned notices for container builds, on any platform")
args = parser.parse_args()
if args.licenses and (args.check or args.universal):
    parser.error("Use --licenses on its own.")
architecture = "universal" if args.universal or args.licenses else platform.machine()
release = json.loads((ROOT / "src/sync/engine/release.json").read_text())
asset = release["assets"][architecture]
url = f"https://github.com/syncthing/syncthing/releases/download/v{release['version']}/{asset['name']}"
destination = ROOT / (".build/engine-universal" if args.universal else ".build/engine")
if args.check:
    try:
        provenance = json.loads((destination / "provenance.json").read_text())
        valid = (provenance["version"] == release["version"] and provenance["archiveURL"] == url
                 and provenance["archiveSHA256"] == asset["sha256"]
                 and provenance["binarySHA256"] == hashlib.sha256((destination / "syncthing").read_bytes()).hexdigest())
    except (OSError, ValueError, KeyError):
        valid = False
    if not valid:
        raise SystemExit("Bundled engine is missing, changed or stale. Run python3 scripts/fetch-engine.py before building.")
    print(f"Verified cached Syncthing {release['version']} ({architecture}).")
    raise SystemExit(0)
archive = urllib.request.urlopen(url, timeout=60).read()
if hashlib.sha256(archive).hexdigest() != asset["sha256"]:
    raise SystemExit("Release checksum mismatch. Nothing was installed.")
destination.mkdir(parents=True, exist_ok=True)
with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
    for name in (("LICENSE.txt", "AUTHORS.txt") if args.licenses else ("syncthing", "LICENSE.txt", "AUTHORS.txt", "README.txt")):
        member = asset["name"].removesuffix(".zip") + "/" + name
        (destination / name).write_bytes(bundle.read(member))
if args.licenses:
    print(f"Verified Syncthing {release['version']} notices for container packaging.")
    raise SystemExit(0)
(destination / "syncthing").chmod(0o755)
binary_hash = hashlib.sha256((destination / "syncthing").read_bytes()).hexdigest()
(destination / "provenance.json").write_text(json.dumps({"version": release["version"], "archiveURL": url, "archiveSHA256": asset["sha256"], "binarySHA256": binary_hash, "source": release["source"]}, indent=2) + "\n")
print(f"Verified Syncthing {release['version']} ({architecture}); no engine started.")
