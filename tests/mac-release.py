"""Notarization and update publication boundaries over disposable files only."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/mac"))
import appcast
import notarize
import package


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="cache-release-")
        self.root = Path(self.temporary.name).resolve()
        self.candidate = self.root / ".build/candidate"
        self.app = self.candidate / "staging/Cache.app"
        self.app.mkdir(parents=True)
        (self.app / "binary").write_bytes(b"signed fixture")
        (self.app / "binary").chmod(0o755)
        self.image = self.candidate / "Cache-0.2.0-universal.dmg"
        self.image.write_bytes(b"notarized fixture archive")
        self.record = dict(version="0.2.0", build="4", artifact=self.image.name, signing="developer-id",
                           notarized=False, sha256=package.digest(self.image.read_bytes()),
                           bundleSHA256=package.bundle_digest(self.app), minimumMacOS={"arm64": "14.0", "x86_64": "26.0"})
        self.save()
        self.before = self.snapshot()
        self.output = self.root / ".build/result"
        self.root_patch = patch.object(package, "ROOT", self.root)
        self.root_patch.start()

    def tearDown(self):
        self.root_patch.stop()
        self.temporary.cleanup()

    def save(self):
        (self.candidate / "package.json").write_text(json.dumps(self.record))

    def snapshot(self):
        return {str(p.relative_to(self.candidate)): (p.stat().st_mode, p.read_bytes())
                for p in self.candidate.rglob("*") if p.is_file()}

    def test_notarization_failure_keeps_candidate_and_interrupted_output(self):
        with patch.object(notarize, "run", return_value=""), patch.object(notarize, "validate_identity"), \
             patch.object(notarize, "notarize", side_effect=ValueError("disposable rejection")):
            with self.assertRaises(ValueError): notarize.prepare(self.candidate, self.output, "fixture", "fixture")
            before = package.bundle_digest(self.output / "staging/Cache.app")
            with self.assertRaises(FileExistsError): notarize.prepare(self.candidate, self.output, "fixture", "fixture")
            self.assertEqual(before, package.bundle_digest(self.output / "staging/Cache.app"))
        self.assertEqual(self.snapshot(), self.before)
        self.assertFalse((self.output / "package.json").exists())

    def test_changed_candidate_never_reaches_apple(self):
        (self.app / "binary").write_bytes(b"changed candidate")
        with patch.object(notarize, "run") as tool:
            with self.assertRaises(ValueError): notarize.prepare(self.candidate, self.output, "fixture", "fixture")
            tool.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_linked_candidate_is_rejected(self):
        link = self.root / ".build/linked"
        link.symlink_to(self.candidate, target_is_directory=True)
        with self.assertRaises(ValueError): notarize.prepare(link, self.output, "fixture", "fixture")
        self.assertEqual(self.snapshot(), self.before)

    def test_unnotarized_archive_cannot_get_an_update_feed(self):
        with patch.object(appcast, "run") as tool:
            with self.assertRaises(ValueError): appcast.prepare(self.candidate, self.output, "fixture")
            tool.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_changed_archive_cannot_get_an_update_feed(self):
        self.record["notarized"] = True
        self.save()
        self.image.write_bytes(b"changed archive")
        with patch.object(appcast, "run") as tool:
            with self.assertRaises(ValueError): appcast.prepare(self.candidate, self.output, "fixture")
            tool.assert_not_called()

    def test_architecture_requirements_are_preserved_in_feeds(self):
        ns = {"sparkle": appcast.SPARKLE}
        for architecture, minimum in [("arm64", "14.0.0"), ("x86_64", "26.0.0")]:
            item = ET.fromstring(appcast.xml_feed(self.record, architecture, "fixture-signature", 123)).find("channel/item")
            self.assertEqual(item.findtext("sparkle:minimumSystemVersion", namespaces=ns), minimum)
            self.assertEqual(item.findtext("sparkle:version", namespaces=ns), "4")
            enclosure = item.find("enclosure")
            self.assertEqual(enclosure.attrib["{" + appcast.SPARKLE + "}edSignature"], "fixture-signature")
            self.assertIn("/download/v0.2.0/Cache-0.2.0-universal.dmg", enclosure.attrib["url"])
            self.assertEqual(enclosure.attrib["length"], "123")

    def test_receipts_are_private_and_never_overwrite(self):
        path = self.root / "receipt.json"
        notarize.receipt(path, {"id": "fixture"})
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(FileExistsError): notarize.receipt(path, {"id": "other"})
        self.assertEqual(json.loads(path.read_text()), {"id": "fixture"})


if __name__ == "__main__": unittest.main()
