#!/usr/bin/env python3
"""Disposable engines: a mass deletion on a Mac, then Umbrel's one-step restore.

Proves the Mac's engine reports each local deletion (what Cache counts for its notice), that
Umbrel keeps every deleted file, and that restore_deleted brings them back everywhere without
replacing files that still exist. Uses only temporary folders, identities and processes.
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
sys.path.insert(0, str(ROOT / 'src/umbrel'))
import recovery
spec = importlib.util.spec_from_file_location('pairing_lab', ROOT / 'tests/pairing-lab.py')
pairing = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pairing)
lab = pairing.lab
COUNT = 120


def run():
    provenance = json.loads((ROOT / '.build/engine/provenance.json').read_text())
    assert hashlib.sha256(lab.ENGINE.read_bytes()).hexdigest() == provenance['binarySHA256']
    with tempfile.TemporaryDirectory(prefix='cache-restore-') as temporary:
        root = Path(temporary)
        home = root / 'Home'
        (home / 'Photos/album').mkdir(parents=True)
        for number in range(COUNT):
            (home / f'Photos/album/{number}.txt').write_text(f'photo {number}')
        (home / 'Photos/kept.txt').write_text('never deleted')
        umbrel = pairing.IsolatedEngine(root / 'companion', home)
        mac = None
        try:
            umbrel.enable('yes')
            mac = lab.Device(root, 'Mac')
            mac.configure(SimpleNamespace(id=umbrel.device_id, name='Umbrel', sync_port=umbrel.sync_port))
            for folder in list(mac.config.getroot().findall('folder')):
                mac.config.getroot().remove(folder)
            mac.config.write(mac.home / 'config.xml')
            mac.start()
            umbrel.pair_home(mac.id, 'Mac', 'yes')
            [shared] = umbrel.record['folders']
            photos = mac.files / 'Photos'
            photos.mkdir()
            lab.wait_for('folder offer', lambda: shared['id'] in mac.api('cluster/pending/folders', device=umbrel.device_id))
            value = mac.api('config/defaults/folder')
            value.update(id=shared['id'], label='Photos', path=str(photos), markerName='.stfolder', type='sendreceive',
                         paused=False, rescanIntervalS=1, fsWatcherDelayS=1,
                         devices=[{'deviceID': mac.id}, {'deviceID': umbrel.device_id}])
            mac.api('config/folders', 'POST', value)
            lab.wait_for('download', lambda: len(list((photos / 'album').glob('*.txt'))) == COUNT, timeout=90)
            import engine as companion
            assert companion.marker_ids(home / 'Photos') == {shared['id']}, 'Syncthing names the folder ID in its marker'
            cursor = mac.api('events', since=0, timeout=1, events='LocalChangeDetected')
            since = cursor[-1]['id'] if cursor else 0

            for path in (photos / 'album').glob('*.txt'):
                path.unlink()
            mac.api('db/scan', 'POST', folder=shared['id'])
            lab.wait_for('deletions reach Umbrel', lambda: not list((home / 'Photos/album').glob('*.txt')), timeout=90)
            events = mac.api('events', since=since, timeout=1, events='LocalChangeDetected')
            deleted = [e for e in events if e['data'].get('action') == 'deleted' and e['data'].get('folder') == shared['id']]
            assert len(deleted) >= COUNT, len(deleted)
            print(f'PASS the Mac reports {len(deleted)} local deletions with the folder ID', flush=True)

            result = recovery.restore_deleted(umbrel, {'folder': shared['id']})
            assert result == {'restored': COUNT, 'failed': 0}, result
            lab.wait_for('restored on Umbrel', lambda: len(list((home / 'Photos/album').glob('*.txt'))) == COUNT)
            lab.wait_for('restored on the Mac', lambda: len(list((photos / 'album').glob('*.txt'))) == COUNT, timeout=90)
            assert (photos / 'album/7.txt').read_text() == 'photo 7'
            assert (home / 'Photos/kept.txt').read_text() == 'never deleted'
            assert recovery.restore_deleted(umbrel, {'folder': shared['id']}) == {'restored': 0}
            print('PASS one-step restore brings every deleted file back everywhere and replaces nothing', flush=True)
        finally:
            if umbrel.running:
                umbrel.stop()
            if mac is not None:
                mac.stop()
    print('CLEANED temporary folders, identities and processes', flush=True)


if __name__ == '__main__':
    run()
