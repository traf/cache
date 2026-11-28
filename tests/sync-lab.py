#!/usr/bin/env python3
"""Two isolated Syncthing processes, loopback only, disposable files and identities.

Never pairs the Mac or an Umbrel. No discovery, relay, NAT traversal or persistent
credentials. All children are stopped and the entire temporary directory removed.
"""
import hashlib
import json
import os
from pathlib import Path
import secrets
import signal
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / ".build/engine/syncthing"
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class Results(list):
    def append(self, result):
        super().append(result)
        print(result, flush=True)


def wait_for(label, predicate, timeout=50):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if predicate():
                return
        except (OSError, ValueError, urllib.error.URLError):
            pass
        time.sleep(0.25)
    raise AssertionError(f"Timed out: {label}")


def free_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


class Device:
    def __init__(self, root, name):
        self.name = name
        self.home = root / name
        self.home.mkdir(mode=0o700)
        self.files = self.home / "files"
        self.files.mkdir()
        self.api_port, self.sync_port = free_port(), free_port()
        self.process = None
        self.log = None
        self.environment = {"PATH": "/usr/bin:/bin", "HOME": str(self.home), "STNORESTART": "1", "STNOUPGRADE": "1", "STNODEFAULTFOLDER": "1"}
        subprocess.run([str(ENGINE), "generate", f"--home={self.home}", "--gui-user=cache-lab", "--gui-password=-", "--no-port-probing"],
                       input=secrets.token_urlsafe(32) + "\n", text=True, env=self.environment,
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.config = ET.parse(self.home / "config.xml")
        self.id = self.config.getroot().find("device").attrib["id"]
        self.key = self.config.getroot().findtext("gui/apikey")

    def configure(self, peer):
        root = self.config.getroot()
        for folder in list(root.findall("folder")):
            root.remove(folder)
        for device in list(root.findall("device")):
            if device.attrib["id"] != self.id:
                root.remove(device)
        gui = root.find("gui")
        gui.set("tls", "false")
        gui.find("address").text = f"127.0.0.1:{self.api_port}"
        options = root.find("options")
        values = {"globalAnnounceEnabled": "false", "localAnnounceEnabled": "false", "relaysEnabled": "false",
                  "natEnabled": "false", "urAccepted": "-1", "autoUpgradeIntervalH": "0", "crashReportingEnabled": "false",
                  "reconnectionIntervalS": "1"}
        for key, value in values.items():
            element = options.find(key)
            if element is None:
                element = ET.SubElement(options, key)
            element.text = value
        for address in list(options.findall("listenAddress")):
            options.remove(address)
        ET.SubElement(options, "listenAddress").text = f"tcp://127.0.0.1:{self.sync_port}"
        device = ET.SubElement(root, "device", {"id": peer.id, "name": peer.name, "compression": "metadata", "introducer": "false", "autoAcceptFolders": "false"})
        ET.SubElement(device, "address").text = f"tcp://127.0.0.1:{peer.sync_port}"
        folder = ET.SubElement(root, "folder", {"id": "cache-lab", "label": "Disposable Cache lab", "path": str(self.files),
                                               "type": "sendreceive", "rescanIntervalS": "1", "fsWatcherEnabled": "true", "fsWatcherDelayS": "1"})
        ET.SubElement(folder, "device", {"id": self.id})
        ET.SubElement(folder, "device", {"id": peer.id})
        ET.SubElement(folder, "minDiskFree", {"unit": "%"}).text = "1"
        versioning = ET.SubElement(folder, "versioning", {"type": "simple"})
        ET.SubElement(versioning, "param", {"key": "keep", "val": "5"})
        self.config.write(self.home / "config.xml")
        (self.home / "config.xml").chmod(0o600)

    def start(self):
        self.log = (self.home / "engine.log").open("ab")
        self.process = subprocess.Popen([str(ENGINE), "serve", f"--home={self.home}", "--no-browser", "--no-upgrade", "--no-restart", "--no-port-probing"],
                                        env=self.environment, stdout=self.log, stderr=self.log, start_new_session=True)
        wait_for(f"{self.name} engine start", lambda: self.api("system/status")["myID"] == self.id)

    def stop(self, hard=False):
        if self.process:
            try:
                os.killpg(self.process.pid, signal.SIGKILL if hard else signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                os.killpg(self.process.pid, signal.SIGKILL)
                self.process.wait(timeout=5)
            self.process = None
        if self.log:
            self.log.close()
            self.log = None

    def api(self, endpoint, method="GET", body=None, **query):
        url = f"http://127.0.0.1:{self.api_port}/rest/{endpoint}"
        if query:
            url += "?" + urllib.parse.urlencode(query)
        data = json.dumps(body).encode() if body is not None else (b"" if method == "POST" else None)
        request = urllib.request.Request(url, data=data, method=method, headers={"X-API-Key": self.key, "Content-Type": "application/json"})
        with HTTP.open(request, timeout=5) as response:
            payload = response.read()
            return json.loads(payload) if payload else None

    def scan(self):
        self.api("db/scan", "POST", folder="cache-lab")

    def folder_config(self, **changes):
        folder = self.api("config/folders/cache-lab")
        folder.update(changes)
        self.api("config/folders/cache-lab", "PUT", folder)


def matches(folder, name, content):
    item = folder / name
    return item.exists() and item.read_bytes() == content


def run():
    provenance = json.loads((ROOT / ".build/engine/provenance.json").read_text())
    if hashlib.sha256(ENGINE.read_bytes()).hexdigest() != provenance["binarySHA256"]:
        raise SystemExit("Engine differs from the verified download. Refusing to run.")
    results = Results()
    with tempfile.TemporaryDirectory(prefix="cache-disposable-") as directory:
        root = Path(directory)
        devices = []
        try:
            a, b = Device(root, "Mac-fixture"), Device(root, "Umbrel-fixture")
            devices = [a, b]
            a.configure(b); b.configure(a)
            a.start(); b.start()
            wait_for("direct connection", lambda: a.api("system/connections")["connections"][b.id]["connected"])

            for device in devices:
                try:
                    HTTP.open(f"http://127.0.0.1:{device.api_port}/rest/system/status", timeout=3)
                    raise AssertionError("Unauthenticated admin request was accepted")
                except urllib.error.HTTPError as error:
                    assert error.code in (401, 403)
                listeners = subprocess.check_output(["/usr/sbin/lsof", "-nP", f"-iTCP:{device.api_port}", "-sTCP:LISTEN"], text=True)
                assert f"127.0.0.1:{device.api_port}" in listeners and "*:" not in listeners
            results.append("PASS admin API requires authentication and listens only on loopback")

            (a.files / "from-mac.txt").write_bytes(b"hello from Mac")
            a.scan()
            wait_for("Mac create", lambda: matches(b.files, "from-mac.txt", b"hello from Mac"))
            (b.files / "from-umbrel.txt").write_bytes(b"hello from Umbrel")
            (b.files / "from-mac.txt").write_bytes(b"edited on Umbrel")
            b.scan()
            wait_for("Umbrel create and edit", lambda: matches(a.files, "from-umbrel.txt", b"hello from Umbrel") and matches(a.files, "from-mac.txt", b"edited on Umbrel"))
            (a.files / "from-umbrel.txt").write_bytes(b"edited on Mac")
            a.scan()
            wait_for("Mac edit", lambda: matches(b.files, "from-umbrel.txt", b"edited on Mac"))
            results.append("PASS creates and edits converge in both directions")

            b.stop()
            (a.files / "offline.txt").write_bytes(b"usable while offline")
            a.scan()
            assert matches(a.files, "offline.txt", b"usable while offline")
            b.start()
            wait_for("offline recovery", lambda: matches(b.files, "offline.txt", b"usable while offline"))
            results.append("PASS offline edit remains usable and converges after peer restart")

            a.api("system/pause", "POST", device=b.id)
            wait_for("pause", lambda: a.api("system/connections")["connections"][b.id]["paused"])
            (a.files / "paused.txt").write_bytes(b"waiting")
            a.scan()
            time.sleep(2)
            assert not (b.files / "paused.txt").exists()
            a.api("system/resume", "POST", device=b.id)
            wait_for("resume", lambda: matches(b.files, "paused.txt", b"waiting"))
            results.append("PASS pause holds changes; resume transfers them")

            (a.files / "from-mac.txt").rename(a.files / "renamed.txt")
            (b.files / "from-umbrel.txt").unlink()
            a.scan(); b.scan()
            wait_for("rename and delete", lambda: matches(b.files, "renamed.txt", b"edited on Umbrel") and not (b.files / "from-mac.txt").exists() and not (a.files / "from-umbrel.txt").exists())
            results.append("PASS rename and deletion propagate")

            (a.files / "conflict.txt").write_bytes(b"shared baseline")
            a.scan()
            wait_for("conflict baseline", lambda: matches(b.files, "conflict.txt", b"shared baseline"))
            # Let both indexes acknowledge the common version before disconnecting.
            wait_for("baseline completion", lambda: a.api("db/completion", folder="cache-lab", device=b.id)["needItems"] == 0)
            a.api("system/pause", "POST", device=b.id)
            (a.files / "conflict.txt").write_bytes(b"independent Mac edit")
            (b.files / "conflict.txt").write_bytes(b"independent Umbrel edit")
            a.scan(); b.scan()
            a.api("system/resume", "POST", device=b.id)
            def conflict_kept():
                versions = [p.read_bytes() for p in a.files.glob("conflict*")]
                return b"independent Mac edit" in versions and b"independent Umbrel edit" in versions
            wait_for("conflict preservation", conflict_kept)
            results.append("PASS concurrent edits preserve both contents in conflict copies")

            # Make an incoming write fail with actual filesystem permissions.
            # Syncthing can temporarily add owner write permission to directories.
            # A disposable macOS ACL exercises a denial it cannot repair with chmod.
            denied_acl = "everyone deny add_file,add_subdirectory"
            subprocess.run(["/bin/chmod", "+a", denied_acl, str(b.files)], check=True)
            try:
                (a.files / "permissions.txt").write_bytes(b"retry after permission restored")
                a.scan(); b.scan()
                wait_for("permission failure", lambda: bool(b.api("folder/errors", folder="cache-lab")["errors"]))
                assert not (b.files / "permissions.txt").exists()
            finally:
                subprocess.run(["/bin/chmod", "-a", denied_acl, str(b.files)], check=True)
            b.scan()
            b.folder_config(paused=True)
            b.folder_config(paused=False)
            wait_for("permission recovery", lambda: matches(b.files, "permissions.txt", b"retry after permission restored"), timeout=90)
            results.append("PASS permission error is reported and recovers when access is restored")

            # Exercise the engine's real disk guard without filling the user's disk.
            b.folder_config(minDiskFree={"value": 1e15, "unit": "B"})
            (a.files / "disk-space.txt").write_bytes(b"pending until space guard clears")
            a.scan(); b.scan()
            wait_for("disk guard", lambda: b.api("db/status", folder="cache-lab")["state"] == "error" or bool(b.api("folder/errors", folder="cache-lab")["errors"]))
            b.folder_config(minDiskFree={"value": 1, "unit": "%"})
            b.scan()
            wait_for("disk guard recovery", lambda: matches(b.files, "disk-space.txt", b"pending until space guard clears"), timeout=90)
            results.append("PASS engine minimum-space guard rejects and later resumes writes (disk not filled)")

            options = a.api("config/options")
            options["maxSendKbps"] = 1024
            # Syncthing skips rate limits on LAN peers by default; loopback counts as LAN.
            options["limitBandwidthInLan"] = True
            a.api("config/options", "PUT", options)
            data = secrets.token_bytes(12 * 1024 * 1024)
            (a.files / "interrupted.bin").write_bytes(data)
            a.scan()
            wait_for("transfer starts", lambda: any(b.files.glob(".syncthing.interrupted*")))
            b.stop(hard=True)
            b.start()
            wait_for("interrupted transfer recovery", lambda: matches(b.files, "interrupted.bin", data), timeout=90)
            results.append("PASS interrupted transfer and hard process restart converge byte-for-byte")

            assert any(p.is_file() for p in (a.files / ".stversions").rglob("*"))
            results.append("PASS incoming replacements/deletions create version history")

            environment = dict(os.environ, CACHE_LAB_URL=f"http://127.0.0.1:{a.api_port}", CACHE_LAB_KEY=a.key,
                               CACHE_LAB_PEER=b.id, CACHE_LAB_FILES=str(a.files))
            check = subprocess.run(["swift", "test", "--filter", "LiveEngineTests"], cwd=ROOT, env=environment,
                                   capture_output=True, text=True)
            if check.returncode:
                raise AssertionError("Swift live adapter test failed:\n" + (check.stdout + check.stderr)[-4000:])
            results.append("PASS Swift adapter reads real engine state and surfaces real conflict copies")
        finally:
            for device in devices:
                device.stop()
            # Permission fixtures must remain removable even when an assertion fails.
            for directory in root.rglob("*"):
                if directory.is_dir():
                    directory.chmod(0o700)
    print("CLEANED all temporary files, device identities, API keys and engine processes")


if __name__ == "__main__":
    run()
