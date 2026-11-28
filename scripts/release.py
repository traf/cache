#!/usr/bin/env python3
"""Audit public source or export a local snapshot. Never publishes or changes Git."""
import argparse
import gzip
import hashlib
import io
import ipaddress
import os
from pathlib import Path
import re
import struct
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[1]
DIRECTORIES = {"src", "scripts", "tests", "docs", ".github"}
FILES = {".gitignore", ".dockerignore", "AGENTS.md", "README.md", "LICENSE", "SECURITY.md", "Package.swift", "VERSION"}
PRIVATE = {".git", ".build", ".swiftpm", ".cacheignore", ".stignore", ".stfolder", ".stversions",
           ".DS_Store", "__pycache__", "node_modules", "session.json", "config.xml"}
PATTERNS = {
    "personal home path": re.compile(rb"/Users/[A-Za-z0-9_. -]+/|[A-Za-z]:\\Users\\[^\\\r\n]+\\"),
    "private key": re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"),
    "service token": re.compile(rb"gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|AKIA[0-9A-Z]{16}|xox[baprs]-[A-Za-z0-9-]{20,}|sk-(?:proj-)?[A-Za-z0-9_-]{30,}"),
}
EMAIL = re.compile(rb"[A-Za-z0-9_.+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})")
IPV4 = re.compile(rb"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])")
EXAMPLE_NETWORKS = tuple(ipaddress.ip_network(value) for value in
                         ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24"))


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], stderr=subprocess.PIPE)


def private_name(path):
    return (bool(set(path.parts) & PRIVATE) or path.suffix.lower() in {".pem", ".key", ".p12", ".pfx", ".xcuserstate"}
            or (path.name.startswith(".env") and path.name != ".env.example"))


def findings(name, data):
    result = []
    for category, pattern in PATTERNS.items():
        for match in pattern.finditer(data):
            line = data.count(b"\n", 0, match.start()) + 1
            result.append(f"{name}:{line}: {category}")
    for match in EMAIL.finditer(data if b"\0" not in data else b""):
        domain = match[1].decode().lower()
        if domain.endswith((".example", ".test", ".invalid", ".localhost", ".noreply.github.com")) or domain in {"example.com", "umbrel.local"}:
            continue
        if re.fullmatch(r"[23]x\.(png|jpg|tiff)", domain):
            continue  # Retina image names such as background@2x.png, not an address.
        result.append(f"{name}: email address needs review")
    for match in IPV4.finditer(data if b"\0" not in data else b""):
        try:
            address = ipaddress.ip_address(match[0].decode())
        except ValueError:
            continue
        if not (address.is_loopback or address.is_unspecified or any(address in net for net in EXAMPLE_NETWORKS)):
            result.append(f"{name}: network address needs review; use a reserved example address")
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        offset = 8
        while offset + 12 <= len(data):
            size = struct.unpack(">I", data[offset:offset + 4])[0]
            kind = data[offset + 4:offset + 8]
            if offset + 12 + size > len(data):
                result.append(f"{name}: malformed PNG chunk")
                break
            if kind in {b"tEXt", b"iTXt", b"zTXt", b"eXIf"}:
                result.append(f"{name}: embedded image metadata needs review")
            offset += 12 + size
    if name.endswith("src/mac/Resources/cacheignore"):
        for line in data.decode().splitlines():
            rule = line.strip()
            if rule.startswith(("/", "!/")) and not rule.startswith("//"):
                result.append(f"{name}: project-specific ignore rule")
    return sorted(set(result))


def standalone_names(root):
    """Walk source without Git, pruning private output before entering it."""
    def failed(error):
        raise error
    for directory, directories, files in os.walk(root, followlinks=False, onerror=failed):
        folder = Path(directory)
        for name in list(directories):
            path = folder / name
            relative = path.relative_to(root)
            if private_name(relative):
                directories.remove(name)
            elif path.is_symlink() or (folder == root and name not in DIRECTORIES):
                directories.remove(name)
                yield str(relative)
        for name in files:
            relative = (folder / name).relative_to(root)
            if not private_name(relative):
                yield str(relative)


def source_files(root):
    if (root / ".git").exists():
        names = git(root, "ls-files", "--cached", "--others", "--exclude-standard", "-z").decode().split("\0")
    else:
        names = standalone_names(root)
    entries, issues = [], []
    for name in sorted(set(filter(None, names))):
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts:
            issues.append("Unsafe source path")
            continue
        if private_name(relative) or (relative.parts[0] not in DIRECTORIES and name not in FILES):
            issues.append(f"{name}: not a public source input")
            continue
        path = root / relative
        if any(parent.is_symlink() for parent in (path, *path.parents) if parent != root and parent.is_relative_to(root)):
            issues.append(f"{name}: linked source input")
            continue
        if not path.exists():  # A tracked deletion is absent from the working snapshot.
            continue
        if not path.is_file():
            issues.append(f"{name}: not an ordinary file")
            continue
        data = path.read_bytes()
        issues.extend(findings(name, data))
        entries.append((name, data, 0o755 if path.stat().st_mode & 0o111 else 0o644))
    return entries, issues


def history_issues(root):
    if not (root / ".git").exists():
        return []  # Never inspect an enclosing project's history.
    issues, seen = [], set()
    for commit in git(root, "rev-list", "--all").decode().splitlines():
        rows = git(root, "ls-tree", "-r", "-z", commit).split(b"\0")
        for row in filter(None, rows):
            metadata, raw_name = row.split(b"\t", 1)
            _, kind, oid = metadata.split()
            if kind != b"blob" or oid in seen:
                continue
            seen.add(oid)
            name = raw_name.decode()
            if private_name(Path(name)):
                issues.append(f"history {commit[:7]} {name}: private source input")
            issues.extend(findings(f"history {commit[:7]} {name}", git(root, "cat-file", "blob", oid.decode())))
    for line in git(root, "log", "--all", "--format=%ae%x00%ce").decode().splitlines():
        if any(not email.endswith("@users.noreply.github.com") for email in line.split("\0")):
            issues.append("Git history: personal author/committer email needs review")
            break
    return sorted(set(issues))


def export_source(root, entries, output):
    output = output.absolute()
    build = root / ".build"
    if ".." in output.parts or not output.is_relative_to(build) or any(p.is_symlink() for p in (output, *output.parents)):
        raise ValueError("Source output must be an ordinary new file under .build.")
    output.parent.mkdir(parents=True, exist_ok=True)
    # Export the exact bytes that passed audit, with no machine owner or timestamps.
    try:
        file = output.open("xb")
    except FileExistsError:
        raise ValueError("Source output already exists; choose a new --output path.") from None
    try:
        with file, gzip.GzipFile(filename="", mode="wb", fileobj=file, mtime=0) as compressed:
            with tarfile.open(fileobj=compressed, mode="w", format=tarfile.USTAR_FORMAT) as archive:
                for name, data, mode in entries:
                    member = tarfile.TarInfo("cache/" + name)
                    member.size, member.mode = len(data), mode
                    archive.addfile(member, io.BytesIO(data))
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    return hashlib.sha256(output.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    audit = commands.add_parser("audit", help="Check current source without exposing matched values")
    audit.add_argument("--history", action="store_true", help="Also review historical blobs and author emails")
    source = commands.add_parser("source", help="Create an audited local source archive without Git history")
    source.add_argument("--output", type=Path, default=ROOT / ".build/distribution/cache-source.tar.gz")
    args = parser.parse_args()
    try:
        entries, issues = source_files(ROOT)
        if getattr(args, "history", False):
            issues += history_issues(ROOT)
            if not (ROOT / ".git").exists():
                print("No local Git history present.")
        if issues:
            for issue in sorted(set(issues)):
                print(issue)
            print("Audit failed. Nothing exported.")
            return 1
        print(f"Source audit passed: {len(entries)} files. Manual review still required.")
        if args.command == "source":
            digest = export_source(ROOT, entries, args.output)
            print(f"Prepared {args.output.relative_to(ROOT) if args.output.is_absolute() else args.output}")
            print(f"SHA-256: {digest}")
            print("Local source snapshot only. Nothing committed or published.")
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Could not prepare source: {error}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
