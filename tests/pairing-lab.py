#!/usr/bin/env python3
"""Production companion pairing against a disposable peer; loopback network only.

Only network addresses/options and granted mount paths differ from production.
The receiving side uses Syncthing's REST API, not the native setup UI.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / 'src/umbrel'))
from engine import Engine
import macs
spec = importlib.util.spec_from_file_location('sync_lab', ROOT / 'tests/sync-lab.py')
lab = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lab)


class IsolatedEngine(Engine):
    def __init__(self, root, sources, port=None, sync_port=None):
        super().__init__(data=root, executable=str(lab.ENGINE), source_root=sources, require_mounts=False)
        self.port = port or lab.free_port()
        self.sync_port = sync_port or lab.free_port()

    def _start(self, *, paused=False):
        # Applied before every process launch: no discovery, relays or external listeners.
        file = self.home / 'config.xml'
        tree = ET.parse(file)
        options = tree.getroot().find('options')
        for name in ['globalAnnounceEnabled', 'localAnnounceEnabled', 'relaysEnabled', 'natEnabled', 'crashReportingEnabled']:
            options.find(name).text = 'false'
        for address in list(options.findall('listenAddress')):
            options.remove(address)
        ET.SubElement(options, 'listenAddress').text = f'tcp://127.0.0.1:{self.sync_port}'
        tree.write(file)
        super()._start(paused=paused)


def run():
    provenance = json.loads((ROOT / '.build/engine/provenance.json').read_text())
    assert hashlib.sha256(lab.ENGINE.read_bytes()).hexdigest() == provenance['binarySHA256']
    with tempfile.TemporaryDirectory(prefix='cache-pairing-') as temporary:
        root = Path(temporary)
        sources = root / 'Home'
        sources.mkdir()
        source, movies = sources / 'Documents', sources / 'Movies'
        source.mkdir(); movies.mkdir()
        (source / 'from-umbrel.txt').write_bytes(b'original document')
        (movies / 'stay-remote.txt').write_bytes(b'not selected')
        engine = IsolatedEngine(root / 'companion', sources)
        mac = None
        try:
            engine.enable('yes')
            assert engine.running and not engine.record['folders']
            assert not engine.api('config')['folders']
            mac = lab.Device(root, 'Mac-fixture')
            mac.configure(SimpleNamespace(id=engine.device_id, name='Umbrel fixture', sync_port=engine.sync_port))
            for folder in list(mac.config.getroot().findall('folder')):
                mac.config.getroot().remove(folder)
            mac.config.write(mac.home / 'config.xml')
            mac.start()
            engine.pair_home(mac.id, 'Disposable Mac', 'yes')
            lab.wait_for('companion connection', lambda: mac.api('system/connections')['connections'][engine.device_id]['connected'])
            print('PASS explicit companion identity and full-ID pairing', flush=True)
            holder = {}
            def exported():
                try:
                    holder['offer'] = engine.export(mac.id)
                    return all(folder['bytes'] is not None for folder in holder['offer']['folders'])
                except ValueError:
                    return False
            lab.wait_for('export scanned folder catalog', exported)
            offer = holder['offer']
            assert offer['macDeviceID'] == mac.id and offer['deviceID'] == engine.device_id
            assert {folder['name'] for folder in offer['folders']} == {'Documents', 'Movies'}
            assert all(folder['bytes'] > 0 for folder in offer['folders'])
            assert not mac.api('config/folders')
            selected = next(folder for folder in offer['folders'] if folder['name'] == 'Documents')
            folder_id = selected['id']
            lab.wait_for('pending shared folder', lambda: folder_id in mac.api('cluster/pending/folders', device=engine.device_id))
            pending = mac.api('cluster/pending/folders', device=engine.device_id)[folder_id]
            assert engine.device_id in pending['offeredBy']
            local = mac.files / 'Documents'
            local.mkdir()
            folder = mac.api('config/defaults/folder')
            folder.update(id=folder_id, label='Documents', path=str(local), markerName='.stfolder', type='sendreceive',
                          devices=[{'deviceID': mac.id}, {'deviceID': engine.device_id}],
                          versioning={'type': 'simple', 'params': {'keep': '5'}})
            mac.api('config/folders', 'POST', folder)
            lab.wait_for('selected folder download', lambda: lab.matches(local, 'from-umbrel.txt', b'original document'))
            assert not (mac.files / 'Movies').exists()
            assert [f['id'] for f in mac.api('config/folders')] == [folder_id]
            print('PASS scanned catalog, pending offers and selected-only download; Movies remains remote', flush=True)
            assert list((source / '.stfolder').glob('syncthing-folder-*.txt'))
            assert list((local / '.stfolder').glob('syncthing-folder-*.txt'))
            assert not list(source.glob('.cache-source-*')) and not list(local.glob('.cache-source-*'))
            (source / '.stfolder/local-only').write_text('never transfer')
            archive = sources / 'Archive'
            archive.mkdir()
            (archive / 'remote-only.txt').write_bytes(b'new unselected folder')
            engine.refresh_home()
            archive_id = next(f['id'] for f in engine.record['folders'] if f['name'] == 'Archive')
            lab.wait_for('automatic new folder offer', lambda: archive_id in mac.api('cluster/pending/folders', device=engine.device_id))
            assert [f['id'] for f in mac.api('config/folders')] == [folder_id]
            assert not (mac.files / 'Archive').exists()
            print('PASS new Home folder appears through Syncthing without reapproval or automatic download', flush=True)
            unavailable = sources / 'App-created folder'
            unavailable.mkdir(mode=0o500)
            saved = json.loads(json.dumps(engine.record))
            try:
                assert not os.access(unavailable, os.W_OK), 'Run this lab without root privileges.'
                engine.refresh_home()
                state = engine.status()
                assert state['engine'] == 'running' and 'App-created folder' in state['problem']
                assert engine.record == saved and not (unavailable / '.stfolder').exists()
                (local / 'while-unavailable.txt').write_bytes(b'existing sync still works')
                mac.api('db/scan', 'POST', folder=folder_id)
                lab.wait_for('existing transfer past inaccessible new folder',
                             lambda: lab.matches(source, 'while-unavailable.txt', b'existing sync still works'))
            finally:
                unavailable.chmod(0o700)
            engine.refresh_home()
            assert engine.problem is None and engine.running
            lab.wait_for('native marker after restored fixture permission', lambda: (unavailable / '.stfolder').is_dir())
            assert not (mac.files / unavailable.name).exists()
            assert [f['id'] for f in mac.api('config/folders')] == [folder_id]
            print('PASS inaccessible new Home folder preserves existing transfers; restored access still requires Mac selection', flush=True)
            (local / 'from-mac.txt').write_bytes(b'Mac edit')
            mac.api('db/scan', 'POST', folder=folder_id)
            lab.wait_for('Mac upload', lambda: lab.matches(source, 'from-mac.txt', b'Mac edit'))
            (source / 'from-umbrel.txt').write_bytes(b'Umbrel edit')
            engine.api('db/scan', 'POST', folder=folder_id)
            lab.wait_for('Umbrel edit', lambda: lab.matches(local, 'from-umbrel.txt', b'Umbrel edit'))
            (local / 'from-mac.txt').unlink()
            mac.api('db/scan', 'POST', folder=folder_id)
            lab.wait_for('delete propagation', lambda: not (source / 'from-mac.txt').exists())
            print('PASS create, edit and delete through the production companion configuration', flush=True)
            port, sync_port, identity = engine.port, engine.sync_port, engine.device_id
            engine.stop()
            engine = IsolatedEngine(root / 'companion', sources, port, sync_port)
            engine.restore()
            assert engine.running, engine.problem
            assert engine.device_id == identity and macs.approved_ids(engine.record) == {mac.id}
            lab.wait_for('restored connection', lambda: mac.api('system/connections')['connections'][identity]['connected'])
            print('PASS persisted identity, pairing, folder bindings and restart', flush=True)
            # Deselection pauses the native folder, retaining its index and marker.
            folder = mac.api('config/folders/' + folder_id)
            folder['paused'] = True
            mac.api('config/folders/' + folder_id, 'PUT', folder)
            lab.wait_for('folder paused', lambda: mac.api('config/folders/' + folder_id)['paused'])
            assert (local / 'from-umbrel.txt').exists() and (source / 'from-umbrel.txt').exists()
            assert (local / '.stfolder').is_dir()
            (source / 'while-paused.txt').write_bytes(b'wait for selection')
            engine.api('db/scan', 'POST', folder=folder_id)
            time.sleep(1)
            assert not (local / 'while-paused.txt').exists()
            folder['paused'] = False
            mac.api('config/folders/' + folder_id, 'PUT', folder)
            lab.wait_for('reselected folder resumes', lambda: lab.matches(local, 'while-paused.txt', b'wait for selection'))
            assert (local / '.stfolder').is_dir()
            assert not (local / '.stfolder/local-only').exists()
            print('PASS native markers stay local; deselection pauses and reselection resumes without marker repair', flush=True)
            engine.stop()
            preserved = root / 'preserved-documents'
            source.rename(preserved)
            source.mkdir()
            engine = IsolatedEngine(root / 'companion', sources, port, sync_port)
            engine.restore()
            assert not engine.running and engine.problem
            assert (preserved / 'from-umbrel.txt').read_bytes() == b'Umbrel edit'
            assert (movies / 'stay-remote.txt').read_bytes() == b'not selected'
            print('PASS deselection preserves copies; replacing a grant prevents restart', flush=True)
        finally:
            engine.stop()
            if mac: mac.stop()
    print('CLEANED temporary identities, folders and both engine processes', flush=True)


if __name__ == '__main__':
    run()
