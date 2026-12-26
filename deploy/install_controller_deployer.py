"""Upgrade the existing no-argument controller helper without changing its sudo grant."""
import argparse
import os
from pathlib import Path
from hashlib import sha256
import re
import stat
import subprocess
import sys
import tempfile
import zipfile

LIB = Path('/usr/local/lib/nnfx-controller-deploy')
HELPER = Path('/usr/local/sbin/nnfx-controller-deploy')
STATE = Path('/var/lib/nnfx-controller-deploy')
POLICY = Path('/etc/sudoers.d/nnfx-controller-deploy')
RULE = b'codexdev ALL=(root) NOPASSWD: NOSETENV: /usr/local/sbin/nnfx-controller-deploy ""\n'
ENV = {'PATH': '/usr/sbin:/usr/bin:/sbin:/bin', 'LC_ALL': 'C', 'HOME': '/root'}
LAUNCHER = b'''#!/bin/sh
exec /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C HOME=/root /usr/bin/python3 -ISB /usr/local/lib/nnfx-controller-deploy/deploy/controller_deploy.py "$@"
'''
SUPPORT = ('deploy/retire_controller.py', 'deploy/controller_deploy.py', 'deploy/controller_update.py', 'deploy/dashboard_deploy.py',
           'deploy/single_practice_mode.py', 'deploy/upgrade_m10.py', 'tests/arm_m10_qualification.py',
           'tests/check_m09_system.py', 'tests/m09_system_worker.py', 'tests/m09_dashboard_worker.py',
           'deploy/nnfx-practice-disable.conf', 'deploy/nnfx-practice-disable@.path',
           'deploy/nnfx-practice-disable@.service', 'deploy/nnfx-practice-finalise',
           'tests/__init__.py', 'deploy/nnfx-practice@.service', 'deploy/nnfx-practice@.timer',
           'deploy/nnfx-practice-qualification@.timer', 'deploy/nnfx-practice-dashboard.service')


RETIREMENT = ('deploy/install_retirement.py', 'deploy/backup_usb.py', 'deploy/practice_backup.py',
              'deploy/nnfx-backup', 'deploy/nnfx-practice-backup')


def build(output, *, retirement=False):
    root = Path(__file__).resolve().parents[1]
    # Freeze imports. Nothing in the request can extend the trusted package.
    names = list(SUPPORT)
    if retirement:
        names.extend(RETIREMENT)
    for package in ('nnfx_practice', 'strategies'):
        names.extend(str(p.relative_to(root)) for p in (root / package).rglob('*')
                     if p.is_file() and p.suffix in ('.py', '.json', '.sql', '.css', '.html'))
    with zipfile.ZipFile(output, 'x') as bundle:
        def add(name, path):
            if path.is_symlink() or path.resolve() != path:
                raise ValueError('Unexpected symlink in installer sources')
            bundle.writestr(zipfile.ZipInfo(name), path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
        add('__main__.py', Path(__file__).resolve())
        for name in sorted(names):
            add('trusted/' + name, root / name)


def protected(path, *, directory=False):
    for item in (*reversed(path.parents), path):
        info = item.lstat()
        folder = directory or item != path
        if (info.st_uid != 0 or info.st_mode & 0o022 or
                not (stat.S_ISDIR(info.st_mode) if folder else stat.S_ISREG(info.st_mode) and info.st_nlink == 1)):
            raise ValueError('Administrator-owned protected path required: ' + str(item))


def launcher(release):
    return LAUNCHER.replace(b'/deploy/controller_deploy.py', b'/' + release.encode() + b'/deploy/controller_deploy.py')


def check_installation():
    for path in (LIB, STATE):
        protected(path, directory=True)
    for path in (HELPER, POLICY):
        protected(path)
    if os.path.lexists(STATE / 'pending'):
        raise ValueError('An incomplete rollout requires administrator recovery')
    previous = HELPER.read_bytes()
    version = re.search(rb'/(release-[a-f0-9]{64})/deploy/controller_deploy.py', previous)
    expected = launcher(version[1].decode()) if version else LAUNCHER
    if previous != expected or not os.access(HELPER, os.X_OK):
        raise ValueError('Unexpected existing launcher')
    if POLICY.read_bytes() != RULE or stat.S_IMODE(POLICY.stat().st_mode) != 0o440:
        raise ValueError('Existing no-argument sudo rule differs')
    subprocess.run(['/usr/sbin/visudo', '-c'], env=ENV, check=True, stdout=subprocess.DEVNULL)
    return previous


def extract(archive, candidate):
    with zipfile.ZipFile(archive) as bundle:
        for name in bundle.namelist():
            if name == '__main__.py':
                continue
            parts = name.split('/')
            if parts[0] != 'trusted' or len(parts) < 3 or any(p in ('', '.', '..') for p in parts):
                raise ValueError('Invalid installer member')
            dest = candidate.joinpath(*parts[1:])
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open('xb') as target:
                target.write(bundle.read(name))


def verify(candidate, publish):
    # Imported from the private verified release, never from the trading venv.
    sys.path.insert(0, str(candidate))
    from deploy.controller_deploy import TOOLS, verify_installation
    if TOOLS != candidate:
        raise ValueError('Unexpected supervisor import location')
    verify_installation(publish)


def install():
    if os.geteuid() != 0 or len(sys.argv) != 1:
        raise ValueError('Administrator upgrade from a verified private copy is required')
    archive = Path(sys.argv[0]).absolute()
    protected(archive)
    os.umask(0o077)
    previous = check_installation()
    candidate = LIB / ('release-' + sha256(archive.read_bytes()).hexdigest())
    if candidate.exists():
        raise ValueError('Release already staged. Inspect the previous installation before proceeding')
    candidate.mkdir(mode=0o700)
    extract(archive, candidate)
    (candidate / 'previous-launcher').write_bytes(previous)

    def publish():
        if check_installation() != previous:
            raise ValueError('Launcher changed during verification')
        # The old toolchain remains available for administrator recovery.
        with tempfile.NamedTemporaryFile(dir=HELPER.parent, prefix='.controller-', delete=False) as handle:
            temporary = Path(handle.name)
            try:
                handle.write(launcher(candidate.name))
                handle.flush()
                os.fchmod(handle.fileno(), 0o755)
                os.fsync(handle.fileno())
                os.replace(temporary, HELPER)
            finally:
                temporary.unlink(missing_ok=True)

    print('Staged supervisor: ' + str(candidate), flush=True)
    if (candidate / 'deploy/install_retirement.py').is_file():
        sys.path.insert(0, str(candidate))
        from deploy.install_retirement import upgrade
        upgrade(candidate, previous, publish)
        print('Retirement installation verified. Prior supervisor and dashboard retained for recovery.')
        return
    verify(candidate, publish)
    if HELPER.read_bytes() != launcher(candidate.name):
        raise ValueError('Supervisor was not activated')
    print('Controller helper upgraded. Sudo rule and operating code unchanged.')


if __name__ == '__main__':
    if zipfile.is_zipfile(sys.argv[0]):
        install()
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument('--build', type=Path, required=True, help='new private installer archive')
        parser.add_argument('--retirement', action='store_true', help='include the one-time host retirement migration')
        args = parser.parse_args()
        build(args.build, retirement=args.retirement)
