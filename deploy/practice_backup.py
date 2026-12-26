"""Create an on-demand recovery archive of a populated NNFX practice deployment."""

import argparse
from contextlib import closing, contextmanager, ExitStack
from datetime import UTC, datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import subprocess
import sys

from nnfx_practice.config import read_registry
from nnfx_practice.evidence import canonical_json
from nnfx_practice.retirement import phase
from nnfx_practice.qualification import DATA_ROOT, NY, PLAN_DIRECTORY, _document, sealed_bytes
from deploy import backup_usb
from deploy.upgrade_m10 import quiet_window


def _direct(path):
    if path != path.resolve(strict=True):
        raise ValueError(f'Expected an absolute path without symlinks: {path}')
    return path


@contextmanager
def _regular(path):
    fd = os.open(_direct(path), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as source:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
            raise ValueError(f'Expected a single regular file: {path}')
        yield source
        after = path.lstat()
        if not os.path.samestat(before, after) or before.st_ctime_ns != after.st_ctime_ns:
            raise ValueError(f'Backup source changed during capture: {path}')


def _copy(path, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    with _regular(path) as source, target.open('xb') as output:
        shutil.copyfileobj(source, output, 1024 * 1024)


def _idle(controllers):
    quiet_window(datetime.now(UTC), NY)
    for controller in controllers:
        raw = subprocess.check_output(['/usr/bin/systemctl', 'show', '--all', f'nnfx-practice@{controller}.service',
                                       '--property=LoadState,ActiveState,Job'], text=True, timeout=15)
        state = dict(line.split('=', 1) for line in raw.splitlines())
        if (state.get('LoadState') not in ('loaded', 'masked') or state.get('Job') not in ('', '0')
                or state.get('ActiveState') not in ('inactive', 'failed')):
            raise ValueError(f'Controller {controller} is active or has a pending launch')


def _plan(root, experiment, payload, *, operating):
    controller = experiment.controller_id
    path = root / 'qualification' / (controller + '.json')

    def read_document(path):
        if operating:
            return sealed_bytes(path)
        with _regular(path) as stream:
            return stream.read()

    raw = read_document(path)
    target = payload / 'settings' / path.relative_to(root)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw)
    plan = _document(raw)
    if (not isinstance(plan, dict) or plan.get('controller_id') != controller
            or plan.get('notebook_id') != experiment.notebook_id or not isinstance(plan.get('evidence'), dict)):
        raise ValueError(f'Protected plan differs from the registered binding: {controller}')
    references = list(plan['evidence'].values())
    if phase(plan, experiment) != 'active':
        original = plan['retirement']['original_plan']
        references.extend(original['evidence'].values())
        references.append(original['automatic_schedule_authority'])
    if plan['version'] == 2:
        references.append(plan['automatic_schedule_authority'])
    for ref in references:
        path = Path(ref['path'])
        if not path.is_absolute():
            raise ValueError('Expected an absolute evidence path in the protected plan')
        raw = read_document(path)
        digest = hashlib.sha256(raw).hexdigest()
        if digest != ref['sha256']:
            raise ValueError(f'Protected evidence checksum differs: {path}')
        if not isinstance(json.loads(raw), dict):
            raise ValueError(f'Expected a protected JSON evidence document: {path}')
        # Several plans can reference the same evidence, including files outside /etc.
        target = payload / 'evidence' / (digest + '.json')
        target.parent.mkdir(exist_ok=True)
        if not target.exists():
            target.write_bytes(raw)


def _freeze(root, settings, working, payload):
    data = payload / 'data'
    _copy(root / 'config.toml', data / 'config.toml')
    registry = read_registry(data)
    operating = root == DATA_ROOT
    if operating:
        _idle(registry)
    with ExitStack() as locks:
        for experiment in registry.values():
            path = experiment.notebook_path(root).with_suffix('.lock')
            lock = locks.enter_context(_regular(path))
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError(f'Notebook is busy: {experiment.notebook_id}') from None
        for experiment in registry.values():
            source = experiment.notebook_path(root)
            _copy(source, working / source.name)
            for suffix in ('-wal', '-journal'):
                sidecar = source.with_name(source.name + suffix)
                try:
                    sidecar.lstat()
                except FileNotFoundError:
                    continue
                _copy(sidecar, working / sidecar.name)
            sessions = root / 'var/qualification' / experiment.controller_id
            if sessions.parent.is_symlink():
                raise ValueError(f'Unexpected symlink: {sessions.parent}')
            try:
                session_files = list(_direct(sessions).iterdir())
            except FileNotFoundError:
                # A newly initialized controller can have no dispatch history yet.
                if sessions.is_symlink():
                    raise
                session_files = []
            for entry in session_files:
                if entry.suffix in ('.claim', '.jsonl'):
                    _copy(entry, data / entry.relative_to(root))
            manifest = Path('strategies', experiment.strategy_version, 'manifest.json')
            if not (data / manifest).exists():
                _copy(root / manifest, data / manifest)
            _plan(settings, experiment, payload, operating=operating)
        if (data / 'config.toml').read_bytes() != (root / 'config.toml').read_bytes():
            raise ValueError('Practice registry changed during capture')
        if operating:
            _idle(registry)
    return registry


def _snapshot(source, destination, experiment):
    destination.parent.mkdir(parents=True, exist_ok=True)
    # SQLite can replay committed WAL or a hot rollback journal on this private copy.
    with closing(sqlite3.connect(source.as_uri() + '?mode=rw', uri=True)) as db:
        with closing(sqlite3.connect(destination)) as snapshot:
            db.backup(snapshot)
            snapshot.execute('PRAGMA journal_mode=DELETE')
            if snapshot.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                raise ValueError(f'Notebook integrity check failed: {experiment.notebook_id}')
            binding = snapshot.execute('SELECT controller_id, notebook_id, strategy_version '
                                       'FROM notebook WHERE singleton=1').fetchone()
            if binding != (experiment.controller_id, experiment.notebook_id, experiment.strategy_version):
                raise ValueError(f'Notebook differs from the registry: {experiment.notebook_id}')


def _capture(root, settings, code, working, output):
    payload = working / 'payload'
    registry = _freeze(root, settings, working, payload)
    for experiment in registry.values():
        destination = experiment.notebook_path(payload / 'data')
        _snapshot(working / destination.name, destination, experiment)

    # Use the same file set and canonical digest as qualification.code_identity().
    # The installed application is a copied release and can differ from the backup checkout.
    _copy(code / 'pyproject.toml', payload / 'code/pyproject.toml')
    hashes = {}
    for package in ('nnfx_practice', 'strategies'):
        for directory, children, files in _direct(code / package).walk(on_error=_raise_walk_error):
            children[:] = [name for name in children if name != '__pycache__']
            for name in files:
                path = directory / name
                if path.is_symlink():
                    raise ValueError(f'Unexpected link in installed package: {path}')
                if path.suffix in ('.py', '.sql', '.json', '.html', '.css'):
                    relative = path.relative_to(code)
                    saved = payload / 'code' / relative
                    _copy(path, saved)
                    hashes[str(relative)] = hashlib.sha256(saved.read_bytes()).hexdigest()
    provenance = {'code_sha256': hashlib.sha256(canonical_json(hashes).encode()).hexdigest(), 'files': hashes}
    (payload / 'source.json').write_text(canonical_json(provenance) + '\n', encoding='utf-8')
    with output.open('xb') as compressed:
        os.fchmod(compressed.fileno(), 0o600)
        subprocess.run(['/usr/bin/tar', '-I', '/usr/bin/zstd --check', '--mode=u+rwX,go-rwx',
                        '-cf', '-', '-C', payload, '.'], stdout=compressed, check=True)
        compressed.flush()
        os.fsync(compressed.fileno())


def _raise_walk_error(error):
    raise error


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=DATA_ROOT, help='practice data root')
    parser.add_argument('--settings-root', type=Path, default=PLAN_DIRECTORY.parent,
                        help='directory containing qualification/<controller>.json')
    parser.add_argument('--code-root', type=Path, default=Path('/opt/nnfx-practice'),
                        help='installed practice application')
    parser.add_argument('--destination', type=Path, default=os.environ.get(
        'NNFX_BACKUP_ROOT', '/mnt/nnfx-usb/backups/practice-recovery'))
    parser.add_argument('--usb-uuid', default=os.environ.get('NNFX_BACKUP_UUID', '0f0f923f-0fae-465f-a7cc-393b755aae3d'))
    args = parser.parse_args(argv)
    try:
        sources = tuple(_direct(path) for path in (args.root, args.settings_root, args.code_root))
        path = backup_usb.publish(args.destination, args.usb_uuid, sources,
                                  lambda working, output: _capture(*sources, working, output))
    except KeyboardInterrupt:
        print('Backup interrupted', file=sys.stderr)
        return 130
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, subprocess.SubprocessError) as error:
        print(f'Backup failed: {error}', file=sys.stderr)
        return 1
    print(f'Backup complete: {path}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
