#!/usr/bin/env python3
"""Prepare local App Store review artwork without editing the package manifest."""
from pathlib import Path
import struct
import subprocess

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / ".build/umbrel-icon"


def strip_metadata(path):
    """Drop the EXIF and text chunks sips adds; the release audit rejects embedded metadata."""
    data, offset = path.read_bytes(), 8
    clean = bytearray(data[:8])
    while offset + 12 <= len(data):
        size = struct.unpack(">I", data[offset:offset + 4])[0]
        if data[offset + 4:offset + 8] not in {b"eXIf", b"tEXt", b"iTXt", b"zTXt"}:
            clean += data[offset:offset + 12 + size]
        offset += 12 + size
    path.write_bytes(bytes(clean))


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    icon = OUTPUT / "icon.png"
    # Keep only the 824 px tile; Umbrel applies its own mask.
    subprocess.run([
        "sips", "--cropToHeightWidth", "824", "824",
        str(ROOT / "src/mac/Resources/cache-dark.png"), "--out", str(icon),
    ], check=True, stdout=subprocess.DEVNULL)
    subprocess.run(["sips", "-Z", "256", str(icon)], check=True, stdout=subprocess.DEVNULL)
    strip_metadata(icon)
    print("Prepared .build/umbrel-icon/icon.png for review. Nothing published.")


if __name__ == "__main__":
    main()
