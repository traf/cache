"""A narrow UI adapter for Syncthing's version listing and restoration."""


def folders(engine):
    if not engine.running or not engine.record or not engine.record.get("peer"):
        raise ValueError("Connect your Mac and start Syncthing first.")
    engine._check_grants()
    known = {folder["id"]: folder for folder in engine.record["folders"]}
    grants = engine.mounted()
    result = []
    for folder in engine.api("config/folders"):
        if engine.record.get("catalog") and folder["id"] == f"cache-{engine.record['installationID']}-catalog":
            continue
        metadata = known.get(folder["id"])
        if metadata is None or folder["path"] != str(engine.folder_path(metadata)):
            raise ValueError("The folder configuration changed. Restart Cache before recovering files.")
        result.append({"id": folder["id"], "name": metadata["name"],
                       "versioning": bool(folder.get("versioning", {}).get("type")),
                       "paused": folder.get("paused", False)})
    return result


def versions(engine, folder_id):
    folder = next((item for item in folders(engine) if item["id"] == folder_id), None)
    if folder is None:
        raise ValueError("This folder is no longer available to Cache.")
    if folder["paused"]:
        raise ValueError("Resume this folder in Syncthing before recovering files.")
    return {"folder": folder, "files": engine.api("folder/versions", folder=folder_id) if folder["versioning"] else {}}


def restore(engine, value):
    if (not isinstance(value, dict) or set(value) != {"folder", "path", "version"}
            or not all(isinstance(item, str) and item for item in value.values())):
        raise ValueError("Choose a saved file version first.")
    path = value["path"]
    if "\\" in path or "\x00" in path or any(part in {"", ".", ".."} for part in path.split("/")):
        raise ValueError("Invalid archived file path.")
    available = versions(engine, value["folder"])["files"]
    if not any(item["versionTime"] == value["version"] for item in available.get(path, [])):
        raise ValueError("That version is no longer available. Reload the file list.")
    # Syncthing owns all file access, replacement and re-indexing. Never retry a
    # restore automatically: a lost response does not mean the operation failed.
    try:
        errors = engine.api("folder/versions", "POST", {path: value["version"]},
                            folder=value["folder"], timeout=60)
    except Exception:
        raise ValueError("Restore could not be confirmed. Check the file before trying again.") from None
    if not isinstance(errors, dict):
        raise ValueError("Restore could not be confirmed. Check the file before trying again.")
    if errors:
        raise ValueError("Syncthing could not restore this version. Check folder access and available space.")
    return {"restored": True}
