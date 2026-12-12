"""Coordinate top-level folder names with each approved Mac.

Each Mac has its own private channel, so every manifest has one writer. Requests never authorize another peer, arbitrary paths,
merges or deletions. A folder removed on the Mac is moved into Home/.cache-removed,
never deleted. The journal makes an interrupted directory move recoverable.
"""
import ctypes
import json
import os
from pathlib import Path
import re
import time
import unicodedata

import macs

REMOVED = ".cache-removed"


def key(name):
    return unicodedata.normalize("NFC", name).casefold()


def identity(path):
    if path.is_symlink() or not path.is_dir():
        raise ValueError("The folder is unavailable or is a shortcut.")
    value = path.stat()
    return [value.st_dev, value.st_ino]


def move(source, destination):
    # Linux renameat2 refuses even an empty existing destination, atomically.
    libc = ctypes.CDLL(None, use_errno=True)
    if not hasattr(libc, "renameat2"):
        raise ValueError("This system cannot safely rename shared folders.")
    libc.renameat2.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    libc.renameat2.restype = ctypes.c_int
    if libc.renameat2(-100, os.fsencode(source), -100, os.fsencode(destination), 1) != 0:
        raise OSError(ctypes.get_errno(), "The destination already exists or the folder could not be renamed.")


def removed_root(engine):
    root = engine.source_root / REMOVED
    if root.is_symlink() or (root.exists() and not root.is_dir()):
        raise ValueError("Home/.cache-removed is not an ordinary folder.")
    return root


def removed_path(engine, pending):
    return removed_root(engine) / pending["removedName"]


class Catalog:
    """One Mac's private request channel: mac.json in, umbrel.json out."""

    def __init__(self, engine, folder_id):
        self.engine = engine
        self.folder_id = folder_id
        self.owner = macs.channels(engine.record).get(folder_id)
        self.path = macs.channel_path(engine.data, folder_id)

    @classmethod
    def for_mac(cls, engine, device_id):
        owned = [i for i, owner in macs.channels(engine.record).items() if owner == device_id]
        return cls(engine, owned[0] if owned else macs.new_channel(engine.record, device_id))

    @classmethod
    def refresh_all(cls, engine):
        """Finish an interrupted folder change once, then answer every approved Mac."""
        pending = engine.record.get("catalogPending")
        approved = macs.approved_ids(engine.record)
        channels = [cls(engine, i) for i, owner in sorted(macs.channels(engine.record).items()) if owner in approved]
        if pending and channels:
            channels[0].apply(pending["request"])
        for channel in channels:
            channel.refresh()

    def configure(self):
        engine = self.engine
        if engine.grants is not None or self.folder_id not in macs.channels(engine.record) and not self.claim():
            return
        if self.owner not in macs.approved_ids(engine.record):
            return  # A revoked Mac's channel stays as it is.
        if self.path.is_symlink():
            raise ValueError("The private folder catalog is unavailable.")
        self.path.mkdir(mode=0o700, exist_ok=True)
        ignores = self.path / ".stignore"
        expected = "!/mac.json\n!/umbrel.json\n*\n"
        if ignores.is_symlink() or (ignores.exists() and ignores.read_text() != expected):
            raise ValueError("The private folder catalog configuration changed.")
        if not ignores.exists():
            with ignores.open("x") as file:
                file.write(expected)
        config = engine.api("config")
        existing = next((f for f in config["folders"] if f["id"] == self.folder_id), None)
        if existing:
            self.verify(existing)
            if existing.get("fsWatcherDelayS") != 1:
                existing["fsWatcherDelayS"] = 1
                engine.api("config", "PUT", config)
            return
        folder = engine.api("config/defaults/folder")
        folder.update(id=self.folder_id, label="Cache folder catalog", path=str(self.path), markerName=".stfolder",
                      type="sendreceive", paused=False, fsWatcherEnabled=True, fsWatcherDelayS=1,
                      devices=[{"deviceID": engine.device_id}, {"deviceID": self.owner}],
                      minDiskFree={"value": 1, "unit": "%"})
        config["folders"].append(folder)
        engine.api("config", "PUT", config)

    def claim(self):
        """Record a new channel for an approved Mac before its folder exists.

        An interrupted config write is recognized by its exact ID and path on restore.
        """
        engine = self.engine
        candidates = [m for m in macs.approved_ids(engine.record) if macs.new_channel(engine.record, m) == self.folder_id]
        if len(candidates) != 1:
            return False
        self.owner = candidates[0]
        engine.record["catalogs"] = {**macs.channels(engine.record), self.folder_id: self.owner}
        engine.record.pop("catalog", None)
        engine._save()
        return True

    def verify(self, folder):
        engine = self.engine
        if (folder.get("path") != str(self.path) or folder.get("markerName") != ".stfolder"
                or folder.get("type") != "sendreceive" or folder.get("paused")
                or {d["deviceID"] for d in folder["devices"]} != {engine.device_id, self.owner}
                or self.path.is_symlink()):
            raise ValueError("Unexpected private folder catalog configuration.")

    def refresh(self):
        from engine import atomic_json, valid_name
        engine = self.engine
        if self.owner not in macs.approved_ids(engine.record):
            return
        self.configure()
        file = self.path / "mac.json"
        if not file.exists():
            return
        if file.is_symlink() or not file.is_file() or file.stat().st_size > 262144:
            raise ValueError("The folder request could not be verified.")
        value = json.loads(file.read_text())
        if (isinstance(value, dict) and value.get("deviceID") != self.owner
                and value.get("deviceID") in engine.record.get("revokedPeers", [])):
            return  # Retain the prior Mac's manifest, but never replay its requests.
        if (not isinstance(value, dict) or value.get("version") != 1
                or value.get("deviceID") != self.owner
                or not isinstance(value.get("requests"), list) or len(value["requests"]) > 256):
            raise ValueError("The folder request could not be verified.")
        replies = []
        tokens, ids = set(), set()
        for request in value["requests"]:
            if (not isinstance(request, dict) or set(request) - {"token", "id", "name", "previousName", "remove"}
                    or request.get("remove") not in (None, True)
                    or not isinstance(request.get("token"), str)
                    or not re.fullmatch(r"[a-f0-9-]{36}", request["token"])
                    or not isinstance(request.get("id"), str) or not valid_name(request.get("name"))
                    or (request.get("previousName") is not None and not valid_name(request["previousName"]))
                    or request["token"] in tokens or request["id"] in ids):
                raise ValueError("The folder request could not be verified.")
            tokens.add(request["token"]); ids.add(request["id"])
        # Requests stay in mac.json until the Mac sees its reply, so each is replayed many times.
        # Apply each token once: a replay must never act on a folder that later took its name.
        handled = engine.record.setdefault("handledRequests", [])
        for request in value["requests"]:
            reply = {k: request[k] for k in ("token", "id", "name")}
            if request["token"] in handled:
                replies.append(reply)
                continue
            try:
                self.apply(request)
                handled.append(request["token"])
                del handled[:-1024]
                engine._save()
            except (ValueError, OSError) as error:
                if engine.record.get("catalogPending"):
                    # Stop on an uncertain write. Never process a second operation
                    # over the journal needed to recover the first one.
                    engine.stop()
                    raise ValueError("A folder change was interrupted. Restart Cache on Umbrel to recover it.") from error
                reply["error"] = str(error)
            replies.append(reply)
        output = self.path / "umbrel.json"
        # The shared folder list lets each Mac follow renames and removals made on another Mac.
        response = {"version": 1, "deviceID": engine.device_id, "replies": replies, "features": ["remove", "follow"],
                    "folders": [{"id": f["id"], "name": f["name"]} for f in engine.record["folders"]],
                    "removed": engine.record.get("removedFolders", [])}
        if output.is_symlink() or (output.exists() and not output.is_file()):
            raise ValueError("The folder response could not be saved.")
        if not output.exists() or json.loads(output.read_text()) != response:
            atomic_json(output, response)

    def apply(self, request):
        from engine import HISTORY, valid_name
        engine = self.engine
        if not valid_name(request["name"]):
            raise ValueError("Choose an ordinary folder name.")
        if request.get("remove"):
            return self.remove(request)
        engine.mounted()  # Verify the Home mount before touching any paths.
        metadata = next((f for f in engine.record["folders"] if f["id"] == request["id"]), None)
        pending = engine.record.get("catalogPending")
        if pending and pending["request"] != request:
            raise ValueError("Another folder change needs recovery first.")
        if metadata and metadata["name"] == request["name"] and not pending:
            engine._check_grants()
            return
        config = engine.api("config")
        folder = next((f for f in config["folders"] if f["id"] == request["id"]), None)
        destination = engine.source_root / request["name"]
        if folder is not None:
            allowed_paths = {str(destination)} if pending else set()
            if metadata:
                allowed_paths.add(str(engine.source_root / metadata["name"]))
            if (folder.get("path") not in allowed_paths or folder.get("type") != "sendreceive"
                    or folder.get("markerName") != (metadata.get("marker", ".cache-source-" + metadata["id"]) if metadata else ".stfolder")
                    or {d["deviceID"] for d in folder.get("devices", [])} != {engine.device_id} | macs.approved_ids(engine.record)):
                raise ValueError("The shared folder configuration changed.")
        elif metadata:
            raise ValueError("The shared folder configuration changed.")
        if not pending:
            if metadata:
                if metadata["name"] != request.get("previousName"):
                    raise ValueError("This folder also changed on Umbrel. Review its name before retrying.")
                engine._check_grants()
            elif (request.get("previousName") is not None or not re.fullmatch(
                    re.escape(f"cache-{engine.record['installationID']}-local-") + r"[a-f0-9]{32}", request["id"])):
                raise ValueError("This folder request is not part of the paired Cache session.")
            if len(engine.record["folders"]) >= 256 and metadata is None:
                raise ValueError("Cache supports up to 256 folders.")
            if any(key(p.name) == key(request["name"]) and (metadata is None or p.name != metadata["name"]) for p in engine.source_root.iterdir()):
                raise ValueError("A folder with this name already exists on Umbrel. Choose another name; files were not combined.")
            source = engine.source_root / metadata["name"] if metadata else None
            pending = {"request": request, "sourceIdentity": identity(source) if source else None}
            engine.record["catalogPending"] = pending
            engine._save()
        if metadata:
            source = engine.source_root / request["previousName"]
            if source.exists():
                if identity(source) != pending["sourceIdentity"]:
                    raise ValueError("The source folder changed during the rename.")
                move(source, destination)
            elif identity(destination) != pending["sourceIdentity"]:
                raise ValueError("The renamed folder could not be verified.")
            if folder is None or folder["path"] not in {str(source), str(destination)}:
                raise ValueError("The shared folder configuration changed.")
        else:
            if destination.exists():
                if pending.get("destinationIdentity") != identity(destination):
                    raise ValueError("The new folder destination needs review.")
            else:
                destination.mkdir()
                pending["destinationIdentity"] = identity(destination)
                engine._save()
            if folder is None:
                folder = engine.api("config/defaults/folder")
                # Shared with every approved Mac, so a folder made on one Mac reaches the others.
                folder.update(id=request["id"], markerName=".stfolder", type="sendreceive", paused=False,
                              fsWatcherEnabled=True, devices=[{"deviceID": d} for d in
                              sorted({engine.device_id} | macs.approved_ids(engine.record))],
                              minDiskFree={"value": 1, "unit": "%"},
                              **HISTORY)
                config["folders"].append(folder)
        folder.update(label=request["name"], path=str(destination))
        engine.api("config", "PUT", config)
        if metadata is None:
            metadata = {"id": request["id"], "marker": ".stfolder"}
            engine.record["folders"].append(metadata)
        metadata.update(name=request["name"], slot=engine.home_slot(request["name"]))
        engine.record.pop("catalogPending", None)
        engine._save()

    def remove(self, request):
        """Set aside a folder the user removed from Cache on the Mac.

        Journal, move the folder whole into Home/.cache-removed, then stop sharing it.
        Nothing is deleted; restoring is moving it back into Home.
        """
        engine = self.engine
        engine.mounted()  # Verify the Home mount before touching any paths.
        pending = engine.record.get("catalogPending")
        if pending and pending["request"] != request:
            raise ValueError("Another folder change needs recovery first.")
        metadata = next((f for f in engine.record["folders"] if f["id"] == request["id"]), None)
        if metadata is None:
            return  # Already set aside, or never shared: nothing to touch.
        if metadata["name"] != request["name"]:
            raise ValueError("This folder also changed on Umbrel, so it was kept there.")
        source = engine.source_root / metadata["name"]
        peers = {engine.device_id} | macs.approved_ids(engine.record)
        config = engine.api("config")
        folder = next((f for f in config["folders"] if f["id"] == request["id"]), None)
        if folder is not None and (folder.get("path") != str(source) or folder.get("type") != "sendreceive"
                                   or {d["deviceID"] for d in folder.get("devices", [])} != peers):
            raise ValueError("The shared folder configuration changed.")
        if not pending:
            if folder is None:
                raise ValueError("The shared folder configuration changed.")
            pending = {"request": request, "sourceIdentity": identity(source),
                       "removedName": f'{metadata["name"]} {time.strftime("%Y-%m-%d %H.%M.%S")}'}
            engine.record["catalogPending"] = pending
            engine._save()
        destination = removed_path(engine, pending)
        if destination.exists() or destination.is_symlink():
            if identity(destination) != pending["sourceIdentity"]:
                raise ValueError("The removed folder could not be verified.")
        else:
            if identity(source) != pending["sourceIdentity"]:
                raise ValueError("The folder changed on Umbrel during removal, so it was kept.")
            destination.parent.mkdir(exist_ok=True)
            move(source, destination)
        if folder is not None:
            config["folders"].remove(folder)
            engine.api("config", "PUT", config)
        engine.record["folders"].remove(metadata)
        # Other Macs set their copies aside too; the newest 256 removals are enough.
        engine.record["removedFolders"] = (engine.record.get("removedFolders", []) + [request["id"]])[-256:]
        engine.record.pop("catalogPending", None)
        engine._save()
