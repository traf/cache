"""Build the drag-to-Applications disk image: a plain dark Finder window with
an arrow from Cache on the left to Applications on the right. The names are
part of the artwork; Finder's own dark labels vanish into the black field.

Finder saves the window layout into the image's .DS_Store, so the layout is
set through Finder itself on a writable HFS+ copy (APFS images drop that file),
then compressed. Modeled on the Odyssey DMG script.
"""
import subprocess
import tempfile
import time
from pathlib import Path

# The window's content area; Finder adds the title bar on top.
WIDTH, HEIGHT, TITLEBAR = 560, 320, 28
ICON = 128
# Icon centers. The icon plus its name below is about 170pt tall, centered vertically.
APP_POSITION = (150, 139)
APPLICATIONS_POSITION = (410, 139)
# Finder colors are 16-bit RGB; black matches background.swift behind any uncovered edge.
BACKGROUND = (0, 0, 0)
ARTWORK = Path(__file__).with_name("background.swift")


def run(command):
    subprocess.run(command, check=True, stdout=subprocess.DEVNULL)


def background(folder):
    """Render the dark field and arrow as one Retina-ready TIFF inside the image."""
    folder.mkdir()
    run(["swift", str(ARTWORK), str(folder)])
    run(["tiffutil", "-cathidpicheck", str(folder / "background.png"), str(folder / "background@2x.png"),
         "-out", str(folder / "background.tiff")])
    for name in ("background.png", "background@2x.png"):
        (folder / name).unlink()
    return folder / "background.tiff"


def layout(mount, app, picture):
    left, top = 200, 120
    right, bottom = left + WIDTH, top + HEIGHT + TITLEBAR
    bounds = f"{{{left}, {top}, {right}, {bottom}}}"
    nudged = f"{{{left}, {top}, {right - 10}, {bottom - 10}}}"
    # Variable names avoid Finder's own terms ("disk", "view", "options").
    script = f'''
tell application "Finder"
  set dmgFolder to POSIX file "{mount}" as alias
  open dmgFolder
  set dmgWindow to front window
  delay 1
  set current view of dmgWindow to icon view
  set toolbar visible of dmgWindow to false
  set statusbar visible of dmgWindow to false
  set pathbar visible of dmgWindow to false
  set the bounds of dmgWindow to {bounds}
  set viewOptions to the icon view options of dmgWindow
  set arrangement of viewOptions to not arranged
  set icon size of viewOptions to {ICON}
  set text size of viewOptions to 13
  set label position of viewOptions to bottom
  set background color of viewOptions to {{{BACKGROUND[0]}, {BACKGROUND[1]}, {BACKGROUND[2]}}}
  set background picture of viewOptions to (POSIX file "{picture}" as alias)
  set position of item "{app}" of dmgFolder to {{{APP_POSITION[0]}, {APP_POSITION[1]}}}
  set position of item "Applications" of dmgFolder to {{{APPLICATIONS_POSITION[0]}, {APPLICATIONS_POSITION[1]}}}
  -- Close, reopen and nudge the window so Finder saves a real background
  -- bookmark and the positions; a shorter sequence isn't kept on macOS 26.
  close dmgWindow
  open dmgFolder
  set dmgWindow to front window
  delay 1
  set statusbar visible of dmgWindow to false
  set the bounds of dmgWindow to {nudged}
  delay 1
  set the bounds of dmgWindow to {bounds}
  update dmgFolder without registering applications
  delay 1
  close dmgWindow
  delay 2
end tell
'''
    subprocess.run(["osascript", "-e", script], check=True, stdout=subprocess.DEVNULL)


def create(payload, image, volume="Cache"):
    """Write a compressed, laid-out image of `payload` (Cache.app + Applications link) to `image`."""
    app = "Cache.app"
    with tempfile.TemporaryDirectory(prefix="cache-dmg-") as work:
        writable = Path(work) / "writable.dmg"
        mount = Path(work) / "mount"
        mount.mkdir()
        run(["hdiutil", "create", "-quiet", "-fs", "HFS+", "-format", "UDRW", "-volname", volume,
             "-srcfolder", str(payload), str(writable)])
        run(["hdiutil", "attach", "-quiet", "-nobrowse", "-noverify", "-noautoopen",
             "-mountpoint", str(mount), str(writable)])
        try:
            layout(mount, app, background(mount / ".background"))
            store = mount / ".DS_Store"
            for _ in range(50):
                if store.exists() and store.stat().st_size:
                    break
                time.sleep(0.1)
            else:
                raise ValueError("Finder did not save the disk image layout.")
            # Finder can tag the bundle while arranging it; strict signing rejects that.
            subprocess.run(["xattr", "-d", "com.apple.FinderInfo", str(mount / app)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            run(["codesign", "--verify", "--deep", "--strict", str(mount / app)])
        finally:
            run(["hdiutil", "detach", "-quiet", str(mount)])
        run(["hdiutil", "convert", "-quiet", str(writable), "-format", "UDZO",
             "-imagekey", "zlib-level=9", "-o", str(image)])
