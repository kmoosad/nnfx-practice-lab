"""Exercise the one-time migration with temporary files and simulated host operations."""

from contextlib import ExitStack
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from deploy import migrate_shared_token as m
from nnfx_practice.config import AccountBinding, AccountConnection, Experiment


class SharedMigration(unittest.TestCase):
    def setUp(self):
        self.registry = {}
        self.identities = {}
        old, new = [], ['PRACTICE_TOKEN=shared-test-only']
        for key, count in zip('abcde', (386, 512, 5000, 5000, 5000), strict=True):
            ctrl, prefix = 'practice-' + key, 'PRACTICE_' + key.upper()
            if ctrl in m.CONTROLLERS:
                self.registry[ctrl] = Experiment(ctrl, 'notebook-' + key, key, 'test', prefix)
            experiment = (self.registry | m.TARGETS)[ctrl]
            fields = [prefix + '_ACCOUNT_ID=test-' + key, prefix + '_HOME_CURRENCY=AUD',
                      prefix + '_LOOKBACK_CANDLES=' + str(count)]
            if ctrl in m.CONTROLLERS:
                old.extend([*fields, prefix + '_TOKEN=old-' + key])
            new.extend(fields)
            binding = AccountBinding(experiment, AccountConnection('test-' + key, 'shared-test-only', 'AUD'))
            self.identities[ctrl] = m.q.account_identity(binding)
        self.previous = ('\n'.join(old) + '\n').encode()
        self.proposed = ('\n'.join(new) + '\n').encode()
        self.user = SimpleNamespace(pw_uid=os.getuid(), pw_gid=os.getgid())
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(m, 'DATA', self.root))
        self.private = self.root / '.env'
        self.private.write_bytes(self.previous)
        self.private.chmod(0o600)

    def bindings(self, proposed):
        return m.candidate_bindings(self.registry, self.previous, proposed, self.identities)

    def test_one_token_five_private_bindings_three_controllers(self):
        bindings = self.bindings(self.proposed)
        self.assertEqual(len(bindings), 5)
        self.assertEqual(set(self.registry), set(m.CONTROLLERS))
        self.assertEqual({b.connection.token for b in bindings}, {'shared-test-only'})
        self.assertNotIn('shared-test-only', repr(bindings))
        for key in 'abcde':
            with self.assertRaises(ValueError):
                self.bindings(self.proposed.replace(('test-' + key).encode(), b'unreviewed'))
        for bad in (self.proposed.replace(b'386', b'513'), self.proposed.replace(b'5000', b'4999'),
                    self.proposed.replace(b'shared-test-only', b''), self.proposed + b'PRACTICE_B_TOKEN=override\n',
                    self.proposed + b'PRACTICE_TOKEN=duplicate\n', self.previous):
            with self.assertRaises(ValueError):
                self.bindings(bad)
        with self.assertRaises(ValueError):
            m.candidate_bindings(self.registry, self.proposed, self.proposed, self.identities)

    def test_private_replacement_rejects_unexpected_permissions_links_and_concurrent_change(self):
        self.private.chmod(0o640)
        with self.assertRaises(ValueError):
            m.private_file(self.private, self.user)
        self.private.chmod(0o600)
        link = self.root / 'linked'
        link.hardlink_to(self.private)
        with self.assertRaises(ValueError):
            m.private_file(self.private, self.user)
        link.unlink()
        with self.assertRaises(ValueError):
            m.replace_private(self.user, b'changed', self.proposed)
        self.assertEqual(self.private.read_bytes(), self.previous)
        m.replace_private(self.user, self.previous, self.proposed)
        self.assertEqual(m.private_file(self.private, self.user), self.proposed)
        self.assertEqual(list(self.root.iterdir()), [self.private])

    def test_access_rejects_wrong_account_incomplete_or_fixture_evidence(self):
        for change in (dict(source='fixture'), dict(http_status=403), dict(account_binding_sha256='other'),
                       dict(status='failed'), dict(host='example.invalid')):
            report = self.report()
            report['accounts'][0].update(change)
            with self.assertRaises(ValueError):
                m.require_access(report, self.bindings(self.proposed)[:3])

    def report(self):
        return dict(status='passed', accounts=[
            dict(status='passed', controller_id=c, account_binding_sha256=self.identities[c],
                 source='practice_get', host=m.q.PRACTICE_HOST, http_status=200) for c in m.CONTROLLERS])

    def test_success_and_failures_preserve_registry_and_never_launch_a_trading_service(self):
        for outcome in ('preflight', 'writer', 'success'):
            with self.subTest(outcome=outcome), TemporaryDirectory() as tmp, ExitStack() as stack:
                base = Path(tmp)
                (base / 'evidence').mkdir()
                (base / '.venv/lib/python3/site-packages').mkdir(parents=True)
                (base / 'var/notebooks').mkdir(parents=True)
                for e in self.registry.values():
                    e.notebook_path(base).with_suffix('.lock').touch()
                (base / 'config.toml').write_bytes(b'unchanged')
                (base / '.env').write_bytes(self.previous)
                (base / '.env').chmod(0o600)
                dashboard = base / 'dashboard.json'
                dashboard.write_text('{}')
                def mock(owner, name, **kwargs):
                    return stack.enter_context(patch.object(owner, name, **kwargs))
                stack.enter_context(patch('builtins.print'))
                for name in ('CODE', 'DATA'):
                    stack.enter_context(patch.object(m, name, base))
                stack.enter_context(patch.object(m.q, 'PLAN_DIRECTORY', base))
                stack.enter_context(patch.object(m.host.dash, 'CONFIG', dashboard))
                mock(m, 'quiet_window')
                mock(m.pwd, 'getpwnam', return_value=self.user)
                mock(m, 'read_registry', return_value=self.registry)
                updated = dict.fromkeys(m.CHANGES, 'updated')
                release = dict(installed_before=dict.fromkeys(m.CHANGES, 'old'), code_files=updated,
                               dashboard_before={}, identities=self.identities)
                mock(m.q, 'code_hashes', return_value=updated)
                mock(m.host, 'check_baseline', return_value=dict.fromkeys(m.CONTROLLERS, b'{}'))
                mock(m.host, 'timer_states', return_value=dict.fromkeys(m.CONTROLLERS,
                     dict(ActiveState='active', UnitFileState='enabled')))
                mock(m, 'verify_dashboard_before')
                mock(m.host.dash, 'verify_host')
                mock(m, 'file_fingerprints', return_value={'records': 'unchanged'})
                mock(m, 'replace_plan')
                mock(m.host, 'service')
                mock(m.host, 'install_code')
                mock(m.host, 'refresh_plans')
                restore = mock(m.host, 'restore')
                # Preserve write paths, but never request ownership changes as the test user.
                mock(m.os, 'chown')
                mock(m.os, 'fchown')
                def offline_command(*args, **kwargs):
                    if args[0] == m.PYTHON:
                        args[-1].write_text(json.dumps(dict(cleanup_errors=[], broker_requests=0,
                            results=dict(fixture_checks_passed=True, actual_notebook_files_preserved=True))))
                run = mock(m, 'run', side_effect=offline_command)
                mock(m, 'check_access', return_value=self.report() if outcome != 'preflight' else {})
                mock(m, 'writer', return_value=json.dumps(self.report() if outcome != 'writer' else {}))
                if outcome == 'success':
                    m.deploy(release, None, self.proposed)
                    restore.assert_called_once()
                    self.assertEqual((base / '.env').read_bytes(), self.proposed)
                else:
                    with self.assertRaises(ValueError):
                        m.deploy(release, None, self.proposed)
                    restore.assert_not_called()
                    if outcome == 'preflight':
                        run.assert_not_called()
                        self.assertEqual((base / '.env').read_bytes(), self.previous)
                    else:
                        for c in m.CONTROLLERS:
                            run.assert_any_call('systemctl', 'mask', '--runtime', 'nnfx-practice@' + c + '.service')
                self.assertEqual((base / 'config.toml').read_bytes(), b'unchanged')
                for call in run.call_args_list:
                    if call.args[0] == 'systemctl':
                        self.assertIn(call.args[1], ('disable', 'mask', 'unmask'))
                for receipt in (base / 'evidence').rglob('*.json'):
                    self.assertNotIn('shared-test-only', receipt.read_text())
