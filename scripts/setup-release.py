#!/usr/bin/env python3
"""One-time setup so GitHub Actions can release Cache without this Mac.

Copies the Developer ID identity, a notarization API key and the update-signing key from this
Mac into encrypted secrets of the "release" environment (usable only from main, after
you approve each release), and
creates the Umbrel community store with a deploy key that can write only to it.
Secret values go from the Keychain to GitHub through files in a private temporary
folder and standard input; they are never printed or passed as arguments to gh.
Safe to run again: it replaces the same secrets and deploy key.
"""
import base64
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts/mac"))
REPOSITORY = "traf/cache"
STORE = "traf/cache-umbrel"
ENVIRONMENT = "release"
DEPLOY_KEY_TITLE = "Cache release workflow"


def run(*command, data=None, env=None, quiet=False):
    result = subprocess.run(command, cwd=ROOT, input=data, env=env, capture_output=True)
    if result.returncode:
        detail = "" if quiet else result.stderr.decode(errors="replace").strip()
        raise SystemExit(f"{Path(command[0]).name} failed. {detail}".strip())
    return result.stdout.decode().strip()


def secret(name, value):
    # gh reads the value from standard input, so it never appears in the process list.
    run("gh", "secret", "set", name, "--env", ENVIRONMENT, "-R", REPOSITORY,
        data=value if isinstance(value, bytes) else value.encode())
    print(f"  ✓ {name}")


def environment():
    # You approve each release in GitHub before any job can read these secrets.
    me = json.loads(run("gh", "api", "user"))["id"]
    run("gh", "api", "-X", "PUT", f"repos/{REPOSITORY}/environments/{ENVIRONMENT}", "--input", "-", data=json.dumps({
        "reviewers": [{"type": "User", "id": me}], "prevent_self_review": False,
        "deployment_branch_policy": {"protected_branches": False, "custom_branch_policies": True}}).encode())
    policies = json.loads(run("gh", "api", f"repos/{REPOSITORY}/environments/{ENVIRONMENT}/deployment-branch-policies"))
    if not any(policy["name"] == "main" for policy in policies["branch_policies"]):
        run("gh", "api", "-X", "POST", f"repos/{REPOSITORY}/environments/{ENVIRONMENT}/deployment-branch-policies",
            "-f", "name=main", "-f", "type=branch")
    print(f"✓ '{ENVIRONMENT}' environment: secrets usable only on main, after you approve each release")


def developer_id():
    listing = run("security", "find-identity", "-v", "-p", "codesigning")
    found = re.findall(r'\b([0-9A-F]{40}) "Developer ID Application: ', listing)
    if len(found) != 1:
        raise SystemExit("Expected exactly one Developer ID Application identity in the Keychain.")
    return found[0]


def certificate(folder, fingerprint):
    print("Developer ID certificate (macOS may ask for your login password to allow the export):")
    password = secrets.token_urlsafe(32)
    p12 = folder / "certificate.p12"
    run("swift", str(ROOT / "scripts/mac/identity.swift"), fingerprint, str(p12),
        env={**os.environ, "CACHE_P12_PASSWORD": password})
    secret("MAC_CERTIFICATE", base64.b64encode(p12.read_bytes()))
    secret("MAC_CERTIFICATE_PASSWORD", password)


def notary():
    # An API key with the Developer role can only notarize; an app-specific password could also read iCloud data.
    print("Notarization API key (App Store Connect → Users and Access → Integrations → Team Keys, role: Developer):")
    path = Path(input("  Downloaded .p8 file: ").strip().strip("'\"")).expanduser()
    key_id = input("  Key ID: ").strip()
    issuer = input("  Issuer ID: ").strip()
    if path.is_symlink() or not path.is_file() or not re.fullmatch(r"[A-Z0-9]{10}", key_id) or not re.fullmatch(r"[0-9a-f-]{36}", issuer):
        raise SystemExit("Give the .p8 file, its 10-character key ID and the issuer ID shown above the keys.")
    run("xcrun", "notarytool", "history", "--key", str(path), "--key-id", key_id, "--issuer", issuer, quiet=True)
    print("  ✓ Apple accepted the key")
    secret("NOTARY_API_KEY", path.read_bytes())
    secret("NOTARY_KEY_ID", key_id)
    secret("NOTARY_ISSUER_ID", issuer)
    print(f"  You can now delete {path}; GitHub holds the only copy you need.")


def update_key(folder):
    from tools import fetch
    print("Update-signing key (macOS may ask to allow access to it):")
    tools = fetch()
    key = folder / "update.key"
    run(str(tools / "generate_keys"), "--account", "cache-updates", "-x", str(key))
    # Prove the exported key is the one installed copies trust before uploading it.
    sample = folder / "sample"
    sample.write_bytes(secrets.token_bytes(64))
    signature = run(str(tools / "sign_update"), "--ed-key-file", str(key), "-p", str(sample))
    public = json.loads((ROOT / "src/mac/updates/config.json").read_text())["publicKey"]
    run("swift", str(ROOT / "scripts/mac/edkey.swift"), public, signature, str(sample))
    secret("SPARKLE_PRIVATE_KEY", key.read_bytes().strip())


def store(folder):
    if subprocess.run(["gh", "repo", "view", STORE], capture_output=True).returncode:
        run("gh", "repo", "create", STORE, "--public", "--add-readme",
            "--description", "Umbrel community app store for Cache")
        print(f"✓ Created {STORE}")
    deploy = folder / "deploy"
    run("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", DEPLOY_KEY_TITLE, "-f", str(deploy))
    for key in json.loads(run("gh", "api", f"repos/{STORE}/keys")):
        if key["title"] == DEPLOY_KEY_TITLE:
            run("gh", "api", "-X", "DELETE", f"repos/{STORE}/keys/{key['id']}")
    run("gh", "repo", "deploy-key", "add", str(deploy.with_suffix(".pub")), "-R", STORE,
        "--allow-write", "--title", DEPLOY_KEY_TITLE)
    print(f"Umbrel store deploy key (writes only to {STORE}):")
    secret("UMBREL_STORE_DEPLOY_KEY", deploy.read_bytes())


def main():
    run("gh", "auth", "status")
    fingerprint = developer_id()
    environment()
    # A private folder that is removed, with everything in it, even if a step fails.
    with tempfile.TemporaryDirectory(prefix="cache-release-") as name:
        folder = Path(name)
        folder.chmod(0o700)
        certificate(folder, fingerprint)
        notary()
        update_key(folder)
        store(folder)
    print(f"""
Done. Releases now run from GitHub: Actions → Release → Run workflow, then approve it (works in the GitHub app).
After the first release, make the image public once: github.com/traf?tab=packages → cache →
Package settings → Change visibility → Public. Then add https://github.com/{STORE}
in umbrelOS under App Store → Community App Stores.
Keep a backup of the update key in your password manager:
  .build/distribution/sparkle-tools/generate_keys --account cache-updates -x <file>""")


if __name__ == "__main__":
    main()
