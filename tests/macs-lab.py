#!/usr/bin/env python3
"""Two Macs and one Umbrel, each a real disposable engine: sharing, privacy and removal."""
import importlib.util
from pathlib import Path
import tempfile
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('pairing_lab', ROOT / 'tests/pairing-lab.py')
pairing = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pairing)
lab, macs = pairing.lab, pairing.macs


def mac_for(root, name, engine):
    mac = lab.Device(root, name)
    mac.configure(SimpleNamespace(id=engine.device_id, name='Umbrel fixture', sync_port=engine.sync_port))
    for folder in list(mac.config.getroot().findall('folder')):
        mac.config.getroot().remove(folder)
    mac.config.write(mac.home / 'config.xml')
    mac.start()
    return mac


def accept(mac, engine, folder_id, path):
    lab.wait_for(f'{mac.name} offer', lambda: folder_id in mac.api('cluster/pending/folders', device=engine.device_id))
    path.mkdir(exist_ok=True)
    value = mac.api('config/defaults/folder')
    value.update(id=folder_id, label=path.name, path=str(path), markerName='.stfolder', type='sendreceive',
                 paused=False, rescanIntervalS=1, fsWatcherDelayS=1,
                 devices=[{'deviceID': mac.id}, {'deviceID': engine.device_id}])
    mac.api('config/folders', 'POST', value)


def run():
    with tempfile.TemporaryDirectory(prefix='cache-macs-') as temporary:
        root = Path(temporary)
        sources = root / 'Home'
        (sources / 'Documents').mkdir(parents=True)
        (sources / 'Documents/shared.txt').write_text('from Umbrel')
        engine = pairing.IsolatedEngine(root / 'companion', sources)
        studio = laptop = None
        try:
            engine.enable('yes')
            studio = mac_for(root, 'Studio', engine)
            engine.pair_home(studio.id, 'Studio', 'yes')
            laptop = mac_for(root, 'Laptop', engine)
            engine.pair_home(laptop.id, 'Laptop', 'yes')
            assert macs.approved_ids(engine.record) == {studio.id, laptop.id}
            first, second = engine.export(studio.id), engine.export(laptop.id)
            assert first['macDeviceID'] == studio.id and second['macDeviceID'] == laptop.id
            assert first['catalogID'] != second['catalogID'], 'each Mac gets its own private channel'
            config = engine.api('config')
            channel = next(f for f in config['folders'] if f['id'] == first['catalogID'])
            assert {d['deviceID'] for d in channel['devices']} == {engine.device_id, studio.id}
            print('PASS a second Mac is approved without disturbing the first; channels stay private', flush=True)

            documents = next(f['id'] for f in engine.record['folders'] if f['name'] == 'Documents')
            accept(studio, engine, documents, studio.files / 'Documents')
            accept(laptop, engine, documents, laptop.files / 'Documents')
            lab.wait_for('both download', lambda: lab.matches(studio.files / 'Documents', 'shared.txt', b'from Umbrel')
                         and lab.matches(laptop.files / 'Documents', 'shared.txt', b'from Umbrel'))
            (studio.files / 'Documents/from-studio.txt').write_text('made on Studio')
            studio.api('db/scan', 'POST', folder=documents)
            lab.wait_for('edit reaches the other Mac through Umbrel',
                         lambda: lab.matches(laptop.files / 'Documents', 'from-studio.txt', b'made on Studio'), timeout=90)
            print('PASS an edit on one Mac reaches the other through Umbrel', flush=True)

            engine.revoke(studio.id, 'revoke')
            assert macs.approved_ids(engine.record) == {laptop.id}
            assert {d['deviceID'] for d in engine.api('config')['devices']} == {engine.device_id, laptop.id}
            (laptop.files / 'Documents/after-revoke.txt').write_text('still syncing')
            laptop.api('db/scan', 'POST', folder=documents)
            lab.wait_for('remaining Mac keeps syncing', lambda: lab.matches(sources / 'Documents', 'after-revoke.txt', b'still syncing'), timeout=90)
            assert (studio.files / 'Documents/shared.txt').read_text() == 'from Umbrel', 'a removed Mac keeps its copy'
            engine.stop(); engine.restore()
            assert engine.running and macs.approved_ids(engine.record) == {laptop.id}, engine.problem
            print('PASS removing one Mac keeps the other syncing and survives restart; files stay on both', flush=True)
        finally:
            engine.stop()
            for mac in (studio, laptop):
                if mac:
                    mac.stop()
    print('CLEANED temporary folders, identities and processes', flush=True)


if __name__ == '__main__':
    run()
