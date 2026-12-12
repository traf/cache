#!/usr/bin/env python3
"""Build, notarize and publish the Mac app to GitHub Releases in one step.

Refuses to run unless the release matches what's on GitHub: a clean checkout,
pushed to main, with passing checks. The release tag always points at that
commit, and the build number must beat the one already published so installed
copies update. Signing settings stay in ignored .build/mac-release.json.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
SETTINGS = ROOT / ".build/mac-release.json"
REPOSITORY = "traf/cache"
LABELS = {
    "Cache.dmg": "⬇ Download Cache for Mac (DMG)",
    "appcast-arm64.xml": "Update feed, Apple silicon (used by the app)",
    "appcast-x86_64.xml": "Update feed, Intel (used by the app)",
    "checksums.txt": "Checksums",
}
NOTES = """## [⬇ Download Cache for Mac](https://github.com/{repository}/releases/latest/download/Cache.dmg)

Open the DMG, drag Cache to Applications, open it and approve your Mac on Umbrel. Works on macOS 14+ (Apple silicon) and macOS 26+ (Intel).

<sub>The other files below are used by the app's updater. You only need the DMG.</sub>
"""


def run(*command, capture=False):
    result = subprocess.run(command, cwd=ROOT, check=True, text=True,
                            stdout=subprocess.PIPE if capture else None)
    return result.stdout.strip() if capture else ""


def require_published_commit(status, local, remote, checks):
    """The release must be exactly what's on main and has passed CI."""
    if status:
        raise ValueError("Commit or discard local changes first.")
    if local != remote:
        raise ValueError("Push main first; the release must match GitHub.")
    if checks != "success":
        raise ValueError(f"Checks for {local[:7]} are {checks or 'missing'}. Wait for them to pass.")


def workflow_checks():
    """In the Release workflow, the checks run as jobs of the same run, before this one."""
    jobs = json.loads(run("gh", "api", f"repos/{REPOSITORY}/actions/runs/{os.environ['GITHUB_RUN_ID']}/jobs",
                          "-q", "[.jobs[] | select(.name | startswith(\"checks / \")) | .conclusion]", capture=True))
    return "success" if jobs and all(state == "success" for state in jobs) else next(
        (state for state in jobs if state != "success"), None) or "missing"


def require_newer_build(published, local):
    """Installed copies only update to a higher build number."""
    if published is not None and int(local) <= int(published):
        raise ValueError(f"Build {local} isn't newer than published build {published}. Raise CFBundleVersion.")


def published_build(version):
    url = f"https://github.com/{REPOSITORY}/releases/download/v{version}/appcast-arm64.xml"
    try:
        feed = urllib.request.urlopen(url, timeout=15).read().decode()
    except Exception:
        return None  # Nothing published for this version yet.
    match = re.search(r"<sparkle:version>(\d+)</sparkle:version>", feed)
    return match[1] if match else None


def tag_commit(version):
    result = subprocess.run(["gh", "api", f"repos/{REPOSITORY}/commits/v{version}", "-q", ".sha"], cwd=ROOT,
                            capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else None


def settings(args):
    saved = json.loads(SETTINGS.read_text()) if SETTINGS.exists() else {}
    identity = args.identity or saved.get("identity")
    profile = args.profile or saved.get("profile")
    if not identity or not profile:
        raise ValueError("Pass --identity and --profile once; they're remembered in .build/mac-release.json.")
    SETTINGS.parent.mkdir(exist_ok=True)
    SETTINGS.write_text(json.dumps({"identity": identity, "profile": profile}, indent=2) + "\n")
    return identity, profile


def publish(output, version, commit):
    tag = f"v{version}"
    files = [str(output / name) for name in LABELS]
    exists = subprocess.run(["gh", "release", "view", tag, "-R", REPOSITORY], cwd=ROOT,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    if exists:
        # Point the tag at this commit so the source downloads match the app.
        run("gh", "api", "-X", "PATCH", f"repos/{REPOSITORY}/git/refs/tags/{tag}",
            "-f", f"sha={commit}", "-F", "force=true", capture=True)
        run("gh", "release", "upload", tag, "-R", REPOSITORY, "--clobber", *files)
    else:
        run("gh", "release", "create", tag, "-R", REPOSITORY, "--target", commit, "--latest",
            "--title", f"Cache {version}", "--notes", NOTES.format(repository=REPOSITORY), *files)
    assets = json.loads(run("gh", "api", f"repos/{REPOSITORY}/releases/tags/{tag}", capture=True))["assets"]
    for asset in assets:
        if asset["name"] in LABELS:
            run("gh", "api", "-X", "PATCH", f"repos/{REPOSITORY}/releases/assets/{asset['id']}",
                "-f", f"label={LABELS[asset['name']]}", capture=True)
    downloaded = subprocess.run(["gh", "release", "download", tag, "-R", REPOSITORY, "-p", "Cache.dmg", "-O", "-"],
                                cwd=ROOT, check=True, stdout=subprocess.PIPE).stdout
    if hashlib.sha256(downloaded).hexdigest() != hashlib.sha256((output / "Cache.dmg").read_bytes()).hexdigest():
        raise ValueError("The uploaded DMG doesn't match the notarized build.")
    return f"https://github.com/{REPOSITORY}/releases/tag/{tag}"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--identity", help="Developer ID Application certificate fingerprint (remembered)")
    parser.add_argument("--profile", help="Saved notarytool keychain profile (remembered)")
    args = parser.parse_args(argv)
    identity, profile = settings(args)
    run("git", "fetch", "-q", "origin", "main")
    commit = run("git", "rev-parse", "HEAD", capture=True)
    checks = workflow_checks() if os.environ.get("GITHUB_ACTIONS") == "true" else run(
        "gh", "run", "list", "-R", REPOSITORY, "--commit", commit, "-L", "1",
        "--json", "conclusion", "-q", ".[0].conclusion", capture=True)
    require_published_commit(run("git", "status", "--porcelain", capture=True), commit,
                             run("git", "rev-parse", "origin/main", capture=True), checks)
    info = plistlib.loads((ROOT / "src/mac/Info.plist").read_bytes())
    version, build = info["CFBundleShortVersionString"], info["CFBundleVersion"]
    published = published_build(version)
    if published == build and tag_commit(version) == commit:
        # Re-running a release job after a later step failed must not fail here.
        print(f"Cache {version} (build {build}) is already published from {commit[:7]}.")
        return
    require_newer_build(published, build)
    base = ROOT / f".build/distribution/mac-{version}-{build}-{commit[:7]}"
    candidate, notarized, release = (Path(f"{base}-{step}") for step in ("candidate", "notarized", "release"))
    cache = [sys.executable, str(ROOT / "scripts/cache")]
    run(*cache, "package", "--identity", identity, "--output", str(candidate))
    run(*cache, "notarize", str(candidate), "--output", str(notarized), "--profile", profile, "--identity", identity)
    run(*cache, "appcast", str(notarized), "--output", str(release))
    print("Published", publish(release, version, commit))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"Release stopped: {error}")
