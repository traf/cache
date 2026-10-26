"""Disposable input-boundary checks. No SSH, Docker, sudo or real app data."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('guard', ROOT / 'scripts/access/guard.py')
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


def archive(entries):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode='w') as output:
        for name, content, kind in entries:
            member = tarfile.TarInfo(name); member.type = kind; member.size = len(content)
            member.linkname = '/etc/sudoers' if kind == tarfile.SYMTYPE else ''
            output.addfile(member, io.BytesIO(content))
    stream.seek(0)
    return stream


class AccessTests(unittest.TestCase):
    def test_receiver_rejects_paths_links_duplicates_and_large_payloads(self):
        for entries in [[('../outside', b'x', tarfile.REGTYPE)], [('/etc/sudoers', b'x', tarfile.REGTYPE)],
                        [('bundle.json', b'', tarfile.SYMTYPE)], [('bundle.json', b'{}', tarfile.REGTYPE)] * 2]:
            with self.subTest(entries=entries), tempfile.TemporaryDirectory() as directory:
                with self.assertRaises(ValueError): guard.receive(archive(entries), Path(directory))
        with tempfile.TemporaryDirectory() as directory, patch.object(guard, 'LIMIT', 3):
            with self.assertRaises(ValueError):
                guard.receive(archive([('bundle.json', b'1234', tarfile.REGTYPE)]), Path(directory))

    def test_uploaded_python_is_data_only(self):
        with tempfile.TemporaryDirectory() as directory:
            guard.receive(archive([('install.py', b'raise RuntimeError("must not execute")', tarfile.REGTYPE)]), Path(directory))
            self.assertTrue((Path(directory) / 'install.py').exists())

    def test_permissions_cannot_change_with_a_new_version(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); bundle = root / 'bundle'; (bundle / 'cache').mkdir(parents=True)
            for name, text in [('umbrel-app.yml', 'id: cache\nversion: "0.1.10"\n'), ('docker-compose.yml', 'user: "1000:1000"\n')]:
                (root / name).write_text(text)
                (bundle / 'cache' / name).write_text(text.replace('0.1.10', '0.1.11'))
            record = {'image': {'file': 'cache-companion-amd64.tar'}, 'registry': guard.REGISTRY,
                      'files': {}, 'update': {'toVersion': '0.1.11'}}
            with patch.object(guard, 'ROOT', root):
                guard.validate(record, bundle)
                (bundle / 'cache/docker-compose.yml').write_text('privileged: true\n')
                with self.assertRaises(ValueError): guard.validate(record, bundle)

    def test_extra_image_index_is_removed_and_wrong_tag_is_rejected(self):
        config = b'{"architecture":"amd64"}'
        manifest = [{'Config': 'config.json', 'Layers': ['layer.tar'], 'RepoTags': ['cache-companion:0.1.11-dev-amd64']}]
        with tempfile.TemporaryDirectory() as directory:
            bundle = Path(directory)
            data = archive([('manifest.json', json.dumps(manifest).encode(), tarfile.REGTYPE),
                            ('config.json', config, tarfile.REGTYPE), ('layer.tar', b'layer', tarfile.REGTYPE),
                            ('index.json', b'other images', tarfile.REGTYPE)])
            (bundle / 'cache-companion-amd64.tar').write_bytes(data.getvalue())
            record = {'image': {'file': 'cache-companion-amd64.tar', 'tag': manifest[0]['RepoTags'][0],
                                'configID': 'sha256:' + hashlib.sha256(config).hexdigest()}}
            guard.isolate_image(record, bundle)
            with tarfile.open(bundle / record['image']['file']) as result:
                self.assertEqual(result.getnames(), ['manifest.json', 'config.json', 'layer.tar'])
            record['image']['file'] = 'cache-companion-amd64.tar'
            record['image']['tag'] = 'cache-companion:0.1.12-dev-amd64'
            with self.assertRaises(ValueError): guard.isolate_image(record, bundle)


if __name__ == '__main__': unittest.main()
