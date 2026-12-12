"""Own one private Syncthing child and only explicitly granted folder roots."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
from catalog import Catalog, identity as folder_identity, removed_path
import connections
import macs
import re
import secrets
import subprocess
import tempfile
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import uuid
import xml.etree.ElementTree as ET

DEVICE_ID = re.compile(r"[A-Z2-7]{7}(?:-[A-Z2-7]{7}){7}\Z")
MAX_FOLDERS = 256


# Umbrel is the hub, so it keeps the long history, like Dropbox's 30 days: staggered versions of
# every change it receives, and every conflict copy (Syncthing deletes those beyond 10 by default).
HISTORY = {"versioning": {"type": "staggered", "params": {"maxAge": str(30 * 24 * 3600)}}, "maxConflicts": -1}
EARLIER_HISTORY = {"type": "simple", "params": {"keep": "5"}}


def earlier_session(value):
    """Validate a reconnecting Mac's memory of this Umbrel: its installation ID and folder IDs.

    Nothing here is secret. IDs only label Home folders; files are matched by name on Umbrel,
    and each Mac still follows its own folders by directory identity.
    """
    if not isinstance(value, dict) or set(value) != {"installationID", "folders"}:
        raise ValueError("Open Cache from your Mac to connect.")
    installation, folders = value["installationID"], value["folders"]
    if not isinstance(installation, str) or not re.fullmatch(r"[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}", installation) \
            or not isinstance(folders, list) or len(folders) > 256:
        raise ValueError("Open Cache from your Mac to connect.")
    pattern = re.compile(re.escape(f"cache-{installation}-") + r"(?:[1-4]|home-[a-f0-9]{32}|local-[a-f0-9]{32})")
    earlier = {}
    for entry in folders:
        if (not isinstance(entry, list) or len(entry) != 2 or not isinstance(entry[0], str) or not pattern.fullmatch(entry[0])
                or not valid_name(entry[1]) or entry[0] in earlier or entry[1] in earlier.values()):
            raise ValueError("Open Cache from your Mac to connect.")
        earlier[entry[0]] = entry[1]
    return installation, earlier


def marker_ids(path):
    """Folder IDs a Home folder's sync markers name: Syncthing's .stfolder/syncthing-folder-*.txt
    and legacy .cache-source-<id> files. An empty set means no marker; None means one exists but
    couldn't be read, so nothing may be decided about it."""
    found = set()
    try:
        stfolder = path / ".stfolder"
        if stfolder.is_dir() and not stfolder.is_symlink():
            files = list(stfolder.glob("syncthing-folder-*.txt"))
            if not files:
                return None
            for file in files:
                if file.is_symlink() or file.stat().st_size > 4096:
                    return None
                match = re.search(r"^folderID: (\S+)$", file.read_text(), re.M)
                if not match:
                    return None
                found.add(match[1])
        for legacy in path.glob(".cache-source-*"):
            if legacy.is_symlink() or not legacy.is_file() or legacy.stat().st_size > 256:
                return None
            found.add(legacy.read_text().strip())
    except (OSError, UnicodeDecodeError):
        return None
    return found


class FolderAccessError(ValueError):
    """A safe, actionable description of a failed folder access check."""


def require_folder_access(path):
    if not os.access(path, os.R_OK | os.W_OK | os.X_OK):
        raise FolderAccessError(f'Cache needs read and write access to “{path.name}” on Umbrel. Check this folder’s permissions.')


def valid_name(value):
    return (isinstance(value, str) and 0 < len(value) <= 60 and value == value.strip()
            and not value.startswith(".") and not any(c in value for c in "/\\:")
            and not any(ord(c) < 32 or ord(c) == 127 for c in value))


def atomic_json(path, value):
    descriptor, temporary = tempfile.mkstemp(prefix=".session-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w") as file:
            json.dump(value, file)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        raise ValueError("The local engine returned an unexpected redirect.")


class Engine:
    def __init__(self, data=Path("/data"), executable="/usr/local/bin/syncthing", grants=None, require_mounts=True, source_root=Path("/umbrel-home")):
        self.data = data
        self.home = data / "engine"
        self.executable = executable
        self.grants = grants
        self.source_root = source_root
        self.require_mounts = require_mounts
        self.port = 8386
        self.child = None
        self.key = None
        self.device_id = None
        self.record = None
        self.lock = threading.RLock()
        self.http = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        self.problem = None
        self.catalog_stamp = None
        self.folder_problems = []   # Shared folders that are missing, unmarked or unwritable right now.
        self.unsupported = []       # Home folders whose names Cache can't sync.
        self.missing_since = {}     # Folder ID -> when it was first seen gone, to confirm a removal.

    def _extend_history(self):
        """Move folders still on the original five-version default to the longer history.

        Existing archived versions stay where they are; anything a user configured is left alone.
        """
        config = self.api("config")
        ours = {f["id"] for f in self.record["folders"]}
        changed = False
        for folder in config["folders"]:
            if folder["id"] in ours and folder.get("versioning", {}).get("type") == "simple" \
                    and folder["versioning"].get("params") == EARLIER_HISTORY["params"]:
                folder["versioning"] = dict(folder["versioning"], **HISTORY["versioning"])
                folder["maxConflicts"] = HISTORY["maxConflicts"]
                changed = True
        if changed:
            self.api("config", "PUT", config)

    def _follow_home_changes(self):
        """Follow shared folders renamed or removed in Umbrel's Files app.

        Proof of identity is the folder ID Syncthing writes inside each folder's .stfolder (or a
        legacy .cache-source-<id> marker), never a name or an inode number, which Linux reuses.
        A shared folder missing from its name whose marker turns up in exactly one other Home folder
        with a supported name is renamed everywhere; Macs follow as for another Mac's rename. A
        folder missing for a minute from an available Home, with its marker nowhere in Home, was
        removed by the user: Umbrel stops sharing it and Macs set their copies aside. Anything
        unreadable or ambiguous waits.
        """
        grants = self.mounted()  # Raises when Home itself is unavailable: nothing is decided then.
        shared = {f["slot"] for f in self.record["folders"]}
        others = {}
        for slot, value in grants.items():
            if slot not in shared:
                ids = marker_ids(value["path"])
                for folder_id in ids or ():
                    others.setdefault(folder_id, []).append(value["path"])
                if ids is None:
                    others.setdefault(None, []).append(value["path"])
        # A folder renamed to a name Cache can't sync still holds its marker: wait, never remove.
        waiting = set()
        for name in self.unsupported:
            ids = marker_ids(self.source_root / name)
            waiting |= ids if ids is not None else {None}
        pending = (self.record.get("catalogPending") or {}).get("request", {}).get("id")
        changed = False
        for folder in list(self.record["folders"]):
            if folder["id"] in waiting or None in waiting:
                self.missing_since.pop(folder["id"], None)
                continue
            if folder["id"] == pending or folder["slot"] in grants:
                self.missing_since.pop(folder["id"], None)
                continue  # Something sits at its name: never a rename or removal.
            moved = others.get(folder["id"], [])
            if moved or None in others:
                self.missing_since.pop(folder["id"], None)
                if len(moved) == 1 and not others.get(None):
                    self._rename_shared(folder, moved[0])
                    changed = True
                continue
            since = self.missing_since.setdefault(folder["id"], time.monotonic())
            if time.monotonic() - since < 60:
                continue
            self.missing_since.pop(folder["id"], None)
            config = self.api("config")
            config["folders"] = [f for f in config["folders"] if f["id"] != folder["id"]]
            self.api("config", "PUT", config)
            self.record["folders"].remove(folder)
            self.record["removedFolders"] = (self.record.get("removedFolders", []) + [folder["id"]])[-256:]
            changed = True
        if changed:
            self._save()

    def _rename_shared(self, folder, path):
        config = self.api("config")
        value = next(f for f in config["folders"] if f["id"] == folder["id"])
        value.update(path=str(path), label=path.name)
        self.api("config", "PUT", config)
        folder.update(name=path.name, slot=self.home_slot(path.name))

    def _new_folder_id(self, slot, name):
        """An ID for a newly shared Home folder.

        IDs never repeat: a folder recreated under a removed folder's name, or under the
        old name of a renamed folder, must not inherit that folder's ID, or replayed
        requests and other Macs would treat the new folder as the old one.
        """
        taken = {f["id"] for f in self.record["folders"]} | set(self.record.get("removedFolders", []))
        # After a reinstall, a Home folder still under its earlier name keeps its earlier ID.
        earlier = next((i for i, n in self.record.get("earlierFolders", {}).items() if n == name and i not in taken), None)
        if earlier:
            return earlier
        prefix = f"cache-{self.record['installationID']}-"
        return prefix + slot if prefix + slot not in taken else prefix + "home-" + uuid.uuid4().hex

    @staticmethod
    def home_slot(name):
        return "home-" + hashlib.sha256(name.encode()).hexdigest()[:32]

    def mounted(self):
        """Kernel mount roots identify overlapping grants even across separate bind mounts."""
        entries = {}
        if self.require_mounts:
            def unescape(value):
                return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), value)
            for line in Path("/proc/self/mountinfo").read_text().splitlines():
                fields = line.split()
                entries[unescape(fields[4])] = (fields[2], PurePosixPath(unescape(fields[3])))
        result = {}
        if self.grants is None:
            root = self.source_root
            if root.is_symlink() or not root.is_dir() or (self.require_mounts and str(root) not in entries):
                raise ValueError("Home is unavailable. Restore Cache’s Home folder access on Umbrel.")
            unsupported = []
            for path in sorted(root.iterdir(), key=lambda p: p.name.casefold()):
                if path.name.startswith(".") or path.is_symlink() or not path.is_dir():
                    continue
                if not valid_name(path.name):
                    # Left out, never fatal: one odd name must not stop sync for every folder.
                    unsupported.append(path.name)
                    continue
                slot = self.home_slot(path.name)
                mount_device, mount_root = entries.get(str(root), (root.stat().st_dev, PurePosixPath(root.resolve())))
                result[slot] = {"path": path, "mount": (mount_device, mount_root / path.name)}
            if len(result) > MAX_FOLDERS:
                raise ValueError("Cache supports up to 256 Home folders.")
            self.unsupported = unsupported
            return result
        for slot, path in self.grants.items():
            if not path.is_dir() or path.is_symlink():
                continue
            if self.require_mounts and str(path) not in entries:
                continue
            result[slot] = {"path": path, "mount": entries.get(str(path), (path.stat().st_dev, PurePosixPath(path.resolve())))}
        return result

    def restore(self):
        with self.lock:
            file = self.data / "session.json"
            if not file.exists():
                return
            try:
                if self.data.is_symlink() or self.home.is_symlink() or not file.is_file() or file.is_symlink() or file.stat().st_mode & 0o077:
                    raise ValueError("Private configuration permissions need repair.")
                self.record = json.loads(file.read_text())
                if self.record.get("version") != 1:
                    raise ValueError("Unsupported private configuration.")
                self._read_identity()
                if connections.journal_path(self).exists() or connections.journal_path(self).is_symlink():
                    connections.resume(self)
                    return
                self._audit()
                self._start()
                self._extend_history()
                Catalog.refresh_all(self)
            except FolderAccessError as error:
                self.stop()
                self.problem = f"{error} Sync is stopped; existing files remain in place."
            except Exception:
                self.stop()
                self.problem = "Cache could not restore its private configuration or folder grants. Files have been left in place. Restore the original grants before restarting."

    def enable(self, consent, previous=None):
        """Create the engine identity. `previous` is what a reconnecting Mac remembers about this
        Umbrel before Cache was reinstalled: reusing its folder IDs lets every Mac resume the same
        folders, indexes and versions instead of meeting them as new, already-populated folders."""
        with self.lock:
            if consent != "yes":
                raise ValueError("Confirm identity creation and encrypted connections first.")
            installation, earlier = earlier_session(previous) if previous is not None else (str(uuid.uuid4()), {})
            if self.record is not None or self.home.exists():
                raise ValueError("An identity already exists. Keep its data in place and restart Cache to recover it.")
            if self.data.is_symlink():
                raise ValueError("Invalid app data directory.")
            self.data.mkdir(mode=0o700, exist_ok=True)
            self.data.chmod(0o700)
            self.home.mkdir(mode=0o700)
            environment = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(self.home), "STNODEFAULTFOLDER": "1", "STNOUPGRADE": "1"}
            subprocess.run([self.executable, "generate", f"--home={self.home}", "--gui-user=cache", "--gui-password=-", "--no-port-probing"],
                           input=secrets.token_urlsafe(32) + "\n", text=True, env=environment, check=True, timeout=20,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            tree = ET.parse(self.home / "config.xml")
            root = tree.getroot()
            for folder in list(root.findall("folder")):
                root.remove(folder)
            self.device_id = root.find("device").attrib["id"]
            gui = root.find("gui")
            gui.set("tls", "false")
            gui.find("address").text = f"127.0.0.1:{self.port}"
            options = root.find("options")
            for key, value in {"globalAnnounceEnabled": "true", "localAnnounceEnabled": "true", "relaysEnabled": "true",
                               "natEnabled": "false", "urAccepted": "-1", "crashReportingEnabled": "false", "autoUpgradeIntervalH": "0"}.items():
                element = options.find(key)
                if element is None:
                    element = ET.SubElement(options, key)
                element.text = value
            for address in list(options.findall("listenAddress")):
                options.remove(address)
            for address in ["tcp://0.0.0.0:22001", "quic://0.0.0.0:22001", "dynamic+https://relays.syncthing.net/endpoint"]:
                ET.SubElement(options, "listenAddress").text = address
            tree.write(self.home / "config.xml")
            (self.home / "config.xml").chmod(0o600)
            self.record = {"version": 1, "deviceID": self.device_id, "installationID": installation, "peers": [], "folders": []}
            if earlier:
                self.record["earlierFolders"] = earlier
            self._save()
            self._read_identity()
            self._start()

    def pair(self, device_id, device_name, selected, consent, *, home_catalog=False):
        """Approve a Mac (if it's new) and share the selected folders with every approved Mac."""
        with self.lock:
            if consent != "yes" or not DEVICE_ID.fullmatch(device_id) or not valid_name(device_name):
                raise ValueError("Confirm the full Mac device ID, a short device name and two-way sync.")
            if not self.running or self.record is None or device_id == self.device_id:
                raise ValueError("Cache is not ready yet. Reload and try again.")
            self._check_grants()
            self._checked(selected)  # Reject bad folder lists before approving anything.
            approved = macs.approved(self.record)
            if device_id not in macs.approved_ids(self.record):
                if len(approved) >= macs.MAX_MACS:
                    raise ValueError(f"Cache supports up to {macs.MAX_MACS} Macs. Remove one first.")
                wanted = approved + [{"deviceID": device_id, "name": device_name}]
                if approved or self.record.get("revokedPeers"):
                    # Existing sync state: journal the change so an interruption can recover.
                    connections.change(self, wanted)
                else:
                    self._approve_first(wanted)
            self._share(selected, home_catalog)

    def _approve_first(self, wanted):
        """The first Mac on a fresh install; there's no prior sync state to recover."""
        config = self.api("config")
        record, settings = connections.desired(self.record, config, wanted, self.api("config/defaults/device"))
        try:
            self.api("config", "PUT", settings)
            self.record = record
            self._save()
        except Exception:
            self.stop()
            self.problem = "Pairing could not be saved. Sync has stopped; source files remain in place. Keep Cache’s app data for recovery."
            raise ValueError(self.problem)

    def _checked(self, selected):
        """Validate a folder selection without writing anything."""
        selected = dict(selected)
        for existing in self.record["folders"]:
            if existing["slot"] in selected and selected[existing["slot"]] != existing["name"]:
                raise ValueError("Keep the names of already shared folders unchanged.")
            selected[existing["slot"]] = existing["name"]
        grants = self.mounted()
        if len(selected) > MAX_FOLDERS or not set(selected).issubset(grants):
            raise ValueError("The folder list changed. Reopen Cache on Umbrel to refresh it.")
        if any(not valid_name(name) for name in selected.values()) or len({unicodedata.normalize("NFC", name).casefold() for name in selected.values()}) != len(selected):
            raise ValueError("Give each folder a different, ordinary name without path separators.")
        # A new Home entry must not enter the saved catalog if Syncthing
        # cannot create its native marker and receive changes there.
        for slot in selected:
            require_folder_access(grants[slot]["path"])
        roots = [grants[slot]["mount"] for slot in selected]
        for index, (device, root) in enumerate(roots):
            for other_device, other in roots[index + 1:]:
                if device == other_device and (root == other or root in other.parents or other in root.parents):
                    raise ValueError("Folder grants overlap. Choose separate source folders.")
        return selected, grants

    def _share(self, selected, home_catalog=False):
        """Share the selected folders with every approved Mac."""
        selected, grants = self._checked(selected)
        config = self.api("config")
        channels = macs.channels(self.record)
        existing = {folder["id"]: folder for folder in config["folders"] if folder["id"] not in channels}
        if set(existing) != {folder["id"] for folder in self.record["folders"]}:
            raise ValueError("The engine folder configuration changed. Keep its data in place for recovery.")
        devices = [{"deviceID": d} for d in sorted({self.device_id} | macs.approved_ids(self.record))]
        folders = []
        metadata = []
        for slot, name in selected.items():
            path = grants[slot]["path"]
            prior = next((f for f in self.record["folders"] if f["slot"] == slot), None)
            folder_id = prior["id"] if prior else self._new_folder_id(slot, name)
            value = existing.get(folder_id)
            if value is None:
                value = self.api("config/defaults/folder")
                value.update(id=folder_id, label=name, path=str(path), markerName=".stfolder", type="sendreceive", paused=False,
                             devices=devices, fsWatcherEnabled=True,
                             minDiskFree={"value": 1, "unit": "%"}, **HISTORY)
            folders.append(value)
            metadata.append({"id": folder_id, "slot": slot, "name": name, "marker": value["markerName"]})
        config["folders"] = folders + [f for f in config["folders"] if f["id"] in channels]
        try:
            self.api("config", "PUT", config)
            self.record["folders"] = metadata
            if home_catalog:
                self.record["homeCatalog"] = True
            self._save()
        except Exception:
            self.stop()
            self.problem = "Pairing could not be saved. Sync has stopped; source files remain in place. Keep Cache’s app data for recovery."
            raise ValueError(self.problem)

    def pair_home(self, device_id, device_name, consent):
        # Only an explicit authenticated approval makes the catalog available to this Mac.
        # The Mac still accepts individual folders before any files transfer.
        with self.lock:
            self.pair(device_id, device_name, self._home_selection(), consent, home_catalog=True)
            if self.grants is None:
                Catalog.for_mac(self, device_id).configure()

    def _home_selection(self):
        """Home folders to share: every one already shared, plus new ones Cache can write.

        A Home folder Cache can't write (often Umbrel's Downloads) is left out rather
        than blocking approval or the other folders; it's offered once access allows.
        """
        shared = {folder["slot"] for folder in self.record["folders"]} if self.record else set()
        return {slot: value["path"].name for slot, value in self.mounted().items()
                if slot in shared or os.access(value["path"], os.R_OK | os.W_OK | os.X_OK)}

    def _unshareable(self):
        """Names of Home folders left out because Cache can't write them."""
        selection = self._home_selection()
        return sorted(value["path"].name for slot, value in self.mounted().items() if slot not in selection)

    def refresh_folder_requests(self):
        """Check each Mac's tiny request file without repeatedly enumerating Home."""
        with self.lock:
            if not self.running or self.grants is not None or not self.record or not macs.approved(self.record):
                return
            try:
                stamps = {}
                for folder_id, owner in macs.channels(self.record).items():
                    try:
                        info = (macs.channel_path(self.data, folder_id) / "mac.json").lstat()
                    except FileNotFoundError:
                        continue
                    stamps[folder_id] = (info.st_ino, info.st_mtime_ns, info.st_size)
                if stamps and stamps != self.catalog_stamp:
                    Catalog.refresh_all(self)
                    self.catalog_stamp = stamps
            except Exception:
                if not self.problem:
                    self.problem = "The folder request could not update. Check folder names and access. Existing files remain in place."

    def refresh_home(self):
        """Offer new Home folders through Syncthing to every approved Mac."""
        with self.lock:
            if not self.running or self.grants is not None or not self.record or not macs.approved(self.record):
                return
            folders = self.record["folders"]
            # Existing Home approvals predate the explicit flag. Legacy individual
            # grants (including an empty old approval) never authorize all of Home.
            if not (self.record.get("homeCatalog") or (folders and all(f["slot"].startswith("home-") for f in folders))):
                return
            try:
                for mac in macs.approved(self.record):
                    Catalog.for_mac(self, mac["deviceID"]).configure()
                self._follow_home_changes()
                Catalog.refresh_all(self)
                self._check_grants()
                selection = self._home_selection()
                if set(selection) - {folder["slot"] for folder in folders}:
                    self._share(selection, True)
                skipped = self._unshareable()
                self.problem = (f"“{self.folder_problems[0]}” is unavailable on Umbrel, so it isn’t syncing. Other folders keep syncing; no files were removed."
                                if len(self.folder_problems) == 1 else
                                f"{len(self.folder_problems)} folders are unavailable on Umbrel, so they aren’t syncing. Other folders keep syncing; no files were removed."
                                if self.folder_problems else
                                f"“{self.unsupported[0]}” isn’t shared: rename it without a colon, slash or leading dot, in 60 characters or fewer."
                                if self.unsupported else
                                f"“{skipped[0]}” isn’t shared: Cache can’t write to it on Umbrel."
                                if len(skipped) == 1 else
                                f"{len(skipped)} folders aren’t shared: Cache can’t write to them on Umbrel."
                                if skipped else None)
            except FolderAccessError as error:
                self.problem = str(error)
            except Exception:
                # Invalid new entries never rewrite existing mappings. An uncertain
                # configuration write still stops the engine inside pair().
                if not self.problem:
                    self.problem = "The folder list could not update. Check Home folder names and access on Umbrel. Existing files remain in place."

    def export(self, device_id):
        """The folder offer for one approved Mac, with its private request channel."""
        with self.lock:
            if not self.running or not self.record or device_id not in macs.approved_ids(self.record):
                raise ValueError("Confirm a Mac first.")
            self._check_grants()
            folders = []
            for folder in self.record["folders"]:
                try:
                    status = self.api("db/status", folder=folder["id"])
                except urllib.error.HTTPError as error:
                    if error.code != 404:
                        raise
                    status = {}
                # Browsing must not wait for a full hash scan of every Home folder.
                size = status.get("globalBytes") if status.get("state") == "idle" and not status.get("pullErrors") else None
                folders.append({"id": folder["id"], "name": folder["name"], "bytes": size})
            offer = {"format": "cache-pairing", "version": 1, "deviceID": self.device_id, "deviceName": "Umbrel",
                     "macDeviceID": device_id, "folders": folders}
            channel = Catalog.for_mac(self, device_id)
            if channel.folder_id in macs.channels(self.record):
                offer["catalogID"] = channel.folder_id
            if len(json.dumps(offer, ensure_ascii=False).encode()) > 60_000:
                raise ValueError("The Home folder list is too large for this version of Cache.")
            return offer

    def revoke(self, device_id, consent):
        with self.lock:
            if consent != "revoke" or not self.record or device_id not in macs.approved_ids(self.record):
                raise ValueError("This Mac is no longer connected. Reload Cache.")
            connections.change(self, [mac for mac in macs.approved(self.record) if mac["deviceID"] != device_id])
            return {"revoked": True}

    def status(self):
        with self.lock:
            base = {"engine": "running" if self.running else "notStarted", "deviceID": self.device_id,
                    "macs": macs.approved(self.record) if self.record else [], "problem": self.problem}
            if self.record and not self.running and not self.problem:
                base["problem"] = "The sync engine stopped. Files remain available. Restart Cache to retry."
            if self.running:
                try:
                    self._check_grants()
                except FolderAccessError as error:
                    self.stop()
                    self.problem = f"{error} Sync has stopped; existing files remain in place."
                    base["engine"] = "stopped"
                    base["problem"] = self.problem
                except Exception:
                    self.stop()
                    self.problem = "A folder grant or engine state could not be verified. Sync has stopped. Restore the original folder grants and restart Cache."
                    base["engine"] = "stopped"
                    base["problem"] = self.problem
            return base

    @property
    def running(self):
        return self.child is not None and self.child.poll() is None

    def stop(self):
        with self.lock:
            if self.running:
                self.child.terminate()
                try:
                    self.child.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    self.child.kill()
                    self.child.wait(timeout=5)
            self.child = None

    def api(self, endpoint, method="GET", body=None, timeout=3, **query):
        address = f"http://127.0.0.1:{self.port}/rest/{endpoint}"
        if query:
            address += "?" + urllib.parse.urlencode(query)
        payload = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(address, data=payload, method=method, headers={"X-API-Key": self.key, "Content-Type": "application/json"})
        with self.http.open(request, timeout=timeout) as response:
            result = response.read()
            return json.loads(result) if result else None

    def _start(self, *, paused=False):
        self.child = subprocess.Popen([self.executable, "serve", f"--home={self.home}", f"--gui-address=127.0.0.1:{self.port}",
                                       "--no-browser", "--no-upgrade", "--no-restart", "--no-port-probing", *(["--paused"] if paused else [])],
                                      env={"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(self.home), "STNORESTART": "1", "STNOUPGRADE": "1"},
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            if not self.running:
                break
            try:
                if self.api("system/status")["myID"] == self.device_id:
                    return
            except (OSError, ValueError):
                pass
            time.sleep(0.1)
        self.stop()
        raise ValueError("The sync engine could not start. Its private data has been kept for recovery.")

    def _read_identity(self):
        file = self.home / "config.xml"
        if not file.is_file() or file.is_symlink() or file.stat().st_mode & 0o077:
            raise ValueError("Invalid private engine configuration.")
        root = ET.parse(file).getroot()
        self.key = root.findtext("gui/apikey")
        self.device_id = self.record["deviceID"]
        if not self.key or not DEVICE_ID.fullmatch(self.device_id):
            raise ValueError("Invalid engine identity.")

    def folder_path(self, folder):
        grants = self.mounted()
        if folder["slot"] in grants:
            return grants[folder["slot"]]["path"]
        pending = self.record.get("catalogPending")
        if pending and pending["request"]["id"] == folder["id"] and pending.get("sourceIdentity"):
            # An interrupted rename or removal: the folder is at its journaled destination.
            if pending["request"].get("remove"):
                destination = removed_path(self, pending)
            else:
                destination = self.source_root / pending["request"]["name"]
            if folder_identity(destination) == pending["sourceIdentity"]:
                return destination
        raise ValueError("A granted source is unavailable.")

    def _check_grants(self):
        """Verify Home and every shared folder; anything uncertain stops sync.

        One exception: in Home mode a shared folder whose path is simply gone (renamed or
        removed in Umbrel's Files app) stops only itself. Syncthing never syncs a folder
        whose path is missing, and refresh_home follows the rename or confirms the removal.
        """
        grants = self.mounted()
        problems = []
        for folder in self.record["folders"]:
            name = folder.get("marker", ".cache-source-" + folder["id"])
            if name not in {".stfolder", ".cache-source-" + folder["id"]}:
                raise ValueError("Unexpected folder marker.")
            try:
                path = self.folder_path(folder)
            except ValueError:
                if self.grants is not None:
                    raise
                problems.append(folder["name"])
                continue
            require_folder_access(path)
            marker = path / name
            if marker.is_symlink() or not marker.exists() or (name != ".stfolder" and marker.read_text() != folder["id"]):
                raise FolderAccessError(f'The sync marker for “{folder["name"]}” on Umbrel is missing or changed. Restore the original folder before restarting Cache.')
        self.folder_problems = problems

    def _audit(self):
        self._check_grants()
        root = ET.parse(self.home / "config.xml").getroot()
        approved = macs.approved_ids(self.record)
        expected_devices = {self.device_id} | approved
        devices = root.findall("device")
        if {device.attrib["id"] for device in devices} != expected_devices or any(device.findtext("autoAcceptFolders") == "true" or device.get("introducer") == "true" for device in devices):
            raise ValueError("Unexpected device configuration.")
        folders = {folder.attrib["id"]: folder for folder in root.findall("folder")}
        for channel_id in macs.channels(self.record):
            catalog = folders.pop(channel_id, None)
            path = macs.channel_path(self.data, channel_id)
            if catalog is not None and (catalog.get("path") != str(path) or path.is_symlink()
                    or catalog.get("type") != "sendreceive" or catalog.findtext("markerName") != ".stfolder"
                    or {d.get("id") for d in catalog.findall("device")} != {self.device_id} | macs.peers_of(self.record, channel_id, approved)):
                raise ValueError("Unexpected folder catalog configuration.")
        pending = self.record.get("catalogPending")
        if pending and pending["request"]["id"] not in {f["id"] for f in self.record["folders"]}:
            added = folders.pop(pending["request"]["id"], None)
            if added is not None:
                destination = self.source_root / pending["request"]["name"]
                if (folder_identity(destination) != pending.get("destinationIdentity")
                        or added.get("path") != str(destination) or added.get("type") != "sendreceive"
                        or added.findtext("markerName") != ".stfolder"
                        or {d.get("id") for d in added.findall("device")} != expected_devices):
                    raise ValueError("Unexpected interrupted folder configuration.")
        expected = {folder["id"] for folder in self.record["folders"]}
        if pending and pending["request"].get("remove"):
            # An interrupted removal may already have stopped sharing its folder.
            expected.discard(pending["request"]["id"])
            folders.pop(pending["request"]["id"], None)
        if set(folders) != expected:
            raise ValueError("Unexpected folder configuration.")
        grants = self.mounted()
        for metadata in self.record["folders"]:
            if metadata["id"] not in folders:
                continue  # The interrupted removal above; recovered by Catalog.refresh().
            value = folders[metadata["id"]]
            try:
                paths = {str(self.folder_path(metadata))}
            except ValueError:
                # Missing right now (renamed or removed on Umbrel); refresh_home settles it.
                paths = {str(self.source_root / metadata["name"])}
            if pending and pending["request"]["id"] == metadata["id"]:
                paths.add(str(self.source_root / metadata["name"]))
            marker = metadata.get("marker", ".cache-source-" + metadata["id"])
            peers = {device.attrib["id"] for device in value.findall("device")}
            if (value.get("path") not in paths or value.findtext("markerName") != marker
                    or value.get("type") != "sendreceive" or peers != expected_devices):
                raise ValueError("Unexpected folder path or peer.")

    def _save(self):
        atomic_json(self.data / "session.json", self.record)
