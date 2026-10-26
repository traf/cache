#!/usr/bin/env python3
"""Prepare local App Store review artwork without editing the package manifest."""
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / ".build/umbrel-icon"


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    icon = OUTPUT / "icon.png"
    # Remove the Mac artwork's transparent optical margin for Umbrel's tile mask.
    subprocess.run([
        "sips", "--cropToHeightWidth", "1024", "1024",
        str(ROOT / "src/mac/Resources/cache-dark.png"), "--out", str(icon),
    ], check=True, stdout=subprocess.DEVNULL)
    subprocess.run(["sips", "-Z", "256", str(icon)], check=True, stdout=subprocess.DEVNULL)
    print("Prepared .build/umbrel-icon/icon.png for review. Nothing published.")


if __name__ == "__main__":
    main()
