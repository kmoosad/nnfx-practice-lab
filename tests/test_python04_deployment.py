"""Python 04 installation boundaries, scheduled prerequisites and four-way isolation."""

from copy import deepcopy
from datetime import UTC, datetime, time, timedelta
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from deploy import add_python04 as install, initialize_python04_05 as early, python04_bootstrap as setup
from nnfx_practice import qualification as q
from nnfx_practice.broker import PracticeBroker
from nnfx_practice.config import AccountBinding, AccountConnection, ConfigurationError, Experiment, load_binding
from nnfx_practice.dashboard import create_app
from nnfx_practice.lifecycle import initialize_qualification
from nnfx_practice.master import run_master
from nnfx_practice.notebook import open_notebook
from nnfx_practice.strategy import STRATEGIES, select_strategy
from tests import test_m10_automatic
from tests.m07_support import EVIDENCE, Service, World
from tests.support import ManualClock
from tests.test_m02 import reply
from tests.test_m03 import daily_body
from tests.test_m04 import instruments_body
from tests.test_vector_eye_hilbert import MANIFEST, provisional_window


REGISTRY = b'''[[experiments]]
controller_id="practice-a"
notebook_id="notebook-a"
notebook_name="Python 01"
strategy_version="t3_bandpass_v1"
connection_key="PRACTICE_A"
''' + (install.ROOT / 'deploy/python02-experiment.toml').read_bytes() + b'\n' + (
    install.ROOT / 'deploy/python03-experiment.toml').read_bytes()


def private(suffix, count):
    return ''.join(f'PRACTICE_{suffix}_{k}={v}\n' for k, v in
                   dict(ACCOUNT_ID='fixture-' + suffix,
                        HOME_CURRENCY='AUD', LOOKBACK_CANDLES=count).items()).encode()


OLD = b'PRACTICE_TOKEN=synthetic-token\n' + private('A', 386) + private('B', 512) + private('C', 5000)
EXTRA = private('D', 5000)
IDENTITY = q.account_identity(AccountBinding(
    Experiment('practice-d', 'notebook-d', 'Python 4 - Vector Trend', 'vector_eye_hilbert_v1', 'PRACTICE_D'),
    AccountConnection('fixture-D', 'synthetic-token', 'AUD')))


class MasterChecks:
    def check_master(self, addition, registry, fields, exit_name, account):
        target = addition.experiment
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / 'config.toml').write_bytes(registry)
        (self.root / '.env').write_bytes(fields)
        (self.root / '.env').chmod(0o600)
        before = {}
        for c, experiment in install.read_registry(self.root).items():
            version = experiment.strategy_version
            folder = self.root / 'strategies' / version
            folder.mkdir(parents=True)
            (folder / 'manifest.json').write_bytes((install.ROOT / 'strategies' / version / 'manifest.json').read_bytes())
            bound = load_binding(self.root, c)
            self.assertIs(select_strategy(bound), STRATEGIES[version])
            if c != target.controller_id:
                with open_notebook(self.root, bound, create=True):
                    pass
                path = bound.experiment.notebook_path(self.root)
                before[path] = path.read_bytes()
        self.bound = load_binding(self.root, target.controller_id)
        bars = provisional_window(58, .09)
        session = bars[-1].timestamp.date() + timedelta(days=1)
        self.clock = ManualClock(datetime.combine(session, time(16, 50), setup.NY).astimezone(UTC))
        self.run_id = addition.name + '-offline'
        world = World(self)
        world.candle_count = dict.fromkeys(q.PERMITTED_PAIRS, 5000)
        def on_call(call):
            if '/EUR_USD/candles?' in call.path:
                body = daily_body(session, count=5000)
                for row, bar in zip(body['candles'][-59:], bars[-59:], strict=True):
                    row['mid'] = {key: f'{value / 10 + 1:.8f}' for key, value in
                                  zip('ohlc', (bar.open, bar.high, bar.low, bar.close), strict=True)}
                return reply(body)
        world.on_call = on_call
        broker = PracticeBroker(self.bound, transport=world, now=self.clock.now)
        initialize_qualification(self.root, target.controller_id, broker, service=Service(), evidence=EVIDENCE)
        self.db = self.enterContext(open_notebook(self.root, self.bound))
        with patch('tests.test_m02.ACCOUNT', self.bound.connection.account_id):
            run_master(self.root, target.controller_id, broker, evidence=EVIDENCE, config_hash='c'*64,
                       code_hash='d'*64, run_id=self.run_id, elapsed=self.clock.monotonic)
        rows = self.db.execute("SELECT * FROM pair_decisions WHERE stage='manage_new' ORDER BY pair_order").fetchall()
        self.assertEqual([r['pair'] for r in rows], list(q.PERMITTED_PAIRS))
        self.assertEqual(rows[0]['outcome'], 'completed', rows[0]['reason'])
        self.assertEqual(json.loads(rows[0]['c1_json'])['rule_id'], STRATEGIES[target.strategy_version].C1_RULE_ID)
        decision = json.loads(rows[0]['triggers_json'])['c2']
        self.assertEqual(decision['decision'], 'allowed')
        self.assertEqual(decision['direction'], 'long')
        self.assertEqual(list(decision['operands'].values()), [-1])
        self.assertEqual(len(world.trades), 2)
        self.assertTrue(all(call.path.startswith('/v3/accounts/' + account) for call in world.calls))
        self.assertEqual({path: path.read_bytes() for path in before}, before)
        client = create_app(self.root, now=self.clock.now).test_client()
        for route in ('/controllers', '/notebooks', '/notebooks/' + target.notebook_id):
            page = client.get(route)
            self.assertEqual(page.status_code, 200)
            self.assertIn(target.notebook_name.encode(), page.data)
            self.assertNotIn(b'synthetic-token', page.data)
            if route != '/controllers':
                for name in ('Vector Trend', 'Entry filter (C2)', 'Eye Trend Zones', exit_name,
                             'Negative tDir confirms long'):
                    self.assertIn(name.encode(), page.data)


class Python04Checks(MasterChecks, unittest.TestCase):
    def test_registration_reuses_only_exact_pending_private_fields(self):
        pending = OLD + EXTRA + private('E', 5000)
        _, saved, bound = install.configuration(install.HILBERT, REGISTRY, pending, EXTRA, IDENTITY)
        self.assertEqual(saved, pending)
        self.assertEqual(bound.connection.account_id, 'fixture-D')
        self.assertEqual(bound.connection.token, 'synthetic-token')
        for bad in (pending.replace(b'fixture-D', b'other'), pending.replace(b'fixture-E', b'fixture-D'),
                    OLD + b'PRACTICE_D_ACCOUNT_ID=fixture-D\n', pending + b'PRACTICE_D_TOKEN=other\n'):
            with self.assertRaises(ValueError):
                install.configuration(install.HILBERT, REGISTRY, bad, EXTRA, IDENTITY)

    def test_addition_is_append_only_and_exact(self):
        registry, fields, bound = install.configuration(install.HILBERT, REGISTRY, OLD, EXTRA, IDENTITY)
        self.assertTrue(registry.startswith(REGISTRY))
        self.assertEqual(fields, OLD + b'\n' + EXTRA)
        self.assertEqual(bound.experiment.notebook_name, 'Python 4 - Vector Trend')
        self.assertEqual(bound.connection.token, 'synthetic-token')
        for change in (EXTRA.replace(b'fixture-D', b'fixture-C'), EXTRA.replace(b'fixture-D', b'other'),
                       EXTRA.replace(b'5000', b'512'), EXTRA.replace(b'AUD', b'USD'),
                       EXTRA + b'PRACTICE_A_TOKEN=replacement\n', EXTRA + b'PRACTICE_D_TOKEN=override\n',
                       EXTRA + b'PRACTICE_TOKEN=replacement\n'):
            with self.assertRaises(ValueError):
                install.configuration(install.HILBERT, REGISTRY, OLD, change, IDENTITY)
        for prior in (OLD.replace(b'synthetic-token', b''), OLD.replace(b'PRACTICE_TOKEN', b'PRACTICE_A_TOKEN')):
            with self.assertRaises(ValueError):
                install.configuration(install.HILBERT, REGISTRY, prior, EXTRA, IDENTITY)
        for old in (REGISTRY.replace(b'notebook-c', b'notebook-d'), REGISTRY + REGISTRY,
                    REGISTRY.replace(b't3_bandpass_v1', b'vector_eye_hilbert_v1')):
            with self.assertRaises(ValueError):
                install.configuration(install.HILBERT, old, OLD, EXTRA, IDENTITY)

    def test_account_read_denial_activity_wrong_binding_and_changed_precision_stop_installation(self):
        _, _, bound = install.configuration(install.HILBERT, REGISTRY, OLD, EXTRA, IDENTITY)
        report = dict(status='passed', source='practice_get', host=q.PRACTICE_HOST, home_currency='AUD',
                      account_binding_sha256=IDENTITY, division=dict(name='OANDA Australia'),
                      execution_review=dict(platform='native-v20', existing_activity=False, hedging_enabled=False),
                      instruments=dict(evidence=dict(body=instruments_body())))
        install.verify_account(report, bound, MANIFEST)
        for bad in (dict(status='incomplete', account=dict(reason='Broker GET returned HTTP 401')),
                    dict(source='fixture'), dict(account_binding_sha256='other'),
                    dict(execution_review=dict(report['execution_review'], hedging_enabled=True)),
                    dict(execution_review=dict(platform='native-v20', existing_activity=True)),
                    dict(division=dict(name='other')), dict(instruments=dict(evidence=dict(body={})))):
            with self.assertRaises(ValueError):
                install.verify_account(report | bad, bound, MANIFEST)

    def test_four_real_packages_only_python04_evaluates_vector_eye_and_opens(self):
        registry, fields, _ = install.configuration(install.HILBERT, REGISTRY, OLD, EXTRA, IDENTITY)
        self.check_master(install.HILBERT, registry, fields, 'Hilbert Channel', 'fixture-D')


class SetupChecks(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.slot = datetime(2026, 12, 14, 21, 50, tzinfo=UTC)
        details = dict(account_binding_sha256=IDENTITY, manifest_sha256='f' * 64)
        plan = dict(details, controller_id=setup.PYTHON04.controller_id, notebook_id=setup.PYTHON04.notebook_id, enabled=False,
                    version=1, evidence={}, dispatch_at=install.next_slot(self.slot).isoformat())
        self.context = dict(details, capture_at=self.slot.isoformat(), pending_plan=plan,
                            automatic_schedule_authority={})
        clear = dict(trades=[], orders=[], openTradeCount=0, pendingOrderCount=0)
        self.report = dict(binding=details, capture=dict(details, status='passed', valid_windows=28,
            session_date='2026-12-14', pairs={k: dict(validation='valid') for k in q.PERMITTED_PAIRS},
            account=dict(evidence=dict(body=dict(account=clear)))))

    def test_slot_is_unique_and_first_dispatch_follows_setup(self):
        setup.check_slot(self.context, self.slot)
        for seconds in (-1, 60, 86400):
            with self.assertRaises(ValueError):
                setup.check_slot(self.context, self.slot + timedelta(seconds=seconds))
        self.assertEqual(self.context['pending_plan']['dispatch_at'], '2026-12-15T21:50:00+00:00')
        with patch.object(setup.os, 'fchown'), patch.object(setup.pwd, 'getpwnam', return_value=SimpleNamespace(pw_gid=1)):
            setup.seal(self.folder, 'attempt.json', b'first')
            with self.assertRaises(FileExistsError):
                setup.seal(self.folder, 'attempt.json', b'second')
        self.assertEqual((self.folder / 'attempt.json').read_bytes(), b'first')

    def test_early_setup_requires_the_approved_day_and_ends_before_maintenance(self):
        early.check_time(early.FIRST - timedelta(hours=8))
        for delta in (-86400, -900, 0, 86400):
            with self.assertRaises(ValueError):
                early.check_time(early.FIRST + timedelta(seconds=delta))

    def test_opening_capture_validates_every_pair_at_actual_read_time(self):
        from tests.test_m04 import account_body, pricing_body
        from nnfx_practice.broker import HTTPReply
        from unittest.mock import Mock

        account = account_body('AUD')
        account['account'].update(id='fixture-D', orders=[], trades=[], openTradeCount=0, pendingOrderCount=0)
        (self.folder / 'config.toml').write_bytes((install.ROOT / 'deploy/python04-experiment.toml').read_bytes())
        (self.folder / '.env').write_bytes(OLD + EXTRA)
        (self.folder / '.env').chmod(0o600)
        package = self.folder / 'strategies' / setup.PYTHON04.strategy_version
        package.mkdir(parents=True)
        (package / 'manifest.json').write_text(json.dumps(MANIFEST))
        binding = load_binding(self.folder, 'practice-d')
        now = early.FIRST - timedelta(hours=8)
        for outcome in ('ok', 'short', 'activity', 'hedging', 'untradeable'):
            with self.subTest(outcome=outcome):
                body = deepcopy(account)
                prices = pricing_body('AUD')
                if outcome == 'activity':
                    body['account'].update(orders=[{'id': '3'}], pendingOrderCount=1)
                if outcome == 'hedging':
                    body['account']['hedgingEnabled'] = True
                if outcome == 'untradeable':
                    prices['prices'][0]['tradeable'] = False
                transport = Mock()
                transport.request.side_effect = [HTTPReply(200, r) for r in (body, instruments_body(), prices)]
                broker = PracticeBroker(binding, transport=transport, now=lambda: now)
                def read(broker, pair, *, session_date):
                    self.assertEqual(session_date, now.astimezone(setup.NY).date())
                    bad = outcome == 'short' and pair == 'EUR-USD'
                    return SimpleNamespace(metadata={'validation': 'unavailable' if bad else 'valid',
                                                     'received_count': 4999 if bad else 5000})
                with patch.object(setup, 'capture_daily_candles', side_effect=read) as calls:
                    if outcome in ('activity', 'hedging', 'untradeable'):
                        with self.assertRaises(ValueError):
                            setup.opening_capture(broker)
                        calls.assert_not_called()
                    else:
                        result = setup.opening_capture(broker)['capture']
                        self.assertEqual(result['timing'], 'before_first_dispatch')
                        self.assertEqual(datetime.fromisoformat(result['started_at']), now)
                        self.assertEqual(result['valid_windows'], 28 if outcome == 'ok' else 27)
                        self.assertEqual(result['status'], 'passed' if outcome == 'ok' else 'incomplete')
                        self.assertEqual([c.args[1] for c in calls.call_args_list], list(q.PERMITTED_PAIRS))
                self.assertTrue(all(c.args[0] == 'GET' for c in transport.request.call_args_list))

    def test_early_setup_rejects_a_used_setup_timer(self):
        name = 'nnfx-python04-prepare'
        idle = dict(LoadState='loaded', DropInPaths='', NeedDaemonReload='no', Job='')
        timer = dict(idle, Unit=name + '.service', LastTriggerUSec='', ActiveState='active',
                     UnitFileState='enabled', SubState='waiting',
                     NextElapseUSecRealtime=early.FIRST.strftime('%a %Y-%m-%d %H:%M:%S UTC'))
        service = dict(idle, ActiveState='inactive', ExecMainStartTimestamp='')
        for t, s in ((dict(timer, LastTriggerUSec='previous run'), service),
                     (timer, dict(service, ExecMainStartTimestamp='started')),
                     (dict(timer, Unit='another.service'), service),
                     (dict(timer, NextElapseUSecRealtime='different date'), service),
                     (timer, dict(service, Job='123'))):
            with patch.object(early, 'state', side_effect=[t, s]), self.assertRaises(ValueError):
                early.check_timer(name, True)

    def test_incomplete_or_foreign_capture_stops_before_q0(self):
        for changed in ('wrong-account', 'wrong-strategy', 'wrong-session', 'missing', 'invalid', 'orders'):
            report = deepcopy(self.report)
            capture = report['capture']
            if changed == 'wrong-account':
                report['binding']['account_binding_sha256'] = 'other'
            if changed == 'wrong-strategy':
                capture['manifest_sha256'] = 'other'
            if changed == 'wrong-session':
                capture['session_date'] = '2026-12-15'
            if changed == 'missing':
                del capture['pairs']['GBP-CHF']
            if changed == 'invalid':
                capture['pairs']['GBP-CHF']['validation'] = 'unavailable'
            if changed == 'orders':
                capture['account']['evidence']['body']['account']['orders'] = [{'id': '77'}]
            with self.assertRaises(ValueError):
                setup.check_capture(self.context, report['binding'], capture)

    def test_opening_permit_never_dispatches(self):
        with patch.object(q, 'sealed_bytes', return_value=b'{"initialization_only":true}'):
            with self.assertRaisesRegex(ConfigurationError, 'opening-balance permit'):
                q.load_permit(q.DATA_ROOT, setup.PYTHON04.controller_id, 'run')

    def simulate(self, fail=None):
        self.commands, self.plans = [], []
        def writer(*args, **kwargs):
            self.commands.append(args)
            if 'capture' in args:
                return json.dumps(self.report)
            if fail == 'initialize':
                raise RuntimeError('failed Q0')
        def run(*args):
            self.commands.append(args)
            if 'enable' in args and fail == 'timer':
                raise RuntimeError('failed timer')
            return 'enabled'
        def replace(previous, plan):
            self.plans.append(plan)
            return 'digest'
        with (patch.object(q, 'host_controls'), patch.object(q, 'schedule_controls'),
              patch.object(q, 'automatic_authority'), patch.object(q, '_evidence'), patch.object(q, 'validate_evidence'),
              patch.object(setup.subprocess, 'run', return_value=SimpleNamespace(returncode=1)),
              patch.object(setup.pwd, 'getpwnam', return_value=SimpleNamespace(pw_uid=1)),
              patch.object(setup, 'writer', writer), patch.object(setup, 'run', run),
              patch.object(setup, 'seal', return_value={}), patch.object(setup, 'replace_plan', replace)):
            record = {}
            setup.initialize(self.context, self.folder, record)
            return record

    def test_setup_orders_and_failure_exclusion(self):
        record = self.simulate()
        self.assertTrue(record['q0_initialized'])
        self.assertEqual(record['status'], 'scheduled')
        self.assertIn('capture', self.commands[0])
        self.assertIn('practice-initialize', self.commands[1])
        self.assertIn('practice-check', self.commands[2])
        self.assertEqual(self.commands[3], ('systemctl', 'enable', '--now', q.qualification_timer(setup.PYTHON04.controller_id)))
        self.assertFalse(any('dispatch' in args for args in self.commands))
        self.assertTrue(self.plans[0]['initialization_only'])
        self.assertFalse(self.plans[1]['initialization_only'])
        for failure in ('initialize', 'timer'):
            with self.assertRaises(RuntimeError):
                self.simulate(failure)
            self.assertFalse(self.plans[-1]['enabled'])
            if failure == 'initialize':
                self.assertFalse(any('enable' in args for args in self.commands))
            else:
                self.assertIn(('systemctl', 'disable', '--now', q.qualification_timer(setup.PYTHON04.controller_id)), self.commands)

    def test_existing_plan_changes_only_code_registry_and_native_control_reference(self):
        originals = {c: dict(version=2, enabled=True, mode='practice', controller_id=c, run_id='prefix-' + c,
                    dispatch_at='original-date', automatic_schedule_authority={'sha256': 'original'},
                    account_binding_sha256=c, manifest_sha256='existing', evidence={'account_preflight': {'id': c}})
                     for c in ("practice-a", "practice-b", "practice-c")}
        written = []
        with (patch.object(q, 'validate_evidence'), patch.object(q, '_evidence'),
              patch.object(q, 'automatic_authority'), patch.object(install, 'run'),
              patch.object(install, 'replace_plan', side_effect=lambda p, h, body: written.append(json.loads(body)))):
            install.refresh_plans({c: setup.encoded(p) for c, p in originals.items()}, dict.fromkeys(originals, 'old'),
                                  'new-config', {'sha256': 'new-controls'})
        self.assertEqual(len(written), 3)
        for actual in written:
            expected = deepcopy(originals[actual['controller_id']])
            expected.update(code_sha256=q.code_identity(), config_sha256='new-config')
            expected['evidence']['m09_controller_controls'] = {'sha256': 'new-controls'}
            self.assertEqual(actual, expected)


class Python04PermitChecks(test_m10_automatic.AutomaticCase):
    addition = install.HILBERT
    extra = EXTRA
    identity = IDENTITY

    def test_pending_setup_to_future_permit_using_actual_evidence_verifier(self):
        self.check_eligibility(advance=False)

    def test_authorized_opening_before_first_dispatch(self):
        self.check_eligibility(advance=True)

    def check_eligibility(self, *, advance):
        import os
        from hashlib import sha256

        target = self.addition.experiment
        entry = install.ROOT / 'deploy' / (self.addition.name + '-experiment.toml')
        (self.root / 'config.toml').write_bytes(entry.read_bytes())
        (self.root / '.env').write_bytes(b'PRACTICE_TOKEN=synthetic-token\n' + self.extra)
        package = self.root / 'strategies' / target.strategy_version
        package.mkdir()
        source = Path(STRATEGIES[target.strategy_version].__file__).parent
        (package / 'manifest.json').write_bytes((source / 'manifest.json').read_bytes())
        bound = load_binding(self.root, target.controller_id)
        config_hash = sha256((self.root / 'config.toml').read_bytes()).hexdigest()
        controls = self.documents['m09_controller_controls']
        controls['registry_sha256'] = config_hash
        account = dict(self.documents['account_preflight'], controller_id=target.controller_id,
                       notebook_id=target.notebook_id, account_binding_sha256=self.identity,
                       instruments=dict(evidence=dict(body=instruments_body())))
        capture = dict(account, phase='candles', session_date=self.clock.now().date().isoformat(),
                       valid_windows=28, pairs=dict.fromkeys(q.PERMITTED_PAIRS, {'validation': 'valid'}),
                       lookback_candles=5000, manifest_sha256=bound.manifest.hash,
                       account=dict(evidence=dict(body=dict(account=dict(trades=[], orders=[],
                                                                          openTradeCount=0, pendingOrderCount=0)))))
        details = dict(self.documents['private_connection']['binding'], account_binding_sha256=self.identity,
                       manifest_sha256=bound.manifest.hash)
        folder = self.protected / self.addition.name
        folder.mkdir()
        self.enterContext(patch.object(install, 'UNITS', folder))
        self.enterContext(patch.object(install, 'CODE', folder))
        self.addition.helper.write_bytes(Path(setup.__file__).read_bytes())
        self.enterContext(patch.object(os, 'fchown'))
        self.enterContext(patch.object(install, 'run'))
        refs = dict(strategy_qualification=setup.seal(folder, 'strategy.json', (source / 'qualification.json').read_bytes()),
                    account_preflight=setup.seal(folder, 'account.json', setup.encoded(account)),
                    m09_controller_controls=setup.seal(folder, 'native.json', setup.encoded(controls)))
        install.write_setup(self.addition, folder, bound.manifest.hash, self.identity, config_hash, refs, self.clock.now())
        unit = (folder / (self.addition.setup + '.service')).read_text()
        self.assertIn(f'{self.addition.helper} --controller {target.controller_id} --context ', unit)
        timer = (folder / (self.addition.setup + '.timer')).read_text()
        self.assertIn('16:50:00 America/New_York', timer)
        self.assertIn('Persistent=false', timer)
        context = json.loads((folder / 'context.json').read_bytes())
        with self.assertRaises(ConfigurationError):
            q.load_permit(self.root, target.controller_id, 'run', now=self.clock.now())

        now = self.clock.now() - timedelta(hours=8) if advance else self.clock.now()
        def writer(*args, **kwargs):
            if 'capture' in args:
                return json.dumps(dict(binding=details, capture=capture))
            self.assertIn('practice-initialize', args)
            permit = q.load_permit(self.root, target.controller_id, 'initialize', now=now)
            self.assertEqual(permit.binding, bound)
            self.assertTrue(permit.plan['initialization_only'])
            with self.assertRaises(ConfigurationError):
                q.load_permit(self.root, target.controller_id, 'run', now=self.clock.now())

        with (patch.object(setup, 'writer', writer), patch.object(setup, 'run', return_value='enabled') as run,
              patch.object(setup.subprocess, 'run', return_value=SimpleNamespace(returncode=1))):
            if advance:
                capture.update(timing='before_first_dispatch', started_at=now.isoformat())
                for row in capture['pairs'].values():
                    row['received_count'] = 5000
                observation = dict(binding=details, capture=capture, account_preflight=account)
                self.enterContext(patch.object(early, 'FIRST', self.clock.now()))
                self.enterContext(patch.object(early, 'CODE', q.code_identity()))
                self.enterContext(patch.object(early, 'check_timer'))
                clock = self.enterContext(patch.object(early, 'datetime', wraps=datetime))
                clock.now.return_value = now
                self.enterContext(patch.object(q, '_command', return_value=dict(SubState='waiting',
                    NextElapseUSecRealtime=self.clock.now().strftime('%a %Y-%m-%d %H:%M:%S UTC'))))
                self.enterContext(patch('builtins.print'))
                self.assertEqual(early.pending(self.addition.name, folder), context)
                early.advance(self.addition.name, folder, context, observation)
                receipt = json.loads((folder / 'outcome.json').read_bytes())
                self.assertEqual(receipt['first_dispatch'], self.clock.now().isoformat())
                self.assertTrue(receipt['q0_initialized'])
                self.assertFalse(receipt['trading_run_invoked'])
                run.assert_any_call('systemctl', 'disable', '--now', self.addition.setup + '.timer')
                run.assert_any_call('systemctl', 'enable', '--now', q.qualification_timer(target.controller_id))
                self.assertFalse(any('dispatch' in call.args or 'start' in call.args for call in run.call_args_list))
                with self.assertRaises(ValueError):
                    early.advance(self.addition.name, folder, context, observation)
            else:
                setup.initialize(context, folder, {})
        first = self.clock.now() if advance else self.clock.now() + timedelta(days=1)
        with self.assertRaises(ConfigurationError):
            q.load_permit(self.root, target.controller_id, 'run', now=first - timedelta(seconds=1))
        self.assertEqual(q.load_permit(self.root, target.controller_id, 'run', now=first).slot, first)
        with self.assertRaises(ConfigurationError):
            q.load_permit(self.root, target.controller_id, 'run', now=first + timedelta(minutes=1))
        permit = q.load_permit(self.root, target.controller_id, 'run', now=self.clock.now() + timedelta(days=1))
        self.assertEqual(permit.binding, bound)
        self.assertEqual(permit.plan['schedule'], q.SCHEDULE)
        self.assertEqual(permit.plan['version'], 2)
        self.assertEqual(permit.slot, self.clock.now() + timedelta(days=1))
