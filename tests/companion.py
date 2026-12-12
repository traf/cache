"""HTTP boundary and granted-folder tests; no real identities or engine processes."""
import http.client
import importlib.util
import json
import shutil
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / 'src/umbrel'))
import macs
from engine import Engine
spec = importlib.util.spec_from_file_location('companion', ROOT / 'src/umbrel/server.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
OWN_ID = '-'.join(['AAAAAAA'] * 8)
PEER_ID = '-'.join(['BBBBBBB'] * 8)


class CompanionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='cache-http-')
        self.engine = Engine(data=Path(self.temporary.name), grants={}, require_mounts=False)
        self.engine.enable = Mock()
        self.engine.pair = Mock()
        self.engine.export = Mock(return_value={'macDeviceID': PEER_ID, 'folders': []})
        self.server = module.CompanionServer(('127.0.0.1', 0), engine=self.engine,
                                             trusted_proxy='127.0.0.1')
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f'http://127.0.0.1:{self.server.server_port}'
        self.origin = 'https://umbrel.local:3453'
        self.http = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temporary.cleanup()

    def request(self, path, body=None, csrf=None, extra=None, secure=True):
        headers = {'Host': 'umbrel.local:3453', 'X-Forwarded-Host': 'umbrel.local:3453'}
        if secure:
            headers['X-Forwarded-Proto'] = 'https'
        headers.update(extra or {})
        if body is not None:
            headers['Content-Type'] = 'application/json'
            headers.setdefault('Origin', self.origin)
        if csrf is not None:
            headers['X-Cache-CSRF'] = csrf
        payload = json.dumps(body).encode() if body is not None else None
        return self.http.open(urllib.request.Request(self.url + path, data=payload, headers=headers), timeout=3)

    def denied(self, status, *args, **kwargs):
        with self.assertRaises(urllib.error.HTTPError) as context:
            self.request(*args, **kwargs)
        self.assertEqual(context.exception.code, status)
        context.exception.close()

    def test_gateway_session_needs_no_second_login(self):
        with self.request('/') as response:
            self.assertEqual(response.status, 200)
            self.assertIsNone(response.headers.get('WWW-Authenticate'))
        self.server.trusted_proxy = module.ipaddress.ip_address('192.0.2.1')
        self.denied(403, '/api/status')

    def test_status_is_unconfigured_and_contains_no_private_key(self):
        self.engine.key = 'never-expose-this-private-key'
        with self.request('/api/status') as response:
            body = response.read()
            self.assertEqual(response.headers['Cache-Control'], 'no-store')
            self.assertNotIn(self.engine.key.encode(), body)
            self.assertEqual(json.loads(body)['engine'], 'notStarted')
            self.assertEqual(set(json.loads(body)), {'engine', 'deviceID', 'macs', 'problem', 'csrf'})

    def test_no_engine_proxy_or_path_traversal(self):
        for route in ['/rest/system/status', '/../server.py', '/api/connect']:
            self.denied(404, route)

    def test_mutations_require_csrf_and_same_origin(self):
        self.denied(403, '/api/connect', body={'consent': 'yes', 'deviceID': PEER_ID, 'name': 'My Mac'})
        self.denied(403, '/api/connect', body={'consent': 'yes', 'deviceID': PEER_ID, 'name': 'My Mac'}, csrf=self.server.csrf,
                    extra={'Origin': 'https://untrusted.example'})
        self.denied(403, '/api/connect', body={'consent': 'yes', 'deviceID': PEER_ID, 'name': 'My Mac'}, csrf=self.server.csrf,
                    extra={'Sec-Fetch-Site': 'cross-site'})
        self.engine.enable.assert_not_called()
        with self.request('/api/connect', body={'consent': 'yes', 'deviceID': PEER_ID, 'name': 'My Mac'}, csrf=self.server.csrf,
                          extra={'Origin': self.origin}) as response:
            self.assertEqual(response.status, 200)
        self.engine.enable.assert_called_once_with('yes', None)

    def test_rejects_malformed_pairing_before_engine_access(self):
        self.denied(400, '/api/connect', body={'folders': '/Home'}, csrf=self.server.csrf)
        self.denied(400, '/api/connect', body=['not a request'], csrf=self.server.csrf)
        self.engine.pair.assert_not_called()

    def test_revoke_requires_same_origin_csrf_and_exact_current_peer(self):
        self.engine.revoke = Mock(return_value={'revoked': True})
        body = {'deviceID': PEER_ID, 'consent': 'revoke'}
        self.denied(403, '/api/revoke', body=body)
        self.denied(403, '/api/revoke', body=body, csrf=self.server.csrf, extra={'Origin': 'https://untrusted.example'})
        self.denied(400, '/api/revoke', body={**body, 'path': '/untrusted'}, csrf=self.server.csrf)
        self.engine.revoke.assert_not_called()
        with self.request('/api/revoke', body=body, csrf=self.server.csrf) as response:
            self.assertEqual(json.load(response), {'revoked': True})
        self.engine.revoke.assert_called_once_with(PEER_ID, 'revoke')

    def test_stale_revocation_cannot_disconnect_a_different_peer(self):
        self.engine.record = {'peers': [{'deviceID': OWN_ID, 'name': 'Other Mac'}]}
        self.denied(400, '/api/revoke', body={'deviceID': PEER_ID, 'consent': 'revoke'}, csrf=self.server.csrf)
        self.assertEqual(self.engine.record['peers'][0]['deviceID'], OWN_ID)

    def test_old_handoff_endpoint_is_removed(self):
        self.denied(404, '/api/handoff', body={'deviceID': PEER_ID}, csrf=self.server.csrf)
        self.engine.export.assert_not_called()

    def test_approval_returns_offer_without_a_second_endpoint(self):
        with self.request('/api/connect', body={'consent': 'yes', 'deviceID': PEER_ID, 'name': 'My Mac'}, csrf=self.server.csrf) as response:
            value = json.load(response)
            self.assertEqual(set(value), {'offer'})
            self.assertEqual(value['offer']['macDeviceID'], PEER_ID)
        self.engine.pair.assert_called_once_with(PEER_ID, 'My Mac', {}, 'yes', home_catalog=True)
        self.engine.export.assert_called_once_with(PEER_ID)

    def test_failed_approval_never_exports_an_offer(self):
        self.engine.pair.side_effect = ValueError('Already paired with another Mac')
        self.denied(400, '/api/connect', body={'consent': 'yes', 'deviceID': OWN_ID, 'name': 'Other Mac'}, csrf=self.server.csrf)
        self.engine.export.assert_not_called()

    def test_invalid_identity_and_consent_never_create_an_engine(self):
        valid = {'consent': 'yes', 'deviceID': PEER_ID, 'name': 'My Mac'}
        for changes in [{'deviceID': ''}, {'deviceID': PEER_ID + '\n'}, {'name': '../Mac'}, {'name': 42}, {'consent': 'no'}, {'folders': {}}]:
            self.denied(400, '/api/connect', body={**valid, **changes}, csrf=self.server.csrf)
        self.engine.enable.assert_not_called()
        self.engine.pair.assert_not_called()
        self.engine.export.assert_not_called()

    def test_missing_gateway_scheme_cannot_read_or_mutate(self):
        for route in ['/', '/api/status', '/style.css', '/app.js']:
            self.denied(400, route, secure=False)
        self.denied(400, '/api/connect', body={'consent': 'yes', 'deviceID': PEER_ID, 'name': 'My Mac'},
                    csrf=self.server.csrf, secure=False)
        self.engine.enable.assert_not_called()
        self.engine.pair.assert_not_called()

    def test_umbrel_default_http_serves_and_approves_with_a_matching_origin(self):
        # umbrelOS serves apps over plain HTTP by default; the page must work there.
        http_request = {'X-Forwarded-Proto': 'http', 'Origin': 'http://umbrel.local:3453'}
        with self.request('/', secure=False, extra={'X-Forwarded-Proto': 'http'}) as response:
            self.assertEqual(response.status, 200)
        with self.request('/api/status', secure=False, extra={'X-Forwarded-Proto': 'http'}) as response:
            csrf = json.loads(response.read())['csrf']
        with self.request('/api/connect', body={'consent': 'yes', 'deviceID': PEER_ID, 'name': 'My Mac'},
                          csrf=csrf, secure=False, extra=http_request) as response:
            self.assertEqual(response.status, 200)

    def test_spoofed_forwarding_headers_from_another_peer_are_rejected(self):
        self.server.trusted_proxy = module.ipaddress.ip_address('192.0.2.1')
        self.denied(403, '/api/status')
        self.denied(403, '/api/connect', body={'consent': 'yes', 'deviceID': PEER_ID, 'name': 'My Mac'}, csrf=self.server.csrf)
        self.engine.enable.assert_not_called()

    def test_unconfigured_proxy_and_subnet_trust_fail_closed(self):
        self.server.trusted_proxy = None
        self.denied(403, '/api/status')
        with self.assertRaises(ValueError):
            module.CompanionServer(('127.0.0.1', 0), trusted_proxy='192.0.2.0/24')

    def test_ambiguous_forwarding_headers_and_unsafe_hosts_are_rejected(self):
        for headers in [
            {'X-Forwarded-Proto': 'https,http'}, {'X-Forwarded-Proto': 'http,https'},
            {'X-Forwarded-Host': 'other.example:3453'}, {'Host': 'evil.example/path:3453'},
            {'Host': 'umbrel.local@evil.example:3453', 'X-Forwarded-Host': 'umbrel.local@evil.example:3453'},
            {'Host': 'umbrel.local:bad', 'X-Forwarded-Host': 'umbrel.local:bad'},
        ]:
            self.denied(400, '/api/status', extra=headers)
        connection = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
        try:
            connection.putrequest('GET', '/api/status', skip_host=True)
            for name, value in [('Host', 'umbrel.local:3453'), ('X-Forwarded-Host', 'umbrel.local:3453'),
                                ('X-Forwarded-Proto', 'https'), ('X-Forwarded-Proto', 'http')]:
                connection.putheader(name, value)
            connection.endheaders()
            response = connection.getresponse()
            self.assertEqual(response.status, 400)
            self.assertIsNone(response.getheader('WWW-Authenticate'))
            response.read()
        finally:
            connection.close()

    def test_origin_must_match_the_gateway_scheme(self):
        body = {'consent': 'yes', 'deviceID': PEER_ID, 'name': 'My Mac'}
        self.denied(403, '/api/connect', body=body, csrf=self.server.csrf, extra={'Origin': 'http://umbrel.local:3453'})
        self.denied(403, '/api/connect', body=body, csrf=self.server.csrf, secure=False,
                    extra={'X-Forwarded-Proto': 'http', 'Origin': 'https://umbrel.local:3453'})
        self.engine.enable.assert_not_called()

    def test_loopback_health_does_not_require_https_or_start_engine(self):
        with self.request('/healthz', secure=False) as response:
            self.assertEqual(json.load(response), {'ready': True})
        self.engine.enable.assert_not_called()


class Child:
    def __init__(self): self.active = True
    def poll(self): return None if self.active else 0
    def terminate(self): self.active = False
    def wait(self, timeout): return 0


class GrantTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='cache-grants-')
        self.root = Path(self.temporary.name)
        self.source = self.root / 'source'
        self.source.mkdir()
        (self.source / 'keep.txt').write_text('must survive')
        self.data = self.root / 'data'
        self.data.mkdir()
        self.engine = Engine(data=self.data, grants={'1': self.source}, require_mounts=False)
        self.engine.child = Child()
        self.engine.device_id = OWN_ID
        self.engine.record = {'version': 1, 'deviceID': OWN_ID, 'installationID': '64a782d5-9531-43d7-a1ae-5337fdc164e2',
                              'peers': [], 'folders': []}
        self.written = None
        self.engine.api = self.api

    def tearDown(self):
        self.engine.stop()
        self.temporary.cleanup()

    def api(self, endpoint, method='GET', body=None, **query):
        if method == 'PUT':
            # Model Syncthing creating its native marker for newly configured roots.
            previous = {f['id'] for f in self.written['folders']} if self.written else set()
            for folder in body['folders']:
                if folder['id'] not in previous and folder['markerName'] == '.stfolder':
                    # Like Syncthing: the marker names its folder ID.
                    (Path(folder['path']) / '.stfolder').mkdir()
                    (Path(folder['path']) / '.stfolder/syncthing-folder-abc123.txt').write_text(
                        f"# This directory is a Syncthing folder marker.\n\nfolderID: {folder['id']}\n")
            self.written = body
            return None
        if endpoint == 'config':
            return json.loads(json.dumps(self.written)) if self.written else {'devices': [{'deviceID': OWN_ID}], 'folders': []}
        if endpoint.startswith('config/defaults/'):
            return {}
        raise AssertionError(endpoint)

    def pair(self, selection=None, consent='yes'):
        self.engine.pair(PEER_ID, 'Test Mac', selection if selection is not None else {'1': 'Documents'}, consent)

    def test_only_granted_sources_can_be_shared(self):
        for selection in [{'2': 'Movies'}, {'/Home': 'Home'}]:
            with self.assertRaises(ValueError): self.pair(selection)
        self.assertIsNone(self.written)
        self.pair()
        self.assertEqual([f['path'] for f in self.written['folders']], [str(self.source)])
        self.assertFalse(self.written['devices'][1]['autoAcceptFolders'])
        self.assertEqual((self.source / 'keep.txt').read_text(), 'must survive')

    def test_pairing_without_sources_then_adding_preserves_peer(self):
        self.pair({})
        self.assertEqual(self.written['folders'], [])
        self.assertEqual(self.engine.record['peers'][0]['deviceID'], PEER_ID)
        self.pair({'1': 'Documents'})
        self.assertEqual(len(self.engine.record['folders']), 1)
        self.pair({})
        self.assertEqual(len(self.engine.record['folders']), 1)
        with self.assertRaises(ValueError): self.pair({'1': 'Renamed'})
        self.assertEqual((self.source / 'keep.txt').read_text(), 'must survive')

    def test_native_markers_are_created_by_the_engine(self):
        self.pair()
        self.assertEqual(self.written['folders'][0]['markerName'], '.stfolder')
        self.assertTrue((self.source / '.stfolder').is_dir())
        self.assertFalse(list(self.source.glob('.cache-source-*')))
        self.engine._check_grants()
        shutil.rmtree(self.source / '.stfolder')
        with self.assertRaises(ValueError): self.engine._check_grants()
        self.assertFalse((self.source / '.stfolder').exists())

    def test_unwritable_grant_is_rejected_before_configuration_changes(self):
        with patch('engine.os.access', return_value=False):
            with self.assertRaisesRegex(ValueError, 'read and write access'):
                self.pair()
        self.assertIsNone(self.written)
        self.assertEqual(self.engine.record['peers'], [])
        self.assertEqual(self.engine.record['folders'], [])
        self.assertFalse((self.source / '.stfolder').exists())
        self.assertEqual((self.source / 'keep.txt').read_text(), 'must survive')

    def test_lost_folder_permissions_report_reason_and_stop(self):
        self.pair()
        previous = json.loads(json.dumps(self.written))
        with patch('engine.os.access', return_value=False):
            status = self.engine.status()
        self.assertEqual(status['engine'], 'stopped')
        self.assertIn('read and write access', status['problem'])
        self.assertFalse(self.engine.running)
        self.assertEqual(self.written, previous)
        self.assertTrue((self.source / '.stfolder').is_dir())
        self.assertEqual((self.source / 'keep.txt').read_text(), 'must survive')

    def test_missing_marker_names_folder_without_recreating_marker(self):
        self.pair()
        shutil.rmtree(self.source / '.stfolder')
        status = self.engine.status()
        self.assertEqual(status['engine'], 'stopped')
        self.assertIn('Documents', status['problem'])
        self.assertIn('marker', status['problem'])
        self.assertFalse((self.source / '.stfolder').exists())

    def test_restore_keeps_folder_permission_error_without_starting_engine(self):
        self.pair()
        self.engine.stop()
        self.engine._read_identity = Mock()
        self.engine._start = Mock()
        with patch('engine.os.access', return_value=False):
            self.engine.restore()
        self.assertIn('read and write access', self.engine.problem)
        self.engine._start.assert_not_called()
        self.assertFalse(self.engine.running)
        self.assertTrue((self.source / '.stfolder').is_dir())

    def test_legacy_markers_stay_unchanged(self):
        self.pair()
        folder_id = self.written['folders'][0]['id']
        legacy = '.cache-source-' + folder_id
        shutil.rmtree(self.source / '.stfolder')
        (self.source / legacy).write_text(folder_id)
        self.written['folders'][0]['markerName'] = legacy
        del self.engine.record['folders'][0]['marker']
        self.pair()
        self.engine._check_grants()
        self.assertEqual(self.written['folders'][0]['markerName'], legacy)
        self.assertEqual((self.source / legacy).read_text(), folder_id)
        self.assertFalse((self.source / '.stfolder').exists())

    def test_consent_is_required(self):
        with self.assertRaises(ValueError): self.pair(consent=None)
        self.assertIsNone(self.written)

    def test_symlink_and_overlapping_grants_are_rejected(self):
        alias = self.root / 'alias'
        alias.symlink_to(self.source, target_is_directory=True)
        self.engine.grants['2'] = alias
        with self.assertRaises(ValueError): self.pair({'2': 'Alias'})
        nested = self.source / 'nested'
        nested.mkdir()
        self.engine.grants['2'] = nested
        with self.assertRaises(ValueError): self.pair({'1': 'Parent', '2': 'Child'})
        self.assertIsNone(self.written)

    def test_unsafe_and_equivalent_names_are_rejected(self):
        for name in ['../escape', '.hidden', 'a/b', 'a:b', ' padded', 'line\nbreak']:
            with self.assertRaises(ValueError): self.pair({'1': name})
        second = self.root / 'second'
        second.mkdir()
        self.engine.grants['2'] = second
        for names in [('Photos', 'photos'), ('Café', 'Cafe\u0301')]:
            with self.assertRaises(ValueError): self.pair(dict(zip(['1', '2'], names)))
        self.assertIsNone(self.written)

    def test_replaced_grant_fails_binding_check(self):
        self.pair()
        self.engine._check_grants()
        other = self.root / 'replacement'
        other.mkdir()
        self.engine.grants['1'] = other
        with self.assertRaises((ValueError, FileNotFoundError)): self.engine._check_grants()
        self.assertEqual((self.source / 'keep.txt').read_text(), 'must survive')

    def test_uncertain_write_stops_engine_and_preserves_sources(self):
        def fail(endpoint, method='GET', body=None, **query):
            if method == 'PUT': raise TimeoutError('outcome unknown')
            return self.api(endpoint, method, body, **query)
        self.engine.api = fail
        with self.assertRaises(ValueError): self.pair()
        self.assertFalse(self.engine.running)
        self.assertEqual((self.source / 'keep.txt').read_text(), 'must survive')


class HomeCatalogTests(unittest.TestCase):
    api = GrantTests.api
    tearDown = GrantTests.tearDown
    def setUp(self):
        GrantTests.setUp(self)
        self.engine.grants = None
        self.engine.source_root = self.source
        for name in ['Documents', 'Photos', 'Videos', 'Downloads', 'Music', 'Projects']:
            (self.source / name).mkdir()

    # These cases exercise the new Home catalog; legacy per-grant cases remain above.
    def test_home_catalog_uses_real_names_and_stable_ids(self):
        before = self.engine.mounted()
        self.assertEqual(len(before), 6)
        self.engine.pair_home(PEER_ID, 'Test Mac', 'yes')
        self.assertEqual({f['name'] for f in self.engine.record['folders']},
                         {'Documents', 'Photos', 'Videos', 'Downloads', 'Music', 'Projects'})
        [channel] = self.engine.record['catalogs']  # This Mac's own private request channel.
        self.assertEqual({f['path'] for f in self.written['folders']}, {str(v['path']) for v in before.values()} | {str(macs.channel_path(self.engine.data, channel))})
        (self.source / 'Archive').mkdir()
        after = self.engine.mounted()
        self.assertTrue(set(before).issubset(after))
        self.engine.pair_home(PEER_ID, 'Test Mac', 'yes')
        self.assertEqual(len(self.engine.record['folders']), 7)
        self.engine._check_grants()
        self.assertFalse(self.written['devices'][1]['autoAcceptFolders'])

    def shared(self, name):
        return next(f for f in self.engine.record['folders'] if f['name'] == name)

    def test_rename_in_umbrel_files_is_followed_with_the_same_id(self):
        self.engine.pair_home(PEER_ID, 'Test Mac', 'yes')
        before = self.shared('Documents')['id']
        (self.source / 'Documents' / 'keep.txt').write_text('keep')
        (self.source / 'Documents').rename(self.source / 'Docs')
        self.engine._check_grants()  # A renamed folder stops only itself.
        self.assertEqual(self.engine.folder_problems, ['Documents'])
        self.engine._follow_home_changes()
        self.assertEqual(self.shared('Docs')['id'], before)
        value = next(f for f in self.written['folders'] if f['id'] == before)
        self.assertEqual((value['path'], value['label']), (str(self.source / 'Docs'), 'Docs'))
        self.assertEqual((self.source / 'Docs' / 'keep.txt').read_text(), 'keep')
        self.engine._check_grants()
        self.assertEqual(self.engine.folder_problems, [])

    def test_removal_in_umbrel_files_is_confirmed_before_stopping_sharing(self):
        self.engine.pair_home(PEER_ID, 'Test Mac', 'yes')
        gone = self.shared('Music')['id']
        shutil.rmtree(self.source / 'Music')
        clock = [1000.0]
        with patch('engine.time.monotonic', lambda: clock[0]):
            self.engine._follow_home_changes()
            self.assertIn(gone, {f['id'] for f in self.engine.record['folders']}, 'a moment of absence is not a removal')
            clock[0] += 61
            self.engine._follow_home_changes()
        self.assertNotIn(gone, {f['id'] for f in self.engine.record['folders']})
        self.assertNotIn(gone, {f['id'] for f in self.written['folders']})
        self.assertEqual(self.engine.record['removedFolders'], [gone])
        self.assertEqual(len(self.engine.record['folders']), 5)

    def test_removal_is_never_inferred_while_a_marked_folder_is_unaccounted_for(self):
        self.engine.pair_home(PEER_ID, 'Test Mac', 'yes')
        shutil.rmtree(self.source / 'Music')
        (self.source / 'Copied elsewhere' / '.stfolder').mkdir(parents=True)  # Unreadable: nothing is decided.
        clock = [1000.0]
        with patch('engine.time.monotonic', lambda: clock[0]):
            self.engine._follow_home_changes()
            clock[0] += 3600
            self.engine._follow_home_changes()
        self.assertIn('Music', {f['name'] for f in self.engine.record['folders']})
        self.assertNotIn('removedFolders', self.engine.record)

    def test_a_new_folder_carrying_another_folders_marker_is_never_mistaken_for_it(self):
        self.engine.pair_home(PEER_ID, 'Test Mac', 'yes')
        music, photos = self.shared('Music')['id'], self.shared('Photos')['id']
        shutil.rmtree(self.source / 'Music')
        # Linux may hand the deleted folder's inode to this copy; only the marker's folder ID counts.
        shutil.copytree(self.source / 'Photos', self.source / 'Photos copy')
        clock = [1000.0]
        with patch('engine.time.monotonic', lambda: clock[0]):
            self.engine._follow_home_changes()
            clock[0] += 61
            self.engine._follow_home_changes()
        self.assertEqual(self.engine.record['removedFolders'], [music])
        self.assertEqual(self.shared('Photos')['id'], photos)
        self.assertNotIn('Photos copy', {f['name'] for f in self.engine.record['folders']})

    def test_a_folder_renamed_to_an_unsupported_name_is_kept(self):
        self.engine.pair_home(PEER_ID, 'Test Mac', 'yes')
        (self.source / 'Music').rename(self.source / 'Mu:sic')
        clock = [1000.0]
        with patch('engine.time.monotonic', lambda: clock[0]):
            self.engine._follow_home_changes()
            clock[0] += 3600
            self.engine._follow_home_changes()
        self.assertIn('Music', {f['name'] for f in self.engine.record['folders']})
        self.assertNotIn('removedFolders', self.engine.record)

    def test_unsupported_home_name_is_skipped_without_stopping_sync(self):
        self.engine.pair_home(PEER_ID, 'Test Mac', 'yes')
        (self.source / 'a:b').mkdir()
        self.assertEqual(len(self.engine.mounted()), 6)
        self.assertEqual(self.engine.unsupported, ['a:b'])
        self.engine.refresh_home()
        self.assertTrue(self.engine.running)
        self.assertIn('a:b', self.engine.status()['problem'])

    def test_hidden_files_and_symlinks_are_not_catalog_entries(self):
        (self.source / '.private').mkdir()
        (self.source / 'Outside').symlink_to(self.root, target_is_directory=True)
        (self.source / 'File.txt').write_text('not a folder')
        self.assertEqual(len(self.engine.mounted()), 6)
        self.assertEqual(list((self.source / 'Documents').iterdir()), [])
        self.assertIsNone(self.written, 'listing alone must not start sharing or create markers')

    def test_handoff_does_not_wait_for_hashing_all_home_folders(self):
        self.engine.pair_home(PEER_ID, 'Test Mac', 'yes')
        self.engine.api = Mock(return_value={'state': 'scanning', 'globalBytes': 12})
        offer = self.engine.export(PEER_ID)
        self.assertEqual(len(offer['folders']), 6)
        self.assertTrue(all(folder['bytes'] is None for folder in offer['folders']))
        self.engine.api = Mock(return_value={'state': 'idle', 'globalBytes': 123})
        self.assertTrue(all(folder['bytes'] == 123 for folder in self.engine.export(PEER_ID)['folders']))

    def test_browser_status_does_not_duplicate_sync_monitoring(self):
        self.engine.pair_home(PEER_ID, 'Test Mac', 'yes')
        self.engine.api = Mock(side_effect=TimeoutError('Index is busy'))
        self.assertEqual(self.engine.status()['engine'], 'running')
        self.assertTrue(self.engine.running)
        self.engine.api.assert_not_called()

    def test_missing_or_symlink_home_is_rejected(self):
        self.engine.source_root = self.root / 'missing'
        with self.assertRaises(ValueError): self.engine.mounted()
        alias = self.root / 'alias'
        alias.symlink_to(self.source, target_is_directory=True)
        self.engine.source_root = alias
        with self.assertRaises(ValueError): self.engine.mounted()

    def test_home_approval_requires_consent_and_unambiguous_names(self):
        with self.assertRaises(ValueError): self.engine.pair_home(PEER_ID, 'Test Mac', None)
        self.assertIsNone(self.written)
        sources = self.engine.mounted()
        sources['collision'] = {'path': self.source / 'photos', 'mount': (0, self.source / 'photos')}
        self.engine.mounted = Mock(return_value=sources)
        # Both names are writable, so only the case-insensitive clash can refuse them.
        with patch('engine.os.access', return_value=True):
            with self.assertRaises(ValueError): self.engine.pair_home(PEER_ID, 'Test Mac', 'yes')
        self.assertIsNone(self.written)

    def test_replaced_home_subfolder_stops_sharing(self):
        self.engine.pair_home(PEER_ID, 'Test Mac', 'yes')
        (self.source / 'Documents').rename(self.source / 'OldDocuments')
        (self.source / 'Documents').mkdir()
        with self.assertRaises((ValueError, FileNotFoundError)): self.engine._check_grants()

    def test_automatic_catalog_requires_home_approval(self):
        self.engine.refresh_home()
        self.assertIsNone(self.written)
        self.engine.pair(PEER_ID, 'Test Mac', {}, 'yes')
        self.engine.refresh_home()
        self.assertEqual(self.engine.record['folders'], [], 'legacy empty approvals must not expand access')

    def test_new_home_folder_is_offered_without_resetting_existing_configuration(self):
        self.engine.pair_home(PEER_ID, 'Test Mac', 'yes')
        self.written['folders'][0]['paused'] = True
        self.written['folders'][0]['versioning']['params']['keep'] = '10'
        self.written['devices'][1]['paused'] = True
        previous = json.loads(json.dumps(self.written))
        (self.source / 'Archive').mkdir()
        self.engine.refresh_home()
        self.assertEqual(len(self.engine.record['folders']), 7)
        self.assertEqual(self.written['devices'], previous['devices'])
        for folder in previous['folders']:
            self.assertIn(folder, self.written['folders'])
        self.assertFalse(self.written['devices'][1]['autoAcceptFolders'])
        self.assertEqual((self.source / 'keep.txt').read_text(), 'must survive')
        api = self.engine.api
        self.engine.api = Mock(side_effect=api)
        self.engine.refresh_home()
        self.assertTrue(all(len(call.args) == 1 for call in self.engine.api.call_args_list), 'unchanged catalog must only read configuration')
        self.assertEqual(self.written['devices'], previous['devices'])

    def test_an_unwritable_home_folder_never_blocks_approving_a_mac(self):
        downloads = next(p for p in self.source.iterdir() if p.name == 'Downloads')
        with patch('engine.os.access', side_effect=lambda path, mode: path != downloads):
            self.engine.pair_home(PEER_ID, 'Test Mac', 'yes')
        self.assertEqual(self.engine.record['peers'][0]['deviceID'], PEER_ID)
        self.assertNotIn('Downloads', {f['name'] for f in self.engine.record['folders']})
        self.assertEqual(len(self.engine.record['folders']), 5)
        self.assertFalse((downloads / '.stfolder').exists())

    def test_unwritable_new_home_folder_does_not_stop_existing_sync(self):
        self.engine.pair_home(PEER_ID, 'Test Mac', 'yes')
        previous = json.loads(json.dumps(self.written))
        saved = json.loads((self.engine.data / 'session.json').read_text())
        incoming = self.source / 'Read-only folder'
        incoming.mkdir()
        with patch('engine.os.access', side_effect=lambda path, mode: path != incoming):
            self.engine.refresh_home()
            state = self.engine.status()
        self.assertTrue(self.engine.running)
        self.assertEqual(state['engine'], 'running')
        self.assertIn('Read-only folder', state['problem'])
        self.assertEqual(self.written, previous)
        self.assertEqual(self.engine.record, saved)
        self.assertEqual(json.loads((self.engine.data / 'session.json').read_text()), saved)
        self.assertFalse((incoming / '.stfolder').exists())
        self.engine.refresh_home()
        self.assertIsNone(self.engine.problem)
        self.assertEqual(len(self.engine.record['folders']), 7)
        self.assertTrue((incoming / '.stfolder').is_dir())

    def test_previous_home_approvals_refresh_but_new_identity_does_not(self):
        self.engine.pair_home(PEER_ID, 'Test Mac', 'yes')
        del self.engine.record['homeCatalog']
        (self.source / 'Archive').mkdir()
        self.engine.refresh_home()
        self.assertEqual(len(self.engine.record['folders']), 7)
        self.assertEqual(self.engine.record['peers'][0]['deviceID'], PEER_ID)

    def test_empty_home_approval_discovers_first_folder(self):
        for path in self.source.iterdir():
            if path.is_dir(): path.rmdir()
        self.engine.pair_home(PEER_ID, 'Test Mac', 'yes')
        (self.source / 'First').mkdir()
        self.engine.refresh_home()
        self.assertEqual([f['name'] for f in self.engine.record['folders']], ['First'])

    def test_automatic_catalog_failure_preserves_existing_mappings(self):
        self.engine.pair_home(PEER_ID, 'Test Mac', 'yes')
        previous = json.loads(json.dumps(self.written))
        mounted = self.engine.mounted
        sources = mounted()
        sources['collision'] = {'path': self.source / 'photos', 'mount': (0, self.source / 'photos')}
        self.engine.mounted = Mock(return_value=sources)
        self.engine.refresh_home()
        self.assertIsNotNone(self.engine.problem)
        self.assertEqual(self.written, previous)
        self.assertTrue(self.engine.running, 'invalid new names must not stop existing sync')
        self.engine.mounted = mounted
        self.engine.refresh_home()
        self.assertIsNone(self.engine.problem)

    def test_automatic_catalog_uncertain_write_stops_and_preserves_sources(self):
        self.engine.pair_home(PEER_ID, 'Test Mac', 'yes')
        (self.source / 'Archive').mkdir()
        def fail(endpoint, method='GET', body=None, **query):
            if method == 'PUT': raise TimeoutError('outcome unknown')
            return self.api(endpoint, method, body, **query)
        self.engine.api = fail
        self.engine.refresh_home()
        self.assertFalse(self.engine.running)
        self.assertEqual((self.source / 'keep.txt').read_text(), 'must survive')



if __name__ == '__main__':
    unittest.main()
