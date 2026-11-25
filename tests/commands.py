"""Local CLI checks; no SSH connections or installations."""
import importlib.util
from importlib.machinery import SourceFileLoader
import hashlib
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('remote', Path(__file__).resolve().parents[1] / 'scripts/remote.py')
remote = importlib.util.module_from_spec(spec)
spec.loader.exec_module(remote)

class CommandTests(unittest.TestCase):
    def test_package_uses_separate_build_and_does_not_stop_or_launch_app(self):
        loader = SourceFileLoader('cache_cli', str(Path(__file__).resolve().parents[1] / 'scripts/cache'))
        cli = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(cli)
        with patch.object(cli, 'quit_running_app') as quit_app, \
             patch.object(cli.subprocess, 'run', return_value=SimpleNamespace(returncode=0)) as run, \
             patch.object(cli.argparse.ArgumentParser, 'parse_args', return_value=SimpleNamespace(command='package', identity=None, output=None)):
            self.assertEqual(cli.main(), 0)
        quit_app.assert_not_called()
        commands = [call.args[0] for call in run.call_args_list]
        self.assertEqual(len(commands), 3)
        self.assertTrue(all('--universal' in command for command in commands[:2]))
        self.assertFalse(any('/usr/bin/open' in command for command in commands))

    def test_run_stops_app_before_replacing_stale_engine(self):
        self._check_run_engine_update(stale=True)

    def test_run_reuses_verified_current_engine(self):
        self._check_run_engine_update(stale=False)

    def _check_run_engine_update(self, stale):
        path = Path(__file__).resolve().parents[1] / 'scripts/cache'
        loader = SourceFileLoader('cache_cli', str(path))
        cli = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(cli)
        events = []
        def run(command, **kwargs):
            events.append(command)
            return SimpleNamespace(returncode=int(stale and '--check' in command))
        with patch.object(cli, 'quit_running_app', side_effect=lambda: events.append('quit')), \
             patch.object(cli.subprocess, 'run', side_effect=run), \
             patch.object(cli.argparse.ArgumentParser, 'parse_args', return_value=SimpleNamespace(command='run')):
            self.assertEqual(cli.main(), 0)
        self.assertEqual(events[0], 'quit')
        self.assertIn('--check', events[1])
        downloads = [e for e in events[2:] if isinstance(e, list) and any(str(v).endswith('fetch-engine.py') for v in e)]
        self.assertEqual(len(downloads), int(stale))

    def test_cached_engine_must_match_current_release_and_binary(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'scripts').mkdir()
            shutil.copy2(Path(__file__).resolve().parents[1] / 'scripts/fetch-engine.py', root / 'scripts/fetch-engine.py')
            metadata = root / 'src/sync/engine/release.json'
            metadata.parent.mkdir(parents=True)
            release = {'version': '1.0.0', 'assets': {platform.machine(): {'name': 'fixture.zip', 'sha256': 'archive'}}}
            metadata.write_text(json.dumps(release))
            cache = root / '.build/engine'
            cache.mkdir(parents=True)
            binary = cache / 'syncthing'
            binary.write_bytes(b'disposable fixture; never executed')
            provenance = {'version': '1.0.0', 'archiveURL': 'https://github.com/syncthing/syncthing/releases/download/v1.0.0/fixture.zip',
                          'archiveSHA256': 'archive', 'binarySHA256': hashlib.sha256(binary.read_bytes()).hexdigest()}
            (cache / 'provenance.json').write_text(json.dumps(provenance))
            def check():
                return subprocess.run([sys.executable, root / 'scripts/fetch-engine.py', '--check'], capture_output=True).returncode
            self.assertEqual(check(), 0)
            release['version'] = '1.0.1'
            metadata.write_text(json.dumps(release))
            self.assertNotEqual(check(), 0, 'A new release pin must not silently package an old engine')
            release['version'] = '1.0.0'
            metadata.write_text(json.dumps(release))
            binary.write_bytes(b'changed')
            self.assertNotEqual(check(), 0)

    def test_selects_highest_prepared_version(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(remote, 'ROOT', Path(directory)):
            for version in ['0.1.2', '0.1.10']:
                bundle = Path(directory) / '.build' / ('private-update-' + version)
                bundle.mkdir(parents=True)
                (bundle / 'bundle.json').write_text(json.dumps({'update': {'toVersion': version}, 'files': {}}))
            self.assertEqual(remote.latest_bundle()[1]['update']['toVersion'], '0.1.10')

    def test_changed_bundle_is_rejected_before_ssh(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(remote, 'ROOT', Path(directory)):
            bundle = Path(directory) / '.build/private-update'
            bundle.mkdir(parents=True)
            (bundle / 'update.py').write_text('changed')
            (bundle / 'bundle.json').write_text(json.dumps({'update': {'toVersion': '0.1.2'}, 'files': {'update.py': 'wrong'}}))
            with self.assertRaises(ValueError): remote.latest_bundle()

    def test_already_updated_skips_transfer_and_sudo(self):
        record = {'update': {'fromVersion': '0.1.1', 'toVersion': '0.1.2'}}
        with patch.object(remote, 'latest_bundle', return_value=(Path('/fixture'), record)), \
             patch.object(remote, 'ssh_options', return_value=[]), \
             patch.object(remote, 'guarded_access', return_value=False), \
             patch.object(remote.subprocess, 'check_output', return_value='0.1.2\n'), \
             patch.object(remote.subprocess, 'run') as run:
            self.assertEqual(remote.update_umbrel('umbrel@umbrel.local'), 0)
            self.assertEqual(len(run.call_args_list), 2)
            self.assertFalse(any('scp' in call.args[0] for call in run.call_args_list))

    def test_ssh_identity_applies_only_to_its_saved_host(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(remote, 'ROOT', Path(directory)):
            folder = Path(directory) / '.build'
            folder.mkdir()
            (folder / 'umbrel-ssh.json').write_text(json.dumps({
                'host': 'umbrel@fixture', 'identity': '/fixture/key', 'options': ['-o', 'StrictHostKeyChecking=yes']}))
            self.assertIn('/fixture/key', remote.ssh_options('umbrel@fixture'))
            self.assertEqual(remote.ssh_options('umbrel@other'), [])

    def test_scoped_update_uses_noninteractive_status_and_skips_current_install(self):
        record = {'update': {'fromVersion': '0.1.9', 'toVersion': '0.1.10'}}
        with patch.object(remote.subprocess, 'check_output', return_value='{"version":"0.1.10"}') as output, \
             patch.object(remote.subprocess, 'run') as run:
            self.assertEqual(remote.guarded_update(['ssh', 'fixture'], Path('/fixture'), record), 0)
            self.assertEqual(output.call_args.args[0][-1], 'sudo -n /home/cache-update/guard.py --status')
            run.assert_not_called()

if __name__ == '__main__': unittest.main()
