#!/usr/bin/env python3
"""Prepare signed, architecture-specific update feeds from a notarized Mac package."""
import argparse
from datetime import datetime, timezone
from email.utils import format_datetime
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import xml.etree.ElementTree as ET

from package import ROOT, bundle_digest, digest, reserve_output, run
from tools import fetch

SPARKLE = "http://www.andymatuschak.org/xml-namespaces/sparkle"
RELEASES = "https://github.com/traf/cache/releases"
ET.register_namespace("sparkle", SPARKLE)


def xml_feed(record, architecture, signature, length):
    minimum = record["minimumMacOS"][architecture].split(".")
    minimum += ["0"] * (3 - len(minimum))
    rss = ET.Element("rss", version="2.0")
    channel = ET.SubElement(rss, "channel")
    ET.SubElement(channel, "title").text = "Cache"
    ET.SubElement(channel, "link").text = RELEASES
    item = ET.SubElement(channel, "item")
    ET.SubElement(item, "title").text = "Cache " + record["version"]
    ET.SubElement(item, "pubDate").text = format_datetime(datetime.now(timezone.utc))
    ET.SubElement(item, "link").text = RELEASES + "/tag/v" + record["version"]
    for name, value in (("version", record["build"]), ("shortVersionString", record["version"]),
                        ("minimumSystemVersion", ".".join(minimum))):
        ET.SubElement(item, "{" + SPARKLE + "}" + name).text = value
    if architecture == "arm64":
        ET.SubElement(item, "{" + SPARKLE + "}hardwareRequirements").text = "arm64"
    ET.SubElement(item, "enclosure", {
        "url": RELEASES + "/download/v" + record["version"] + "/" + record["artifact"],
        "length": str(length), "type": "application/octet-stream", "{" + SPARKLE + "}edSignature": signature,
    })
    ET.indent(rss)
    return ET.tostring(rss, encoding="utf-8", xml_declaration=True) + b"\n"


def prepare(candidate, output, account, key_file=None):
    candidate = candidate.absolute()
    if any(p.is_symlink() for p in (candidate, *candidate.parents)):
        raise ValueError("The notarized package must not follow links.")
    record = json.loads((candidate / "package.json").read_text())
    artifact = candidate / record["artifact"]
    app = candidate / "staging/Cache.app"
    if (record.get("notarized") is not True or record.get("signing") != "developer-id"
            or not re.fullmatch(r"\d+\.\d+(\.\d+)?", record["version"])
            or Path(record["artifact"]).name != record["artifact"] or artifact.is_symlink()
            or digest(artifact.read_bytes()) != record["sha256"] or bundle_digest(app) != record["bundleSHA256"]):
        raise ValueError("Choose an unchanged, notarized package.")
    run(["codesign", "--verify", "--deep", "--strict", str(app)])
    run(["xcrun", "stapler", "validate", str(artifact)])
    configuration = json.loads((ROOT / "src/mac/updates/config.json").read_text())
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    if any(info.get(key) != configuration[value] for key, value in (
            ("SUPublicEDKey", "publicKey"), ("SUFeedURL", "feedURL"), ("CFBundleIdentifier", "bundleIdentifier"))):
        raise ValueError("The candidate's update configuration differs from the reviewed source.")
    tools = fetch()
    if not key_file:
        key = run([str(tools / "generate_keys"), "--account", account, "-p"]).strip()
        if key != configuration["publicKey"]:
            raise ValueError("The update key does not match the app's public configuration.")
    output = reserve_output(output)
    target = output / record["artifact"]
    shutil.copyfile(artifact, target)
    if digest(target.read_bytes()) != record["sha256"]:
        raise ValueError("The copied release artifact changed.")
    # GitHub Actions signs from a key file; a local release uses the Keychain account.
    sign = [str(tools / "sign_update"), *(["--ed-key-file", str(key_file)] if key_file else ["--account", account])]
    signature = run([*sign, "-p", str(target)]).strip()
    run([*sign, "--verify", str(target), signature])
    if key_file:
        # The key file must match the public key installed copies trust.
        run(["swift", str(ROOT / "scripts/mac/edkey.swift"), configuration["publicKey"], signature, str(target)])
    files = {target.name: record["sha256"]}
    for architecture in ("arm64", "x86_64"):
        feed = output / f"appcast-{architecture}.xml"
        feed.write_bytes(xml_feed(record, architecture, signature, target.stat().st_size))
        run([*sign, str(feed)])
        run([*sign, "--verify", str(feed)])
        files[feed.name] = digest(feed.read_bytes())
    (output / "checksums.txt").write_text("".join(f"{sha}  {name}\n" for name, sha in sorted(files.items())))
    print("Prepared and verified the Mac archive and both signed update feeds. Nothing published.")
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--account", default="cache-updates", help="Existing Keychain update-signing account")
    parser.add_argument("--key-file", type=Path, default=os.environ.get("CACHE_UPDATE_KEY_FILE"),
                        help="Update-signing key file instead of the Keychain (used by GitHub Actions)")
    args = parser.parse_args()
    try:
        prepare(args.candidate, args.output, args.account, args.key_file)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"{error}\n")
