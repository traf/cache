#!/usr/bin/env python3
"""Notarize a reviewed Developer ID candidate; keep receipts local and publish nothing."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from package import bundle_digest, digest, reserve_output, run, validate_identity


def receipt(path, value):
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
        json.dump(value, stream, indent=2)
        stream.write("\n")


def notarize(file, profile, output, label):
    submission = output / (label + "-submission.json")
    if submission.exists():
        submitted = json.loads(submission.read_text())
    else:
        submitted = json.loads(run(["xcrun", "notarytool", "submit", str(file), "--keychain-profile", profile, "--output-format", "json"]))
        receipt(submission, submitted)
    print(f"Waiting for Apple to review the {label}…", flush=True)
    result = subprocess.run(["xcrun", "notarytool", "wait", submitted["id"], "--keychain-profile", profile,
                             "--output-format", "json", "--timeout", "20m"], capture_output=True, text=True)
    try:
        status = json.loads(result.stdout)
    except ValueError:
        raise ValueError("Apple's result is not yet confirmed. The submission receipt has been retained.")
    report = output / (label + "-result.json")
    if not report.exists(): receipt(report, status)
    if result.returncode or status.get("status") != "Accepted":
        raise ValueError("Apple has not accepted this artifact. Keep the submission receipt and inspect its notarization log.")


def prepare(candidate, output, profile, identity):
    candidate = candidate.absolute()
    if any(p.is_symlink() for p in (candidate, *candidate.parents)):
        raise ValueError("Candidate paths must not follow links.")
    manifest = json.loads((candidate / "package.json").read_text())
    if manifest["signing"] != "developer-id" or manifest["notarized"]:
        raise ValueError("Choose an unnotarized Developer ID candidate.")
    original = candidate / manifest["artifact"]
    app = candidate / "staging/Cache.app"
    if (Path(manifest["artifact"]).name != manifest["artifact"] or original.is_symlink()
            or digest(original.read_bytes()) != manifest["sha256"] or bundle_digest(app) != manifest["bundleSHA256"]):
        raise ValueError("The candidate changed after packaging. Prepare a new candidate.")
    run(["codesign", "--verify", "--deep", "--strict", str(app)])
    validate_identity(identity)
    output = reserve_output(output)
    payload = output / "staging"
    target = payload / "Cache.app"
    shutil.copytree(app, target, symlinks=True, copy_function=shutil.copyfile)
    for source in app.rglob("*"):
        if source.is_file() and not source.is_symlink():
            (target / source.relative_to(app)).chmod(source.stat().st_mode & 0o777)
    if bundle_digest(target) != manifest["bundleSHA256"]:
        raise ValueError("The staged app changed during copying.")
    run(["ditto", "-c", "-k", "--keepParent", str(target), str(output / "app-submission.zip")])
    notarize(output / "app-submission.zip", profile, output, "app")
    run(["xcrun", "stapler", "staple", str(target)])
    run(["xcrun", "stapler", "validate", str(target)])
    run(["codesign", "--verify", "--deep", "--strict", str(target)])
    (payload / "Applications").symlink_to("/Applications", target_is_directory=True)
    name = "Cache.dmg"  # A plain name; the release tag carries the version.
    image = output / name
    run(["hdiutil", "create", "-quiet", "-fs", "HFS+", "-format", "UDZO", "-volname",
         "Cache - drag to Applications", "-srcfolder", str(payload), str(image)])
    run(["codesign", "--sign", identity, "--timestamp", str(image)])
    notarize(image, profile, output, "dmg")
    run(["xcrun", "stapler", "staple", str(image)])
    run(["xcrun", "stapler", "validate", str(image)])
    run(["hdiutil", "verify", "-quiet", str(image)])
    run(["spctl", "--assess", "--type", "execute", str(target)])
    run(["spctl", "--assess", "--type", "open", "--context", "context:primary-signature", str(image)])
    manifest.update(artifact=name, notarized=True, sha256=digest(image.read_bytes()), bundleSHA256=bundle_digest(target))
    receipt(output / "package.json", manifest)
    print(f"Notarized and stapled {image}. Nothing published.", flush=True)
    return image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--output", required=True, type=Path, help="New directory inside .build")
    parser.add_argument("--profile", required=True, help="Existing Keychain notarization profile name")
    parser.add_argument("--identity", required=True, help="Developer ID Application certificate fingerprint")
    args = parser.parse_args()
    try:
        prepare(args.candidate, args.output, args.profile, args.identity)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__": main()
