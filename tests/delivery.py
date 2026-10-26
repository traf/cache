"""Private update guards; disposable files and mocked system commands only."""
from contextlib import nullcontext
import copy
import hashlib
import importlib.util
import json
import shutil
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("updater", ROOT / "scripts/update-umbrel.py")
updater = importlib.util.module_from_spec(spec)
spec.loader.exec_module(updater)


class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="cache-update-check-")
        self.root = Path(self.temporary.name)
        self.store = self.root / "store"
        self.app = self.store / "cache"
        self.data = self.root / "app-data/cache"
        self.bundle = self.root / "bundle"
        for path in (self.app, self.data, self.bundle / "cache"):
            path.mkdir(parents=True)
        original = {"umbrel-app.yml": 'version: "0.1.0"\n', "docker-compose.yml": "services: {}\n"}
        for name, value in original.items():
            (self.app / name).write_text(value)
        (self.data / "umbrel-app.yml").write_text(original["umbrel-app.yml"])
        (self.bundle / "cache/umbrel-app.yml").write_text('version: "0.1.1"\n')
        self.record = {
            "image": {"tag": "cache-companion:0.1.1-dev-amd64", "imageID": "new", "configID": "new-config"},
            "update": {"fromVersion": "0.1.0", "toVersion": "0.1.1", "imageID": "old",
                       "packageFiles": {name: hashlib.sha256(value.encode()).hexdigest()
                                        for name, value in original.items()}},
        }
        self.commands = []
        def run(*args, **kwargs):
            self.commands.append(args)
            if args[:2] == ("docker", "inspect"):
                return "old"
            if args[:2] == ("docker", "ps") and "--all" not in args:
                return "container-id"
            return ""
        self.patches = [
            patch.object(updater.delivery, "UMBREL", self.root),
            patch.object(updater.delivery, "STORE", self.store),
            patch.object(updater.delivery, "APP", self.app),
            patch.object(updater.delivery, "BUNDLE", self.bundle),
            patch.object(updater, "run", run),
            patch.object(updater.os, "geteuid", return_value=0),
            patch.object(updater.platform, "system", return_value="Linux"),
            patch.object(updater.platform, "machine", return_value="x86_64"),
            patch.object(updater.shutil, "which", side_effect=lambda command: "/fixture/" + command),
        ]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temporary.cleanup()

    def test_preflight_only_reads_and_preserves_data(self):
        sentinel = self.data / "keep"
        sentinel.write_text("preserved")
        backup, image = updater.preflight(self.record)
        self.assertEqual(image, "old")
        self.assertFalse(backup.exists())
        self.assertEqual(sentinel.read_text(), "preserved")
        self.assertTrue(all(command[0] == "ss" or command[:2] in
                            [("docker", "ps"), ("docker", "inspect"), ("docker", "image")]
                            for command in self.commands))

    def test_source_layout_change_requires_an_empty_shared_catalog(self):
        self.record["update"]["requiresEmptyCatalog"] = True
        session = self.data / "data/session.json"
        session.parent.mkdir()
        session.write_text(json.dumps({"folders": [{"id": "existing"}]}))
        with self.assertRaisesRegex(RuntimeError, "need migration"):
            updater.preflight(self.record)
        self.assertFalse(self.commands)
        session.write_text(json.dumps({"folders": []}))
        updater.preflight(self.record)

    def test_changed_package_stops_before_docker(self):
        (self.app / "docker-compose.yml").write_text("changed")
        with self.assertRaisesRegex(RuntimeError, "package changed"):
            updater.preflight(self.record)
        self.assertFalse(self.commands)

    def test_different_installed_version_is_rejected(self):
        (self.data / "umbrel-app.yml").write_text('version: "9.0.0"')
        with self.assertRaisesRegex(RuntimeError, "Installed version differs"):
            updater.preflight(self.record)

    def test_partial_update_backup_requires_review(self):
        self.bundle.with_name("cache-update-backup-0.1.0").mkdir()
        with self.assertRaisesRegex(RuntimeError, "earlier update backup"):
            updater.preflight(self.record)

    def test_symlink_and_unexpected_file_set_are_rejected(self):
        (self.app / "docker-compose.yml").unlink()
        (self.app / "docker-compose.yml").symlink_to(self.data / "umbrel-app.yml")
        with self.assertRaisesRegex(RuntimeError, "package changed"):
            updater.preflight(self.record)
        record = copy.deepcopy(self.record)
        record["update"]["packageFiles"]["../../escape"] = "digest"
        with self.assertRaisesRegex(RuntimeError, "exactly the reviewed"):
            updater.preflight(record)

    def remove_store_package_with_verified_recovery(self):
        shutil.copytree(self.app, self.bundle / "baseline")
        shutil.rmtree(self.app)

    def test_missing_store_entry_is_checked_without_mutating_install(self):
        self.remove_store_package_with_verified_recovery()
        backup, image = updater.preflight(self.record)
        self.assertEqual(image, "old")
        self.assertFalse(self.app.exists())
        self.assertFalse(backup.exists())

    def test_missing_or_changed_recovery_is_rejected(self):
        self.remove_store_package_with_verified_recovery()
        (self.bundle / "baseline/docker-compose.yml").write_text("unreviewed")
        with self.assertRaisesRegex(RuntimeError, "package changed"):
            updater.preflight(self.record)
        shutil.rmtree(self.bundle / "baseline")
        with self.assertRaisesRegex(RuntimeError, "recovery copy"):
            updater.preflight(self.record)
        self.assertFalse(self.commands)

    def test_recovery_cannot_mask_a_changed_or_linked_store_entry(self):
        self.remove_store_package_with_verified_recovery()
        self.app.symlink_to(self.bundle / "baseline", target_is_directory=True)
        with self.assertRaisesRegex(RuntimeError, "Unexpected package location"):
            updater.preflight(self.record)
        self.app.unlink()
        self.app.mkdir()
        with self.assertRaisesRegex(RuntimeError, "package changed"):
            updater.preflight(self.record)
        self.assertFalse(self.commands)

    def test_update_recovers_store_entry_and_preserves_app_data(self):
        self.remove_store_package_with_verified_recovery()
        (self.bundle / "cache/docker-compose.yml").write_text("image: __CACHE_PRIVATE_IMAGE__\n")
        sentinel = self.data / "keep"
        sentinel.write_text("preserved")
        backup, image = updater.preflight(self.record)
        with patch.object(updater.delivery, "delivered_image", return_value=nullcontext(("pinned-image", "new"))), \
             patch.object(updater.delivery, "wait_companion"), patch.object(updater, "verify_transport"):
            updater.update(self.record, backup, image)
        self.assertEqual((self.app / "docker-compose.yml").read_text(), "image: pinned-image\n")
        self.assertEqual((backup / "docker-compose.yml").read_text(), "services: {}\n")
        self.assertEqual(sentinel.read_text(), "preserved")
        self.assertEqual(list(self.store.glob(".cache-update-*")), [])
        self.assertIn(("umbreld", "client", "apps.update.mutate", "--appId", "cache"), self.commands)

    def test_invalid_update_version_is_rejected(self):
        self.record["update"]["fromVersion"] = "../../escape"
        with self.assertRaisesRegex(RuntimeError, "Invalid update version"):
            updater.preflight(self.record)

    def test_different_running_image_is_rejected(self):
        self.record["update"]["imageID"] = "unreviewed"
        with self.assertRaisesRegex(RuntimeError, "running image differs"):
            updater.preflight(self.record)


if __name__ == "__main__":
    unittest.main()
