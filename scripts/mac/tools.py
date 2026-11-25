"""Fetch only the checksum-pinned upstream Sparkle release tools."""
import hashlib
import io
from pathlib import Path
import tarfile
import urllib.request

from package import ROOT

VERSION = "2.10.1"
SHA256 = "1a856d2a9edb8e628de88121d7be04cf0e2167f8641650b78fca00b14244cf27"
NAMES = ("generate_keys", "generate_appcast", "sign_update")


def fetch():
    output = ROOT / ".build/distribution/sparkle-tools"
    if any(p.is_symlink() for p in (output, *output.parents)):
        raise ValueError("Release tools must not follow links.")
    output.mkdir(parents=True, exist_ok=True)
    archive = output.parent / f"Sparkle-{VERSION}.tar.xz"
    if archive.is_symlink():
        raise ValueError("The cached tool archive must not be a link.")
    if archive.exists():
        data = archive.read_bytes()
    else:
        url = f"https://github.com/sparkle-project/Sparkle/releases/download/{VERSION}/Sparkle-{VERSION}.tar.xz"
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read(128 * 1024 * 1024)
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("The Sparkle release tools failed checksum verification.")
    if not archive.exists():
        with archive.open("xb") as stream: stream.write(data)
    with tarfile.open(fileobj=io.BytesIO(data)) as bundle:
        for name in NAMES:
            member = bundle.getmember("./bin/" + name)
            if not member.isfile():
                raise ValueError("Unexpected release tool archive entry.")
            content = bundle.extractfile(member).read()
            target = output / name
            if target.is_symlink() or (target.exists() and target.read_bytes() != content):
                raise ValueError("A cached release tool changed. Keep it for inspection and choose a fresh tool cache.")
            if not target.exists():
                with target.open("xb") as stream: stream.write(content)
                target.chmod(0o755)
    return output


if __name__ == "__main__":
    fetch()
    print("Verified the pinned Sparkle release tools.")
