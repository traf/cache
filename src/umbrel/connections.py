"""Journal peer changes without removing folders, indexes, markers or versions."""
import copy
import json
import os
import uuid


def read_private(path):
    if (path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o077 or path.stat().st_uid != os.geteuid()
            or path.stat().st_size > 4 * 1024 * 1024):
        raise ValueError("The connection recovery record could not be verified.")
    return json.loads(path.read_text())


def desired(record, config, peers, device_template=None):
    """The record and engine config with exactly `peers` approved.

    Shared folders go to every approved Mac; each private channel only to its
    owner. Removed Macs are remembered so their old requests never replay.
    """
    from engine import DEVICE_ID, valid_name
    import macs
    own = record["deviceID"]
    previous = macs.approved_ids(record)
    wanted = [mac["deviceID"] for mac in peers]
    if (len(peers) > macs.MAX_MACS or len(set(wanted)) != len(wanted)
            or any(set(mac) != {"deviceID", "name"} or not DEVICE_ID.fullmatch(mac["deviceID"])
                   or mac["deviceID"] == own or not valid_name(mac["name"]) for mac in peers)):
        raise ValueError("Invalid Mac connection.")
    if {d["deviceID"] for d in config["devices"]} != {own} | previous or any(
            {d["deviceID"] for d in f["devices"]} != {own} | macs.peers_of(record, f["id"], previous)
            for f in config["folders"]):
        raise ValueError("The engine peer configuration changed. Sync has stopped for recovery.")
    updated, settings = copy.deepcopy(record), copy.deepcopy(config)
    updated["catalogs"] = macs.channels(record)
    updated.pop("catalog", None)
    updated.pop("peer", None)
    updated["peers"] = copy.deepcopy(peers)
    removed = previous - set(wanted)
    if removed:
        updated["revokedPeers"] = sorted(set(record.get("revokedPeers", [])) | removed)
    existing = {d["deviceID"]: d for d in settings["devices"]}
    settings["devices"] = [existing[own]]
    for mac in peers:
        if mac["deviceID"] in existing:
            settings["devices"].append(existing[mac["deviceID"]])
            continue
        if not isinstance(device_template, dict):
            raise ValueError("The new device defaults could not be verified.")
        device = copy.deepcopy(device_template)
        device.update(deviceID=mac["deviceID"], name=mac["name"], addresses=["dynamic"],
                      introducer=False, autoAcceptFolders=False, paused=False)
        settings["devices"].append(device)
    for folder in settings["folders"]:
        kept = {d["deviceID"]: d for d in folder["devices"]}
        folder["devices"] = [kept[own]] + [
            kept.get(device, {"deviceID": device, "introducedBy": "", "encryptionPassword": ""})
            for device in wanted if device in macs.peers_of(updated, folder["id"], set(wanted))]
    return updated, settings


def comparable(config, *, paused=False):
    value = copy.deepcopy(config)
    value["devices"].sort(key=lambda d: d["deviceID"])
    value["folders"].sort(key=lambda f: f["id"])
    for folder in value["folders"]:
        folder["devices"].sort(key=lambda d: d["deviceID"])
    if paused:
        # --paused is used only while resuming an already recorded transaction.
        for item in value["devices"] + value["folders"]:
            item.pop("paused", None)
    return value


def journal_path(engine):
    return engine.data / "connection.json"


def change(engine, peers):
    """Approve exactly `peers`. Caller holds the engine lock and has authenticated consent."""
    from engine import atomic_json
    path = journal_path(engine)
    if path.exists() or path.is_symlink():
        raise ValueError("A connection change needs recovery. Restart Cache on Umbrel first.")
    try:
        if not engine.running or not engine.record or engine.record.get("catalogPending"):
            raise ValueError("Finish the current folder operation before changing the connection.")
        engine._audit()
        before = engine.api("config")
        defaults = engine.api("config/defaults/device")
        desired(engine.record, before, peers, defaults)
        operation = {"version": 2, "id": str(uuid.uuid4()), "record": engine.record,
                     "config": before, "peers": peers, "deviceTemplate": defaults}
        atomic_json(path, operation)
        finish(engine, operation)
    except Exception:
        engine.stop()
        engine.problem = "The connection change could not finish. Sync has stopped; files and recovery state remain in place. Restart Cache on Umbrel to retry."
        raise


def finish(engine, operation, *, paused=False):
    validate(engine, operation)

    updated, settings = desired(operation["record"], operation["config"], target(operation), operation["deviceTemplate"])
    if engine.record not in (operation["record"], updated):
        raise ValueError("Private state changed during the connection operation.")
    current = comparable(engine.api("config"), paused=paused)
    if current not in (comparable(operation["config"], paused=paused), comparable(settings, paused=paused)):
        raise ValueError("Engine state changed during the connection operation.")
    engine.api("config", "PUT", settings)
    if comparable(engine.api("config")) != comparable(settings):
        raise ValueError("The engine did not confirm the connection change.")
    engine.record = updated
    engine._save()
    archive(engine, operation)
    engine.problem = None
    engine.catalog_stamp = None


def target(operation):
    """The Macs a journal approves; version 1 journals named one Mac or none."""
    if operation["version"] == 1:
        return [operation["peer"]] if operation["peer"] else []
    return operation["peers"]


def validate(engine, operation):
    if (operation.get("version") not in (1, 2) or str(uuid.UUID(operation["id"])) != operation["id"]
            or operation["record"]["deviceID"] != engine.device_id):
        raise ValueError("Unexpected connection recovery record.")


def archive(engine, operation):
    recovery = engine.data / "recovery"
    if recovery.is_symlink():
        raise ValueError("The private recovery folder is unavailable.")
    recovery.mkdir(mode=0o700, exist_ok=True)
    if not recovery.is_dir() or recovery.stat().st_mode & 0o077:
        raise ValueError("The private recovery folder could not be verified.")
    target = recovery / ("connection-" + operation["id"] + ".json")
    # An immutable copy remains available even after a successful change.
    if target.exists():
        if read_private(target) != operation:
            raise ValueError("The connection recovery copy changed.")
    else:
        os.link(journal_path(engine), target, follow_symlinks=False)
    descriptor = os.open(recovery, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    journal_path(engine).unlink()
    descriptor = os.open(engine.data, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def resume(engine):
    operation = read_private(journal_path(engine))
    validate(engine, operation)
    updated, _ = desired(operation["record"], operation["config"], target(operation), operation["deviceTemplate"])
    if engine.record not in (operation["record"], updated):
        raise ValueError("Private state changed during the connection operation.")
    # Both sides of the journal are known. Audit whichever complete config reached disk.
    saved = engine.record
    verified = False
    try:
        for record in (operation["record"], updated):
            engine.record = record
            try:
                engine._audit()
                verified = True
                break
            except (ValueError, OSError):
                continue
    finally:
        engine.record = saved
    if not verified:
        raise ValueError("The interrupted connection configuration could not be verified.")
    engine._start(paused=True)
    finish(engine, operation, paused=True)
