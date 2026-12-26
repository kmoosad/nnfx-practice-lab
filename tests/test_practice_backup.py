"""Exercise the operator command against two bound notebooks on isolated storage."""

from contextlib import closing, redirect_stderr, redirect_stdout
from dataclasses import asdict
import fcntl
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import stat
import subprocess
import tempfile
from unittest import mock

from deploy import backup_usb, practice_backup
from nnfx_practice import qualification
from tests.support import NotebookCase, TOKEN


class PracticeBackupTests(NotebookCase):
    def setUp(self):
        super().setUp()
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.usb = self.work / 'usb'
        self.usb.mkdir(mode=0o700)
        self.settings = self.work / 'etc'
        plans = self.settings / 'qualification'
        plans.mkdir(parents=True)
        evidence = self.settings / 'prerequisite.json'
        evidence.write_bytes(b'{"status":"passed"}')
        ref = {'path': str(evidence), 'sha256': hashlib.sha256(evidence.read_bytes()).hexdigest()}
        self.code = self.work / 'installed'
        for package in ('nnfx_practice', 'strategies'):
            (self.code / package).mkdir(parents=True)
            (self.code / package / '__init__.py').write_bytes(b'# deployed release\n')
        (self.code / 'pyproject.toml').write_bytes(b'[project]\n')
        self.paths = []
        self.writers = []
        for controller in ('controller-a', 'controller-b'):
            binding = self.binding(controller)
            db = self.notebook(binding)
            self.writers.append(db)
            db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            self.start_run(db, 'retained-' + controller)
            path = binding.experiment.notebook_path(self.root)
            self.assertGreater(Path(str(path) + '-wal').stat().st_size, 0)
            self.paths.append(path)
            path.with_suffix('.lock').touch(mode=0o600)
            plan = {'version': 2, 'controller_id': controller, 'notebook_id': binding.experiment.notebook_id,
                    'evidence': {'prerequisite': ref}, 'automatic_schedule_authority': ref}
            (plans / (controller + '.json')).write_text(json.dumps(plan))
        session = self.root / 'var/qualification/controller-a'
        session.mkdir(parents=True)
        (session / '2026-12-04.claim').write_bytes(b'claim without a matching run')
        (session / 'capture.jsonl').write_bytes(b'raw capture\n')
        (session / 'old.env').write_text(TOKEN)
        info = self.usb.stat()
        self.identity = (1, info.st_dev, info.st_ino)
        self.mount = self.enterContext(mock.patch.object(backup_usb, '_mount', return_value=self.identity))
        self.enterContext(mock.patch.object(backup_usb, 'STAGING_ROOT', self.work))

    def invoke(self, expected=0):
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            status = practice_backup.main(['--root', str(self.root), '--settings-root', str(self.settings),
                                           '--code-root', str(self.code), '--destination', str(self.usb)])
        self.assertEqual(status, expected, output.getvalue())
        return output.getvalue()

    def test_restore_wal_only_commits_claims_and_both_bindings(self):
        live = [Path(str(path) + suffix) for path in self.paths for suffix in ('', '-wal', '-shm')]
        before = {path: path.read_bytes() for path in live}
        # The committed run only exists in the WAL at the instant of capture.
        for path in self.paths:
            with closing(sqlite3.connect(path.as_uri() + '?immutable=1', uri=True)) as main_file:
                self.assertEqual(main_file.execute('SELECT count(*) FROM runs').fetchone()[0], 0)
        self.invoke()
        archive, = self.usb.iterdir()
        self.assertRegex(archive.name, r'^nnfx-practice-backup-.*Z\.tar\.zst$')
        self.assertEqual(stat.S_IMODE(archive.stat().st_mode), 0o600)
        subprocess.run(['zstd', '-qt', archive], check=True)
        recovered = self.work / 'restored'
        recovered.mkdir(mode=0o700)
        subprocess.run(['tar', '--zstd', '-xf', archive, '-C', recovered], check=True)
        for path in self.paths:
            restored = recovered / 'data' / path.relative_to(self.root)
            controller = path.stem.replace('notebook', 'controller')
            with closing(sqlite3.connect(restored.as_uri() + '?immutable=1', uri=True)) as db:
                self.assertEqual(db.execute('PRAGMA integrity_check').fetchone(), ('ok',))
                self.assertEqual(db.execute('SELECT run_id FROM runs').fetchall(), [('retained-' + controller,)])
                self.assertEqual(db.execute('SELECT controller_id FROM notebook').fetchone(), (controller,))
        self.assertEqual(before, {path: path.read_bytes() for path in live})
        self.assertEqual((recovered / 'data/config.toml').read_bytes(), (self.root / 'config.toml').read_bytes())
        self.assertEqual((recovered / 'data/strategies/fixture-v1/manifest.json').read_bytes(), self.manifest_path.read_bytes())
        saved = recovered / 'data/var/qualification/controller-a'
        self.assertEqual((saved / '2026-12-04.claim').read_bytes(), b'claim without a matching run')
        self.assertEqual((saved / 'capture.jsonl').read_bytes(), b'raw capture\n')
        self.assertEqual((recovered / 'code/nnfx_practice/__init__.py').read_bytes(), b'# deployed release\n')
        with mock.patch.object(qualification, 'CODE_ROOT', self.code):
            source = json.loads((recovered / 'source.json').read_bytes())
            self.assertEqual(source['code_sha256'], qualification.code_identity())
            self.assertEqual(source['files'], qualification.code_hashes())
        for plan in (self.settings / 'qualification').iterdir():
            self.assertEqual((recovered / 'settings/qualification' / plan.name).read_bytes(), plan.read_bytes())
        evidence, = (recovered / 'evidence').iterdir()
        self.assertEqual(evidence.stem, hashlib.sha256(evidence.read_bytes()).hexdigest())
        for path in recovered.rglob('*'):
            if path.is_file():
                self.assertFalse(path.name.endswith(('.env', '-wal', '-shm', '.lock')))
                self.assertNotIn(TOKEN.encode(), path.read_bytes())
        self.invoke()
        self.assertEqual(len(list(self.usb.iterdir())), 2)
        self.assertEqual(list(self.work.glob('nnfx-practice-backup-*')), [])

    def test_retirement_preserves_original_evidence_after_a_later_release(self):
        path = self.settings/'qualification/controller-a.json'
        original = dict(json.loads(path.read_bytes()), enabled=True, run_id='initial',
                        account_binding_sha256='a'*64, manifest_sha256='b'*64,
                        config_sha256='c'*64, code_sha256='d'*64)
        proof = self.settings/'old.json'
        proof.write_bytes(b'{"original":true}')
        digest = hashlib.sha256(proof.read_bytes()).hexdigest()
        original['evidence']['old'] = dict(path=str(proof), sha256=digest)
        receipt = dict(original_plan=original, experiment=asdict(self.binding().experiment), receipt_id='f'*32,
                       disabled_at='2026-12-10T21:50:00Z', timer_stopped=True, phase='archived',
                       final=dict(snapshot_id='e'*32, boundary='10', currency='USD',
                                  refreshed_at='2026-12-10T23:50:00Z', opening_balance='10', balance='10',
                                  cash_adjustments='0', trading_pl='0'))
        path.write_text(json.dumps(dict(original, enabled=False, evidence={}, retirement=receipt)))
        self.invoke()
        archive, = self.usb.iterdir()
        recovered = self.work/'restore'
        recovered.mkdir()
        subprocess.run(['tar','--zstd','-xf',archive,'-C',recovered], check=True)
        self.assertEqual((recovered/'settings/qualification/controller-a.json').read_bytes(), path.read_bytes())
        self.assertEqual((recovered/'evidence'/(digest+'.json')).read_bytes(), proof.read_bytes())
        self.assertTrue((recovered/'data/var/notebooks/notebook-a.sqlite3').exists())
        self.assertTrue((recovered/'data/var/qualification/controller-a/2026-12-04.claim').exists())

    def test_without_sidecars(self):
        fresh = self.paths[1]
        self.writers[1].close()
        self.assertFalse(Path(str(fresh) + '-wal').exists())
        self.invoke()
        self.assertFalse(Path(str(fresh) + '-wal').exists())

    def test_notebook_identity_mismatch(self):
        self.write_registry(strategy_b='fixture-v2')
        manifest = self.manifest_path.parent.with_name('fixture-v2') / 'manifest.json'
        manifest.parent.mkdir()
        manifest.write_bytes(self.manifest_path.read_bytes())
        self.assertIn('differs from the registry', self.invoke(1))
        self.assertEqual(list(self.usb.iterdir()), [])

    def test_busy_missing_or_mismatched_inputs_publish_nothing(self):
        with self.paths[1].with_suffix('.lock').open('rb') as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertIn('busy', self.invoke(1))
        with self.paths[0].with_suffix('.lock').open('rb') as released:
            fcntl.flock(released, fcntl.LOCK_EX | fcntl.LOCK_NB)
        evidence = self.settings / 'prerequisite.json'
        evidence.write_bytes(b'{}')
        self.assertIn('checksum', self.invoke(1))
        evidence.unlink()
        self.invoke(1)
        evidence.symlink_to(self.root / '.env')
        self.assertIn('symlinks', self.invoke(1))
        self.assertEqual(list(self.usb.iterdir()), [])
        self.assertEqual(list(self.work.glob('nnfx-practice-backup-*')), [])

    def test_failed_transfers_retain_local_and_never_overwrite(self):
        real_digest = backup_usb._transfer_digest

        def damaged(source, target=None):
            if target is None:
                source.write(b'corrupt')
                source.seek(0)
            return real_digest(source, target)

        with mock.patch.object(backup_usb, '_transfer_digest', side_effect=damaged):
            self.assertIn('SHA-256', self.invoke(1))
        partial, = self.usb.iterdir()
        local, = self.work.glob('nnfx-practice-backup-*/*.tar.zst')
        self.assertEqual(partial.name, local.name + '.partial')
        subprocess.run(['zstd', '-qt', local], check=True)
        self.assertNotEqual(partial.read_bytes(), local.read_bytes())
        with mock.patch.object(backup_usb, 'datetime') as clock:
            clock.now.return_value.isoformat.return_value = '2026-12-01T00:00:00.123+00:00'
            self.invoke()
            archive, = self.usb.glob('*.tar.zst')
            original = archive.read_bytes()
            self.assertIn('File exists', self.invoke(1))
            self.assertEqual(original, archive.read_bytes())

    def test_wrong_or_changed_mount(self):
        self.mount.side_effect = ValueError('wrong media')
        with mock.patch.object(practice_backup, '_capture') as capture:
            self.assertIn('wrong media', self.invoke(1))
            capture.assert_not_called()
        self.mount.side_effect = [self.identity, self.identity, (2, *self.identity[1:])]
        self.assertIn('USB changed', self.invoke(1))
        self.assertEqual(list(self.usb.glob('*.tar.zst')), [])
        self.assertEqual(len(list(self.work.glob('nnfx-practice-backup-*/*.tar.zst'))), 1)

    def test_launcher_rejects_wrong_filesystem_without_writing(self):
        launcher = Path(__file__).resolve().parents[1] / 'deploy/nnfx-backup'
        result = subprocess.run([launcher, '--root', self.root, '--settings-root', self.settings,
                                 '--code-root', self.code, '--destination', self.usb,
                                 '--usb-uuid', '00000000-0000-0000-0000-000000000000'],
                                cwd=self.work, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn('specified writable ext4 USB', result.stderr)
        self.assertEqual(list(self.usb.iterdir()), [])

    def test_operating_capture_defers_on_active_or_pending_controller(self):
        with mock.patch.object(practice_backup, 'quiet_window'), mock.patch('subprocess.check_output') as show:
            for state, job in (('active', ''), ('inactive', '23'), ('inactive', '')):
                show.return_value = f'LoadState=loaded\nActiveState={state}\nJob={job}'
                if state == 'inactive' and not job:
                    practice_backup._idle(['controller-a'])
                else:
                    with self.assertRaisesRegex(ValueError, 'active or has a pending'):
                        practice_backup._idle(['controller-a'])
                self.assertEqual(show.call_args.args[0][1], 'show')
