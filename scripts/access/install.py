#!/usr/bin/env python3
"""Install Cache's scoped updater and its persistent boot hook once, with sudo."""
import os
from pathlib import Path
import shutil
import subprocess

SOURCE = Path(__file__).resolve().parent
DEST = Path('/home/cache-update')
HOOK = Path('/home/umbrel/umbrel/custom-hooks/pre-start')
RULE = Path('/etc/sudoers.d/cache-update')
FILES = ('guard.py', 'restore.py', 'update.py', 'install.py', 'umbreld', 'umbrel-app.yml', 'docker-compose.yml')
BOOT = '#!/bin/sh\n# Restore Cache update permission through Umbrel’s existing startup hook.\nexec /usr/bin/python3 -I /home/cache-update/restore.py\n'


def main():
    if os.geteuid() != 0 or os.environ.get('SUDO_USER') != 'umbrel':
        raise RuntimeError('Run with sudo from the Umbrel account')
    for path in (DEST, HOOK, RULE):
        if path.exists() or path.is_symlink():
            raise RuntimeError(f'Existing configuration must be reviewed: {path}')
    for path in (Path('/home'), RULE.parent, Path('/opt/umbreld'), Path('/opt/umbreld/source'),
                 Path('/opt/umbreld/node_modules'), Path('/usr/bin'), Path('/usr/sbin')):
        info = path.stat()
        if path.is_symlink() or info.st_uid != 0 or info.st_mode & 0o022:
            raise RuntimeError(f'Unsafe system directory: {path}')
    if HOOK.parent.is_symlink() or not Path('/opt/umbrel-custom-hooks/run-pre-start').is_file():
        raise RuntimeError('Supported Umbrel startup hook is unavailable')
    hooks_existed = HOOK.parent.exists()
    try:
        DEST.mkdir(mode=0o755)
        for name in FILES:
            target = DEST / name
            shutil.copyfile(SOURCE / 'payload' / name, target)
            target.chmod(0o755 if name in ('guard.py', 'restore.py', 'umbreld') else 0o644)
        subprocess.run([str(DEST / 'umbreld'), '--help'], check=True, stdout=subprocess.DEVNULL,
                       env={'PATH': str(DEST) + ':/usr/sbin:/usr/bin:/sbin:/bin', 'HOME': '/root'})
        subprocess.run([str(DEST / 'restore.py')], check=True)
        # Check the actual unprivileged account can invoke only the installed entry point.
        subprocess.run(['/usr/sbin/runuser', '-u', 'umbrel', '--', '/usr/bin/sudo', '-n', str(DEST / 'guard.py'), '--status'], check=True)
        HOOK.parent.mkdir(mode=0o755, exist_ok=True)
        with HOOK.open('x') as output: output.write(BOOT)
        HOOK.chmod(0o755)
        # Exercise Umbrel's actual wrapper without restarting the OS or any app.
        rule = RULE.read_text()
        RULE.unlink()
        subprocess.run(['/opt/umbrel-custom-hooks/run-pre-start'], check=True)
        if not RULE.exists() or RULE.read_text() != rule:
            raise RuntimeError('Startup permission restoration failed')
        subprocess.run(['/usr/sbin/runuser', '-u', 'umbrel', '--', '/usr/bin/sudo', '-n', str(DEST / 'guard.py'), '--status'], check=True)
        print('Cache update access installed and startup restoration checked. No app was restarted.')
    except Exception:
        HOOK.unlink(missing_ok=True)
        if not hooks_existed and HOOK.parent.exists(): HOOK.parent.rmdir()
        RULE.unlink(missing_ok=True)
        shutil.rmtree(DEST, ignore_errors=True)
        raise


if __name__ == '__main__':
    main()
