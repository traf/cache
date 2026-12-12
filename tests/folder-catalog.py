"""Disposable configuration fixtures; no live engine, pairing or user folders."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/umbrel"))
from catalog import Catalog
from engine import Engine

OWN = "-".join(["AAAAAAA"] * 8)
PEER = "-".join(["BBBBBBB"] * 8)
INSTALL = "12345678-1234-1234-1234-123456789abc"
PREFIX = f"cache-{INSTALL}-"


class FolderCatalogTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        root = Path(self.temporary.name)
        self.home = root / "Home"
        self.home.mkdir()
        self.engine = Engine(data=root / "data", source_root=self.home, require_mounts=False)
        self.engine.data.mkdir()
        self.engine.device_id = OWN
        self.engine.record = {"version": 1, "deviceID": OWN, "installationID": INSTALL,
                              "peer": {"deviceID": PEER, "name": "Mac"}, "folders": []}
        self.config = {"folders": []}
        self.engine.api = self.api
        self.catalog = Catalog.for_mac(self.engine, PEER)
        # macOS fixtures use a checked move; production uses Linux's atomic
        # no-replace rename. Never substitute this helper in the companion.
        self.mover = patch("catalog.move", self.move)
        self.mover.start()

    def tearDown(self):
        self.mover.stop()
        self.temporary.cleanup()

    def move(self, source, destination):
        if destination.exists():
            raise FileExistsError(destination)
        source.rename(destination)

    def api(self, endpoint, method="GET", body=None, **query):
        if endpoint == "config/defaults/folder":
            return {}
        if endpoint == "config" and method == "GET":
            return copy.deepcopy(self.config)
        if endpoint == "config" and method == "PUT":
            self.config = copy.deepcopy(body)
            for folder in self.config["folders"]:
                (Path(folder["path"]) / folder["markerName"]).mkdir(exist_ok=True)
            return None
        raise AssertionError((endpoint, method))

    def request(self, name="code"):
        return {"id": PREFIX + "local-" + "a" * 32, "token": "12345678-1234-1234-1234-123456789abc", "name": name}

    def test_create_then_retry_preserves_identity_and_files(self):
        request = self.request()
        self.catalog.apply(request)
        (self.home / "code/draft.txt").write_text("keep")
        self.catalog.apply(request)
        self.assertEqual(len(self.engine.record["folders"]), 1)
        self.assertEqual(self.config["folders"][0]["id"], request["id"])
        self.assertEqual((self.home / "code/draft.txt").read_text(), "keep")

    def test_rename_preserves_native_marker_and_configuration(self):
        request = self.request("documents")
        self.catalog.apply(request)
        self.config["folders"][0]["paused"] = True
        (self.home / "documents/draft.txt").write_text("keep")
        request = dict(request, previousName="documents", name="docs")
        self.catalog.apply(request)
        self.catalog.apply(request)
        folder = self.config["folders"][0]
        self.assertEqual(folder["id"], request["id"])
        self.assertTrue(folder["paused"])
        self.assertEqual(folder["versioning"]["type"], "staggered")
        self.assertEqual(folder["maxConflicts"], -1)
        self.assertTrue((self.home / "docs/.stfolder").is_dir())
        self.assertFalse((self.home / "documents").exists())
        self.assertEqual((self.home / "docs/draft.txt").read_text(), "keep")

    def test_collision_does_not_merge_or_move(self):
        request = self.request("documents")
        self.catalog.apply(request)
        (self.home / "docs").mkdir()
        (self.home / "docs/other.txt").write_text("other")
        with self.assertRaises(ValueError):
            self.catalog.apply(dict(request, previousName="documents", name="docs"))
        self.assertTrue((self.home / "documents/.stfolder").is_dir())
        self.assertEqual((self.home / "docs/other.txt").read_text(), "other")
        self.assertNotIn("catalogPending", self.engine.record)

    def test_resume_after_move_before_config_write(self):
        request = self.request("documents")
        self.catalog.apply(request)
        request = dict(request, previousName="documents", name="docs")
        original = self.engine.api
        def interrupted(endpoint, method="GET", body=None, **query):
            if method == "PUT":
                raise OSError("interrupted")
            return original(endpoint, method, body, **query)
        self.engine.api = interrupted
        with self.assertRaises(OSError):
            self.catalog.apply(request)
        self.assertIn("catalogPending", self.engine.record)
        self.assertTrue((self.home / "docs").is_dir())
        self.engine.api = original
        self.catalog.apply(request)
        self.assertEqual(self.config["folders"][0]["path"], str(self.home / "docs"))
        self.assertNotIn("catalogPending", self.engine.record)

    def shared(self, name="life-backups"):
        request = self.request(name)
        self.catalog.apply(request)
        (self.home / name / "notes.txt").write_text("keep")
        return dict(request, token="22345678-1234-1234-1234-123456789abc", previousName=name, remove=True)

    def removed(self):
        return list((self.home / ".cache-removed").iterdir())

    def test_removal_sets_folder_aside_whole_and_stops_sharing(self):
        request = self.shared()
        self.catalog.apply(request)
        self.catalog.apply(request)  # A repeated request touches nothing.
        [kept] = self.removed()
        self.assertTrue(kept.name.startswith("life-backups "))
        self.assertEqual((kept / "notes.txt").read_text(), "keep")
        self.assertTrue((kept / ".stfolder").is_dir())
        self.assertFalse((self.home / "life-backups").exists())
        self.assertEqual(self.config["folders"], [])
        self.assertEqual(self.engine.record["folders"], [])
        self.assertNotIn("catalogPending", self.engine.record)
        self.assertNotIn(".cache-removed", {v["path"].name for v in self.engine.mounted().values()})

    def test_replayed_removal_never_touches_a_folder_recreated_under_its_name(self):
        removal = self.shared()
        self.catalog.configure()
        (self.catalog.path / "mac.json").write_text(json.dumps({"version": 1, "deviceID": PEER, "requests": [removal]}))
        self.catalog.refresh()
        self.assertEqual(len(self.removed()), 1)
        # The Mac hasn't cleared its request yet, and a folder with the same ID and name is shared again.
        self.catalog.apply(dict(self.request("life-backups"), id=removal["id"]))
        (self.home / "life-backups" / "new.txt").write_text("new")
        self.catalog.refresh()
        self.catalog.refresh()
        self.assertEqual((self.home / "life-backups" / "new.txt").read_text(), "new")
        self.assertEqual(len(self.removed()), 1)
        response = json.loads((self.catalog.path / "umbrel.json").read_text())
        self.assertEqual([r["token"] for r in response["replies"]], [removal["token"]])
        self.assertNotIn("error", response["replies"][0])

    def test_history_upgrade_keeps_custom_settings_and_skips_other_folders(self):
        old = {"type": "simple", "params": {"keep": "5"}, "cleanupIntervalS": 3600}
        self.engine.record["folders"] = [{"id": PREFIX + "1"}, {"id": PREFIX + "2"}]
        self.config = {"folders": [
            {"id": PREFIX + "1", "path": str(self.home), "markerName": ".stfolder", "versioning": copy.deepcopy(old), "maxConflicts": 10},
            {"id": PREFIX + "2", "path": str(self.home), "markerName": ".stfolder", "versioning": {"type": "trashcan", "params": {"cleanoutDays": "9"}}},
            {"id": "someone-else", "path": str(self.home), "markerName": ".stfolder", "versioning": copy.deepcopy(old)}]}
        self.engine._extend_history()
        upgraded, custom, other = self.config["folders"]
        self.assertEqual(upgraded["versioning"], {"type": "staggered", "params": {"maxAge": "2592000"}, "cleanupIntervalS": 3600})
        self.assertEqual(upgraded["maxConflicts"], -1)
        self.assertEqual(custom["versioning"]["type"], "trashcan")
        self.assertEqual(other["versioning"], old)

    def test_new_home_folder_ids_never_reuse_removed_or_renamed_ids(self):
        slot = self.engine.home_slot("Photos")
        self.assertEqual(self.engine._new_folder_id(slot, "Photos"), PREFIX + slot)
        self.engine.record["removedFolders"] = [PREFIX + slot]
        fresh = self.engine._new_folder_id(slot, "Photos")
        self.assertRegex(fresh, "^" + PREFIX + "home-[a-f0-9]{32}$")
        self.assertNotEqual(fresh, self.engine._new_folder_id(slot, "Photos"))
        self.engine.record["removedFolders"] = []
        self.engine.record["folders"] = [{"id": PREFIX + slot, "slot": self.engine.home_slot("Pics"), "name": "Pics"}]
        self.assertNotEqual(self.engine._new_folder_id(slot, "Photos"), PREFIX + slot)

    def test_every_mac_hears_about_removals_and_current_names(self):
        removal = self.shared()
        self.catalog.apply(removal)
        self.catalog.configure()
        (self.catalog.path / "mac.json").write_text(json.dumps({"version": 1, "deviceID": PEER, "requests": []}))
        self.catalog.refresh()
        response = json.loads((self.catalog.path / "umbrel.json").read_text())
        self.assertEqual(response["removed"], [removal["id"]])
        self.assertEqual(response["folders"], [])
        self.assertIn("follow", response["features"])

    def test_interrupted_removal_resumes_without_losing_files(self):
        request = self.shared()
        original = self.engine.api
        def interrupted(endpoint, method="GET", body=None, **query):
            if method == "PUT":
                raise OSError("interrupted")
            return original(endpoint, method, body, **query)
        self.engine.api = interrupted
        with self.assertRaises(OSError):
            self.catalog.apply(request)
        pending = self.engine.record["catalogPending"]
        [kept] = self.removed()
        self.assertEqual(self.engine.folder_path(self.engine.record["folders"][0]), kept)
        with self.assertRaises(ValueError):
            self.catalog.apply(self.request("other"))  # Nothing else runs over the journal.
        self.engine.api = original
        self.catalog.apply(pending["request"])
        self.assertEqual((kept / "notes.txt").read_text(), "keep")
        self.assertEqual(self.config["folders"], [])
        self.assertNotIn("catalogPending", self.engine.record)

    def test_removal_keeps_a_folder_renamed_on_umbrel(self):
        renamed = self.shared()
        (self.home / "life-backups").rename(self.home / "backups")
        self.engine.record["folders"][0]["name"] = "backups"
        with self.assertRaises(ValueError):
            self.catalog.apply(renamed)
        self.assertEqual((self.home / "backups/notes.txt").read_text(), "keep")
        self.assertFalse((self.home / ".cache-removed").exists())

    def test_removal_keeps_a_folder_replaced_on_umbrel(self):
        replaced = self.shared()
        self.engine.record["catalogPending"] = {"request": replaced, "sourceIdentity": [0, 0], "removedName": "life-backups x"}
        with self.assertRaises(ValueError):
            self.catalog.apply(replaced)
        self.assertEqual((self.home / "life-backups/notes.txt").read_text(), "keep")
        self.assertEqual(len(self.config["folders"]), 1)

    def test_removal_refuses_a_shortcut_in_place_of_the_removed_folder(self):
        request = self.shared()
        (self.home / ".cache-removed").symlink_to(self.temporary.name)
        with self.assertRaises(ValueError):
            self.catalog.apply(request)
        self.assertEqual((self.home / "life-backups/notes.txt").read_text(), "keep")

    def test_unrelated_id_and_path_escape_are_rejected(self):
        for request in [dict(self.request(), id="unrelated"), self.request("../outside")]:
            with self.assertRaises(ValueError):
                self.catalog.apply(request)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_catalog_is_private_and_peer_scoped(self):
        self.catalog.configure()
        folder = self.config["folders"][0]
        self.assertEqual(folder["path"], str(self.catalog.path))
        self.assertEqual(self.catalog.path.parent, self.engine.data)
        self.assertEqual({d["deviceID"] for d in folder["devices"]}, {OWN, PEER})
        self.assertEqual((self.catalog.path / ".stignore").read_text(), "!/mac.json\n!/umbrel.json\n*\n")
        (self.catalog.path / "mac.json").write_text(json.dumps({"version": 1, "deviceID": OWN, "requests": []}))
        with self.assertRaises(ValueError):
            self.catalog.refresh()

    def test_faster_catalog_migrates_only_its_watcher_delay(self):
        self.catalog.apply(self.request())
        user_folder = copy.deepcopy(self.config["folders"][0])
        self.catalog.configure()
        folder = next(f for f in self.config["folders"] if f["id"] == self.catalog.folder_id)
        folder["fsWatcherDelayS"] = 10
        before = copy.deepcopy(folder)
        self.catalog.configure()
        updated = next(f for f in self.config["folders"] if f["id"] == self.catalog.folder_id)
        self.assertEqual(updated, dict(before, fsWatcherDelayS=1))
        self.assertEqual(self.config["folders"][0], user_folder)

    def test_fast_refresh_skips_unchanged_requests_and_retries_errors(self):
        self.catalog.configure()
        self.engine.child = Mock()
        self.engine.child.poll.return_value = None
        file = self.catalog.path / "mac.json"
        file.write_text('{}')
        with patch.object(Catalog, 'refresh') as refresh:
            self.engine.refresh_folder_requests()
            self.engine.refresh_folder_requests()
            self.assertEqual(refresh.call_count, 1)
            replacement = file.with_suffix('.new')
            replacement.write_text('{"changed":true}')
            replacement.replace(file)
            refresh.side_effect = OSError('temporarily unavailable')
            self.engine.refresh_folder_requests()
            refresh.side_effect = None
            self.engine.refresh_folder_requests()
            self.assertEqual(refresh.call_count, 3)


if __name__ == "__main__":
    unittest.main()
