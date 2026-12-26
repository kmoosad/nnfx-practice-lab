"""Offline end-to-end retirement with fixture notebooks, broker and service controls."""

from contextlib import nullcontext
from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path
import re
from unittest.mock import patch

from deploy import controller_deploy as host, retire_controller as tool
from nnfx_practice import dashboard, finalise, qualification as q, retirement as r
from nnfx_practice.broker import PracticeBroker
from nnfx_practice.config import ConfigurationError, load_account_bindings, load_binding
from nnfx_practice.control import controller_exclusion, MaintenanceDeferred
from nnfx_practice.ledger import account_report
from nnfx_practice.lifecycle import initialize_qualification
from nnfx_practice.notebook import open_notebook, open_readonly, prepare_attempt
from .m07_support import EVIDENCE
from .support import ACCOUNT, TOKEN, Interrupted
from . import test_m02
from .test_m02 import order_fill, open_trade, reply
from .test_m10_automatic import AutomaticCase


class RetirementChecks(AutomaticCase):
    register = test_m02.ReconciliationChecks.register
    c = 'controller-a'

    def setUp(self):
        super().setUp()
        self.world.balance = '10000.00'
        self.initialize()
        self.world.calls.clear()
        self.clock.advance(30)
        self.protected = self.root/'plans'
        self.protected.mkdir()
        self.plan_path = self.plan_path.rename(self.protected/self.plan_path.name)
        self.enterContext(patch.object(q, 'PLAN_DIRECTORY', self.protected))
        self.enterContext(patch.object(r, 'INSTALLATION', self.root))
        self.enterContext(patch.object(r, 'STATUS', self.root / 'status'))
        self.enterContext(patch.object(r, 'REQUESTS', self.root / 'requests'))
        r.REQUESTS.mkdir()
        r.STATUS.mkdir()
        self.marker = r.REQUESTS / self.c
        self.status = r.STATUS / (self.c + '.json')
        self.enterContext(patch.multiple(host, DATA=self.root, STATE=self.root/'deployment', writer_files=nullcontext))
        self.enterContext(patch.multiple(host.dash, locked=nullcontext, protected=lambda *a, **k: None,
                                         protected_parents=lambda *a: None))
        self.enterContext(patch.object(host.os, 'fchown'))
        self.ctl = self.enterContext(patch.object(host, 'ctl'))
        clock = self.enterContext(patch.object(tool, 'datetime'))
        clock.now.side_effect = lambda _: self.clock.now()
        self.other = self.protected/'controller-b.json'
        self.other.write_text(json.dumps(dict(self.plan, controller_id='controller-b', notebook_id='notebook-b')))
        self.other_raw = self.other.read_bytes()
        self.enterContext(patch.object(finalise, 'PracticeBroker', side_effect=lambda b: PracticeBroker(
            b, transport=self.world, now=self.clock.now)))
        self.writer_program = tool.writer
        self.write = self.enterContext(patch.object(tool, 'writer', side_effect=lambda c, raw, fd:
            finalise.write(c, host.update.digest(raw), fd)))
        self.account = {}
        snapshot = self.world.snapshot

        def with_counts():
            result = snapshot()
            result['account'].update(openTradeCount=len(self.world.trades), pendingOrderCount=len(self.world.orders),
                                     positions=[], openPositionCount=0)
            result['account'].update(self.account)
            return result

        self.world.snapshot = with_counts
        tool.operate('sync', self.c)
        self.client = dashboard.create_app(self.root, now=self.clock.now).test_client()

    def disable(self):
        self.marker.touch()
        status = tool.operate('consume', self.c)
        self.clock.advance(10)
        self.ids = {k: status[k] for k in ('controller_id', 'notebook_id', 'receipt_id')}
        return status

    def finish(self):
        return tool.request(json.dumps(self.ids).encode())

    def get(self, path):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    def test_disable_is_one_way_and_stale_permit_cannot_claim(self):
        permit = self.permit()
        first = self.disable()
        self.assertEqual(first, self.disable())
        self.assertEqual(self.other_raw, self.other.read_bytes())
        self.ctl.assert_called_once_with('disable', '--now', q.qualification_timer(self.c))
        self.assertFalse(self.world.calls)
        self.assertEqual(first['phase'], 'disabled')
        with self.assertRaisesRegex(ConfigurationError, 'revoked'):
            permit.claim(self.root)
        for action in ('run', 'initialize'):
            with self.assertRaises(ConfigurationError):
                q.execute(self.root, self.c, action)
        with self.assertRaises(ConfigurationError):
            with open_notebook(self.root, self.bound):
                self.fail()
        self.assertFalse((self.root/'var/qualification').exists())
        self.assertEqual([b.experiment.controller_id for b in load_account_bindings(self.root)], ['controller-b'])
        self.assertEqual(load_binding(self.root, self.c, allow_disabled=True), self.bound)
        self.assertFalse(self.world.calls)

    def test_locks_precede_claim_and_do_not_interrupt_or_queue(self):
        self.marker.touch()
        with controller_exclusion(self.root, self.bound):
            with self.assertRaises(BlockingIOError):
                tool.operate('consume', self.c)
            with patch.object(q, 'load_permit', return_value=self.permit()), self.assertRaises(MaintenanceDeferred):
                q.execute(self.root, self.c, 'run')
        self.assertFalse(self.marker.exists())
        self.assertFalse((self.root/'var/qualification').exists())
        self.ctl.assert_not_called()
        self.assertEqual(json.loads(self.plan_path.read_bytes()), self.plan)

    def test_interruption_after_revoke_recovers_original_receipt(self):
        self.ctl.side_effect = OSError()
        with self.assertRaises(OSError):
            self.disable()
        interrupted = json.loads(self.plan_path.read_bytes())
        self.assertFalse(interrupted['enabled'])
        self.assertEqual(interrupted['retirement']['phase'], 'revoked')
        self.assertIn('Disable status unknown', self.get('/controllers'))
        with self.assertRaises(ConfigurationError):
            load_binding(self.root, self.c, allow_disabled=True)
        self.ctl.side_effect = None
        status = tool.operate('sync', self.c)
        self.assertEqual(status['receipt_id'], interrupted['retirement']['receipt_id'])
        self.assertEqual(status['phase'], 'disabled')
        self.assertFalse(self.world.calls)

    def test_only_bound_confirmed_same_origin_post_creates_fixed_empty_marker(self):
        url = '/controllers/controller-a/disable'
        page = self.get('/controllers')
        csrf = re.search('name="csrf" value="([^"]+)"', page)[1]
        data = dict(csrf=csrf, confirm='disable')
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.assertEqual(self.client.post(url, data=dict(csrf=csrf)).status_code, 403)
        self.assertEqual(self.client.post(url, data=data, headers={'Origin':'https://other.test'}).status_code, 403)
        self.assertEqual(self.client.post(url.replace('-a/', '-b/'), data=data).status_code, 403)
        self.assertEqual(self.client.post('/controllers/unknown/disable', data=data).status_code, 404)
        self.assertFalse(list(r.REQUESTS.iterdir()))
        for _ in range(2):
            self.assertEqual(self.client.post(url, data=data).status_code, 303)
        self.assertEqual(self.marker.read_bytes(), b'')
        self.assertIn('Pending ·', self.get('/notebooks'))
        self.ctl.assert_not_called()
        status = self.disable()
        self.clock.advance(86400*10)
        for page in ('/controllers','/notebooks'):
            text = self.get(page)
            self.assertIn('Disabled · awaiting reconciliation', text)
            self.assertIn('Copy Codex prompt', text)
            self.assertIn(status['receipt_id'], text)
            self.assertIn('Finalise NNFX practice controller controller-a, notebook notebook-a', text)
            self.assertNotIn('scheduled run time', text)
            self.assertNotIn(ACCOUNT, text)
            self.assertNotIn(TOKEN, text)
        self.assertIn('No archived experiments yet.', self.get('/archive'))
        self.assertFalse(self.world.calls)

    def test_closes_and_charges_finalise_once_then_reuse_at_new_balance_and_cursor(self):
        self.register()
        self.world.trades = {str(i): open_trade(i, leg=n, stop_id=str(i+10)) for n, i in enumerate((40,41), 1)}
        self.disable()
        self.assertIn('trades', self.finish()['blockers'])
        self.assertIn('Open trades remain', self.get('/notebooks'))
        self.world.records.append(order_fill(101,40,units='200',effect='reduce',pl='45',reason='MARKET_ORDER_TRADE_CLOSE'))
        self.world.cursor = 101
        self.world.balance = '10045'
        self.world.trades['40']['currentUnits'] = '800'
        self.world.add_fill(self.world.trades['40'], pl='200')
        self.world.add_fill(self.world.trades['41'], reason='STOP_LOSS_ORDER')
        self.world.add('DAILY_FINANCING', financing='-5')
        self.world.add('TRANSFER_FUNDS', amount='50')
        self.world.balance = '10290'
        self.clock.advance(30)
        status = self.finish()
        self.assertEqual(status['phase'], 'archived', status)
        self.assertEqual(Decimal(status['final']['trading_pl']), 240)
        self.assertEqual(Decimal(status['final']['cash_adjustments']), 50)
        self.assertEqual(self.db.execute('SELECT count(*) FROM fills').fetchone()[0], 3)
        self.assertEqual({call.method for call in self.world.calls}, {'GET'})
        self.write_private(account_b=ACCOUNT, count=386)
        settings = self.root/'.env'
        settings.write_text(settings.read_text().replace('B_LOOKBACK_CANDLES=50', 'B_LOOKBACK_CANDLES=386')
                            .replace('B_HOME_CURRENCY=EUR','B_HOME_CURRENCY=USD'))
        self.world.add('TRANSFER_FUNDS', amount='-290')
        self.world.balance = '10000'
        self.world.known_binding = new = load_binding(self.root, 'controller-b')
        with PracticeBroker(new, transport=self.world, now=self.clock.now) as broker:
            initialize_qualification(self.root, 'controller-b', broker, service=self.service, evidence=EVIDENCE)
        with open_readonly(self.root, new.experiment) as db:
            report = account_report(db)
            self.assertEqual((report.balance, report.opening_balance, report.boundary, report.net_posted),
                             (10000, 10000, '106', 0))
            self.assertEqual(db.execute('SELECT count(*) FROM broker_transactions').fetchone()[0], 0)
        self.assertIn('+240.0000', self.get('/archive'))
        self.assertEqual(account_report(self.db).balance, 10290)
        with self.assertRaises(ConfigurationError):
            load_binding(self.root, self.c, allow_disabled=True)
        settings.unlink()
        self.world.calls.clear()
        self.assertEqual(self.finish(), status)
        self.assertFalse(self.world.calls)
        self.assertEqual(self.other.read_bytes(), self.other_raw)

    def test_failed_get_bad_counts_and_mismatched_balance_retain_reservation(self):
        self.disable()
        self.world.on_call = lambda _: reply({}, status=503)
        self.assertEqual(self.finish()['blockers'], ['snapshot'])
        self.world.on_call = None
        for fields in [dict(openTradeCount=1), dict(openPositionCount=None), dict(positions=[{}]),
                       dict(id='wrong'), dict(currency='EUR'), dict(balance='0')]:
            self.account = fields
            self.assertEqual(self.finish()['blockers'], ['snapshot'])
        self.assertEqual(self.db.execute("SELECT count(*) FROM account_snapshots WHERE reconciliation_status='failed'").fetchone()[0], 7)
        self.assertEqual(account_report(self.db).balance, 10000)
        self.write_private(account_b=ACCOUNT, count=386)
        with self.assertRaisesRegex(ConfigurationError, 'Duplicate'):
            load_binding(self.root, 'controller-b')

    def test_open_position_pending_order_and_uncertain_attempt_keep_facts(self):
        self.disable()
        self.account.update(openPositionCount=1, positions=[{'long':{'units':'3'}, 'short':{'units':'0'}}])
        self.assertIn('positions', self.finish()['blockers'])
        self.account.clear()
        self.world.orders['102'] = dict(id='102', instrument='EUR_USD', type='LIMIT', state='PENDING')
        self.assertIn('orders', self.finish()['blockers'])
        self.world.orders.clear()
        self.start_run(self.db)
        prepare_attempt(self.db, self.bound, attempt_id='a', run_id='run-a', stage='manage_new',
                        purpose='entry', method='POST', path='/orders', prepared_at=self.clock.now())
        self.assertIn('attempts', self.finish()['blockers'])
        self.assertEqual(self.db.execute("SELECT count(*) FROM account_snapshots WHERE purpose='retirement' AND reconciliation_status='reconciled'").fetchone()[0], 3)
        self.assertTrue(self.db.execute("SELECT 1 FROM issues WHERE status='open'").fetchone())

    def test_known_newer_transaction_blocks_even_when_next_read_has_no_interval(self):
        self.disable()
        self.world.add('TRANSFER_FUNDS', amount='1')
        self.world.add('TRANSFER_FUNDS', amount='5')
        self.account.update(balance='10001')
        original = self.world.snapshot
        with patch.object(self.world, 'snapshot', side_effect=lambda:dict(original(),lastTransactionID='101')):
            for _ in range(2):
                self.assertIn('boundary', self.finish()['blockers'])
        self.account.update(balance='10006')
        self.assertEqual(self.finish()['phase'], 'archived')

    def test_no_release_on_invalid_request_receipt_or_stale_binding(self):
        self.disable()
        for data in (dict(self.ids, receipt_id='b'*32), dict(self.ids, path='/tmp'),
                     dict(self.ids, notebook_id='notebook-b'), dict(self.ids, controller_id='../x')):
            with self.assertRaises(ConfigurationError):
                tool.request(json.dumps(data).encode())
        self.write.assert_not_called()
        self.write_private(account_a='different', count=386)
        self.assertEqual(self.finish()['blockers'], ['failure'])
        self.assertFalse(self.world.calls)
        plan = json.loads(self.plan_path.read_bytes())
        for change in (dict(phase='archived'), dict(timer_stopped=False), dict(receipt_id='')):
            broken = deepcopy(plan)
            broken['retirement'].update(change)
            self.plan_path.write_text(json.dumps(broken))
            with self.assertRaises(ConfigurationError):
                load_binding(self.root, 'controller-b')

    def test_crash_after_snapshot_before_seal_and_after_seal_before_publish(self):
        self.disable()
        with patch.object(tool, 'replace', side_effect=Interrupted), self.assertRaises(Interrupted):
            self.finish()
        self.assertEqual(json.loads(self.plan_path.read_bytes())['retirement']['phase'], 'disabled')
        self.assertEqual(self.db.execute("SELECT count(*) FROM account_snapshots WHERE purpose='retirement'").fetchone()[0], 1)
        with patch.object(tool, 'publish', side_effect=Interrupted), self.assertRaises(Interrupted):
            self.finish()
        self.world.calls.clear()
        self.assertEqual(self.finish()['phase'], 'archived')
        self.assertFalse(self.world.calls)

    def test_history_is_bound_on_demand_and_stale_summary_cannot_mix_notebooks(self):
        self.start_run(self.db, 'original')
        self.db.execute("UPDATE runs SET status='failed'")
        self.start_run(self.db, 'later')
        self.disable()
        self.finish()
        for page in ('/controllers', '/notebooks'):
            self.assertNotIn('Fixture A', self.get(page))
        with patch.object(dashboard, '_read_run', side_effect=AssertionError):
            archive = self.get('/archive')
            runs = self.get('/archive/controller-a/runs')
        self.assertIn('Fixture A', archive)
        self.assertIn('Not used', archive)
        self.assertIn('STD-Adaptive T3 Channel', archive)
        self.assertNotIn('Final update', archive)
        self.assertLess(runs.index('later'), runs.index('original'))
        self.assertIn('Unfinished', runs)
        self.assertIn('Failed', runs)
        for path in ('/notebooks/notebook-a?status=closed', '/controllers/controller-a/runs/original'):
            page = self.get(path)
            self.assertIn('aria-current="page">Archive', page)
            self.assertNotIn('Disable permanently', page)
            self.assertNotIn('scheduled run time', page)
        self.assertEqual(self.client.get('/archive/controller-b/runs').status_code, 404)
        status = json.loads(self.status.read_bytes())
        status['final']['snapshot_id'] = '0'*32
        self.status.write_text(json.dumps(status))
        self.assertIn('Notebook unavailable', self.get('/archive'))
        self.assertIn('Notebook unavailable', self.get('/notebooks/notebook-a'))
        self.status.unlink()
        self.assertIn('Disable status unknown', self.get('/controllers'))

    def test_current_indicator_titles_and_missing_c2(self):
        manifest = json.loads((Path(__file__).parents[1]/'strategies/vector_eye_hilbert_v1/manifest.json').read_text())
        self.assertEqual(dashboard.indicator_titles(manifest), {
            'c1':'Vector Trend', 'c2':'Eye Trend Zones [EyeAlgo]',
            'exit':'[blackcat] L2 Ehlers Hilbert Channel Breakout Trading System'})
        del manifest['research_provenance']['roles']['c2']
        self.assertEqual(dashboard.indicator_titles(manifest)['c2'], 'Unavailable')

    def archive_second(self):
        """Provision another reviewed strategy on the released account, then retire it."""
        self.clock.advance(600)
        version = 'vector_eye_hilbert_v1'
        registry = self.root/'config.toml'
        head, tail = registry.read_text().rsplit('t3_bandpass_v1', 1)
        registry.write_text((head + version + tail).replace('controller-b', 'future-d').replace('notebook-b', 'fresh-book'))
        self.other.unlink()
        path = Path('strategies')/version/'manifest.json'
        raw = (Path(__file__).parents[1]/path).read_bytes()
        (self.root/path).parent.mkdir()
        (self.root/path).write_bytes(raw)
        settings = self.root/'.env'
        count = json.loads(raw)['qualified_total_candle_count']
        self.write_private(account_b=ACCOUNT)
        settings.write_text(settings.read_text().replace('B_LOOKBACK_CANDLES=50', f'B_LOOKBACK_CANDLES={count}')
                            .replace('B_HOME_CURRENCY=EUR','B_HOME_CURRENCY=USD'))
        new = self.world.known_binding = load_binding(self.root, 'future-d')
        plan = dict(self.plan, controller_id='future-d', notebook_id='fresh-book', account_binding_sha256=q.account_identity(new),
                    config_sha256=host.update.digest(registry.read_bytes()), manifest_sha256=new.manifest.hash,
                    run_id='second')
        (self.protected/'future-d.json').write_text(json.dumps(plan))
        with PracticeBroker(new, transport=self.world, now=self.clock.now) as broker:
            initialize_qualification(self.root, 'future-d', broker, service=self.service, evidence=EVIDENCE)
        tool.operate('sync', 'future-d')
        (r.REQUESTS/'future-d').touch()
        status = tool.operate('consume', 'future-d')
        self.clock.advance(60)
        status = tool.operate('finalise', 'future-d', notebook_id='fresh-book', receipt_id=status['receipt_id'])
        self.assertEqual(status['phase'], 'archived', status)
        self.client = dashboard.create_app(self.root, now=self.clock.now).test_client()

    def test_all_archived_same_account_and_original_receipt_survives_reuse(self):
        self.disable()
        original = self.finish()
        self.archive_second()
        (self.root/'.env').unlink()
        self.assertEqual(load_account_bindings(self.root), [])
        self.assertEqual(original, self.finish())
        for path in ('/controllers', '/notebooks'):
            self.assertIn('View Archive', self.get(path))
        archive = self.get('/archive')
        self.assertLess(archive.index('Fixture B'), archive.index('Fixture A'))
        self.assertIn('Eye Trend Zones [EyeAlgo]', archive)
        self.assertIn('Not used', archive)
        self.assertEqual(archive.count('>Trading journal</a>'), 2)
        self.assertEqual(archive.count('>Run history</a>'), 2)

    def test_tampered_private_mapping_never_frees_a_reserved_account(self):
        self.disable()
        self.write_private(account_a='different', account_b=ACCOUNT, count=386)
        with self.assertRaisesRegex(ConfigurationError, 'Reserved'):
            load_account_bindings(self.root)
        self.plan_path.unlink()
        with self.assertRaises((ConfigurationError, OSError)):
            load_account_bindings(self.root)

    def test_missing_close_evidence_does_not_release_on_an_empty_account(self):
        self.register()
        self.db.execute("UPDATE trade_legs SET broker_state='closed',exit_transaction_id='90',exit_price='1.0'")
        self.disable()
        self.assertIn('fills', self.finish()['blockers'])

    def test_writer_invocation_uses_fixed_identity_and_inherits_only_the_lock(self):
        with patch.object(tool.subprocess, 'run') as run:
            run.return_value.returncode = 0
            run.return_value.stdout = b'{"blockers":["trades"]}'
            self.assertEqual(self.writer_program(self.c, b'plan', 12), {'blockers':['trades']})
            args, options = run.call_args
            self.assertEqual(args[0][:4], [host.PYTHON, '-IB', '-m', 'nnfx_practice.finalise'])
            self.assertEqual((options['user'], options['group'], options['pass_fds']), ('nnfx-run','nnfx-read',(12,)))
            self.assertFalse(options['extra_groups'])
            self.assertFalse(self.world.calls)

    def test_native_finalisation_is_get_only_even_across_history_import(self):
        self.disable()
        self.world.add('TRANSFER_FUNDS', amount='5')
        self.world.balance = '10005'
        self.native(None)
        with patch.object(finalise, 'PracticeBroker', side_effect=lambda b: PracticeBroker(b, now=self.clock.now)):
            self.assertEqual(self.finish()['phase'], 'archived')
        self.assertEqual([c.method for c in self.world.calls], ['GET', 'GET'])

    def test_disabled_disposition_cannot_restore_a_contradictory_timer(self):
        from nnfx_practice.control import maintenance
        self.disable()
        with self.assertRaisesRegex(MaintenanceDeferred, 'unexpected active timer'):
            with maintenance(self.root, self.bound, self.service, allow_disabled=True):
                self.fail()

    def test_marker_is_never_followed_and_repeated_click_never_changes_archive(self):
        self.marker.symlink_to(self.other)
        status = tool.operate('consume', self.c)
        self.assertFalse(self.marker.is_symlink())
        self.assertEqual(self.other.read_bytes(), self.other_raw)
        self.ids = {k:status[k] for k in ('controller_id','notebook_id','receipt_id')}
        archived = self.finish()
        self.marker.touch()
        self.assertEqual(tool.operate('consume', self.c), archived)
        self.ctl.assert_called_once()
        self.write.assert_called_once()

    def test_dashboard_release_health_when_every_experiment_is_archived(self):
        from unittest.mock import MagicMock
        self.disable()
        self.finish()
        self.archive_second()
        def response(url, timeout):
            result = self.client.get(url.removeprefix('http://127.0.0.1:8879'))
            wrapper = MagicMock()
            wrapper.__enter__.return_value.status = result.status_code
            wrapper.__enter__.return_value.read.return_value = result.data
            return wrapper
        with patch.object(host.dash, 'build_opener') as opener:
            opener.return_value.open.side_effect = response
            host.dash.health()
            self.assertEqual(opener.return_value.open.call_count, 4)

    def test_deleting_disabled_registry_row_cannot_release_a_reserved_account(self):
        self.disable()
        registry = self.root/'config.toml'
        registry.write_text(registry.read_text().split('\n\n', 1)[1])
        self.write_private(account_b=ACCOUNT, count=386)
        with self.assertRaises(ConfigurationError):
            load_account_bindings(self.root)
        self.assertFalse(self.world.calls)

    def test_watermark_ahead_of_history_blocks_even_without_a_returned_newer_record(self):
        self.disable()
        self.world.add('TRANSFER_FUNDS', amount='1')
        self.world.balance = '10001'
        self.world.on_call = lambda c: (reply(test_m02.history('102', *self.world.records))
                                        if '/transactions/' in c.path else None)
        self.assertIn('boundary', self.finish()['blockers'])
        self.world.on_call = None
        self.assertIn('boundary', self.finish()['blockers'])
        self.world.add('TRANSFER_FUNDS', amount='-1')
        self.world.balance = '10000'
        self.assertEqual(self.finish()['phase'], 'archived')
