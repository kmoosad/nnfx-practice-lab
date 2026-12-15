"""Administrator-only addition of reviewed practice bindings.

Single additions accept three private fields on stdin. --both uses only the
already provisioned settings. Each setup service owns its own Q0 and timer.
"""

from contextlib import ExitStack
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import pwd
import stat
import sys
import tarfile
import tomllib
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    if os.geteuid() != 0 or not sys.flags.isolated or not __debug__:
        sys.exit('Use an administrator-owned verified release with Python -I -B')
    for path in (ROOT, *ROOT.parents):
        info = path.lstat()
        if info.st_uid != 0 or info.st_mode & 0o022:
            sys.exit('Release directory and parents must be protected')
    sys.path.insert(0, str(ROOT))

from deploy import dashboard_deploy as dash
from deploy.add_python03 import private_fields
from deploy.python03_bootstrap import next_slot
from deploy.python04_bootstrap import NY, PYTHON, PYTHON04, PYTHON05, TARGETS, encoded, require, run, seal, writer
from deploy.single_practice_mode import (CODE, DATA, SERVICE_KEYS, TIMER_KEYS,
                                         properties, updated_plan, verify_dashboard_before, verify_release)
from deploy.upgrade_m10 import file_fingerprints, quiet_window
from nnfx_practice import qualification as q
from nnfx_practice.broker import PracticeBroker
from nnfx_practice.config import AccountBinding, Experiment, _account_connection, read_registry
from nnfx_practice.preflight import check_account
from tests.arm_m10_qualification import replace_plan, write_new


UNITS = Path('/etc/systemd/system')


@dataclass(frozen=True)
class Addition:
    name: str
    experiment: Experiment
    authority: str

    @property
    def setup(self):
        return f'nnfx-{self.name}-prepare'

    @property
    def helper(self):
        return CODE / (self.name + '_bootstrap.py')

    @property
    def policy(self):
        return Path('/etc/sudoers.d') / f'nnfx-{self.name}-maintenance'


HILBERT = Addition('python04', PYTHON04,
    'On 13 December 2026 the owner requested Vector Trend, Eye Trend Zones and Hilbert Channel '
    'for Python 4 on OANDA Australia native v20 practice, authorizing the weekday 16:50 New York '
    'practice schedule after successful checks.')
BANDPASS = Addition('python05', PYTHON05,
    'On 13 December 2026 the owner selected the historical Vector Trend, Eye Trend Zones and Adaptive '
    'BandPass result for Python 5 on OANDA Australia native v20 practice. The owner confirmed doLongExit '
    'closes shorts and doShortExit closes longs, and authorized automatic weekday 16:50 New York practice '
    'trading after successful account and setup checks.')


def digest(body):
    return sha256(body).hexdigest()


def configuration(addition, registry, private, extra, account_hash):
    """Append one reviewed binding. Either C2 experiment can be installed first."""
    from nnfx_practice.strategy import LEGACY_BINDINGS

    combined = registry + b'\n' + (ROOT / 'deploy' / (addition.name + '-experiment.toml')).read_bytes()
    parsed = tomllib.loads(combined.decode())
    rows = [Experiment(**row) for row in parsed['experiments']]
    expected = addition.experiment
    existing = rows[:-1]
    original = {(r.controller_id, r.notebook_id, r.strategy_version) for r in existing
                if r.controller_id not in TARGETS}
    require(set(parsed) == {'experiments'} and rows[-1] == expected
            and original == LEGACY_BINDINGS and len({r.controller_id for r in rows}) == len(rows)
            and all(r == TARGETS[r.controller_id] for r in existing if r.controller_id in TARGETS)
            and all(r.connection_key == 'PRACTICE_' + r.controller_id[-1].upper() for r in rows),
            'Unexpected registry or existing binding')
    old = private_fields(private)
    prefix = expected.connection_key
    required = {prefix + '_' + k for k in ('ACCOUNT_ID', 'HOME_CURRENCY', 'LOOKBACK_CANDLES')}
    new = ({k: old[k] for k in required if k in old} if extra is None else private_fields(extra))
    pending = bool(required.intersection(old))
    require(set(new) == required and (not pending or new.items() <= old.items())
            and new[prefix + '_HOME_CURRENCY'] == 'AUD' and new[prefix + '_LOOKBACK_CANDLES'] == '5000',
            'Expected only the new AUD private binding with 5000 candles')
    settings = old | new
    accounts = [v for k, v in settings.items() if k.endswith('_ACCOUNT_ID')]
    require(len(set(accounts)) == len(accounts) and all(accounts)
            and all(r.connection_key + '_ACCOUNT_ID' in settings for r in rows),
            'Distinct account bindings are required')
    bound = AccountBinding(expected, _account_connection(settings, prefix, new[prefix + '_ACCOUNT_ID']))
    require(q.account_identity(bound) == account_hash, 'Account differs from the requested binding')
    return combined, private if pending else private + b'\n' + extra, bound


def verify_account(account, binding, manifest):
    require(account.get('status') == 'passed' and account.get('source') == 'practice_get'
            and account.get('account_binding_sha256') == q.account_identity(binding)
            and account.get('home_currency') == 'AUD' and account.get('host') == q.PRACTICE_HOST
            and account['division']['name'] == 'OANDA Australia'
            and account['execution_review']['platform'] == 'native-v20'
            and account['execution_review']['existing_activity'] is False
            and account['execution_review'].get('hedging_enabled') is False,
            'Installation requires a clear intended-account preflight matching the selected profile')
    q._check_indicator_precisions(account, manifest['instrument_display_precisions'])


def service(controller, *, masked=False):
    state = properties(f'nnfx-practice@{controller}.service', SERVICE_KEYS)
    require(state['LoadState'] == ('masked' if masked else 'loaded')
            and state['ActiveState'] in ('inactive', 'failed') and state['MainPID'] == '0'
            and state['Job'] in ('', '0') and not state['DropInPaths'],
            'Controller busy, modified or unavailable. Defer without interrupting it.')
    return state


def timer_states(controllers, new=None):
    timers = {}
    new = (new,) if isinstance(new, str) else new or ()
    for controller in (*controllers, *new):
        service(controller)
        q.host_controls(controller, 'inspect')
        state = properties(q.qualification_timer(controller), TIMER_KEYS)
        active = state['ActiveState'] == 'active'
        require(state['ActiveState'] in ('active', 'inactive') and state['UnitFileState'] in ('enabled', 'disabled')
                and (not active or state['SubState'] == 'waiting')
                and (controller not in new or not active and state['UnitFileState'] == 'disabled'),
                'Unexpected practice schedule state')
        q.schedule_controls(controller, running=active)
        timers[controller] = state
    return timers


def restore(timers, controllers, new):
    for c in controllers:
        if timers[c]['UnitFileState'] == 'enabled':
            run('systemctl', 'enable', q.qualification_timer(c))
        if timers[c]['ActiveState'] == 'active':
            run('systemctl', 'start', q.qualification_timer(c))
    require(timer_states(controllers, new) == timers, 'Timer settings or next launch changed during maintenance')


def write_setup(addition, folder, manifest_hash, account_hash, config_hash, references, capture_at):
    target = addition.experiment
    controller = target.controller_id
    scope = dict(controller_id=controller, notebook_id=target.notebook_id, account_binding_sha256=account_hash,
                 ordinary_activation_authorized=False, ordinary_scheduled_trading_authorized=False)
    execution = dict(scope, account_label=target.notebook_name, practice_host=q.PRACTICE_HOST, manifest_sha256=manifest_hash,
                     strategy_version=target.strategy_version, owner_statement=addition.authority, strategy_changes_authorized=False,
                     trade_2_unit_reduction_authorized=False)
    authority = dict(scope, statement=addition.authority, schedule=q.SCHEDULE)
    references = dict(references, execution_authority=seal(folder, 'execution.json', encoded(execution)))
    plan = dict(version=1, mode='practice', enabled=False, controller_id=controller, notebook_id=target.notebook_id,
                host=q.PRACTICE_HOST, account_binding_sha256=account_hash, manifest_sha256=manifest_hash,
                code_sha256=q.code_identity(), config_sha256=config_hash, kernel=q.host_identity()[1],
                run_id=addition.name + '-' + uuid4().hex[:12], dispatch_at=next_slot(capture_at).isoformat(),
                evidence=references)
    # Keep a disabled record for the backup tool while scheduled checks are pending.
    seal(q.PLAN_DIRECTORY, controller + '.json', encoded(plan))
    context = dict(account_binding_sha256=account_hash, manifest_sha256=manifest_hash, pending_plan=plan,
                   helper_sha256=digest(addition.helper.read_bytes()), capture_at=capture_at.isoformat(),
                   automatic_schedule_authority=seal(folder, 'schedule.json', encoded(authority)))
    path = seal(folder, 'context.json', encoded(context))['path']
    calendar = capture_at.astimezone(NY).strftime('%Y-%m-%d %H:%M:%S America/New_York')
    service_body = (f'[Unit]\nDescription={addition.name} initial account setup\nWants=network-online.target\n'
                    'After=network-online.target time-sync.target\n[Service]\nType=oneshot\nRestart=no\n'
                    'TimeoutStartSec=15min\nUMask=0027\nWorkingDirectory=/opt/nnfx-practice\n'
                    f'ExecStart={PYTHON} -I -B {addition.helper} --controller {controller} --context {path}\n')
    timer_body = (f'[Unit]\nDescription={addition.name} single setup window\n[Timer]\n'
                  f'OnCalendar={calendar}\nUnit={addition.setup}.service\n'
                  'AccuracySec=1s\nRandomizedDelaySec=0\nPersistent=false\n[Install]\nWantedBy=timers.target\n')
    for suffix, body in (('.service', service_body), ('.timer', timer_body)):
        write_new(UNITS / (addition.setup + suffix), body.encode(), uid=0, gid=0, mode=0o644)
    run('systemctl', 'daemon-reload')


def install_code(files, wheel, folder, site):
    with tarfile.open(folder / 'previous-code.tar', 'x') as archive:
        for directory, prefix in ((CODE, 'source'), (site, 'wheel')):
            for name in ('nnfx_practice', 'strategies'):
                archive.add(directory / name, arcname=prefix + '/' + name)
        for path in site.glob('nnfx_practice-*.dist-info'):
            archive.add(path, arcname='wheel/' + path.name)
        archive.add(CODE / 'pyproject.toml', arcname='source/pyproject.toml')
    for name in (*files, 'pyproject.toml'):
        target = CODE / name
        if not target.parent.exists():
            target.parent.mkdir()
            target.parent.chmod(0o755)
        dash.atomic_file(target, (ROOT / name).read_bytes(), 0o644)
    old_mask = os.umask(0o022)
    try:
        run(PYTHON, '-I', '-B', '-m', 'pip', '--isolated', 'install', '--no-cache-dir',
            '--no-index', '--no-deps', '--force-reinstall', '--no-compile', wheel)
    finally:
        os.umask(old_mask)
    for root in (CODE, site):
        for name, expected in files.items():
            path = root / name
            dash.protected_parents(path)
            dash.protected(path)
            require(digest(path.read_bytes()) == expected, 'Installed source or wheel mismatch')


def install_registry(folder, registry, private, previous):
    if private != previous:
        write_new(folder / 'candidate.env', private, uid=0, gid=0, mode=0o600)
        run('install', '-o', 'nnfx-run', '-g', 'nnfx-read', '-m', '0600', folder / 'candidate.env', DATA / '.env')
    seal(folder, 'candidate.toml', registry)
    run('install', '-o', 'root', '-g', 'nnfx-read', '-m', '0640', folder / 'candidate.toml', DATA / 'config.toml')


def install_binding(addition, folder, bound, manifest_hash):
    controller = addition.experiment.controller_id
    version = addition.experiment.strategy_version
    target = DATA / 'strategies' / version
    target.mkdir()
    os.chown(target, 0, pwd.getpwnam('nnfx-run').pw_gid)
    target.chmod(0o750)
    seal(target, 'manifest.json', (ROOT / 'strategies' / version / 'manifest.json').read_bytes())
    write_new(addition.helper, (ROOT / 'deploy/python04_bootstrap.py').read_bytes(), uid=0, gid=0, mode=0o644)
    allowed = [f'/usr/bin/systemctl --no-ask-password {op} {q.qualification_timer(controller)}' for op in ('start', 'stop')]
    allowed += [f'/usr/bin/systemctl --no-ask-password {op} --runtime nnfx-practice@{controller}.service'
                for op in ('mask', 'unmask')]
    text = 'nnfx-run ALL=(root) NOPASSWD: ' + ', '.join(allowed) + '\n'
    write_new(folder / 'maintenance', text.encode(), uid=0, gid=0, mode=0o440)
    run('visudo', '-c', '-f', folder / 'maintenance')
    write_new(addition.policy, text.encode(), uid=0, gid=0, mode=0o440)
    observed = json.loads(writer(str(addition.helper), '--controller', controller, '--writer', 'prepare',
                                 q.account_identity(bound), manifest_hash))
    require(observed == dict(account_binding_sha256=q.account_identity(bound), manifest_sha256=manifest_hash),
            'Installed notebook differs from reviewed binding')


def publish_dashboard(targets, files, config, previous, release):
    destination = dash.RELEASES / release
    destination.mkdir()
    for name in files:
        file = destination / name
        file.parent.mkdir(parents=True, exist_ok=True)
        write_new(file, (ROOT / name).read_bytes(), uid=0, gid=0, mode=0o644)
    for path in (destination, *destination.rglob('*')):
        if path.is_dir():
            path.chmod(0o755)
    require(dash.hashes(dash.file_map(destination)) == files, 'Incomplete dashboard release')
    updated = dict(json.loads(config), base_files=files, trading_files=files)
    try:
        dash.atomic_file(dash.CONFIG, encoded(updated), 0o644)
        dash.select_release(release)
        dash.command('restart', dash.UNIT)
        dash.health()
        dash.verify_host(updated)
        http = dash.build_opener(dash.ProxyHandler({}), dash.NoRedirect())
        notebooks = ['/notebooks/' + r.notebook_id for r in read_registry(DATA).values()]
        for route in ('/controllers', '/notebooks', *notebooks):
            with http.open('http://127.0.0.1:8879' + route, timeout=5) as response:
                body = response.read(dash.MAX_INPUT + 1)
                require(response.status == 200 and len(body) <= dash.MAX_INPUT and b'Notebook unavailable' not in body
                        and all((route not in ('/controllers', '/notebooks') or t.notebook_name.encode() in body)
                                and (not route.endswith(t.notebook_id) or b'Entry filter (C2)' in body)
                                for t in targets),
                        'Practice dashboard verification failed')
    except BaseException:
        dash.select_release(previous)
        dash.atomic_file(dash.CONFIG, config, 0o644)
        dash.command('restart', dash.UNIT)
        raise


def check_baseline(release, registry, private, site):
    """Validate existing plans against the currently installed code."""
    old = release['installed_before']
    for root in (CODE, site):
        for name in old:
            dash.protected_parents(root / name)
            dash.protected(root / name)
        actual = {str(p.relative_to(root)): digest(p.read_bytes())
                  for pkg in ('nnfx_practice', 'strategies') for p in (root / pkg).rglob('*')
                  if p.suffix in ('.py', '.html', '.css', '.sql', '.json') and '__pycache__' not in p.parts}
        require(actual == old, 'Installed files differ from reviewed baseline')
    require(not set(old).difference(release['code_files']), 'This installation may not remove modules')
    settings = private_fields(private)
    originals = {}
    for c, experiment in read_registry(DATA).items():
        raw = originals[c] = q.sealed_bytes(q.PLAN_DIRECTORY / (c + '.json'))
        plan = q._document(raw)
        prefix = experiment.connection_key
        connection = _account_connection(settings, prefix, settings[prefix + '_ACCOUNT_ID'])
        version = experiment.strategy_version
        manifest = q.manifest_for_hash(plan['manifest_sha256'])
        require(plan['code_sha256'] == digest(q.canonical_json(old).encode())
                and plan['config_sha256'] == digest(registry) and plan['notebook_id'] == experiment.notebook_id
                and plan['account_binding_sha256'] == q.account_identity(AccountBinding(experiment, connection))
                and plan['schedule'] == q.SCHEDULE and plan['host'] == q.PRACTICE_HOST
                and manifest['strategy_version'] == version
                and q._document((DATA / 'strategies' / version / 'manifest.json').read_bytes()) == manifest
                and settings[prefix + '_LOOKBACK_CANDLES'] == str(manifest['qualified_total_candle_count']),
                'Existing binding changed')
        updated_plan(plan, c, plan['code_sha256'], {})
        q.automatic_authority(plan)
    # Check native evidence against the previous code before installing this release.
    run(PYTHON, '-I', '-B', '-c', """
import sys
from nnfx_practice import qualification as q
for c in sys.argv[1:]:
    p = q._document(q.sealed_bytes(q.PLAN_DIRECTORY / (c + '.json')))
    q.validate_evidence(p, q._evidence(p))
""", *originals)
    return originals


def refresh_plans(originals, disabled, config_hash, controls):
    for c, raw in originals.items():
        plan = updated_plan(q._document(raw), c, q.code_identity(), controls)
        plan['config_sha256'] = config_hash
        q.validate_evidence(plan, q._evidence(plan))
        q.automatic_authority(plan)
        replace_plan(q.PLAN_DIRECTORY / (c + '.json'), disabled[c], encoded(plan))
        run(PYTHON, '-I', '-B', '-m', 'nnfx_practice.host', 'practice-check', c)


def require_unused(addition):
    target = addition.experiment
    new = target.controller_id
    require(not any((DATA / 'var/notebooks').glob(target.notebook_id + '.*'))
            and not any(os.path.lexists(path) for path in (
                DATA / 'var/qualification' / new, DATA / 'strategies' / target.strategy_version,
                q.PLAN_DIRECTORY / (new + '.json'), addition.helper, addition.policy,
                UNITS / (addition.setup + '.timer'), UNITS / (addition.setup + '.service'))),
            'Existing setup state requires inspection. Never replay setup.')


def preflight(addition, binding, replay):
    package = ROOT / 'strategies' / addition.experiment.strategy_version
    manifest = json.loads((package / 'manifest.json').read_bytes())
    manifest_hash = digest(q.canonical_json(manifest).encode())
    report = (package / 'qualification.json').read_bytes()
    require(digest(report) == manifest['qualification_report_sha256'] and json.loads(report)['status'] == 'passed'
            and (ROOT / replay).read_bytes() == report, 'Strategy replay does not match the release')
    with PracticeBroker(binding) as broker:
        account = check_account(broker, division='OANDA Australia', platform='native-v20',
                                profile_reference=f'Owner-confirmed {addition.name} profile, 13 December 2026')
    verify_account(account, binding, manifest)
    return manifest_hash, report, account


def deploy(additions, release, wheel, extra):
    targets = tuple(a.experiment for a in additions)
    new = tuple(t.controller_id for t in targets)
    both = len(additions) == 2
    now = datetime.now(UTC)
    for moment in (now, now + timedelta(minutes=20)):
        quiet_window(moment, NY)
    require(not Path('/var/lib/nnfx-controller-deploy/pending').exists(), 'Previous deployment needs recovery')
    for addition in additions:
        require_unused(addition)
    user = pwd.getpwnam('nnfx-run')
    info = (DATA / '.env').lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == user.pw_uid
            and info.st_gid == user.pw_gid and stat.S_IMODE(info.st_mode) == 0o600,
            'Unexpected private configuration metadata')
    registry, private = (DATA / 'config.toml').read_bytes(), (DATA / '.env').read_bytes()
    new_registry, new_private = registry, private
    bindings = {}
    for addition in additions:
        expected = (release['identities'][addition.experiment.controller_id] if both
                    else release['account_binding_sha256'])
        new_registry, new_private, bindings[addition] = configuration(
            addition, new_registry, new_private, extra, expected)
    require(not both or new_private == private, 'Combined installation requires both pre-provisioned accounts')
    config_hash = digest(new_registry)
    site, = (CODE / '.venv/lib').glob('python*/site-packages')
    originals = check_baseline(release, registry, private, site)
    config = dash.CONFIG.read_bytes()
    previous = verify_dashboard_before(dash, json.loads(config), release['installed_before'], release['dashboard_before'])
    controllers = tuple(originals)
    timers = timer_states(controllers, new)
    checks = {a: preflight(a, bindings[a], a.name + '-replay.json' if both else 'replay.json')
              for a in additions}
    ident = '-'.join(a.name for a in additions) + '-' + uuid4().hex[:12]
    folder = q.PLAN_DIRECTORY / 'evidence' / ident
    folder.mkdir()
    os.chown(folder, 0, user.pw_gid)
    folder.chmod(0o750)
    print('Protected installation evidence:', folder, flush=True)
    folders, references = {}, {}
    for addition, (_, report, account) in checks.items():
        dest = folder / addition.name if both else folder
        if both:
            dest.mkdir()
            os.chown(dest, 0, user.pw_gid)
            dest.chmod(0o750)
        folders[addition] = dest
        references[addition] = dict(strategy_qualification=seal(dest, 'strategy.json', report),
                                    account_preflight=seal(dest, 'account.json', encoded(account)))
    seal(folder, 'previous-registry.toml', registry)
    seal(folder, 'previous-dashboard.json', config)
    write_new(folder / 'previous.env', private, uid=0, gid=0, mode=0o600)
    for c, raw in originals.items():
        seal(folder, c + '-before.json', raw)
    seal(folder, 'timers-before.json', encoded(timers))
    receipt = dict(status='blocked', previous_dashboard=previous, trading_run_invoked=False)
    excluded = False
    try:
        with ExitStack() as locks:
            for c, experiment in read_registry(DATA).items():
                fd = os.open(experiment.notebook_path(DATA).with_suffix('.lock'), os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK)
                locks.callback(os.close, fd)
                info = os.fstat(fd)
                require(stat.S_ISREG(info.st_mode) and info.st_uid == user.pw_uid and info.st_nlink == 1,
                        'Unexpected notebook lock')
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            require(timer_states(controllers, new) == timers and (DATA / '.env').read_bytes() == private
                    and (DATA / 'config.toml').read_bytes() == registry, 'Host changed during preparation')
            before = file_fingerprints()
            seal(folder, 'records-before.json', encoded(before))
            excluded = True
            for c in timers:
                run('systemctl', 'disable', '--now', q.qualification_timer(c))
                run('systemctl', 'mask', '--runtime', f'nnfx-practice@{c}.service')
                service(c, masked=True)
            disabled = {}
            for c, raw in originals.items():
                body = encoded(dict(q._document(raw), enabled=False))
                replace_plan(q.PLAN_DIRECTORY / (c + '.json'), digest(raw), body)
                disabled[c] = digest(body)
            install_code(release['code_files'], wheel, folder, site)
            install_registry(folder, new_registry, new_private, private)
            for addition in additions:
                install_binding(addition, folders[addition], bindings[addition], checks[addition][0])
            for c in timers:
                run('systemctl', 'unmask', '--runtime', f'nnfx-practice@{c}.service')
            host = folder / 'host.json'
            run(PYTHON, '-I', '-B', ROOT / 'tests/check_m09_system.py',
                '--preserve-existing-notebooks', '--output', host, timeout=600)
            controls = json.loads(host.read_bytes())
            require(controls['cleanup_errors'] == [] and controls['results']['fixture_checks_passed'] is True
                    and controls['results']['actual_notebook_files_preserved'] is True and not controls['broker_requests'],
                    'Native host controls or record preservation failed')
            controls_ref = seal(folder, 'controls.json', host.read_bytes())
            refresh_plans(originals, disabled, config_hash, controls_ref)
            capture_at = next_slot(datetime.now(UTC))
            for addition in additions:
                references[addition]['m09_controller_controls'] = controls_ref
                write_setup(addition, folders[addition], checks[addition][0], q.account_identity(bindings[addition]),
                            config_hash, references[addition], capture_at)
            publish_dashboard(targets, release['code_files'], config, previous, 'dashboard-' + ident)
            after = file_fingerprints()
            require(all(after.get(name) == info for name, info in before.items())
                    and all(Path(name).name.startswith(tuple(t.notebook_id + '.' for t in targets))
                            for name in after.keys() - before.keys())
                    and (DATA / '.env').read_bytes() == new_private and (DATA / 'config.toml').read_bytes() == new_registry,
                    'History, claims or bindings changed')
            quiet_window(datetime.now(UTC), NY)
            receipt.update(records_preserved=True, capture_at=capture_at.isoformat())
        restore(timers, controllers, new)
        excluded = False
        receipt['prior_schedules_restored'] = True
        units = [a.setup + '.timer' for a in additions]
        run('systemctl', 'enable', '--now', *units)
        receipt['setup_timers'] = {unit: properties(unit, TIMER_KEYS) for unit in units}
        for unit, state in receipt['setup_timers'].items():
            require(state['ActiveState'] == 'active' and state['SubState'] == 'waiting'
                    and state['UnitFileState'] == 'enabled' and state['Unit'] == unit.removesuffix('.timer') + '.service'
                    and state['NextElapseUSecRealtime'] and not state['DropInPaths'], 'Setup scheduling needs inspection')
        receipt['status'] = 'awaiting scheduled candle checks and Q0'
    except BaseException as error:
        receipt['error'] = type(error).__name__
        if excluded:
            receipt['exclusion_errors'] = []
            for c in timers:
                for args in (('disable', '--now', q.qualification_timer(c)),
                             ('mask', '--runtime', f'nnfx-practice@{c}.service')):
                    try:
                        run('systemctl', *args)
                    except Exception:
                        receipt['exclusion_errors'].append(list(args))
        raise
    finally:
        seal(folder, 'installation.json', encoded(receipt))
    print(receipt['status'], receipt['capture_at'])


def main(addition):
    require(os.geteuid() == 0, 'Administrator installation is required')
    os.umask(0o077)
    release, wheel = verify_release(ROOT)
    require(q.code_hashes() == release['code_files'], 'Release code mismatch')
    if addition == HILBERT and sys.argv[1:] == ['--both']:
        additions, extra = (HILBERT, BANDPASS), None
    else:
        require(len(sys.argv) == 1, 'Unexpected installer arguments')
        info = os.fstat(sys.stdin.fileno())
        require(stat.S_ISREG(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o600
                and info.st_nlink == 1 and 0 < info.st_size <= 4096, 'Redirect a private mode-0600 settings file')
        additions, extra = (addition,), sys.stdin.buffer.read(4097)
    with dash.locked():
        deploy(additions, release, wheel, extra)


if __name__ == '__main__':
    main(HILBERT)
