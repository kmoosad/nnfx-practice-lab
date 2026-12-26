"""Rehearse the one-time migration with real staged files and synthetic host boundaries."""

from contextlib import ExitStack, nullcontext
import json
import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from deploy import install_controller_deployer as setup, install_retirement as i

d, host, r, q, u = i.dash, i.host, i.r, i.q, i.update


class RetirementInstall(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.callback(os.umask, os.umask(0o077))
        root = Path(stack.enter_context(TemporaryDirectory()))
        self.root = root
        archive = root / 'installer.pyz'
        setup.build(archive, retirement=True)
        candidate = root / 'release'
        setup.extract(archive, candidate)
        for member in setup.RETIREMENT:
            self.assertEqual((candidate / member).read_bytes(), (i.ROOT / member).read_bytes())
        files = candidate / 'deploy'
        releases = root / 'releases'
        (releases / i.PREVIOUS).mkdir(parents=True)
        code = root / 'runtime'
        for package in ('strategies', 'nnfx_practice'):
            shutil.copytree(candidate / package, code / package)
        # Change one controller module and one dashboard module against the frozen tree.
        for name in ('broker', 'dashboard'):
            (code / 'nnfx_practice' / (name + '.py')).write_bytes(b'previous')
        installed = u.hashes(code)
        self.config = dict(trading_files=installed, security=dict(InaccessiblePaths=['-private']),
                           base_files={}, unit_sha256='old')
        self.original = b'previous launcher'
        self.registry = {c: SimpleNamespace(controller_id=c, notebook_id='book-' + c) for c in i.IDS}
        self.watchers = set()

        def override(obj, **kwargs):
            stack.enter_context(patch.multiple(obj, **kwargs))

        override(i, ROOT=candidate, FILES=files, BASE=u.identity(installed), SOURCE=u.identity(u.hashes(candidate)),
                 POLICY=root / 'sudoers', OLD_VIEW=u.identity({}), PINS=d.digest(host.encoded(self.config)), LAUNCHER=d.digest(self.original),
                 OLD_DEPLOYER=d.digest(b'previous deployer'), TEMPLATES=tuple(root / f.name for f in i.TEMPLATES),
                 **{name: root / getattr(i, name).name for name in ('BACKUP', 'CONTROLLER', 'LINK',
                                                                    'TMPFILES', 'FINALISE')})
        override(d, ADMIN_UID=os.geteuid(), RELEASES=releases, CURRENT=releases / 'current',
                 CONFIG=root / 'config', HELPER=root / 'helper', UNIT_FILE=root / d.UNIT_FILE.name,
                 locked=nullcontext, command=Mock(), health=Mock(), verify_host=Mock(),
                 properties=self.properties, protected_parents=Mock())
        override(host, TOOLS=candidate, CODE=code, registry_snapshot=lambda: (self.registry, '', ''),
                 check_window=Mock(), timer=lambda c: {'UnitFileState': 'enabled'}, service=Mock(),
                 ctl=self.control, command=Mock(), verify_installation=lambda publish: publish())
        override(q, PLAN_DIRECTORY=root, schedule_controls=Mock(), sealed_bytes=Path.read_bytes)
        override(r, REQUESTS=root / 'markers', STATUS=root / 'status')
        override(i.pwd, getpwnam=lambda name: SimpleNamespace(pw_uid=995, pw_gid=982))
        override(i.os, chown=Mock(), fchown=Mock())
        override(i.subprocess, run=Mock(side_effect=self.tool))
        d.select_release(i.PREVIOUS)
        d.CONFIG.write_bytes(host.encoded(self.config))
        d.UNIT_FILE.write_bytes(b'previous viewer')
        d.HELPER.write_bytes(b'previous deployer')
        i.CONTROLLER.write_bytes(self.original)
        i.BACKUP.write_bytes((files / i.BACKUP.name).read_bytes())
        for c, experiment in self.registry.items():
            (root / (c + '.json')).write_text(json.dumps(dict(
                controller_id=c, notebook_id=experiment.notebook_id, version=2, enabled=True,
                manifest_sha256='a' * 64)))

    def tool(self, argv, *, input, check, **kwargs):
        if argv[0] == '/usr/sbin/visudo':
            self.assertEqual(input, i.RULE)
            return
        self.assertEqual(argv, [i.CONTROLLER])
        base, files = u.request(input)
        self.assertEqual(base, i.BASE)
        self.assertFalse(set(files) & d.ALLOWED)
        for key, value in files.items():
            (host.CODE / key).write_bytes(value)
        self.expected = dict(self.config, trading_files=u.hashes(host.CODE))
        d.CONFIG.write_bytes(host.encoded(self.expected))

    def control(self, *args):
        if args == ('daemon-reload',):
            return
        command, now, unit = args
        self.assertEqual(now, '--now')
        self.assertIn(unit, [f'nnfx-practice-disable@{c}.path' for c in i.IDS])
        if command == 'enable':
            self.watchers.add(unit)
        else:
            self.assertEqual(command, 'disable')
            self.watchers.remove(unit)

    def properties(self, unit, keys):
        if unit.endswith('.service'):
            return dict(FragmentPath=str(i.TEMPLATES[1]), DropInPaths='', ActiveState='inactive')
        self.assertIn(unit, self.watchers)
        return dict(FragmentPath=str(i.TEMPLATES[0]), DropInPaths='', ActiveState='active',
                    SubState='waiting', UnitFileState='enabled')

    def run_upgrade(self):
        i.upgrade(i.ROOT, self.original, lambda: i.CONTROLLER.write_bytes(b'new launcher'))

    def test_success_preserves_schedules_stages_complete_view_and_publishes_status(self):
        self.run_upgrade()
        self.assertEqual(len(self.watchers), 5)
        self.assertEqual(d.hashes(d.file_map(d.CURRENT.resolve())), u.hashes(i.ROOT))
        self.assertEqual(i.LINK.resolve(), i.ROOT)
        self.assertEqual(i.POLICY.read_bytes(), i.RULE)
        self.assertEqual(i.POLICY.stat().st_mode & 0o777, 0o440)
        self.assertIn(bytes(i.LINK), i.BACKUP.read_bytes())
        self.assertEqual(i.CONTROLLER.read_bytes(), b'new launcher')
        config = json.loads(d.CONFIG.read_bytes())
        self.assertEqual(config['trading_files'], u.hashes(host.CODE))
        self.assertEqual(config['base_files'], u.hashes(i.ROOT))
        self.assertEqual(config['security']['ReadWritePaths'], [str(r.REQUESTS)])
        self.assertEqual(r.REQUESTS.stat().st_mode & 0o777, 0o700)
        self.assertFalse(list(r.REQUESTS.iterdir()))
        for c in i.IDS:
            self.assertEqual(json.loads((r.STATUS / (c + '.json')).read_bytes())['phase'], 'active')
        d.health.assert_called_once()

    def test_viewer_failure_restores_old_view_grants_and_helpers_after_runtime_commit(self):
        def fail():
            self.assertEqual(r.REQUESTS.stat().st_mode & 0o777, 0o750)
            raise ValueError('failed health')
        d.health.side_effect = fail
        with self.assertRaisesRegex(ValueError, 'failed health'):
            self.run_upgrade()
        self.assertFalse(self.watchers)
        self.assertEqual(d.active_release(), i.PREVIOUS)
        self.assertEqual(i.CONTROLLER.read_bytes(), self.original)
        self.assertEqual(i.BACKUP.read_bytes(), (i.FILES / i.BACKUP.name).read_bytes())
        self.assertEqual(d.HELPER.read_bytes(), b'previous deployer')
        self.assertEqual(d.UNIT_FILE.read_bytes(), b'previous viewer')
        self.assertEqual(json.loads(d.CONFIG.read_bytes()), self.expected)
        for path in (i.LINK, i.POLICY, i.FINALISE, i.TMPFILES, r.STATUS, r.REQUESTS, *i.TEMPLATES):
            self.assertFalse(os.path.lexists(path))

    def test_drift_refuses_before_runtime_or_viewer_changes(self):
        i.CONTROLLER.write_bytes(b'unexpected launcher')
        with self.assertRaisesRegex(ValueError, 'launcher'):
            self.run_upgrade()
        i.subprocess.run.assert_not_called()
        self.assertEqual(d.active_release(), i.PREVIOUS)
        self.assertFalse(r.REQUESTS.exists())

    def test_existing_marker_directory_is_never_adopted(self):
        r.REQUESTS.mkdir()
        with self.assertRaisesRegex(ValueError, 'existing installation'):
            self.run_upgrade()
        i.subprocess.run.assert_not_called()
        self.assertTrue(r.REQUESTS.is_dir())
