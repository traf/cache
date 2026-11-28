"""Deliver prepared updates using SSH login and interactive administrator approval."""
import hashlib
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import tarfile

ROOT = Path(__file__).resolve().parents[1]


def ssh_options(host):
    path = ROOT / '.build/umbrel-ssh.json'
    if not path.exists():
        return []
    access = json.loads(path.read_text())
    if host != access['host']:
        return []
    return ['-i', access['identity'], '-o', 'IdentitiesOnly=yes',
            '-o', 'BatchMode=yes', *access['options']]


def guarded_access(host):
    path = ROOT / '.build/umbrel-update-access.json'
    return path.exists() and json.loads(path.read_text()).get('host') == host


def guarded_update(ssh, bundle, record):
    command = 'sudo -n /home/cache-update/guard.py '
    try:
        current = json.loads(subprocess.check_output(ssh + [command + '--status'], text=True))['version']
    except subprocess.CalledProcessError:
        return None  # The helper only reads state here; nothing has changed yet.
    target = record['update']['toVersion']
    if version(current) >= version(target):
        print(f'Cache {current} is already up to date.')
        return 0
    if current != record['update']['fromVersion']:
        raise ValueError(f'This bundle expects {record["update"]["fromVersion"]}; Umbrel has {current}. Prepare a matching update.')
    print(f'Installing Cache {target} with its scoped update permission…', flush=True)
    with tempfile.TemporaryFile(dir=ROOT / '.build') as stream:
        with tarfile.open(fileobj=stream, mode='w') as archive:
            for name in ['bundle.json', *record['files']]:
                archive.add(bundle / name, arcname=name, recursive=False)
        stream.seek(0)
        result = subprocess.run(ssh + [command + '--update'], stdin=stream, stderr=subprocess.PIPE, text=True)
    if result.returncode:
        sys.stderr.write(result.stderr)
        # The helper only installs packages identical to the approved one. It refuses a
        # changed package before touching anything, so the password path can take over.
        if 'administrator approval required' in result.stderr or 'Invalid version' in result.stderr:
            return None
        raise subprocess.CalledProcessError(result.returncode, 'guard --update')
    print('Updated. Refresh Cache on Umbrel.')
    return 0


def version(value):
    if not re.fullmatch(r"\d+\.\d+(\.\d+)?", value):
        raise ValueError("Invalid update version")
    parts = tuple(map(int, value.split(".")))
    return parts + (0,) * (3 - len(parts))


def latest_bundle():
    candidates = []
    for record in (ROOT / ".build").glob("private-update*/bundle.json"):
        data = json.loads(record.read_text())
        if data.get("update"):
            candidates.append((version(data["update"]["toVersion"]), record.parent, data))
    if not candidates:
        raise ValueError("No prepared Umbrel update yet. Ask Codex to prepare one first.")
    _, bundle, data = max(candidates, key=lambda item: item[0])
    for name, expected in data["files"].items():
        path = bundle / name
        if Path(name).is_absolute() or ".." in Path(name).parts or path.is_symlink():
            raise ValueError("Unsafe update bundle path")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != expected:
            raise ValueError(f"Prepared update changed: {name}. Prepare it again.")
    return bundle, data


def update_umbrel(host=None):
    try:
        bundle, record = latest_bundle()
        saved = ROOT / ".build/umbrel-host"
        host = host or (saved.read_text().strip() if saved.exists() else "umbrel@umbrel.local")
        if not re.fullmatch(r"[a-zA-Z0-9_.-]+@[a-zA-Z0-9_.-]+", host):
            raise ValueError("Use an SSH destination such as umbrel@umbrel.local")
        options = ssh_options(host)
        if guarded_access(host):
            result = guarded_update(['ssh', '-T', *options, host], bundle, record)
            if result is not None:
                return result
            print("The scoped helper can't apply this update. Continuing with your Umbrel password.", flush=True)
        target = record["update"]["toVersion"]
        print(f"Checking Cache on {host}. Use your Umbrel password if asked.", flush=True)
        with tempfile.TemporaryDirectory(prefix="cache-ssh-") as directory:
            socket = str(Path(directory) / "connection")
            ssh = ["ssh", "-S", socket, "-o", "ControlMaster=no", *options, host]
            subprocess.run(["ssh", "-M", "-S", socket, "-o", "ControlPersist=no", "-fN", *options, host], check=True)
            try:
                script = ('from pathlib import Path; import re; '
                          's=(Path.home()/"umbrel/app-data/cache/umbrel-app.yml").read_text(); '
                          'print(re.search(r\'^version: [\\\"]?([0-9.]+)\',s,re.M).group(1))')
                current = subprocess.check_output(ssh + ["python3 -c " + shlex.quote(script)], text=True).strip()
                if version(current) >= version(target):
                    print(f"Cache {current} is already up to date.")
                    return 0
                if current != record["update"]["fromVersion"]:
                    raise ValueError(f"This update expects {record['update']['fromVersion']}; Umbrel has {current}. Prepare a matching update.")
                remote = subprocess.check_output(ssh + [f'mktemp -d "$HOME/cache-update-{target}-XXXXXX"'], text=True).strip()
                if not re.fullmatch(r"/[a-zA-Z0-9_./-]+", remote):
                    raise ValueError("Unexpected remote staging path")
                print(f"Transferring Cache {target}…", flush=True)
                subprocess.run(["scp", "-o", f"ControlPath={socket}", *options, "-r", str(bundle) + "/.", f"{host}:{remote}/"], check=True)
                print("Installing. The sudo prompt also uses your Umbrel password.", flush=True)
                subprocess.run(ssh[:1] + ["-t"] + ssh[1:] + [f"sudo python3 {shlex.quote(remote + '/update.py')} --update"], check=True)
                print("Updated. Refresh Cache on Umbrel.")
            finally:
                subprocess.run(["ssh", "-S", socket, "-O", "exit", host], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (ValueError, OSError) as error:
        print(str(error))
        return 1
    return 0
