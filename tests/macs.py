"""Several approved Macs: sharing, private channels and old single-Mac records."""
import copy
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/umbrel"))
import connections
import macs

OWN, A, B, C = ("-".join([letter * 7] * 8) for letter in "OABC")
INSTALL = "12345678-1234-1234-1234-123456789abc"
FOLDER = f"cache-{INSTALL}-home-" + "a" * 32
LEGACY = f"cache-{INSTALL}-catalog"
TEMPLATE = {"deviceID": "", "name": "", "addresses": []}


def device(id):
    return {"deviceID": id}


def shared(config, folder_id):
    return {d["deviceID"] for d in next(f for f in config["folders"] if f["id"] == folder_id)["devices"]}


class MacsTests(unittest.TestCase):
    def single_mac_install(self):
        """A record and config as the single-Mac releases wrote them."""
        record = {"version": 1, "deviceID": OWN, "installationID": INSTALL, "catalog": True,
                  "peer": {"deviceID": A, "name": "Studio"}, "folders": [{"id": FOLDER}]}
        config = {"devices": [device(OWN), device(A)],
                  "folders": [{"id": FOLDER, "devices": [device(OWN), device(A)]},
                              {"id": LEGACY, "devices": [device(OWN), device(A)]}]}
        return record, config

    def test_single_mac_records_keep_their_channel(self):
        record, _ = self.single_mac_install()
        self.assertEqual(macs.approved_ids(record), {A})
        self.assertEqual(macs.channels(record), {LEGACY: A})
        self.assertEqual(macs.channel_path(Path("/data"), LEGACY), Path("/data/catalog"))

    def test_second_mac_gets_shared_folders_but_not_the_first_macs_channel(self):
        record, config = self.single_mac_install()
        before = copy.deepcopy(config)
        updated, settings = connections.desired(record, config, [record["peer"], {"deviceID": B, "name": "Laptop"}], TEMPLATE)
        self.assertEqual(config, before, "computing a change never edits the live config")
        self.assertEqual(macs.approved_ids(updated), {A, B})
        self.assertNotIn("peer", updated)
        self.assertEqual({d["deviceID"] for d in settings["devices"]}, {OWN, A, B})
        self.assertEqual(shared(settings, FOLDER), {OWN, A, B})
        self.assertEqual(shared(settings, LEGACY), {OWN, A}, "each Mac's requests stay private")
        channel = macs.new_channel(updated, B)
        self.assertNotEqual(channel, LEGACY)
        self.assertEqual(macs.channel_path(Path("/data"), channel).parent, Path("/data"))

    def test_removing_one_mac_keeps_the_other_and_never_replays_its_requests(self):
        record, config = self.single_mac_install()
        two, settings = connections.desired(record, config, [record["peer"], {"deviceID": B, "name": "Laptop"}], TEMPLATE)
        one, after = connections.desired(two, settings, [{"deviceID": B, "name": "Laptop"}], TEMPLATE)
        self.assertEqual(macs.approved_ids(one), {B})
        self.assertIn(A, one["revokedPeers"])
        self.assertEqual(shared(after, FOLDER), {OWN, B})
        self.assertEqual(shared(after, LEGACY), {OWN}, "a removed Mac's channel is kept, unshared")
        again, restored = connections.desired(one, after, [{"deviceID": B, "name": "Laptop"}, {"deviceID": A, "name": "Studio"}], TEMPLATE)
        self.assertEqual(shared(restored, LEGACY), {OWN, A}, "approving a Mac again restores its channel")

    def test_changed_engine_state_and_bad_lists_are_refused(self):
        record, config = self.single_mac_install()
        drifted = copy.deepcopy(config)
        drifted["folders"][0]["devices"].append(device(C))
        for peers, live in [([record["peer"]], drifted),
                            ([record["peer"], record["peer"]], config),
                            ([{"deviceID": OWN, "name": "Self"}], config),
                            ([{"deviceID": f"{letter * 7}-" * 7 + letter * 7, "name": "Mac"} for letter in "ABCDEFGHI"], config)]:
            with self.assertRaises(ValueError):
                connections.desired(record, live, peers, TEMPLATE)


if __name__ == "__main__":
    unittest.main()
