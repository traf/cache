"""Release metadata checks in disposable source folders; no builds or installs."""
import importlib.util
import json
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("cache_version", ROOT / "scripts/version.py")
version = importlib.util.module_from_spec(spec)
spec.loader.exec_module(version)


class VersionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="cache-version-")
        self.root = Path(self.temporary.name).resolve()
        for name in version.INPUTS:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
        (self.root / "VERSION").write_text("0.1.9\n")
        self.plist = self.root / "src/mac/Info.plist"
        self.plist.write_bytes(plistlib.dumps({"CFBundleShortVersionString": "0.1.9", "CFBundleVersion": "7",
                                            "CFBundleIdentifier": "example.cache.fixture"}))
        (self.root / "src/umbrel/cache/umbrel-app.yml").write_text('version: "0.1.9"\nport: 3453\n')

    def tearDown(self):
        self.temporary.cleanup()

    def test_numeric_version_order_and_format(self):
        self.assertGreater(version.number("0.1.11"), version.number("0.1.2"))
        self.assertGreater(version.number("1.2"), version.number("1.1.1"), "two-part releases follow older three-part ones")
        self.assertEqual(version.number("1.2"), version.number("1.2.0"))
        for invalid in ("0.01.2", "1", "v0.1.2", "0.1.2" + ".3", "-1.0", "1.02", "0.1.2\n"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                version.number(invalid)

    def test_advances_all_metadata_preserving_other_fields(self):
        self.assertEqual(version.advance("minor", self.root), ("0.2", 8), "releases are MAJOR.MINOR")
        self.assertEqual(version.check(self.root), ("0.2", 8))
        self.assertEqual(version.advance("0.3", self.root), ("0.3", 9))
        self.assertEqual(version.advance("major", self.root), ("1.0", 10))
        self.assertEqual(version.advance("minor", self.root), ("1.1", 11))
        self.assertEqual(plistlib.loads(self.plist.read_bytes())["CFBundleIdentifier"], "example.cache.fixture")
        self.assertIn("port: 3453", (self.root / "src/umbrel/cache/umbrel-app.yml").read_text())

    def test_rejects_downgrades_and_unchanged_versions_without_writing(self):
        original = version.inputs(self.root)
        for target in ("0.1.2", "0.1.9", "broken"):
            with self.subTest(target=target), self.assertRaises(ValueError):
                version.advance(target, self.root)
            self.assertEqual(version.inputs(self.root), original)

    def test_rejects_mismatch_before_build_and_preserves_source(self):
        (self.root / "VERSION").write_text("0.1.10\n")
        original = version.inputs(self.root)
        with self.assertRaises(ValueError):
            version.advance("minor", self.root)
        self.assertEqual(version.inputs(self.root), original)
        scripts = self.root / "scripts"
        scripts.mkdir()
        for name in ("version.py", "build.py", "prepare-umbrel.py"):
            shutil.copy2(ROOT / "scripts" / name, scripts / name)
        # No engine, compiler or image exists here: version validation must run first.
        for name in ("build.py", "prepare-umbrel.py"):
            result = subprocess.run([sys.executable, scripts / name], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("versions must match", result.stderr)
        self.assertFalse((self.root / ".build").exists())

    def test_failed_write_restores_source(self):
        original = version.inputs(self.root)
        write = Path.write_bytes
        failed = False
        def fail_once(path, data):
            nonlocal failed
            if path == self.plist and not failed:
                failed = True
                write(path, data[:12])
                raise OSError("Interrupted write fixture")
            return write(path, data)
        with patch.object(Path, "write_bytes", fail_once), self.assertRaises(OSError):
            version.advance("minor", self.root)
        self.assertEqual(version.inputs(self.root), original)

    def test_bundle_preparation_rejects_wrong_image_and_update_versions(self):
        scripts = self.root / "scripts"
        scripts.mkdir()
        for name in ("version.py", "prepare-umbrel.py"):
            shutil.copy2(ROOT / "scripts" / name, scripts / name)
        build = self.root / "image-build"
        build.mkdir()
        (build / "build.json").write_text(json.dumps({"images": [
            {"architecture": "amd64", "tag": "cache-companion:0.1.8-dev-amd64"}]}))
        result = subprocess.run([sys.executable, scripts / "prepare-umbrel.py", "--build-dir", build],
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Image tag differs", result.stderr)
        baseline = build / "baseline.json"
        baseline.write_text(json.dumps({"toVersion": "0.1.8"}))
        result = subprocess.run([sys.executable, scripts / "prepare-umbrel.py", "--update-baseline", baseline],
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Update target differs", result.stderr)
        self.assertFalse((self.root / ".build").exists())

    def test_linked_metadata_is_never_modified(self):
        target = self.root / "original.plist"
        self.plist.rename(target)
        before = target.read_bytes()
        self.plist.symlink_to(target)
        with self.assertRaises(ValueError):
            version.advance("minor", self.root)
        self.assertEqual(target.read_bytes(), before)

    def test_check_is_read_only(self):
        original = version.inputs(self.root)
        self.assertEqual(version.check(self.root), ("0.1.9", 7))
        self.assertEqual(version.inputs(self.root), original)


if __name__ == "__main__":
    unittest.main()
