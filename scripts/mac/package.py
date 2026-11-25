#!/usr/bin/env python3
"""Prepare a local Mac disk image. Never install, notarize, upload or publish it."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
FILES = {
    "Contents/Info.plist", "Contents/MacOS/Cache", "Contents/Resources/Cache.icns",
    "Contents/Resources/LICENSE", "Contents/Resources/Cache_CacheApp.bundle/Contents/Info.plist",
    *(f"Contents/Resources/Engine/{name}" for name in
      ("syncthing", "provenance.json", "LICENSE.txt", "AUTHORS.txt", "README.txt", "NOTICE.md")),
    *(f"Contents/Resources/Cache_CacheApp.bundle/Contents/Resources/{name}" for name in
      ("cache-dark.png", "cache-mark.svg", "umbrel-dark.png", "cacheignore")),
}
EXECUTABLES = ("Contents/MacOS/Cache", "Contents/Resources/Engine/syncthing")
FRAMEWORK = "Contents/Frameworks/Sparkle.framework"
HELPERS = tuple(FRAMEWORK + "/Versions/Current/" + name for name in (
    "Sparkle", "Autoupdate", "Updater.app/Contents/MacOS/Updater",
    "XPCServices/Installer.xpc/Contents/MacOS/Installer",
    "XPCServices/Downloader.xpc/Contents/MacOS/Downloader"))


def upstream_framework():
    return ROOT / ".build/mac-universal/swift/artifacts/cache/Sparkle/Sparkle.xcframework/macos-arm64_x86_64/Sparkle.framework"


def run(command):
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode:
        raise ValueError(f"{Path(command[0]).name} failed. No release artifact was completed.")
    return result.stdout


def digest(data):
    return hashlib.sha256(data).hexdigest()


def bundle_digest(app):
    if not app.is_dir() or any(p.is_symlink() for p in (app, *app.parents)):
        raise ValueError("The app must be an ordinary directory without linked parents.")
    value = hashlib.sha256()
    for path in sorted(app.rglob("*")):
        value.update(str(path.relative_to(app)).encode() + b"\0")
        if path.is_symlink():
            value.update(b"link\0" + str(path.readlink()).encode())
        elif path.is_file():
            value.update(str(path.stat().st_mode & 0o777).encode() + b"\0" + path.read_bytes())
        elif not path.is_dir():
            raise ValueError("Unexpected bundle entry.")
    return value.hexdigest()


def validate_identity(identity):
    if not re.fullmatch(r"[0-9A-Fa-f]{40}", identity):
        raise ValueError("Use a Developer ID Application certificate SHA-1 fingerprint.")
    identities = run(["security", "find-identity", "-v", "-p", "codesigning"])
    if not any(identity.upper() in line.upper() and '\"Developer ID Application:' in line for line in identities.splitlines()):
        raise ValueError("A valid Developer ID Application identity is required.")


def snapshot(app):
    """Only package known public bundle inputs; never follow links or copy xattrs."""
    if any(path.is_symlink() for path in (app, *app.parents)) or not app.is_dir():
        raise ValueError("The input app must be a real local directory.")
    paths = list(app.rglob("*"))
    if any(not (path.is_file() or path.is_dir() or path.is_symlink()) for path in paths):
        raise ValueError("Special bundle content is not supported.")
    expected = set(FILES)
    trusted = upstream_framework()
    if not trusted.is_dir():
        raise ValueError("The checksum-pinned Sparkle framework is missing. Rebuild the universal app.")
    framework_paths = [p for p in trusted.rglob("*") if p.is_file() or p.is_symlink()]
    expected.update(FRAMEWORK + "/" + str(p.relative_to(trusted)) for p in framework_paths)
    found = {str(path.relative_to(app)) for path in paths if path.is_file() or path.is_symlink()}
    if found != expected:
        raise ValueError("The app contains missing or unexpected files. Rebuild it from reviewed source.")
    links, data = {}, {}
    for name in sorted(expected):
        path = app / name
        if name.startswith(FRAMEWORK + "/"):
            original = trusted / path.relative_to(app / FRAMEWORK)
            if original.is_symlink():
                if (not path.is_symlink() or path.readlink() != original.readlink()
                        or (app / FRAMEWORK).resolve() not in path.resolve().parents):
                    raise ValueError("A Sparkle framework link changed or escapes its bundle.")
                links[name] = str(path.readlink())
                continue
            if path.is_symlink() or path.read_bytes() != original.read_bytes():
                raise ValueError("The Sparkle framework does not match its pinned upstream bytes.")
        elif path.is_symlink():
            raise ValueError("Linked app content is not supported outside the pinned framework.")
        if not path.is_file():
            raise ValueError("Special bundle content is not supported.")
        data[name] = path.read_bytes()
    for name, content in data.items():
        if any(str(path).encode() in content for path in (ROOT, Path.home())):
            raise ValueError(f"Private build path in {name}; packaging stopped.")
    provenance = json.loads(data["Contents/Resources/Engine/provenance.json"])
    release = json.loads((ROOT / "src/sync/engine/release.json").read_text())
    asset = release["assets"]["universal"]
    expected_url = f"https://github.com/syncthing/syncthing/releases/download/v{release['version']}/{asset['name']}"
    if (provenance.get("binarySHA256") != digest(data[EXECUTABLES[1]])
            or provenance.get("version") != release["version"]
            or provenance.get("archiveURL") != expected_url
            or provenance.get("archiveSHA256") != asset["sha256"]):
        raise ValueError("The bundled engine does not match its pinned universal provenance.")
    info = plistlib.loads(data["Contents/Info.plist"])
    source_info = plistlib.loads((ROOT / "src/mac/Info.plist").read_bytes())
    for key in ("CFBundleIdentifier", "CFBundleVersion", "CFBundleShortVersionString"):
        if info.get(key) != source_info[key]:
            raise ValueError("The app metadata is stale. Rebuild before packaging.")
    if info["CFBundleShortVersionString"] != (ROOT / "VERSION").read_text().strip():
        raise ValueError("The app version does not match VERSION.")
    return data, links, info


def reserve_output(output):
    output = output.absolute()
    build = ROOT / ".build"
    if ".." in output.parts or output == build or build not in output.parents:
        raise ValueError("Package output must be a new directory inside .build.")
    if any(path.is_symlink() for path in (output, *output.parents)):
        raise ValueError("Package output must not follow links.")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.mkdir()  # Exclusive: existing artifacts and interrupted work remain untouched.
    return output


def sign(app, identity):
    signer = identity or "-"
    options = ["--timestamp", "--options", "runtime"] if identity else []
    engine = app / EXECUTABLES[1]
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    run(["codesign", "--force", "--sign", signer, *options, "--identifier",
         info["CFBundleIdentifier"] + ".engine", str(engine)])
    run(["codesign", "--verify", "--strict", str(engine)])
    manifest = app / "Contents/Resources/Engine/provenance.json"
    provenance = json.loads(manifest.read_text())
    provenance["upstreamBinarySHA256"] = provenance["binarySHA256"]
    provenance["binarySHA256"] = digest(engine.read_bytes())
    manifest.write_text(json.dumps(provenance, indent=2) + "\n")
    framework = app / FRAMEWORK
    current = framework / "Versions/Current"
    for relative in ("XPCServices/Installer.xpc", "XPCServices/Downloader.xpc", "Updater.app", "Autoupdate"):
        run(["codesign", "--force", "--sign", signer, *options, "--preserve-metadata=identifier,entitlements", str(current / relative)])
    run(["codesign", "--force", "--sign", signer, *options, str(framework)])
    run(["codesign", "--verify", "--deep", "--strict", str(framework)])
    # The app signature seals the updated engine checksum. Never use --deep to sign.
    run(["codesign", "--force", "--sign", signer, *options, str(app)])
    run(["codesign", "--verify", "--deep", "--strict", str(app)])


def minimum_versions(app, baseline):
    """Include the engine's requirements, which can differ between architectures."""
    def version(value):
        parts = tuple(int(part) for part in value.split("."))
        return parts + (0,) * (3 - len(parts))
    result = {}
    for architecture in ("arm64", "x86_64"):
        values = [baseline]
        for name in (*EXECUTABLES, *HELPERS):
            metadata = run(["xcrun", "vtool", "-arch", architecture, "-show-build", str(app / name)])
            matches = re.findall(r"^\s*minos\s+(\d+(?:\.\d+){1,2})\s*$", metadata, re.MULTILINE)
            if len(matches) != 1:
                raise ValueError("Could not verify the minimum macOS version of every executable.")
            values.extend(matches)
        result[architecture] = max(values, key=version)
    return result


def package(app, output, identity=None):
    data, links, info = snapshot(app)
    if identity:
        validate_identity(identity)
    output = reserve_output(output)
    payload = output / "staging"
    staged = payload / "Cache.app"
    for name, content in data.items():
        target = staged / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(content)
        target.chmod(0o755 if name in EXECUTABLES or (app / name).stat().st_mode & 0o111 else 0o644)
    for name, destination in links.items():
        target = staged / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.symlink_to(destination)
    for name in EXECUTABLES:
        if set(run(["lipo", "-archs", str(staged / name)]).split()) != {"arm64", "x86_64"}:
            raise ValueError("Both the app and engine must contain arm64 and x86_64.")
    info["CacheDistribution"] = True
    updates = json.loads((ROOT / "src/mac/updates/config.json").read_text())
    if len(base64.b64decode(updates["publicKey"], validate=True)) != 32 or not updates["feedURL"].startswith("https://"):
        raise ValueError("The public update configuration is invalid.")
    info.update(CFBundleIdentifier=updates["bundleIdentifier"], SUFeedURL=updates["feedURL"],
                SUPublicEDKey=updates["publicKey"], CacheUpdatesEnabled=bool(identity), SUEnableAutomaticChecks=False,
                SUAutomaticallyUpdate=False, SUEnableSystemProfiling=False, SUVerifyUpdateBeforeExtraction=True,
                SURequireSignedFeed=True)
    minimums = minimum_versions(staged, info["LSMinimumSystemVersion"])
    info["LSMinimumSystemVersionByArchitecture"] = minimums
    (staged / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
    sign(staged, identity)
    (payload / "Applications").symlink_to("/Applications", target_is_directory=True)
    mode = "candidate" if identity else "preview"
    name = f"Cache-{info['CFBundleShortVersionString']}-universal-{mode}.dmg"
    partial = output / ".incomplete.dmg"
    run(["hdiutil", "create", "-quiet", "-fs", "HFS+", "-format", "UDZO", "-volname",
         "Cache - drag to Applications", "-srcfolder", str(payload), str(partial)])
    if identity:
        run(["codesign", "--sign", identity, "--timestamp", str(partial)])
        run(["codesign", "--verify", "--strict", str(partial)])
    run(["hdiutil", "verify", "-quiet", str(partial)])
    artifact = output / name
    os.link(partial, artifact)  # Finalize locally without replacing any existing file.
    partial.unlink()
    record = {"version": info["CFBundleShortVersionString"], "build": info["CFBundleVersion"],
              "bundleIdentifier": info["CFBundleIdentifier"],
              "architectures": ["arm64", "x86_64"], "signing": "developer-id" if identity else "ad-hoc",
              "minimumMacOS": minimums,
              "bundleSHA256": bundle_digest(staged),
              "notarized": False, "artifact": name, "sha256": digest(artifact.read_bytes())}
    with (output / "package.json").open("x") as stream:
        json.dump(record, stream, indent=2)
        stream.write("\n")
    return artifact


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--identity", help="Developer ID Application certificate fingerprint; omit for a local preview")
    parser.add_argument("--output", type=Path, help="New output directory inside .build; existing directories are never replaced")
    args = parser.parse_args(argv)
    info = plistlib.loads((ROOT / "src/mac/Info.plist").read_bytes())
    mode = "candidate" if args.identity else "preview"
    output = args.output or ROOT / f".build/distribution/mac-{info['CFBundleShortVersionString']}-{info['CFBundleVersion']}-{mode}"
    try:
        artifact = package(ROOT / ".build/mac-universal/Cache.app", output, args.identity)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"{error}\n")
    print(f"Prepared {artifact}\nLocal {mode} only; not notarized or published.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
