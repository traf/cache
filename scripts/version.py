#!/usr/bin/env python3
"""Check or advance Cache's shared release version. Never builds or publishes."""
import argparse
from pathlib import Path
import plistlib
import re

ROOT = Path(__file__).resolve().parents[1]
INPUTS = ("VERSION", "src/mac/Info.plist", "src/umbrel/cache/umbrel-app.yml")


def number(value):
    """Releases are MAJOR.MINOR (1.2); older ones had a patch part (1.1.1)."""
    if not re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(\.(0|[1-9][0-9]*))?", value):
        raise ValueError("Use MAJOR.MINOR, like 1.2, with no leading zeroes.")
    parts = tuple(map(int, value.split(".")))
    return parts + (0,) * (3 - len(parts))


def inputs(root):
    result = {}
    for name in INPUTS:
        path = root / name
        if any(p.is_symlink() for p in (path, *path.parents) if p.is_relative_to(root)):
            raise ValueError(f"Linked version input: {name}")
        result[name] = path.read_bytes()
    return result


def checked(data):
    value = data["VERSION"].decode().strip()
    number(value)
    info = plistlib.loads(data["src/mac/Info.plist"])
    manifest = re.findall(r'^version: "([^"]+)"$', data["src/umbrel/cache/umbrel-app.yml"].decode(), re.M)
    if info["CFBundleShortVersionString"] != value or manifest != [value]:
        raise ValueError("VERSION, Mac and Umbrel versions must match before building.")
    build = info["CFBundleVersion"]
    if not re.fullmatch(r"[1-9][0-9]*", build):
        raise ValueError("Mac build number must be a positive integer.")
    return value, int(build)


def check(root=ROOT):
    return checked(inputs(root))


def advance(target, root=ROOT):
    original = inputs(root)
    current, build = checked(original)
    major, minor, _ = number(current)
    target = {"minor": f"{major}.{minor + 1}", "major": f"{major + 1}.0"}.get(target, target)
    if number(target) <= number(current):
        raise ValueError(f"The next release must be newer than {current}.")
    updated = dict(original)
    updated["VERSION"] = (target + "\n").encode()
    info = original["src/mac/Info.plist"].decode()
    for key, value in (("CFBundleShortVersionString", target), ("CFBundleVersion", str(build + 1))):
        info, count = re.subn(rf"(<key>{key}</key>\s*<string>)[^<]*(</string>)",
                              lambda match: match[1] + value + match[2], info)
        if count != 1:
            raise ValueError(f"Expected one {key} in the Mac plist.")
    updated["src/mac/Info.plist"] = info.encode()
    updated["src/umbrel/cache/umbrel-app.yml"] = re.sub(
        rb'^version: "[^"]+"$', f'version: "{target}"'.encode(),
        original["src/umbrel/cache/umbrel-app.yml"], flags=re.M)
    checked(updated)
    # Restore the original source on ordinary write failures. An interrupted edit
    # leaves a detectable mismatch: builds always check these inputs first.
    written = []
    try:
        for name, data in updated.items():
            written.append(name)
            (root / name).write_bytes(data)
    except OSError:
        for name in reversed(written):
            (root / name).write_bytes(original[name])
        raise
    return target, build + 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", nargs="?", help="minor (1.1 to 1.2), major (1.2 to 2.0) or an explicit newer version")
    args = parser.parse_args(argv)
    try:
        value, build = advance(args.target) if args.target else check()
        print(f"Cache {value} · Mac build {build}")
        if args.target:
            print("Source metadata updated. Nothing built, installed or published.")
        return 0
    except (OSError, ValueError, KeyError, plistlib.InvalidFileException) as error:
        print(f"Version check failed: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
