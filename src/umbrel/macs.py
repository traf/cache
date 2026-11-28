"""Approved Macs and each Mac's private folder-request channel.

Records from single-Mac releases stored one Mac as "peer" and one shared
channel. They read the same way here, so existing installs keep their channel.
"""
import hashlib

MAX_MACS = 8


def approved(record):
    """Every approved Mac, as {"deviceID", "name"}."""
    if "peers" in record:
        return list(record["peers"])
    return [record["peer"]] if record.get("peer") else []


def approved_ids(record):
    return {mac["deviceID"] for mac in approved(record)}


def channels(record):
    """Channel folder ID -> the Mac that owns it. A revoked Mac's channel is kept, inactive."""
    if "catalogs" in record:
        return dict(record["catalogs"])
    if record.get("catalog"):
        peer = record.get("peer")
        return {legacy_channel(record): peer["deviceID"] if peer else None}
    return {}


def legacy_channel(record):
    return f"cache-{record['installationID']}-catalog"


def new_channel(record, device_id):
    return f"{legacy_channel(record)}-{hashlib.sha256(device_id.encode()).hexdigest()[:8]}"


def channel_path(data, folder_id):
    suffix = folder_id.rsplit("-catalog", 1)[1]
    return data / ("catalog" + suffix)


def peers_of(record, folder_id, macs=None):
    """The Macs a folder is shared with: its owner for a channel, every approved Mac otherwise."""
    macs = approved_ids(record) if macs is None else macs
    owners = channels(record)
    if folder_id in owners:
        return {owners[folder_id]} & macs
    return set(macs)
