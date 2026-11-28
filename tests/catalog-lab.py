#!/usr/bin/env python3
"""Paired disposable engines exercising production folder coordination."""
import ctypes
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import uuid
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / 'src/umbrel'))
import catalog
spec = importlib.util.spec_from_file_location('pairing_lab', ROOT / 'tests/pairing-lab.py')
pairing = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pairing)
lab = pairing.lab

# The production companion runs Linux. Use macOS's equivalent atomic no-replace
# rename only in the Mac fixture. The container run exercises renameat2 unchanged.
if sys.platform == 'darwin':
    def move(source, destination):
        libc = ctypes.CDLL(None, use_errno=True)
        libc.renamex_np.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        if libc.renamex_np(os.fsencode(source), os.fsencode(destination), 4):
            raise OSError(ctypes.get_errno(), 'Fixture rename refused')
    catalog.move = move


def run():
    provenance = json.loads((ROOT / '.build/engine/provenance.json').read_text())
    assert hashlib.sha256(lab.ENGINE.read_bytes()).hexdigest() == provenance['binarySHA256']
    with tempfile.TemporaryDirectory(prefix='cache-catalog-') as temporary:
        root = Path(temporary)
        sources = root / 'Home'
        sources.mkdir()
        (sources / 'documents').mkdir()
        (sources / 'documents/original.txt').write_text('keep original')
        (sources / 'Movies').mkdir()
        (sources / 'Movies/remote.txt').write_text('keep remote')
        engine = pairing.IsolatedEngine(root / 'companion', sources)
        mac = None
        try:
            engine.enable('yes')
            mac = lab.Device(root, 'Mac')
            mac.configure(SimpleNamespace(id=engine.device_id, name='Umbrel fixture', sync_port=engine.sync_port))
            for folder in list(mac.config.getroot().findall('folder')):
                mac.config.getroot().remove(folder)
            mac.config.write(mac.home / 'config.xml')
            mac.start()
            engine.pair_home(mac.id, 'Fixture Mac', 'yes')
            control_id = catalog.Catalog.for_mac(engine, mac.id).folder_id
            doc_id = next(f['id'] for f in engine.record['folders'] if f['name'] == 'documents')
            control = mac.home / 'catalog'
            control.mkdir()
            (control / '.stignore').write_text('!/mac.json\n!/umbrel.json\n*\n')
            (mac.files / '.cacheignore').write_text((ROOT / 'src/mac/Resources/cacheignore').read_text())

            def accept(folder_id, path):
                path.mkdir(exist_ok=True)
                if path.parent == mac.files:
                    (path / '.stignore').write_text('#include ../.cacheignore\n')
                lab.wait_for('pending folder', lambda: folder_id in mac.api('cluster/pending/folders', device=engine.device_id))
                value = mac.api('config/defaults/folder')
                value.update(id=folder_id, label=path.name, path=str(path), markerName='.stfolder',
                             type='sendreceive', paused=False, rescanIntervalS=3600 if folder_id == control_id else 1, fsWatcherDelayS=1,
                             devices=[{'deviceID': mac.id}, {'deviceID': engine.device_id}],
                             versioning={'type': 'simple', 'params': {'keep': '5'}})
                mac.api('config/folders', 'POST', value)

            def relocate(folder_id, old, name):
                target = old.with_name(name)
                old.rename(target)
                value = mac.api('config/folders/' + folder_id)
                value.update(path=str(target), label=name)
                mac.api('config/folders/' + folder_id, 'PUT', value)
                return target

            def request(folder_id, name, previous=None, remove=False):
                value = {'id': folder_id, 'name': name, 'token': str(uuid.uuid4())}
                if previous is not None:
                    value['previousName'] = previous
                if remove:
                    value['remove'] = True
                catalog_path = control / 'mac.json'
                temporary_path = control / '.next.json'
                temporary_path.write_text(json.dumps({'version': 1, 'deviceID': mac.id, 'requests': [value]}))
                temporary_path.replace(catalog_path)
                return value

            def response(value):
                next_check = 0
                def received():
                    nonlocal next_check
                    if time.monotonic() >= next_check:
                        engine.refresh_folder_requests()
                        next_check = time.monotonic() + 1
                    if not engine.running:
                        raise AssertionError(engine.problem)
                    if not (control / 'umbrel.json').exists():
                        return False
                    return any(r['token'] == value['token'] for r in json.loads((control / 'umbrel.json').read_text())['replies'])
                lab.wait_for('folder acknowledgement', received, timeout=70)
                return next(r for r in json.loads((control / 'umbrel.json').read_text())['replies'] if r['token'] == value['token'])

            accept(control_id, control)
            empty = mac.files / 'empty'
            empty.mkdir()
            empty_id = f"cache-{engine.record['installationID']}-local-{uuid.uuid4().hex}"
            started = time.monotonic()
            assert 'error' not in response(request(empty_id, 'empty'))
            accept(empty_id, empty)
            lab.wait_for('empty folder accepted', lambda: mac.api('db/completion', folder=empty_id,
                         device=engine.device_id).get('remoteState') == 'valid')
            print(f'PASS empty folder setup in {time.monotonic() - started:.1f}s using native watchers, without forced scans', flush=True)
            documents = mac.files / 'documents'
            accept(doc_id, documents)
            lab.wait_for('initial download', lambda: lab.matches(documents, 'original.txt', b'keep original'))
            docs = relocate(doc_id, documents, 'docs')
            value = request(doc_id, 'docs', 'documents')
            assert 'error' not in response(value)
            assert not (sources / 'documents').exists()
            assert (sources / 'docs/original.txt').read_text() == 'keep original'
            (docs / 'after-rename.txt').write_text('rename still syncs')
            mac.api('db/scan', 'POST', folder=doc_id)
            lab.wait_for('transfer after rename', lambda: lab.matches(sources / 'docs', 'after-rename.txt', b'rename still syncs'))
            assert engine.api('config/folders/' + doc_id)['versioning']['params']['keep'] == '5'
            print('PASS local rename, remote rename, unchanged folder ID and working transfers', flush=True)

            code = mac.files / 'code'
            code.mkdir()
            (code / 'readme.txt').write_text('source code')
            for directory in ['node_modules/pkg', '.next/cache', 'nested/node_modules/pkg']:
                generated = code / directory
                generated.mkdir(parents=True)
                for i in range(100):
                    (generated / f'{i}.js').write_text('generated')
            (code / '.git').mkdir()
            (code / '.git/keep').write_text('no Git special handling')
            code_id = f"cache-{engine.record['installationID']}-local-{uuid.uuid4().hex}"
            value = request(code_id, 'code')
            assert 'error' not in response(value)
            assert not (sources / 'code/readme.txt').exists(), 'no files transfer before local configuration'
            accept(code_id, code)
            lab.wait_for('new code folder', lambda: lab.matches(sources / 'code', 'readme.txt', b'source code'))
            lab.wait_for('ordinary hidden file', lambda: (sources / 'code/.git/keep').exists())
            lab.wait_for('code scan idle', lambda: mac.api('db/status', folder=code_id)['state'] == 'idle')
            assert not (sources / 'code/node_modules').exists()
            assert not (sources / 'code/.next').exists()
            assert not (sources / 'code/nested/node_modules').exists()
            assert not (mac.files / 'Movies').exists()
            print('PASS new local folder, 300 generated files excluded, Git unchanged, remote Movies unselected', flush=True)

            collision = request(code_id, 'Movies', 'code')
            assert response(collision).get('error')
            assert (sources / 'Movies/remote.txt').read_text() == 'keep remote'
            assert (sources / 'code/readme.txt').read_text() == 'source code'
            print('PASS collision refuses merging and preserves both folders', flush=True)

            port, sync_port = engine.port, engine.sync_port
            engine.stop()
            code = relocate(code_id, code, 'src')
            value = request(code_id, 'src', 'code')
            engine = pairing.IsolatedEngine(root / 'companion', sources, port, sync_port)
            engine.restore()
            assert engine.running, engine.problem
            assert 'error' not in response(value)
            assert (sources / 'src/readme.txt').read_text() == 'source code'
            print('PASS offline rename and companion restart', flush=True)

            # Persist a real journal after the directory move, then lose the
            # configuration write. Restart must finish that exact operation.
            docs = relocate(doc_id, docs, 'notes')
            value = request(doc_id, 'notes', 'docs')
            channel = catalog.macs.channel_path(engine.data, control_id) / 'mac.json'
            lab.wait_for('rename request arrives', lambda: channel.exists() and
                         json.loads(channel.read_text())['requests'][0]['token'] == value['token'])
            real_api = engine.api
            def interrupted(endpoint, method='GET', body=None, **query):
                if endpoint == 'config' and method == 'PUT':
                    raise OSError('fixture interruption after directory move')
                return real_api(endpoint, method, body, **query)
            engine.api = interrupted
            engine.refresh_home()
            assert not engine.running and engine.record.get('catalogPending')
            assert (sources / 'notes/original.txt').exists()
            engine = pairing.IsolatedEngine(root / 'companion', sources, port, sync_port)
            engine.restore()
            assert engine.running, engine.problem
            assert 'error' not in response(value)
            assert not engine.record.get('catalogPending')
            (docs / 'after-recovery.txt').write_text('still syncing')
            mac.api('db/scan', 'POST', folder=doc_id)
            lab.wait_for('recovered transfer', lambda: lab.matches(sources / 'notes', 'after-recovery.txt', b'still syncing'))
            print('PASS interrupted rename recovers its journal and resumes transfers', flush=True)

            # Moving a folder out of ~/Cache: the Mac stops sharing it, then asks
            # Umbrel to set its copy aside. Every file survives on both sides.
            outside = root / 'moved-out'
            docs.rename(outside)
            mac.api('config/folders/' + doc_id, 'DELETE')
            value = request(doc_id, 'notes', 'notes', remove=True)
            assert 'error' not in response(value)
            [kept] = (sources / '.cache-removed').iterdir()
            for name, content in [('original.txt', 'keep original'), ('after-recovery.txt', 'still syncing')]:
                assert (kept / name).read_text() == content
                assert (outside / name).read_text() == content
            assert not (sources / 'notes').exists()
            assert doc_id not in {f['id'] for f in engine.record['folders']}
            assert doc_id not in {f['id'] for f in engine.export(mac.id)['folders']}
            engine.stop()
            engine = pairing.IsolatedEngine(root / 'companion', sources, port, sync_port)
            engine.restore()
            assert engine.running, engine.problem
            engine.refresh_home()
            assert doc_id not in {f['id'] for f in engine.export(mac.id)['folders']}
            assert len(list((sources / '.cache-removed').iterdir())) == 1
            print('PASS removed folder is set aside whole on Umbrel, kept on the Mac and stays out after restart', flush=True)
        finally:
            engine.stop()
            if mac:
                mac.stop()
    print('CLEANED temporary folders, identities and processes', flush=True)


if __name__ == '__main__':
    run()
