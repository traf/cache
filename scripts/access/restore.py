#!/usr/bin/python3 -I
"""Restore only Cache's reviewed sudo rule through Umbrel's existing boot hook."""
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path('/home/cache-update')
RULE = Path('/etc/sudoers.d/cache-update')
CONTENT = ('umbrel ALL=(root) NOPASSWD: /home/cache-update/guard.py --status, '
           '/home/cache-update/guard.py --check, /home/cache-update/guard.py --update\n')


def restore():
    if os.geteuid() != 0:
        raise RuntimeError('Administrator access required')
    for path in (Path('/home'), ROOT, RULE.parent):
        info = path.stat()
        if path.is_symlink() or info.st_uid != 0 or info.st_mode & 0o022:
            raise RuntimeError(f'Unsafe configuration directory: {path}')
    for name in ('guard.py', 'update.py', 'install.py', 'restore.py', 'umbreld', 'umbrel-app.yml', 'docker-compose.yml'):
        path = ROOT / name
        info = path.stat()
        if path.is_symlink() or not path.is_file() or info.st_uid != 0 or info.st_mode & 0o022:
            raise RuntimeError(f'Unsafe helper: {path}')
    if RULE.is_symlink() or (RULE.exists() and RULE.read_text() != CONTENT):
        raise RuntimeError('An unrelated Cache sudo rule exists; review it first')
    with tempfile.TemporaryDirectory(prefix='cache-rule-') as directory:
        candidate = Path(directory) / 'rule'
        candidate.write_text(CONTENT); candidate.chmod(0o440)
        subprocess.run(['/usr/sbin/visudo', '-cf', str(candidate)], check=True)
        if not RULE.exists():
            with RULE.open('x') as output: output.write(CONTENT)
        RULE.chmod(0o440)
        subprocess.run(['/usr/sbin/visudo', '-cf', str(RULE)], check=True)


if __name__ == '__main__':
    restore()
