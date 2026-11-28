"""Mac packaging boundaries using disposable apps and simulated signing/image tools."""
import hashlib
import importlib.util
import json
from pathlib import Path
import plistlib
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

REPOSITORY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY / "scripts/mac"))
spec = importlib.util.spec_from_file_location("package_mac", REPOSITORY / "scripts/mac/package.py")
package_mac = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package_mac)


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="cache-package-")
        self.root = Path(self.temporary.name).resolve()
        for name in ("src/mac/Info.plist", "src/mac/updates/config.json", "src/sync/engine/release.json", "VERSION"):
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(REPOSITORY / name, target)
        self.app = self.root / ".build/mac-universal/Cache.app"
        for name in package_mac.FILES:
            target = self.app / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"Disposable public fixture")
        shutil.copyfile(self.root / "src/mac/Info.plist", self.app / "Contents/Info.plist")
        release = json.loads((self.root / "src/sync/engine/release.json").read_text())
        asset = release["assets"]["universal"]
        self.provenance = {"version": release["version"], "archiveSHA256": asset["sha256"],
                           "archiveURL": f"https://github.com/syncthing/syncthing/releases/download/v{release['version']}/{asset['name']}",
                           "binarySHA256": package_mac.digest((self.app / package_mac.EXECUTABLES[1]).read_bytes())}
        (self.app / "Contents/Resources/Engine/provenance.json").write_text(json.dumps(self.provenance))
        framework = self.root / package_mac.upstream_framework().relative_to(REPOSITORY)
        (framework / 'Versions/B').mkdir(parents=True)
        (framework / 'Versions/B/Sparkle').write_bytes(b'pinned framework fixture')
        (framework / 'Versions/Current').symlink_to('B', target_is_directory=True)
        (framework / 'Sparkle').symlink_to('Versions/Current/Sparkle')
        shutil.copytree(framework, self.app / package_mac.FRAMEWORK, symlinks=True)
        self.private = self.root / "private-state"
        self.private.mkdir()
        for name in ("session.json", "config.xml", "cert.pem", "key.pem", "saved-version", "user-file"):
            (self.private / name).write_bytes(b"Keep existing files exactly as they are.")
        self.before_app = self.snapshot(self.app)
        self.before_private = self.snapshot(self.private)
        self.output = self.root / ".build/distribution/fixture"
        self.root_patch = patch.object(package_mac, "ROOT", self.root)
        self.root_patch.start()

    def tearDown(self):
        self.root_patch.stop()
        self.temporary.cleanup()

    def snapshot(self, folder):
        return {str(path.relative_to(folder)): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in folder.rglob("*") if path.is_file()}

    def tool(self, command):
        if command[0] == "lipo":
            return "arm64 x86_64\n"
        if command[:2] == ["xcrun", "vtool"]:
            minimum = "26.0" if command[3] == "x86_64" and command[-1].endswith("/syncthing") else "14.0"
            return f"    minos {minimum}\n"
        if command[0] == "codesign" and "--sign" in command and command[-1].endswith("/syncthing"):
            with Path(command[-1]).open("ab") as stream:
                stream.write(b"simulated signature")
        return ""

    @staticmethod
    def image(payload, image):
        Path(image).write_bytes(b"simulated disk image")

    def test_preview_only_changes_the_staged_copy(self):
        with patch.object(package_mac, "run", side_effect=self.tool), \
             patch.object(package_mac.dmg, "create", side_effect=self.image):
            artifact = package_mac.package(self.app, self.output)
        staged = self.output / "staging/Cache.app"
        self.assertTrue(plistlib.loads((staged / "Contents/Info.plist").read_bytes())["CacheDistribution"])
        provenance = json.loads((staged / "Contents/Resources/Engine/provenance.json").read_text())
        self.assertEqual(provenance["upstreamBinarySHA256"], self.provenance["binarySHA256"])
        self.assertEqual(provenance["binarySHA256"], package_mac.digest((staged / package_mac.EXECUTABLES[1]).read_bytes()))
        self.assertEqual((self.output / "staging/Applications").readlink(), Path("/Applications"))
        self.assertTrue(artifact.is_file())
        self.assertEqual(self.snapshot(self.app), self.before_app)
        self.assertEqual(self.snapshot(self.private), self.before_private)
        record = json.loads((self.output / "package.json").read_text())
        self.assertFalse(record["notarized"])
        self.assertEqual(record["signing"], "ad-hoc")
        self.assertEqual(record["minimumMacOS"], {"arm64": "14.0", "x86_64": "26.0"})
        self.assertEqual(plistlib.loads((staged / "Contents/Info.plist").read_bytes())["LSMinimumSystemVersionByArchitecture"],
                         record["minimumMacOS"])

    def test_interrupted_packaging_and_retry_preserve_every_existing_file(self):
        def failure(payload, image):
            Path(image).write_bytes(b"interrupted output")
            raise ValueError("simulated interruption")
        with patch.object(package_mac, "run", side_effect=self.tool), \
             patch.object(package_mac.dmg, "create", side_effect=failure):
            with self.assertRaises(ValueError):
                package_mac.package(self.app, self.output)
        interrupted = self.snapshot(self.output)
        self.assertFalse((self.output / "package.json").exists())
        with patch.object(package_mac, "run", side_effect=self.tool):
            with self.assertRaises(FileExistsError):
                package_mac.package(self.app, self.output)
        self.assertEqual(self.snapshot(self.output), interrupted)
        self.assertEqual(self.snapshot(self.app), self.before_app)
        self.assertEqual(self.snapshot(self.private), self.before_private)

    def test_existing_artifact_is_never_overwritten(self):
        self.output.mkdir(parents=True)
        previous = self.output / "release.dmg"
        previous.write_bytes(b"previous reviewed release")
        with patch.object(package_mac, "run") as tool:
            with self.assertRaises(FileExistsError):
                package_mac.package(self.app, self.output)
            tool.assert_not_called()
        self.assertEqual(previous.read_bytes(), b"previous reviewed release")

    def test_private_or_linked_bundle_entries_are_rejected_before_output(self):
        unexpected = self.app / "Contents/Resources/session.json"
        unexpected.write_bytes(b"private")
        with self.assertRaises(ValueError): package_mac.package(self.app, self.output)
        unexpected.unlink()
        icon = self.app / "Contents/Resources/Cache.icns"
        icon.unlink()
        icon.symlink_to(self.private / "user-file")
        with self.assertRaises(ValueError): package_mac.package(self.app, self.output)
        self.assertFalse(self.output.exists())
        self.assertEqual(self.snapshot(self.private), self.before_private)

    def test_changed_engine_or_version_is_rejected_before_output(self):
        engine = self.app / package_mac.EXECUTABLES[1]
        original = engine.read_bytes()
        engine.write_bytes(b"unverified engine")
        with self.assertRaises(ValueError): package_mac.package(self.app, self.output)
        engine.write_bytes(original)
        info_path = self.app / "Contents/Info.plist"
        info = plistlib.loads(info_path.read_bytes())
        info["CFBundleVersion"] = "0"
        info_path.write_bytes(plistlib.dumps(info))
        with self.assertRaises(ValueError): package_mac.package(self.app, self.output)
        self.assertFalse(self.output.exists())

    def test_architecture_failure_never_creates_a_finished_image(self):
        with patch.object(package_mac, "run", return_value="arm64\n"):
            with self.assertRaises(ValueError): package_mac.package(self.app, self.output)
        self.assertFalse((self.output / "package.json").exists())
        self.assertEqual(self.snapshot(self.app), self.before_app)

    def test_output_cannot_escape_build_or_follow_a_link(self):
        for output in (self.root / "release", self.root / ".build/../release", self.root / ".build"):
            with self.assertRaises(ValueError): package_mac.reserve_output(output)
        link = self.root / ".build/linked"
        link.symlink_to(self.private, target_is_directory=True)
        with self.assertRaises(ValueError): package_mac.reserve_output(link / "output")
        self.assertEqual(self.snapshot(self.private), self.before_private)

    def test_missing_minimum_os_metadata_is_rejected(self):
        with patch.object(package_mac, "run", return_value="unrecognized load commands"):
            with self.assertRaises(ValueError): package_mac.minimum_versions(self.app, "14.0")

    def test_changed_framework_or_escaping_symlink_is_rejected(self):
        binary = self.app / package_mac.FRAMEWORK / 'Versions/B/Sparkle'
        original = binary.read_bytes()
        binary.write_bytes(b'changed dependency')
        with self.assertRaises(ValueError): package_mac.package(self.app, self.output)
        binary.write_bytes(original)
        link = self.app / package_mac.FRAMEWORK / 'Sparkle'
        link.unlink()
        link.symlink_to(self.private / 'user-file')
        with self.assertRaises(ValueError): package_mac.package(self.app, self.output)
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
