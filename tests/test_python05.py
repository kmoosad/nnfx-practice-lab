"""Python 5 historical rule, account isolation and protected setup."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from deploy import add_python04 as install, python04_bootstrap as setup
from nnfx_practice import qualification as q
from nnfx_practice.config import AccountBinding, AccountConnection, PERMITTED_PAIRS
from nnfx_practice.manage_open import _observe
from nnfx_practice.signal_actions import exit_reasons
from strategies import vector_eye_bandpass_v1 as strategy
from tests import test_python04_deployment as fixtures
from tests.test_vector_eye_hilbert import MANIFEST as HILBERT_MANIFEST, provisional_window


PACKAGE = Path(strategy.__file__).parent
MANIFEST = json.loads((PACKAGE / 'manifest.json').read_bytes())
EXTRA = fixtures.private('E', 5000)
IDENTITY = q.account_identity(AccountBinding(
    setup.PYTHON05, AccountConnection('fixture-E', 'synthetic-token', 'AUD')))


class Python05Checks(fixtures.MasterChecks, unittest.TestCase):
    def test_exact_result_and_shared_calculations(self):
        self.assertEqual(MANIFEST['research_result_id'], '7a0bcda2-04dc-403d-9312-9e3aa966209b')
        self.assertEqual(MANIFEST['research_provenance']['total_pips'], 8686.471428571425)
        self.assertEqual(MANIFEST['implementation_hashes'],
                         {p.name: sha256(p.read_bytes()).hexdigest() for p in PACKAGE.glob('*.py')})
        for name, digest in MANIFEST['dependency_hashes'].items():
            self.assertEqual(sha256((install.ROOT / name).read_bytes()).hexdigest(), digest, name)
        report = (PACKAGE / 'qualification.json').read_bytes()
        self.assertEqual(sha256(report).hexdigest(), MANIFEST['qualification_report_sha256'])
        self.assertEqual(json.loads(report)['result_id'], MANIFEST['research_result_id'])
        self.assertEqual(set(MANIFEST['instrument_display_precisions']), set(PERMITTED_PAIRS))
        for field in ('instrument_display_precisions', 'history_initialization', 'qualified_total_candle_count'):
            self.assertEqual(MANIFEST[field], HILBERT_MANIFEST[field])
        for role in ('c1', 'c2'):
            for field in ('parameters', 'output_bindings', 'signal_rules', 'conversion_hashes'):
                self.assertEqual(MANIFEST[field][role], HILBERT_MANIFEST[field][role])

    def test_selected_historical_exit_closes_only_the_opposite_side(self):
        self.assertEqual(strategy.EXIT_RULE_ID, 'e439e29b-5d80-498d-b503-2d694a730b4c')
        self.assertEqual(strategy.EXIT_OUTPUTS, ('doLongExit', 'doShortExit'))
        for index, current, signal, side in ((42, (True, False), 'long', 'short'),
                                             (48, (False, True), 'short', 'long')):
            self.assertEqual(strategy.observe_exit(provisional_window(index, 0)).direction, 'no_event')
            window = provisional_window(index, .09)
            event = _observe(window, 'exit', strategy, pair='EUR-USD')
            self.assertEqual((event.current, event.direction), (current, signal))
            self.assertEqual(exit_reasons(side, c1='no_event', exit_signal=event.direction), ('exit',))
            self.assertEqual(exit_reasons(signal, c1='no_event', exit_signal=event.direction), ())
            missing_origin = tuple(replace(bar, timestamp=bar.timestamp - timedelta(hours=1))
                                   if bar.timestamp == strategy.HISTORY_START else bar for bar in window)
            self.assertEqual(strategy.observe_exit(missing_origin).direction, 'unavailable')

    def test_adding_python05_without_python04_and_then_python04(self):
        registry, fields, binding = install.configuration(
            install.BANDPASS, fixtures.REGISTRY, fixtures.OLD, EXTRA, IDENTITY)
        self.assertEqual(binding.experiment, setup.PYTHON05)
        self.assertEqual(fields, fixtures.OLD + b'\n' + EXTRA)
        self.assertNotIn(b'practice-d', registry)
        self.assertIn(b'practice-e', registry)
        both, combined, _ = install.configuration(install.HILBERT, registry, fields, fixtures.EXTRA, fixtures.IDENTITY)
        self.assertTrue(both.startswith(registry) and combined.startswith(fields))
        for bad in (EXTRA.replace(b'fixture-E', b'fixture-A'), EXTRA.replace(b'5000', b'512'),
                    EXTRA.replace(b'fixture-E', b'other'), fixtures.EXTRA, EXTRA + fixtures.EXTRA):
            with self.assertRaises(ValueError):
                install.configuration(install.BANDPASS, fixtures.REGISTRY, fixtures.OLD, bad, IDENTITY)
        with self.assertRaises(ValueError):
            install.configuration(install.BANDPASS, registry, fields, EXTRA, IDENTITY)

    def test_five_real_packages_only_python05_evaluates_and_opens(self):
        registry, fields, _ = install.configuration(install.HILBERT, fixtures.REGISTRY, fixtures.OLD,
                                                     fixtures.EXTRA, fixtures.IDENTITY)
        with self.assertRaises(ValueError):
            install.configuration(install.BANDPASS, registry, fields, EXTRA.replace(b'fixture-E', b'fixture-D'), IDENTITY)
        registry, fields, _ = install.configuration(install.BANDPASS, registry, fields, EXTRA, IDENTITY)
        self.check_master(install.BANDPASS, registry, fields, 'Adaptive BandPass Filter', 'fixture-E')

    def test_foreign_or_failed_account_cannot_proceed_to_setup(self):
        _, _, binding = install.configuration(install.BANDPASS, fixtures.REGISTRY, fixtures.OLD, EXTRA, IDENTITY)
        report = dict(status='passed', source='practice_get', host=q.PRACTICE_HOST, home_currency='AUD',
                      account_binding_sha256=IDENTITY, division=dict(name='OANDA Australia'),
                      execution_review=dict(platform='native-v20', existing_activity=False, hedging_enabled=False),
                      instruments=dict(evidence=dict(body=fixtures.instruments_body())))
        install.verify_account(report, binding, MANIFEST)
        for change in (dict(status='incomplete'), dict(account_binding_sha256=fixtures.IDENTITY),
                       dict(execution_review=dict(report['execution_review'], existing_activity=True)),
                       dict(execution_review=dict(report['execution_review'], hedging_enabled=True))):
            with self.assertRaises(ValueError):
                install.verify_account(report | change, binding, MANIFEST)

    def test_restore_only_previously_running_timers(self):
        timers = {c: dict(UnitFileState='enabled', ActiveState='active') for c in ('practice-a', 'practice-b')}
        timers.update({c: dict(UnitFileState='disabled', ActiveState='inactive') for c in ('practice-c', 'practice-e')})
        with patch.object(install, 'timer_states', return_value=timers), patch.object(install, 'run') as run:
            install.restore(timers, ('practice-a', 'practice-b', 'practice-c'), 'practice-e')
            self.assertEqual([c.args for c in run.call_args_list],
                             [('systemctl', op, q.qualification_timer(c))
                              for c in ('practice-a', 'practice-b') for op in ('enable', 'start')])

    def test_following_weekday_tracks_new_york_across_dst(self):
        for start, end in (('2027-03-12T21:50', '2027-03-15T20:50'), ('2027-11-05T20:50', '2027-11-08T21:50')):
            slot = install.next_slot(datetime.fromisoformat(start).replace(tzinfo=UTC))
            self.assertEqual(slot, datetime.fromisoformat(end).replace(tzinfo=UTC))
            self.assertEqual(slot.astimezone(setup.NY).strftime('%H:%M'), '16:50')


class Python05PermitChecks(fixtures.Python04PermitChecks):
    addition = install.BANDPASS
    extra = EXTRA
    identity = IDENTITY


class CombinedInstallation(unittest.TestCase):
    additions = (install.HILBERT, install.BANDPASS)

    def setUp(self):
        root = self.root = Path(self.enterContext(TemporaryDirectory()))
        for directory in ('evidence', 'strategies', 'var/notebooks', '.venv/lib/python3/site-packages'):
            (root / directory).mkdir(parents=True)
        (root / 'config.toml').write_bytes(fixtures.REGISTRY)
        self.credentials = root / '.env'
        self.credentials.write_bytes(fixtures.OLD + fixtures.EXTRA + EXTRA)
        self.credentials.chmod(0o600)
        self.originals = {}
        for c, exp in install.read_registry(root).items():
            self.originals[c] = b'{}'
            exp.notebook_path(root).with_suffix('.lock').touch()
        self.release = dict(identities={'practice-d': fixtures.IDENTITY, 'practice-e': IDENTITY},
                            code_files={}, installed_before={}, dashboard_before={})
        self.enterContext(patch('builtins.print'))
        for name in ('CODE', 'DATA', 'UNITS'):
            self.enterContext(patch.object(install, name, root))
        self.enterContext(patch.object(q, 'PLAN_DIRECTORY', root))
        self.enterContext(patch.object(install.dash, 'CONFIG', root / 'dashboard.json'))
        install.dash.CONFIG.write_bytes(b'{}')
        self.enterContext(patch.object(install.Addition, 'policy', property(lambda a: root / (a.name + '.policy'))))
        user = SimpleNamespace(pw_uid=os.getuid(), pw_gid=os.getgid())
        self.enterContext(patch.object(install.pwd, 'getpwnam', return_value=user))
        for name in ('chown', 'fchown'):
            self.enterContext(patch.object(os, name))
        for name in ('quiet_window', 'verify_dashboard_before', 'install_code', 'publish_dashboard',
                     'replace_plan', 'service'):
            self.enterContext(patch.object(install, name, return_value=None))
        self.mock('check_baseline', return_value=self.originals)
        self.mock('file_fingerprints', return_value={})
        self.mock('timer_states', return_value={c: dict(UnitFileState='enabled' if c in self.originals else 'disabled',
            ActiveState='active' if c in self.originals else 'inactive') for c in (*self.originals, *setup.TARGETS)})
        self.refresh = self.mock('refresh_plans')
        self.check = self.mock('preflight', return_value=('a' * 64, b'{}', {}))
        self.commands = self.mock('run', side_effect=self.run_command)
        self.mock('writer', side_effect=lambda *args: json.dumps(dict(
            account_binding_sha256=args[-2], manifest_sha256=args[-1])))
        self.mock('properties', side_effect=lambda unit, keys: dict(ActiveState='active', SubState='waiting',
            UnitFileState='enabled', Unit=unit.replace('.timer', '.service'), NextElapseUSecRealtime='next', DropInPaths=''))
        self.host_passed = True

    def mock(self, name, **kwargs):
        return self.enterContext(patch.object(install, name, **kwargs))

    def run_command(self, *args, **kwargs):
        if args[0] == 'install':
            self.assertEqual(args[-1], self.root / 'config.toml')
            args[-1].write_bytes(args[-2].read_bytes())
        elif args[0] == install.PYTHON:
            args[-1].write_text(json.dumps(dict(cleanup_errors=[], broker_requests=0,
                results=dict(fixture_checks_passed=self.host_passed, actual_notebook_files_preserved=True))))
        else:
            self.assertIn(args[0], ('systemctl', 'visudo'))

    def test_one_registry_two_disabled_plans_and_independent_setup_timers(self):
        before = self.credentials.stat()
        install.deploy(self.additions, self.release, None, None)
        self.assertEqual(self.credentials.stat().st_mtime_ns, before.st_mtime_ns)
        self.assertEqual(set(install.read_registry(self.root)), set(self.originals) | set(setup.TARGETS))
        config_hash = sha256((self.root / 'config.toml').read_bytes()).hexdigest()
        self.assertEqual(self.refresh.call_args.args[2], config_hash)
        folder, = (self.root / 'evidence').iterdir()
        receipt = json.loads((folder / 'installation.json').read_bytes())
        self.assertTrue(receipt['prior_schedules_restored'])
        self.assertTrue(receipt['records_preserved'])
        self.assertEqual(set(receipt['setup_timers']), {a.setup + '.timer' for a in self.additions})
        for addition in self.additions:
            c = addition.experiment.controller_id
            context = json.loads((folder / addition.name / 'context.json').read_bytes())
            plan = json.loads((self.root / (c + '.json')).read_bytes())
            self.assertEqual(plan, context['pending_plan'])
            self.assertFalse(plan['enabled'])
            self.assertEqual(context['capture_at'], receipt['capture_at'])
            self.assertEqual(plan['config_sha256'], config_hash)
            self.assertEqual(plan['account_binding_sha256'], self.release['identities'][c])
            self.assertIn('--controller ' + c, (self.root / (addition.setup + '.service')).read_text())
        for call in self.commands.call_args_list:
            if call.args[0] == 'systemctl' and call.args[1] in ('enable', 'start'):
                self.assertTrue(all(arg in ('--now', *receipt['setup_timers'],
                    *(q.qualification_timer(c) for c in self.originals)) for arg in call.args[2:]))
        with self.assertRaisesRegex(ValueError, 'Never replay'):
            install.deploy(self.additions, self.release, None, None)

    def test_wrong_identity_or_second_account_failure_never_excludes_prior_schedules(self):
        bad = dict(self.release, identities=dict.fromkeys(setup.TARGETS, fixtures.IDENTITY))
        with self.assertRaises(ValueError):
            install.deploy(self.additions, bad, None, None)
        self.check.assert_not_called()
        self.check.side_effect = [('a' * 64, b'{}', {}), ValueError('untradeable')]
        with self.assertRaisesRegex(ValueError, 'untradeable'):
            install.deploy(self.additions, self.release, None, None)
        self.commands.assert_not_called()
        self.assertEqual((self.root / 'config.toml').read_bytes(), fixtures.REGISTRY)

    def test_failed_native_controls_do_not_schedule_setup(self):
        self.host_passed = False
        with self.assertRaisesRegex(ValueError, 'Native host'):
            install.deploy(self.additions, self.release, None, None)
        self.refresh.assert_not_called()
        self.assertFalse(any('enable' in c.args or 'start' in c.args for c in self.commands.call_args_list))
        for c in (*self.originals, *setup.TARGETS):
            self.commands.assert_any_call('systemctl', 'mask', '--runtime', f'nnfx-practice@{c}.service')
