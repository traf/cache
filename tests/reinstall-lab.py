#!/usr/bin/env python3
"""Disposable engines: Cache reinstalled on Umbrel, then a Mac reconnects to the same folders.

Proves the reinstalled companion reuses the Mac's folder IDs, that resuming keeps every file and
every edit made on either side while Cache was gone, and that sync keeps working afterwards.
Uses only temporary folders, identities and engine processes.
"""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location('pairing_lab', ROOT / 'tests/pairing-lab.py')
pairing = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pairing)
lab = pairing.lab


def contents(folder):
    """Every file's bytes under a folder, ignoring Syncthing's own folders."""
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob('*')
            if p.is_file() and not {'.stfolder', '.stversions'} & set(p.relative_to(folder).parts)}


def run():
    provenance = json.loads((ROOT / '.build/engine/provenance.json').read_text())
    assert hashlib.sha256(lab.ENGINE.read_bytes()).hexdigest() == provenance['binarySHA256']
    with tempfile.TemporaryDirectory(prefix='cache-reinstall-') as temporary:
        root = Path(temporary)
        home = root / 'Home'
        (home / 'docs/sub').mkdir(parents=True)
        (home / 'docs/edited.txt').write_text('original')
        (home / 'docs/deleted.txt').write_text('deleted on the Mac while Umbrel was gone')
        (home / 'docs/sub/same.txt').write_text('unchanged everywhere')
        first = pairing.IsolatedEngine(root / 'first', home)
        second = None
        mac = None
        try:
            first.enable('yes')
            mac = lab.Device(root, 'Mac')
            mac.configure(SimpleNamespace(id=first.device_id, name='Umbrel', sync_port=first.sync_port))
            for folder in list(mac.config.getroot().findall('folder')):
                mac.config.getroot().remove(folder)
            mac.config.write(mac.home / 'config.xml')
            mac.start()
            first.pair_home(mac.id, 'Mac', 'yes')
            [shared] = first.record['folders']
            docs = mac.files / 'docs'
            docs.mkdir()
            lab.wait_for('folder offer', lambda: shared['id'] in mac.api('cluster/pending/folders', device=first.device_id))
            value = mac.api('config/defaults/folder')
            value.update(id=shared['id'], label='docs', path=str(docs), markerName='.stfolder', type='sendreceive',
                         paused=False, rescanIntervalS=1, fsWatcherDelayS=1,
                         devices=[{'deviceID': mac.id}, {'deviceID': first.device_id}])
            mac.api('config/folders', 'POST', value)
            lab.wait_for('first download', lambda: contents(docs) == contents(home / 'docs'))
            print('PASS initial sync', flush=True)

            # Cache is uninstalled on Umbrel; its app data is gone but Home keeps the folder.
            first.stop()
            earlier = {'installationID': first.record['installationID'], 'folders': [[shared['id'], 'docs']]}
            (docs / 'edited.txt').write_text('edited on the Mac')
            (docs / 'deleted.txt').unlink()
            (docs / 'mac-only.txt').write_text('added on the Mac')
            (home / 'docs/umbrel-only.txt').write_text('added on Umbrel')
            mac.api('db/scan', 'POST', folder=shared['id'])
            before = {**contents(home / 'docs'), **{k: v for k, v in contents(docs).items()}}

            # Reinstalled: a new identity that takes back the Mac's folder IDs.
            second = pairing.IsolatedEngine(root / 'second', home)
            second.enable('yes', earlier)
            assert second.device_id != first.device_id
            second.pair_home(mac.id, 'Mac', 'yes')
            [again] = second.record['folders']
            assert again['id'] == shared['id'], (again, shared)
            print('PASS reinstalled companion reuses the folder ID', flush=True)

            # The Mac moves its folder to Umbrel's new identity, as EngineSession.moveToReinstalledUmbrel does.
            device = mac.api('config/defaults/device')
            device.update(deviceID=second.device_id, name='Umbrel', addresses=[f'tcp://127.0.0.1:{second.sync_port}'],
                          introducer=False, autoAcceptFolders=False)
            config = mac.api('config')
            config['devices'] = [d for d in config['devices'] if d['deviceID'] != first.device_id] + [device]
            for folder in config['folders']:
                folder['devices'] = [{'deviceID': second.device_id} if d['deviceID'] == first.device_id else d
                                     for d in folder['devices']]
            mac.api('config', 'PUT', config)

            def converged():
                return (mac.api('db/completion', folder=shared['id'], device=second.device_id).get('completion') == 100
                        and second.api('db/completion', folder=shared['id'], device=mac.id).get('completion') == 100
                        and contents(docs) == contents(home / 'docs'))
            lab.wait_for('resumed sync', converged, timeout=90)
            after = contents(home / 'docs')
            kept = set(after.values())
            for name, data in before.items():
                assert data in kept, f'{name} lost its content: {data!r}'
            assert after['sub/same.txt'] == b'unchanged everywhere'
            assert not [n for n in after if n.startswith('sub/') and 'sync-conflict' in n], 'identical files must not conflict'
            assert after['mac-only.txt'] == b'added on the Mac' and after['umbrel-only.txt'] == b'added on Umbrel'
            assert b'deleted on the Mac while Umbrel was gone' in kept, 'a delete made during the gap may come back, never lose data'
            print('PASS resume keeps every file and both sides\' edits; identical files do not conflict', flush=True)

            (docs / 'later.txt').write_text('synced after reconnecting')
            mac.api('db/scan', 'POST', folder=shared['id'])
            lab.wait_for('sync after reconnecting', lambda: lab.matches(home / 'docs', 'later.txt', b'synced after reconnecting'))
            print('PASS sync continues after reconnecting', flush=True)
        finally:
            for engine in (second, first):
                if engine is not None and engine.running:
                    engine.stop()
            if mac is not None:
                mac.stop()
    print('CLEANED temporary folders, identities and processes', flush=True)


if __name__ == '__main__':
    run()
