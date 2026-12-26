"""Controller deployment using temporary package copies, synthetic plans and a simulated service manager."""
import base64
from contextlib import nullcontext
from dataclasses import asdict
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import zipfile

from deploy import controller_deploy as d, controller_update as u, install_controller_deployer as setup, upgrade_m10

MODULE = 'nnfx_practice/qualification.py'


class ProtocolChecks(unittest.TestCase):
    def test_accepts_controller_bytes_and_rejects_other_paths_and_duplicate_fields(self):
        base = 'a'*64
        def raw(name):
            return json.dumps(dict(base=base, files={name:'module = 1\n'})).encode()
        self.assertEqual(u.request(raw(MODULE)), (base, {MODULE:b'module = 1\n'}))
        for name in ('nnfx_practice/../config.toml', 'strategies/existing.py', '/etc/sudoers', 'nnfx_practice/schema.sql',
                     'nnfx_practice/dashboard.py', 'nnfx_practice/serve.py', 'deploy/controller_deploy.py'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                u.request(raw(name))
        with self.assertRaises(ValueError):
            u.request(b'{"base":"a","base":"b","files":{}}')
        with self.assertRaises(ValueError):
            u.request(b'x'*(u.MAX_INPUT+1))

    def test_installer_contains_fixed_verifier_and_limits_the_sudo_command(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)/'setup.pyz'
            setup.build(path)
            with zipfile.ZipFile(path) as bundle:
                for name in (*setup.SUPPORT, 'nnfx_practice/config.py', MODULE):
                    self.assertEqual(bundle.read('trusted/'+name), (Path(__file__).resolve().parents[1]/name).read_bytes())
                self.assertFalse(any('.env' in name for name in bundle.namelist()))
            with self.assertRaises(FileExistsError):
                setup.build(path)
        self.assertIn(b'NOSETENV: /usr/local/sbin/nnfx-controller-deploy ""', setup.RULE)
        subprocess.run(['/usr/sbin/visudo','-cf','-'],input=setup.RULE,check=True,capture_output=True)

    def test_upgrade_preserves_the_grant_and_activates_only_after_verification(self):
        for outcome in ('success', 'failed probe', 'pending', 'policy', 'launcher', 'concurrent change'):
            with self.subTest(outcome=outcome), TemporaryDirectory() as directory:
                root = Path(directory)
                archive = root/'setup.pyz'
                setup.build(archive)
                self._exercise_upgrade(root, archive, outcome)

    def _exercise_upgrade(self, root, archive, outcome):
        with patch.multiple(setup, LIB=root/'lib', STATE=root/'state', POLICY=root/'policy',
                            HELPER=root/'helper'), patch.object(setup, 'protected'), \
                patch.object(os, 'geteuid', return_value=0), patch.object(sys, 'argv', [str(archive)]), \
                patch.object(setup.subprocess, 'run') as run:
            setup.LIB.mkdir()
            setup.STATE.mkdir()
            receipt = setup.STATE/'old-receipt'
            receipt.write_bytes(b'keep')
            if outcome == 'pending':
                (setup.STATE/'pending').touch()
            rule = setup.RULE if outcome != 'policy' else b'unexpected rule'
            previous = setup.LAUNCHER if outcome != 'launcher' else b'unexpected launcher'
            setup.POLICY.write_bytes(rule)
            setup.POLICY.chmod(0o440)
            setup.HELPER.write_bytes(previous)
            setup.HELPER.chmod(0o755)
            def verify(candidate, publish):
                self.assertEqual(setup.HELPER.read_bytes(), previous)
                self.assertEqual((candidate/'previous-launcher').read_bytes(), previous)
                self.assertEqual((candidate/'deploy/controller_deploy.py').read_bytes(), Path(d.__file__).read_bytes())
                if outcome == 'failed probe':
                    raise ValueError('probe failed')
                if outcome == 'concurrent change':
                    setup.HELPER.write_bytes(b'changed')
                publish()
            mask = os.umask(0o077)
            try:
                with patch.object(setup, 'verify', side_effect=verify) as probe:
                    if outcome == 'success':
                        setup.install()
                        probe.assert_called_once()
                        candidate = probe.call_args.args[0]
                        self.assertEqual(setup.HELPER.read_bytes(), setup.launcher(candidate.name))
                        with self.assertRaisesRegex(ValueError, 'already staged'):
                            setup.install()
                    else:
                        with self.assertRaises(ValueError):
                            setup.install()
                        if outcome in ('policy', 'pending', 'launcher'):
                            probe.assert_not_called()
                        expected = b'changed' if outcome == 'concurrent change' else previous
                        self.assertEqual(setup.HELPER.read_bytes(), expected)
                self.assertTrue(all(call.args[0] == ['/usr/sbin/visudo', '-c'] for call in run.call_args_list))
                self.assertEqual(receipt.read_bytes(), b'keep')
                self.assertEqual(setup.POLICY.read_bytes(), rule)
            finally:
                os.umask(mask)

    def test_candidate_rejects_caller_selected_scope(self):
        for key in ('controller', 'controllers', 'config', 'registry'):
            raw = json.dumps({'base': '0'*64, 'files': {MODULE:'x=2'}, key:'other'}).encode()
            with self.assertRaises(ValueError):
                u.request(raw)

    def test_cli_rejects_arguments_before_reading_input(self):
        with patch.object(sys, 'argv', ['helper', '/tmp/other']), patch.object(os,'geteuid',return_value=0), \
                patch.object(d,'deploy') as deploy, self.assertRaises(ValueError):
            d.main()
        deploy.assert_not_called()


class RolloutChecks(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.code = self.root/'code'
        self.site = self.code/'.venv/lib/python3/site-packages'
        self.data = self.root/'data'
        self.plans = self.root/'plans'
        self.state = self.root/'state'
        self.archives = self.root/'archives'
        self.config = self.root/'dashboard.json'
        for p in (self.state, self.archives, self.plans, self.data/'var/notebooks'):
            p.mkdir(parents=True)
        old_body = b'old = 1\n'
        for directory in (self.site, self.code):
            path = directory / MODULE
            path.parent.mkdir(parents=True)
            path.write_bytes(old_body)
        dist = self.site/'nnfx_practice-0.1.0.dist-info'
        dist.mkdir()
        self.record = dist/'RECORD'
        h = base64.urlsafe_b64encode(sha256(old_body).digest()).rstrip(b'=').decode()
        self.record.write_text(f'{MODULE},sha256={h},{len(old_body)}\n')
        self.validate_evidence = d.q.validate_manifest_evidence
        (self.data/'.env').write_bytes(b'synthetic account')
        (self.data/'.env').chmod(0o600)
        self.binding_checks = []
        self.inspected = []
        self.configure(('receipt', 'east-7', 'other_42', '4', 'z-last'))
        self.busy = False
        for obj, name, value in (
            (d,'CODE',self.code), (d,'DATA',self.data), (d,'ARCHIVES',self.archives), (d,'STATE',self.state),
            (d,'writer_files',nullcontext),
            (upgrade_m10,'DATA',self.data), (d.q,'PLAN_DIRECTORY',self.plans), (d.q,'CODE_ROOT',self.code),
            (d.q,'host_controls',Mock()), (d.q,'sealed_bytes',lambda p:p.read_bytes()), (d.q,'_evidence',Mock()),
            (d.q,'validate_manifest_evidence',Mock()), (d.q,'automatic_authority',Mock()),
            (d,'properties',self.properties), (d,'ctl',self.ctl), (d,'quiet_window',Mock()),
            (d.dash,'CONFIG',self.config), (d.dash,'locked',nullcontext), (d.dash,'active_release',lambda:'existing'),
            (d.dash,'verify_host',Mock()), (d.dash,'protected',Mock()), (d.dash,'protected_parents',Mock()),
            (d.os,'chown',Mock()), (d.os,'fchown',Mock()), (d.pwd,'getpwnam',lambda _:SimpleNamespace(
                pw_uid=os.getuid(), pw_gid=os.getgid())), (d,'command',self.inspection)):
            self.enterContext(patch.object(obj,name,value))
        self.probe_real = d.host_fixture
        self.probe = self.enterContext(patch.object(d,'host_fixture',side_effect=self.fixture))

    def configure(self, controllers):
        self.controllers = tuple(controllers)
        for path in self.plans.glob('*.json'):
            path.unlink()
        self.original_plans = {}
        self.timers = {}
        self.masks = set()
        self.calls = []
        registry = self.data/'config.toml'
        registry.write_text(''.join(
            f'[[experiments]]\ncontroller_id="{c}"\nnotebook_id="book-{c}"\nnotebook_name="Synthetic {c}"\n'
            f'strategy_version="strategy_{c}"\nconnection_key="KEY_{i}"\n' for i,c in enumerate(controllers)))
        self.registry = d.read_registry(self.data)
        for c, experiment in self.registry.items():
            notebook = experiment.notebook_path(self.data)
            notebook.write_bytes(b'existing notebook')
            notebook.with_suffix('.lock').touch()
            manifest = dict(strategy_version=experiment.strategy_version)
            for root in (self.code, self.site):
                path = root / 'strategies' / experiment.strategy_version / 'manifest.json'
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(d.encoded(manifest))
        self.original = u.hashes(self.code)
        self.base = u.identity(self.original)
        self.config.write_bytes(d.encoded(dict(trading_files=self.original, immutable='same')))
        for c, experiment in self.registry.items():
            self.original_plans[c] = dict(controller_id=c, notebook_id=experiment.notebook_id, version=2,
                mode='practice', enabled=True, host=d.q.PRACTICE_HOST, schedule=d.q.SCHEDULE,
                code_sha256=self.base, config_sha256=u.digest(registry.read_bytes()), kernel='reviewed',
                run_id=c, immutable='keep', evidence={'m09_controller_controls': {'path':'original'}})
            (self.plans/(c+'.json')).write_bytes(d.encoded(self.original_plans[c]))
            self.timers[c] = ['enabled', 'active']

    def properties(self, unit, keys):
        c = unit.split('@')[1].split('.')[0]
        if unit.endswith('.timer'):
            enabled,active = self.timers[c]
            return dict(LoadState='loaded', ActiveState=active, UnitFileState=enabled, Job='', DropInPaths='',
                        Unit=f'nnfx-practice@{c}.service', Persistent='no', AccuracyUSec='1s',
                        RandomizedDelayUSec='0', TimersCalendar='{ OnCalendar='+d.q.SCHEDULE+' ; next=fixture }')
        return dict(TriggeredBy=d.q.qualification_timer(c), MainPID='12' if self.busy is True or self.busy == c else '0', Job='', DropInPaths='',
                    LoadState='masked' if c in self.masks else 'loaded', ActiveState='failed',
                    ExecMainStartTimestamp='previous', InvocationID='old')

    def ctl(self, op, *args):
        self.calls.append((op, args[-1]))
        c = args[-1].split('@')[1].split('.')[0]
        if op == 'disable':
            self.timers[c] = ['disabled', 'inactive']
        elif op == 'enable':
            self.timers[c][0] = 'enabled'
        elif op == 'start':
            self.assertTrue(args[-1].endswith('.timer'))
            self.timers[c][1] = 'active'
        elif op == 'mask':
            self.masks.add(c)
        elif op == 'unmask':
            self.masks.discard(c)
        else:
            self.fail(op)

    def fixture(self, archive, new):
        self.assertTrue(all(s==['disabled','inactive'] for s in self.timers.values()))
        self.assertFalse(self.masks)
        self.assertTrue(all(not json.loads(p.read_bytes())['enabled'] for p in self.plans.glob('*.json')))
        self.assertEqual(u.hashes(self.site),new)
        return {'status':'passed','path':str(archive/'host.json'),'sha256':'0'*64}

    def inspection(self, *args):
        if 'list-units' in args:
            return '\n'.join(f'nnfx-practice@{c}.service loaded inactive dead' for c in self.controllers)
        if '-c' in args:
            self.assertEqual(args[:len(d.WRITER)],d.WRITER)
            self.assertIn('PrivateNetwork=yes',args)
            self.binding_checks.append(args[args.index('-c')+2:])
            return 'verified'
        self.inspected.append(args[-1])
        self.assertEqual(args[:len(d.INSPECT)],d.INSPECT)
        self.assertEqual(args[-2], 'practice-check')
        return '{"plan_valid": true}'

    def retire(self, c, *, archived):
        original = dict(self.original_plans[c], account_binding_sha256='a'*64, manifest_sha256='b'*64)
        receipt = dict(original_plan=original, experiment=asdict(self.registry[c]), receipt_id='c'*32,
                       disabled_at='2026-12-12T01:00:00Z', timer_stopped=True, phase='disabled')
        if archived:
            receipt.update(phase='archived', final=dict(snapshot_id='d'*32, boundary='10', currency='AUD',
                           refreshed_at='2026-12-12T02:00:00Z', opening_balance='10', balance='11',
                           trading_pl='1', cash_adjustments='0'))
        raw = d.encoded(dict(original, enabled=False, retirement=receipt))
        (self.plans/(c+'.json')).write_bytes(raw)
        self.timers[c] = ['disabled','inactive']
        return raw

    def test_release_renews_disabled_without_rearming_and_keeps_archive_bytes(self):
        sealed = self.retire('east-7', archived=True)
        disabled = self.retire('receipt', archived=False)
        d.deploy(self.base, {MODULE:b'next = 2'})
        self.assertEqual((self.plans/'east-7.json').read_bytes(), sealed)
        updated = json.loads((self.plans/'receipt.json').read_bytes())
        self.assertEqual(updated['retirement'], json.loads(disabled)['retirement'])
        self.assertFalse(updated['enabled'])
        self.assertNotEqual(updated['code_sha256'], self.base)
        self.assertNotIn('east-7', self.inspected)
        self.assertIn('receipt', self.inspected)
        for c in ('receipt', 'east-7'):
            self.assertEqual(self.timers[c], ['disabled','inactive'])
            self.assertNotIn(('enable',d.q.qualification_timer(c)),self.calls)

    def test_all_archived_release_never_restores_or_rewrites_history(self):
        sealed = {c:self.retire(c, archived=True) for c in self.controllers}
        d.deploy(self.base, {MODULE:b'next = 2'})
        self.assertFalse(self.inspected)
        self.assertTrue(all(not check for check in self.binding_checks))
        for c, raw in sealed.items():
            self.assertEqual((self.plans/(c+'.json')).read_bytes(), raw)
            self.assertEqual(self.timers[c], ['disabled','inactive'])

    def test_contradictory_retired_schedule_blocks_release_before_mutation(self):
        self.retire('receipt', archived=False)
        self.timers['receipt'] = ['enabled','inactive']
        with self.assertRaisesRegex(ValueError, 'Retired schedule'):
            d.deploy(self.base, {MODULE:b'next = 2'})
        self.assertFalse(self.calls)

    def test_multi_controller_success_preserves_plans_and_independent_timer_states(self):
        self.timers['east-7'] = ['enabled','inactive']
        self.timers['4'] = ['disabled','active']
        before = {k:list(v) for k,v in self.timers.items()}
        d.deploy(self.base, {MODULE:b'new = 2\n'})
        self.assertEqual(before,self.timers)
        self.assertFalse(self.masks)
        self.assertFalse((self.state/'pending').exists())
        self.assertEqual(u.hashes(self.code),u.hashes(self.site))
        self.assertEqual(json.loads(self.config.read_bytes()),dict(trading_files=u.hashes(self.code),immutable='same'))
        archive, = self.archives.iterdir()
        self.assertEqual(json.loads((archive/'receipt.json').read_bytes())['phase'],'completed')
        for c in self.controllers:
            after = json.loads((self.plans/(c+'.json')).read_bytes())
            expected = self.original_plans[c].copy()
            self.assertEqual(after.pop('code_sha256'),u.identity(u.hashes(self.code)))
            expected.pop('code_sha256')
            self.assertNotEqual(after.pop('evidence'),expected.pop('evidence'))
            self.assertEqual(after,expected)
            self.assertEqual(json.loads((archive/'plans'/(c+'.json')).read_bytes()),self.original_plans[c])

    def test_stale_busy_and_preexisting_rollout_have_no_effects(self):
        with self.assertRaises(ValueError):
            d.deploy('f'*64, {MODULE:b'new'})
        self.busy = True
        with self.assertRaisesRegex(ValueError,'busy'):
            d.deploy(self.base,{MODULE:b'new'})
        (self.state/'pending').touch()
        with self.assertRaisesRegex(ValueError,'recovery'):
            d.deploy(self.base,{MODULE:b'new'})
        self.assertFalse(self.calls)
        self.assertFalse(list(self.archives.iterdir()))

    def test_failure_preserves_backups_and_excludes_new_runs(self):
        self.probe.side_effect = RuntimeError('fixture failure')
        with self.assertRaisesRegex(RuntimeError,'recovery receipt'):
            d.deploy(self.base,{MODULE:b'new'})
        archive, = self.archives.iterdir()
        self.assertEqual(json.loads((archive/'receipt.json').read_bytes())['phase'],'failed')
        self.assertTrue((self.state/'pending').is_file())
        self.assertEqual((archive/'qualification.py').read_bytes(),b'old = 1\n')
        self.assertEqual(self.masks,set(self.controllers))
        self.assertTrue(all(s==['disabled','inactive'] for s in self.timers.values()))

    def test_new_module_and_explicit_removal_update_both_copies_and_package_record(self):
        new = 'nnfx_practice/future.py'
        d.deploy(self.base, {new:b'new = 2\n'})
        self.assertTrue((self.code/new).is_file())
        self.assertIn(new,self.record.read_text())
        d.deploy(u.identity(u.hashes(self.code)), {new:None})
        self.assertFalse((self.code/new).exists())
        self.assertFalse((self.site/new).exists())
        self.assertNotIn(new,self.record.read_text())

    def test_setup_probe_uses_current_code_and_preserves_all_plans_and_timers(self):
        self.probe.side_effect = lambda archive, hashes: {'status':'passed', 'path':str(archive/'host.json')}
        publish = Mock()
        d.verify_installation(publish)
        publish.assert_called_once()
        self.probe.assert_called_once()
        self.assertFalse(self.calls)
        self.assertFalse((self.state/'pending').exists())
        for c in self.controllers:
            self.assertEqual(self.original_plans[c],json.loads((self.plans/(c+'.json')).read_bytes()))

    def test_matching_release_is_read_only(self):
        d.deploy(self.base,{MODULE:b'old = 1\n'})
        self.assertFalse(self.calls)
        self.assertFalse(list(self.archives.iterdir()))

    def test_controller_counts_and_names_come_from_the_registry(self):
        for controllers in (('single_9',), ('practice-e', 'practice-b', 'practice-a', 'practice-d', 'practice-c'),
                            tuple(f'new-{n}' for n in range(8))):
            with self.subTest(controllers=controllers):
                self.configure(controllers)
                self.inspected.clear()
                self.binding_checks.clear()
                d.deploy(self.base, {MODULE:b'new = 2\n'})
                self.assertEqual(self.inspected, sorted(controllers))
                self.assertEqual(self.binding_checks, [tuple(sorted(controllers))]*2)
                self.assertEqual(len(self.calls), len(controllers)*5)
                self.assertFalse(self.masks)
                self.assertTrue(all(s==['enabled','active'] for s in self.timers.values()))
                d.deploy(u.identity(u.hashes(self.code)), {MODULE:b'old = 1\n'})

    def test_missing_extra_and_mismatched_plans_fail_before_mutation(self):
        last = self.controllers[-1]
        plan_path = self.plans/(last+'.json')
        plan_path.unlink()
        with self.assertRaisesRegex(ValueError, 'plan set'):
            d.deploy(self.base,{MODULE:b'new'})
        plan_path.write_bytes(d.encoded(self.original_plans[last]))
        extra = self.plans/'another.json'
        extra.write_text('{}')
        with self.assertRaisesRegex(ValueError, 'plan set'):
            d.deploy(self.base,{MODULE:b'new'})
        extra.unlink()
        for key, value in [('controller_id','different'), ('notebook_id','wrong'), ('enabled',False),
                           ('initialization_only',True), ('schedule','different'), ('host','different'),
                           ('config_sha256','other'), ('code_sha256','other'), ('version',1)]:
            plan_path.write_bytes(d.encoded(dict(self.original_plans[last], **{key:value})))
            with self.subTest(key=key), self.assertRaises(ValueError):
                d.deploy(self.base,{MODULE:b'new'})
        self.assertFalse(self.calls)
        self.assertFalse(list(self.archives.iterdir()))

    def test_invalid_registry_is_rejected_before_systemd(self):
        path = self.data/'config.toml'
        raw = path.read_bytes()
        for body in (b'experiments=[]', b'bad', raw + raw, raw.replace(b'z-last', b'../other'),
                     raw.replace(b'book-z-last', b'book-4')):
            path.write_bytes(body)
            with patch.object(d,'properties') as show, self.assertRaises(ValueError):
                d.deploy(self.base,{MODULE:b'new'})
            show.assert_not_called()
        self.assertFalse(self.calls)

    def test_last_notebook_lock_and_last_busy_service_block_entire_update(self):
        last = sorted(self.controllers)[-1]
        path = self.registry[last].notebook_path(self.data)
        with path.with_suffix('.lock').open() as held:
            d.fcntl.flock(held, d.fcntl.LOCK_EX)
            with self.assertRaises(BlockingIOError):
                d.deploy(self.base, {MODULE:b'new'})
        self.busy = last
        with self.assertRaisesRegex(ValueError,'busy'):
            d.deploy(self.base, {MODULE:b'new'})
        self.assertFalse(self.calls)
        self.assertFalse(list(self.archives.iterdir()))

    def test_binding_failures_are_private_and_precede_mutation(self):
        failure = RuntimeError('private output')
        failure.command_details = {'stderr':'synthetic private output'}
        with patch.object(d, 'command', side_effect=['', failure]), self.assertRaisesRegex(ValueError,'binding') as caught:
            d.deploy(self.base, {MODULE:b'new'})
        self.assertNotIn('private', str(caught.exception))
        self.assertFalse(hasattr(caught.exception,'command_details'))
        self.assertFalse(self.calls)

    def test_mid_rollout_changes_keep_original_scope_excluded_and_archived(self):
        def change(archive, new):
            result = self.fixture(archive, new)
            path = self.data/'config.toml'
            path.write_text(path.read_text().replace('z-last','unreviewed'))
            return result
        self.probe.side_effect = change
        with self.assertRaisesRegex(RuntimeError,'recovery receipt'):
            d.deploy(self.base, {MODULE:b'new'})
        self.assertEqual(self.masks, set(self.controllers))
        self.assertTrue(all('unreviewed' not in unit for op,unit in self.calls))
        archive, = self.archives.iterdir()
        receipt = json.loads((archive/'receipt.json').read_bytes())
        self.assertEqual(receipt['controllers'],sorted(self.controllers))
        self.assertEqual(receipt['phase'],'failed')

    def test_setup_refuses_publication_on_private_settings_change(self):
        publish = Mock()
        def change(archive, new):
            (self.data/'.env').write_bytes(b'changed')
            return {'status':'passed','path':str(archive/'host.json')}
        self.probe.side_effect = change
        with self.assertRaisesRegex(ValueError,'settings changed'):
            d.verify_installation(publish)
        publish.assert_not_called()
        self.assertFalse(self.calls)

    def test_independent_evidence_check_rejects_changed_manifest(self):
        manifest = {'strategy_version':'introduced_later'}
        with self.assertRaisesRegex(ValueError, 'manifest differs'):
            self.validate_evidence({'manifest_sha256':'f'*64}, {}, manifest)


    def test_orphan_service_and_pending_trigger_refuse_before_changes(self):
        with patch.object(d, 'command', return_value='nnfx-practice@unregistered.service loaded active running'):
            with self.assertRaisesRegex(ValueError, 'Unregistered'):
                d.deploy(self.base, {MODULE:b'new'})
        def pending(unit, keys):
            state = self.properties(unit, keys)
            if unit == d.q.qualification_timer('z-last'):
                state['Job'] = '123'
            return state
        with patch.object(d, 'properties', side_effect=pending), self.assertRaisesRegex(ValueError, 'schedule'):
            d.deploy(self.base, {MODULE:b'new'})
        self.assertFalse(self.calls)
        self.assertFalse(list(self.archives.iterdir()))

    def test_history_change_after_install_blocks_restore_for_all(self):
        def change(archive, new):
            result = self.fixture(archive, new)
            self.registry['z-last'].notebook_path(self.data).write_bytes(b'changed')
            return result
        self.probe.side_effect = change
        with self.assertRaisesRegex(RuntimeError,'recovery receipt'):
            d.deploy(self.base, {MODULE:b'new'})
        self.assertEqual(self.masks,set(self.controllers))
        self.assertFalse(any(op == 'start' for op, unit in self.calls))

    def test_service_restore_failure_excludes_every_registered_controller(self):
        def fail(op, *args):
            if op == 'start' and 'z-last' in args[-1]:
                raise RuntimeError('last timer failed')
            self.ctl(op, *args)
        with patch.object(d,'ctl',side_effect=fail), self.assertRaisesRegex(RuntimeError,'recovery receipt'):
            d.deploy(self.base,{MODULE:b'new'})
        self.assertEqual(self.masks, set(self.controllers))
        self.assertTrue(all(state == ['disabled','inactive'] for state in self.timers.values()))

    def test_setup_expected_code_and_history_are_inspected_without_real_service_calls(self):
        seen = []
        def inspect(*args, **kwargs):
            seen.append(args)
            report = Path(args[args.index('--output')+1])
            expected = Path(args[args.index('--expected-code')+1])
            report.write_bytes(d.encoded(dict(broker_requests=0, cleanup_errors=[],
                results=dict(fixture_checks_passed=True,actual_notebook_files_preserved=True),
                deployed_source_hashes=json.loads(expected.read_bytes()))))
        with patch.object(d, 'command', side_effect=inspect):
            ref = self.probe_real(self.archives, self.original)
        self.assertEqual(ref['status'],'passed')
        self.assertIn('--preserve-existing-notebooks',seen[0])
        self.assertEqual(seen[0][:2],('/usr/bin/python3','-ISB'))
