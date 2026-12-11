"""Stage a private archive locally, then verify and publish it on the selected USB."""

from contextlib import ExitStack
from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
from uuid import UUID


STAGING_ROOT = Path('/var/tmp')


def _mount(destination, usb_uuid, sources):
    if str(UUID(usb_uuid)) != usb_uuid or destination != destination.resolve(strict=True):
        raise ValueError('Select an existing absolute USB directory and its filesystem UUID')
    info = destination.stat()
    if (not stat.S_ISDIR(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o700
            or info.st_uid != os.geteuid() or not os.access(destination, os.W_OK | os.X_OK)):
        raise ValueError('The USB directory must be writable, owned by the operator and mode 0700')
    raw = subprocess.check_output(['/usr/bin/findmnt', '--json', '--target', destination,
                                   '--output', 'ID,TARGET,FSROOT,FSTYPE,UUID,OPTIONS,MAJ:MIN'])
    record, = json.loads(raw)['filesystems']
    point = Path(record['target'])
    options = record['options'].split(',')
    mounts = Path('/proc/self/mountinfo').read_text().splitlines()
    if (not point.is_relative_to('/mnt') or point == Path('/mnt') or not destination.is_relative_to(point)
            or point == destination or record['fsroot'] != '/' or record['fstype'] != 'ext4'
            or record['uuid'] != usb_uuid or 'rw' not in options or 'ro' in options
            or record['maj:min'] != f'{os.major(info.st_dev)}:{os.minor(info.st_dev)}'
            or sum(line.split()[2] == record['maj:min'] for line in mounts) != 1
            or any(source.stat().st_dev == info.st_dev for source in (*sources, STAGING_ROOT))):
        raise ValueError('Destination must be on the specified writable ext4 USB, separate from the sources and staging')
    return record['id'], info.st_dev, info.st_ino


def _transfer_digest(source, target=None):
    digest = hashlib.sha256()
    size = 0
    while block := source.read(1024 * 1024):
        digest.update(block)
        size += len(block)
        if target is not None:
            target.write(block)
    return size, digest.digest()


def publish(destination, usb_uuid, sources, capture):
    identity = _mount(destination, usb_uuid, sources)
    with ExitStack() as handles:
        # Pin the directory even if the USB is unmounted or its path replaced.
        directory = os.open(destination, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        handles.callback(os.close, directory)
        opened = os.fstat(directory)
        if (opened.st_dev, opened.st_ino) != identity[1:]:
            raise ValueError('USB directory changed before capture')

        def check_mount():
            if _mount(destination, usb_uuid, sources) != identity:
                raise ValueError('Backup USB changed during capture or transfer')

        stamp = datetime.now(UTC).isoformat(timespec='milliseconds').replace('+00:00', 'Z').replace(':', '-')
        name = f'nnfx-practice-backup-{stamp}.tar.zst'
        stage = Path(tempfile.mkdtemp(prefix='nnfx-practice-backup-', dir=STAGING_ROOT))
        local = stage / name
        try:
            print('Capturing practice notebooks and recovery files', flush=True)
            building = stage / 'capture.partial'
            with tempfile.TemporaryDirectory(dir=stage) as working:
                capture(Path(working), building)
            building.rename(local)
            stage_fd = os.open(stage, os.O_RDONLY | os.O_DIRECTORY)
            handles.callback(os.close, stage_fd)
            os.fsync(stage_fd)
        except BaseException:
            shutil.rmtree(stage)
            raise

        print(f'Local archive ready: {local}', flush=True)
        check_mount()
        partial = name + '.partial'
        print(f'Copying and verifying {destination / partial}', flush=True)
        fd = os.open(partial, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)
        with os.fdopen(fd, 'w+b') as copied, local.open('rb') as source:
            expected = _transfer_digest(source, copied)
            copied.flush()
            os.fsync(copied.fileno())
            copied.seek(0)
            if _transfer_digest(copied) != expected:
                raise ValueError('USB size or SHA-256 verification failed')
            check_mount()
            if not os.path.samestat(os.fstat(fd), os.stat(partial, dir_fd=directory, follow_symlinks=False)):
                raise ValueError('USB partial file changed during verification')
            os.link(partial, name, src_dir_fd=directory, dst_dir_fd=directory, follow_symlinks=False)
        os.unlink(partial, dir_fd=directory)
        os.fsync(directory)
        check_mount()
        local.unlink()
        stage.rmdir()
        return destination / name
