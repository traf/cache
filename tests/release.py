"""Public-source safeguards with temporary files and Git repositories only."""
import importlib.util
from pathlib import Path
import subprocess
import shutil
import tarfile
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("release", Path(__file__).resolve().parents[1] / "scripts/release.py")
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="cache-source-")
        self.root = Path(self.temporary.name).resolve()
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        (self.root / ".gitignore").write_text(".build/\n.env\n.cacheignore\n")
        (self.root / "README.md").write_text("Public source\n")
        (self.root / "scripts").mkdir()
        command = self.root / "scripts/cache"
        command.write_text("#!/bin/sh\nexit 0\n")
        command.chmod(0o755)

    def tearDown(self):
        self.temporary.cleanup()

    def test_export_excludes_git_ignored_credentials_and_local_rules(self):
        (self.root / ".env").write_text("PRIVATE=local-only\n")
        (self.root / ".cacheignore").write_text("/personal-project\n")
        (self.root / ".build").mkdir()
        (self.root / ".build/device.json").write_text("private state\n")
        entries, issues = release.source_files(self.root)
        self.assertEqual(issues, [])
        output = self.root / ".build/source.tar.gz"
        release.export_source(self.root, entries, output)
        with tarfile.open(output) as archive:
            self.assertEqual(set(archive.getnames()), {"cache/.gitignore", "cache/README.md", "cache/scripts/cache"})
            for item in archive:
                self.assertEqual((item.uid, item.gid, item.uname, item.gname, item.mtime), (0, 0, "", "", 0))
            self.assertEqual(archive.getmember("cache/scripts/cache").mode, 0o755)

    def test_standalone_export_excludes_private_files_and_generated_repositories(self):
        shutil.rmtree(self.root / ".git")
        (self.root / "VERSION").write_text("0.1.11\n")
        (self.root / ".env").write_text("PRIVATE=local-only\n")
        (self.root / ".build/nested/.git").mkdir(parents=True)
        (self.root / ".build/nested/.git/config").write_text("private remote\n")
        (self.root / "scripts/__pycache__").mkdir()
        (self.root / "scripts/__pycache__/fixture.pyc").write_bytes(b"private compiled path")
        with patch.object(release, "git", side_effect=AssertionError("Do not inspect a parent repository")):
            entries, issues = release.source_files(self.root)
            self.assertEqual(release.history_issues(self.root), [])
        self.assertEqual(issues, [])
        output = self.root / ".build/standalone.tar.gz"
        release.export_source(self.root, entries, output)
        with tarfile.open(output) as archive:
            self.assertEqual(set(archive.getnames()),
                             {"cache/.gitignore", "cache/README.md", "cache/VERSION", "cache/scripts/cache"})

    def test_standalone_source_rejects_links_and_unexpected_directories(self):
        shutil.rmtree(self.root / ".git")
        (self.root / "docs").symlink_to(self.root / "scripts", target_is_directory=True)
        (self.root / "unreviewed").mkdir()
        (self.root / "unreviewed/private.txt").write_text("Do not read")
        entries, issues = release.source_files(self.root)
        self.assertTrue(any("docs: linked source" in issue for issue in issues))
        self.assertTrue(any("unreviewed: not a public" in issue for issue in issues))
        self.assertFalse(any(name.startswith(("docs/", "unreviewed/")) for name, _, _ in entries))

    def test_export_uses_audited_bytes_even_if_working_file_changes(self):
        entries, issues = release.source_files(self.root)
        self.assertEqual(issues, [])
        (self.root / "README.md").write_text("Changed after review\n")
        output = self.root / ".build/source.tar.gz"
        release.export_source(self.root, entries, output)
        with tarfile.open(output) as archive:
            self.assertEqual(archive.extractfile("cache/README.md").read(), b"Public source\n")

    def test_export_is_deterministic_and_never_overwrites(self):
        entries, _ = release.source_files(self.root)
        first = self.root / ".build/first.tar.gz"
        second = self.root / ".build/second.tar.gz"
        self.assertEqual(release.export_source(self.root, entries, first), release.export_source(self.root, entries, second))
        with self.assertRaises(ValueError):
            release.export_source(self.root, entries, first)

    def test_rejects_source_links_without_reading_target(self):
        (self.root / "docs").symlink_to(self.root / "scripts", target_is_directory=True)
        entries, issues = release.source_files(self.root)
        self.assertTrue(any("linked source" in item for item in issues))
        self.assertNotIn("docs/cache", [item[0] for item in entries])

    def test_rejects_forced_tracked_private_files(self):
        (self.root / ".env").write_text("PRIVATE=local-only\n")
        subprocess.run(["git", "-C", str(self.root), "add", "-f", ".env"], check=True)
        _, issues = release.source_files(self.root)
        self.assertTrue(any(".env: not a public" in item for item in issues))

    def test_redacts_findings(self):
        private_path = b"/Users/" + b"fixture/Documents/"
        token = b"ghp_" + b"a" * 36
        key = b"-----BEGIN " + b"PRIVATE KEY-----"
        issues = release.findings("README.md", private_path + b"\n" + token + b"\n" + key)
        self.assertEqual(len(issues), 3)
        self.assertFalse(any(token.decode() in item or private_path.decode() in item for item in issues))

    def test_shipped_ignores_reject_project_rules_but_allow_generic_defaults(self):
        name = "src/mac/Resources/cacheignore"
        self.assertEqual(release.findings(name, b"// Comment\nnode_modules\n.yarn/cache\n.build\n"), [])
        self.assertTrue(release.findings(name, b"/project/build\n"))

    def test_home_path_check_covers_spaces_and_windows(self):
        mac = b"/Users/" + b"Example User/Documents/"
        windows = b"C:" + bytes([92]) + b"Users" + bytes([92]) + b"Example" + bytes([92])
        self.assertTrue(release.findings("README.md", mac))
        self.assertTrue(release.findings("README.md", windows))

    def test_network_addresses_require_reserved_examples(self):
        self.assertEqual(release.findings("README.md", b"127.0.0.1 0.0.0.0 192.0.2.1 198.51.100.1 203.0.113.1"), [])
        address = b"100.64." + b"0.1"
        issues = release.findings("README.md", address)
        self.assertTrue(any("network address" in item for item in issues))
        self.assertFalse(any(address.decode() in item for item in issues))

    def test_history_reports_private_email_without_exposing_it(self):
        subprocess.run(["git", "-C", str(self.root), "add", "."], check=True)
        email = "fixture" + "@example.test"
        subprocess.run(["git", "-C", str(self.root), "-c", "user.name=Fixture", "-c", f"user.email={email}",
                        "commit", "-qm", "Fixture"], check=True)
        issues = release.history_issues(self.root)
        self.assertTrue(any("author/committer email" in item for item in issues))
        self.assertFalse(any(email in item for item in issues))

    def test_export_rejects_outside_and_linked_destinations(self):
        entries, _ = release.source_files(self.root)
        with self.assertRaises(ValueError):
            release.export_source(self.root, entries, self.root / "source.tar.gz")
        with self.assertRaises(ValueError):
            release.export_source(self.root, entries, self.root / ".build/../source.tar.gz")
        (self.root / ".build").symlink_to(self.root / "scripts", target_is_directory=True)
        with self.assertRaises(ValueError):
            release.export_source(self.root, entries, self.root / ".build/source.tar.gz")


if __name__ == "__main__":
    unittest.main()
