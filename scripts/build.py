#!/usr/bin/env python3
"""Build a local review app. Does not launch, install or register background services."""
from pathlib import Path
import argparse
import shutil
import subprocess
import sys
from version import check

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--universal", action="store_true", help="Build Intel + Apple silicon in separate distribution output")
args = parser.parse_args()
check(ROOT)
engine_options = ["--universal"] if args.universal else []
subprocess.run([sys.executable, ROOT / "scripts/fetch-engine.py", "--check", *engine_options], cwd=ROOT, check=True)
output = ROOT / (".build/mac-universal" if args.universal else ".build")
build = ["swift", "build", "-c", "release"]
if args.universal:
    build += ["--arch", "arm64", "--arch", "x86_64", "--scratch-path", str(output / "swift")]
prefix = f"{ROOT}=/source/cache"
subprocess.run([*build,
                "-Xswiftc", "-debug-prefix-map", "-Xswiftc", prefix,
                "-Xswiftc", "-file-prefix-map", "-Xswiftc", prefix,
                "-Xlinker", "-rpath", "-Xlinker", "@executable_path/../Frameworks",
                "-Xlinker", "-S"], cwd=ROOT, check=True)
binary_dir = subprocess.check_output([*build, "--show-bin-path"], cwd=ROOT, text=True).strip()
binary = Path(binary_dir) / "Cache"
contents = binary.read_bytes()
if any(str(path).encode() in contents for path in (ROOT, Path.home())):
    raise SystemExit("The executable contains a private build path. Nothing packaged.")
app = output / "Cache.app/Contents"
if app.parent.exists():
    shutil.rmtree(app.parent)
(app / "MacOS").mkdir(parents=True, exist_ok=True)
(app / "Resources").mkdir(parents=True, exist_ok=True)
shutil.copy2(binary, app / "MacOS/Cache")
shutil.copy2(ROOT / "src/mac/Info.plist", app / "Info.plist")
resources = app / "Resources/Cache_CacheApp.bundle"
if resources.exists():
    shutil.rmtree(resources)
shutil.copytree(Path(binary_dir) / "Cache_CacheApp.bundle", resources)
scratch = output / "swift" if args.universal else output
framework = scratch / "artifacts/cache/Sparkle/Sparkle.xcframework/macos-arm64_x86_64/Sparkle.framework"
(app / "Frameworks").mkdir()
shutil.copytree(framework, app / "Frameworks/Sparkle.framework", symlinks=True)
iconset = output / "Cache.iconset"
iconset.mkdir(parents=True, exist_ok=True)
for size in (16, 32, 128, 256, 512):
    for scale in (1, 2):
        suffix = "@2x" if scale == 2 else ""
        target = iconset / f"icon_{size}x{size}{suffix}.png"
        subprocess.run(["sips", "-z", str(size * scale), str(size * scale),
                        ROOT / "src/mac/Resources/cache-dark.png", "--out", target],
                       check=True, stdout=subprocess.DEVNULL)
subprocess.run(["iconutil", "-c", "icns", iconset, "-o", app / "Resources/Cache.icns"], check=True)
engine = app / "Resources/Engine"
if engine.exists():
    shutil.rmtree(engine)
engine.mkdir()
for name in ("syncthing", "LICENSE.txt", "AUTHORS.txt", "README.txt", "provenance.json"):
    shutil.copy2(ROOT / (".build/engine-universal" if args.universal else ".build/engine") / name, engine / name)
shutil.copy2(ROOT / "src/sync/engine/NOTICE.md", engine / "NOTICE.md")
shutil.copy2(ROOT / "LICENSE", app / "Resources/LICENSE")
print(f"Built {app.parent}. Engine bundled; this build command does not activate sync.")
