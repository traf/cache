#!/usr/bin/env python3
"""Revocation, re-pairing and interrupted recovery with disposable loopback engines."""
import errno
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('pairing_lab', ROOT / 'tests/pairing-lab.py')
pairing = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pairing)
lab = pairing.lab
macs = pairing.macs


def files(root):
    return {str(p.relative_to(root)): (p.stat().st_ino, hashlib.sha256(p.read_bytes()).hexdigest())
            for p in root.rglob('*') if p.is_file()}


def run():
    with tempfile.TemporaryDirectory(prefix='cache-connections-') as directory:
        root = Path(directory)
        sources = root / 'Home'
        source = sources / 'Documents'
        source.mkdir(parents=True)
        (source / 'keep.txt').write_text('Original file stays in place.')
        engine = pairing.IsolatedEngine(root / 'companion', sources)
        mac = replacement = None
        try:
            engine.enable('yes')
            mac = lab.Device(root, 'First-Mac')
            mac.configure(SimpleNamespace(id=engine.device_id, name='Umbrel fixture', sync_port=engine.sync_port))
            for folder in list(mac.config.getroot().findall('folder')): mac.config.getroot().remove(folder)
            mac.config.write(mac.home / 'config.xml')
            mac.start()
            engine.pair_home(mac.id, 'First Mac', 'yes')
            lab.wait_for('connected original peer', lambda: mac.api('system/connections')['connections'][engine.device_id]['connected'])
            lab.wait_for('engine marker', lambda: (source / '.stfolder').is_dir())
            saved = source / '.stversions'
            saved.mkdir(exist_ok=True)
            (saved / 'kept-version').write_text('Existing incoming version.')
            folder_id = engine.record['folders'][0]['id']
            config = engine.api('config')
            next(f for f in config['folders'] if f['id'] == folder_id)['paused'] = True
            engine.api('config', 'PUT', config)
            original = files(sources)
            identity = {name: (engine.home / name).read_bytes() for name in ('cert.pem', 'key.pem')}
            folder_ids = {f['id'] for f in config['folders']}

            # No journal means no durable request: fail before touching configuration.
            with patch('engine.atomic_json', side_effect=OSError(errno.ENOSPC, 'disposable full disk')):
                try: engine.revoke(mac.id, 'revoke')
                except OSError: pass
                else: raise AssertionError('The failed journal write was not reported')
            assert not engine.running and not (engine.data / 'connection.json').exists()
            assert files(sources) == original
            engine.restore()
            assert engine.running and macs.approved_ids(engine.record) == {mac.id}
            assert files(sources) == original
            print('PASS failed journal creation changes no files or grants; restart retains the prior connection', flush=True)

            engine.revoke(mac.id, 'revoke')
            assert not macs.approved(engine.record)
            assert mac.id not in {d['deviceID'] for d in engine.api('config')['devices']}
            lab.wait_for('old connection closed', lambda: not mac.api('system/connections')['connections'].get(engine.device_id, {}).get('connected'))
            assert files(sources) == original
            assert {f['id'] for f in engine.api('config')['folders']} == folder_ids
            assert next(f for f in engine.api('config')['folders'] if f['id'] == folder_id)['paused']
            assert len(list((engine.data / 'recovery').glob('connection-*.json'))) == 1
            engine.stop(); engine.restore()
            assert engine.running and not macs.approved(engine.record)
            print('PASS revoke and restart retain files, markers, versions, folder IDs and pause state', flush=True)

            # Re-pair an existing Mac without changing its identity or server folder IDs.
            engine.pair_home(mac.id, 'First Mac', 'yes')
            assert macs.approved_ids(engine.record) == {mac.id}
            lab.wait_for('reapproved original peer', lambda: mac.api('system/connections')['connections'][engine.device_id]['connected'])
            assert files(sources) == original
            print('PASS explicit reapproval restores the original peer without recreating folders', flush=True)

            # A failed state write occurs after the engine accepted revocation.
            with patch.object(engine, '_save', side_effect=OSError(errno.ENOSPC, 'disposable full disk')):
                try: engine.revoke(mac.id, 'revoke')
                except OSError: pass
                else: raise AssertionError('The failed write was not reported')
            assert not engine.running and (engine.data / 'connection.json').exists()
            assert files(sources) == original
            engine.restore()
            assert engine.running and not macs.approved(engine.record), engine.problem
            assert not (engine.data / 'connection.json').exists()
            assert files(sources) == original
            print('PASS disk-full state write stops sync; paused restart completes the recorded revocation', flush=True)

            replacement = lab.Device(root, 'Replacement-Mac')
            replacement.configure(SimpleNamespace(id=engine.device_id, name='Umbrel fixture', sync_port=engine.sync_port))
            for folder in list(replacement.config.getroot().findall('folder')): replacement.config.getroot().remove(folder)
            replacement.config.write(replacement.home / 'config.xml')
            replacement.start()
            engine.pair_home(replacement.id, 'Replacement Mac', 'yes')
            assert macs.approved_ids(engine.record) == {replacement.id}
            assert mac.id not in {d['deviceID'] for d in engine.api('config')['devices']}
            # The replacement gets its own private channel; the old Mac's stays, unshared.
            assert {f['id'] for f in engine.api('config')['folders']} == folder_ids | {macs.new_channel(engine.record, replacement.id)}
            assert next(f for f in engine.api('config')['folders'] if f['id'] == folder_id)['paused']
            assert files(sources) == original
            assert all((engine.home / name).read_bytes() == data for name, data in identity.items())
            # Stale requests from the revoked Mac are retained but never replayed.
            old_channel = next(i for i, owner in macs.channels(engine.record).items() if owner == mac.id)
            manifest = macs.channel_path(engine.data, old_channel) / 'mac.json'
            manifest.write_text(json.dumps({'version': 1, 'deviceID': mac.id, 'requests': [{'invalid': 'old request'}]}))
            stale = manifest.read_bytes()
            engine.refresh_folder_requests()
            assert engine.running and manifest.read_bytes() == stale
            assert files(sources) == original
            engine.stop(); engine.restore()
            assert engine.running and macs.approved_ids(engine.record) == {replacement.id}, engine.problem
            assert files(sources) == original
            print('PASS replacement Mac keeps server identity, roots and versions; old requests cannot replay', flush=True)
        finally:
            engine.stop()
            if mac: mac.stop()
            if replacement: replacement.stop()


if __name__ == '__main__': run()
