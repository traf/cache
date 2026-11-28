#!/usr/bin/python3 -I
"""Run only prepared Cache updates through administrator-owned delivery code."""
import fcntl
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tarfile
import tempfile

ROOT = Path('/home/cache-update')
REGISTRY = 'registry:3@sha256:ddf754342cfc8acc51a56d5d0ab6af06826461864460636d8bd5c546dab2a7b8'
FILES = {'bundle.json', 'cache-companion-amd64.tar', 'cache/umbrel-app.yml', 'cache/docker-compose.yml',
         'cache/data/.gitkeep', 'install.py', 'update.py', 'baseline/umbrel-app.yml', 'baseline/docker-compose.yml'}
LIMIT = 2 * 1024 ** 3


def receive(stream, destination):
    seen, total = set(), 0
    with tarfile.open(fileobj=stream, mode='r|') as archive:
        for member in archive:
            if member.name not in FILES or member.name in seen or not member.isfile() or member.size < 0:
                raise ValueError('Unexpected, duplicate or linked update file')
            seen.add(member.name)
            total += member.size
            maximum = LIMIT if member.name.endswith('.tar') else 1024 * 1024
            if member.size > maximum or total > LIMIT:
                raise ValueError('Update bundle is too large')
            target = destination / member.name
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with archive.extractfile(member) as source, target.open('xb') as output:
                shutil.copyfileobj(source, output)


def validate(record, bundle):
    if record['image']['file'] != 'cache-companion-amd64.tar' or record['registry'] != REGISTRY:
        raise ValueError('Update must use the approved image layout and registry')
    if not set(record['files']).issubset(FILES - {'bundle.json'}):
        raise ValueError('Unexpected bundle paths')
    version = record['update']['toVersion']
    if not re.fullmatch(r'[0-9]+\.[0-9]+(\.[0-9]+)?', version):
        raise ValueError('Invalid version')
    for name in ('umbrel-app.yml', 'docker-compose.yml'):
        expected = (ROOT / name).read_text()
        if name == 'umbrel-app.yml':
            expected, count = re.subn(r'^version: "[0-9]+\.[0-9]+(\.[0-9]+)?"$',
                                      f'version: "{version}"', expected, flags=re.M)
            if count != 1:
                raise ValueError('Invalid approved manifest')
        if (bundle / 'cache' / name).read_text() != expected:
            raise ValueError('Package permissions or metadata changed; administrator approval required')


def isolate_image(record, bundle):
    """Discard extra images, tags and OCI indexes before handing the tar to Docker."""
    image = record['image']
    output_path = bundle / 'verified-image.tar'
    with tarfile.open(bundle / image['file'], mode='r:') as source:
        names = source.getnames()
        if len(names) > 10000 or len(set(names)) != len(names):
            raise ValueError('Ambiguous image archive')
        member = source.getmember('manifest.json')
        if not member.isfile() or member.size > 1024 * 1024:
            raise ValueError('Invalid image manifest')
        manifest = json.load(source.extractfile(member))
        if len(manifest) != 1 or manifest[0]['RepoTags'] != [image['tag']]:
            raise ValueError('Archive must contain only the declared Cache image')
        entry = manifest[0]
        paths = [entry['Config'], *entry['Layers']]
        if len(set(paths)) != len(paths) or 'manifest.json' in paths:
            raise ValueError('Ambiguous image components')
        selected = []
        for name in paths:
            if not isinstance(name, str) or Path(name).is_absolute() or '..' in Path(name).parts:
                raise ValueError('Unsafe image component')
            member = source.getmember(name)
            if not member.isfile():
                raise ValueError('Linked image components are not supported')
            selected.append(member)
        if selected[0].size > 1024 * 1024:
            raise ValueError('Image configuration is too large')
        config = source.extractfile(selected[0]).read()
        if 'sha256:' + hashlib.sha256(config).hexdigest() != image['configID']:
            raise ValueError('Image configuration differs from its build record')
        manifest_bytes = json.dumps([{key: entry[key] for key in ('Config', 'Layers', 'RepoTags')}]).encode()
        with tarfile.open(output_path, mode='w') as output:
            clean = tarfile.TarInfo('manifest.json'); clean.size = len(manifest_bytes)
            output.addfile(clean, io.BytesIO(manifest_bytes))
            for member in selected:
                clean = tarfile.TarInfo(member.name); clean.size = member.size
                with source.extractfile(member) as content:
                    output.addfile(clean, content)
    image['file'] = output_path.name


def updater():
    spec = importlib.util.spec_from_file_location('update', ROOT / 'update.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def status(update):
    delivery = update.delivery
    manifest = delivery.UMBREL / 'app-data/cache/umbrel-app.yml'
    version = re.search(r'^version: "([0-9]+\.[0-9]+(?:\.[0-9]+)?)"$', manifest.read_text(), re.M)
    if not version:
        raise ValueError('Installed version unavailable')
    ids = delivery.run('docker', 'ps', '--filter', 'label=com.docker.compose.project=cache',
                       '--filter', 'label=com.docker.compose.service=server', '--format', '{{.ID}}', capture=True).splitlines()
    if len(ids) != 1:
        raise ValueError('Expected one running Cache companion')
    image = delivery.run('docker', 'inspect', '--format', '{{.Image}}', ids[0], capture=True)
    hashes = {name: hashlib.sha256((delivery.APP / name).read_bytes()).hexdigest()
              for name in ('umbrel-app.yml', 'docker-compose.yml')}
    return {'accessVersion': 1, 'version': version.group(1), 'imageID': image, 'packageFiles': hashes}


def main():
    if os.geteuid() != 0 or sys.argv[1:] not in (['--status'], ['--check'], ['--update']):
        raise ValueError('Use the installed Cache update command')
    # /usr/local/bin is writable by umbrel on this OS. Use the root-owned CLI.
    os.environ.clear()
    os.environ.update(PATH=str(ROOT) + ':/usr/sbin:/usr/bin:/sbin:/bin', HOME='/root', LANG='C.UTF-8')
    immutable_node = Path('/run/rugix/mounts/system/usr/local/bin/node')
    if immutable_node.is_symlink() or not os.statvfs(immutable_node).f_flag & os.ST_RDONLY:
        raise ValueError('Umbrel’s read-only Node runtime is unavailable')
    os.chdir('/')
    os.umask(0o077)
    update = updater()
    if sys.argv[1] == '--status':
        print(json.dumps(status(update)))
        return
    history = ROOT / 'history'
    history.mkdir(mode=0o700, exist_ok=True)
    with (history / 'lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        job = Path(tempfile.mkdtemp(prefix='update-', dir=history))
        bundle = job / 'bundle'; bundle.mkdir(mode=0o700)
        try:
            receive(sys.stdin.buffer, bundle)
            record = json.loads((bundle / 'bundle.json').read_text())
            validate(record, bundle)
            update.delivery.BUNDLE = bundle
            record = update.delivery.verify_bundle()
            isolate_image(record, bundle)
            backup, current = update.preflight(record)
            if sys.argv[1] == '--check':
                print('Prepared Cache update validated; nothing installed.')
                return
            update.update(record, backup, current)
            result = status(update)
            (job / 'result.json').write_text(json.dumps(result) + '\n')
            print(json.dumps(result))
        finally:
            shutil.rmtree(bundle)
            if not any(job.iterdir()): job.rmdir()


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print(f'Cache update stopped: {error}', file=sys.stderr)
        sys.exit(1)
