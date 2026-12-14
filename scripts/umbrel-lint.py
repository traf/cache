#!/usr/bin/env python3
"""Lint the rendered community store package with Umbrel's own App Store linter. Never publishes.

Renders the package with a placeholder digest, places it in a pinned checkout of
getumbrel/umbrel-apps (so ports are checked against every official app) and fails on any
error except `submission`, which only official store pull requests fill in.
Usage: umbrel-lint.py [--image <ref@sha256:...> --check-images]
"""
import argparse
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from version import check

ROOT = Path(__file__).resolve().parent.parent
# Bump deliberately after reading what changed in Umbrel's packaging rules.
UMBREL_APPS = "https://github.com/getumbrel/umbrel-apps"
UMBREL_APPS_COMMIT = "ad6287bae71f901279564488307ef89763334184"
# Community stores have no store pull request to point `submission` at.
ALLOWED_ERRORS = {"manifest.submission"}

_spec = importlib.util.spec_from_file_location("umbrel_store", ROOT / "scripts/umbrel-store.py")
umbrel_store = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(umbrel_store)


def run(*command, cwd):
    subprocess.run(command, cwd=cwd, check=True, stdout=subprocess.DEVNULL)


def lint(image, check_images):
    with tempfile.TemporaryDirectory() as temp:
        temp = Path(temp)
        store, apps = temp / "store", temp / "umbrel-apps"
        store.mkdir()
        umbrel_store.render(image, store)
        apps.mkdir()
        run("git", "init", "-q", cwd=apps)
        run("git", "fetch", "-q", "--depth", "1", UMBREL_APPS, UMBREL_APPS_COMMIT, cwd=apps)
        run("git", "checkout", "-q", "FETCH_HEAD", cwd=apps)
        # Umbrel's lockfile, with install scripts off: only the YAML parser is needed.
        run("npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund", cwd=apps)
        shutil.copytree(store / umbrel_store.APP_ID, apps / umbrel_store.APP_ID)
        command = ["node", ".tools/lint-apps.mjs", umbrel_store.APP_ID, "--format", "json"]
        if check_images:
            command.append("--check-images")
        result = subprocess.run(command, cwd=apps, capture_output=True, text=True)
        try:
            issues = json.loads(result.stdout)["issues"]
        except (ValueError, KeyError):
            raise SystemExit(f"Umbrel's linter failed to run:\n{result.stdout}{result.stderr}")
    failures = [i for i in issues if i["severity"] == "error" and i["rule"] not in ALLOWED_ERRORS]
    for issue in issues:
        if issue["rule"] not in ALLOWED_ERRORS:
            print(f"{issue['severity'].upper()} {issue['rule']} {issue['file']}: {issue['message']}")
    if failures:
        raise SystemExit(f"Umbrel store lint found {len(failures)} error(s).")
    print(f"Umbrel store lint passed for {umbrel_store.APP_ID}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", help="Published image to lint; defaults to a placeholder digest.")
    parser.add_argument("--check-images", action="store_true", help="Also check the image is public and multi-arch.")
    args = parser.parse_args()
    if args.check_images and not args.image:
        parser.error("--check-images needs --image.")
    version, _ = check(ROOT)
    lint(args.image or f"ghcr.io/traf/cache:{version}@sha256:{'0' * 64}", args.check_images)
