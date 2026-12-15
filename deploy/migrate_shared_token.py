"""One-time protected migration for the installed Python 01–03 controllers.

The input is the private five-account settings file. Only 01–03 are registered.
This never invokes a trading service, adds a controller or changes a strategy.
"""

from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
import fcntl
import json
import os
from pathlib import Path
import pwd
import stat
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    if os.geteuid() or not sys.flags.isolated or not __debug__ or len(sys.argv) != 1:
        sys.exit('Run the protected migration as administrator with python3 -I -B')
    for parent in (ROOT, *ROOT.parents):
        if parent.stat().st_uid != 0 or parent.stat().st_mode & 0o022:
            sys.exit('Extract the verified release into a private root-owned directory')
    sys.path.insert(0, str(ROOT))

from deploy import add_python04 as host
from deploy.add_python03 import private_fields
from deploy.python04_bootstrap import NY, PYTHON, TARGETS, encoded, require, run, seal, writer
from deploy.single_practice_mode import CODE, CONTROLLERS, DATA, verify_dashboard_before, verify_release
from deploy.upgrade_m10 import file_fingerprints, quiet_window
from nnfx_practice import qualification as q
from nnfx_practice.config import AccountBinding, _account_connection, read_registry
from nnfx_practice.preflight import check_access
from tests.arm_m10_qualification import replace_plan, write_new


CHANGES = {'nnfx_practice/config.py', 'nnfx_practice/preflight.py'}
FIELDS = ('ACCOUNT_ID', 'HOME_CURRENCY', 'LOOKBACK_CANDLES')


def candidate_bindings(registry, previous, proposed, expected):
    """Pin all five identities and retain every installed non-token field."""
    require(set(registry) == set(CONTROLLERS), 'Unexpected controller registry')
    old, new = private_fields(previous), private_fields(proposed)
    installed = {e.connection_key + '_' + key for e in registry.values() for key in FIELDS}
    legacy = {e.connection_key + '_TOKEN' for e in registry.values()}
    experiments = registry | TARGETS
    fields = {e.connection_key + '_' + key for e in experiments.values() for key in FIELDS}
    require(set(old) == installed | legacy and set(new) == fields | {'PRACTICE_TOKEN'}
            and all(old[k] == new[k] for k in installed), 'Expected original configuration and unchanged account fields')
    bindings = []
    for controller, experiment in experiments.items():
        prefix = experiment.connection_key
        account = new[prefix + '_ACCOUNT_ID']
        binding = AccountBinding(experiment, _account_connection(new, prefix, account))
        require(q.account_identity(binding) == expected[controller]
                and (controller not in TARGETS or new[prefix + '_LOOKBACK_CANDLES'] == '5000'),
                'Private binding differs from the reviewed controller')
        bindings.append(binding)
    require(len({b.connection.account_id for b in bindings}) == 5, 'Expected five distinct practice accounts')
    return bindings


def require_access(report, bindings):
    rows = report.get('accounts', [])
    require(report.get('status') == 'passed' and len(rows) == len(bindings) == 3,
            'Access to all three installed accounts is required')
    for row, binding in zip(rows, bindings, strict=True):
        require(row.get('controller_id') == binding.experiment.controller_id
                and row.get('account_binding_sha256') == q.account_identity(binding)
                and row.get('source') == 'practice_get' and row.get('host') == q.PRACTICE_HOST
                and row.get('http_status') == 200 and row.get('status') == 'passed',
                'Writer verification did not match the registered account')


def private_file(path, user):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as f:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o600
                and info.st_nlink == 1 and info.st_uid == user.pw_uid and info.st_gid == user.pw_gid
                and 0 < info.st_size <= 4096, 'Unexpected private file metadata')
        return f.read(4097)


def replace_private(user, previous, proposed):
    path = DATA / '.env'
    temp = DATA / ('.env-' + uuid4().hex)
    write_new(temp, proposed, uid=user.pw_uid, gid=user.pw_gid, mode=0o600)
    try:
        require(private_file(path, user) == previous and private_file(temp, user) == proposed,
                'Settings changed during maintenance')
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    require(private_file(path, user) == proposed, 'Installed settings differ')


def deploy(release, wheel, proposed):
    now = datetime.now(UTC)
    for moment in (now, now + timedelta(minutes=20)):
        quiet_window(moment, NY)
    before, after = release['installed_before'], release['code_files']
    require(q.code_hashes() == after and before.keys() == after.keys()
            and {name for name in after if after[name] != before[name]} == CHANGES,
            'Only the shared token loader and access checker may change')
    require(not Path('/var/lib/nnfx-controller-deploy/pending').exists(), 'Pending controller recovery')
    user = pwd.getpwnam('nnfx-run')
    registry = read_registry(DATA)
    raw = (DATA / 'config.toml').read_bytes()
    previous = private_file(DATA / '.env', user)
    bindings = candidate_bindings(registry, previous, proposed, release['identities'])
    active = [b for b in bindings if b.experiment.controller_id in CONTROLLERS]
    site, = (CODE / '.venv/lib').glob('python*/site-packages')
    originals = host.check_baseline(release, raw, proposed, site)
    dashboard = host.dash.CONFIG.read_bytes()
    verify_dashboard_before(host.dash, json.loads(dashboard), before, release['dashboard_before'])
    timers = host.timer_states(CONTROLLERS)
    require(all(s['ActiveState'] == 'active' and s['UnitFileState'] == 'enabled'
                for s in timers.values()), 'Expected the three reviewed active schedules')
    require_access(check_access(active), active)
    folder = q.PLAN_DIRECTORY / 'evidence' / ('shared-token-' + uuid4().hex[:12])
    folder.mkdir()
    os.chown(folder, 0, user.pw_gid)
    folder.chmod(0o750)
    print('Protected migration evidence', folder, flush=True)
    write_new(folder / 'previous.env', previous, uid=0, gid=0, mode=0o600)
    seal(folder, 'dashboard-before.json', dashboard)
    seal(folder, 'timers-before.json', encoded(timers))
    for controller, content in originals.items():
        seal(folder, controller + '-before.json', content)
    receipt = dict(status='blocked', trading_run_invoked=False, controller_additions=0)
    excluded = False
    try:
        with ExitStack() as locks:
            for experiment in registry.values():
                lock = experiment.notebook_path(DATA).with_suffix('.lock')
                fd = os.open(lock, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK)
                locks.callback(os.close, fd)
                info = os.fstat(fd)
                require(stat.S_ISREG(info.st_mode) and info.st_uid == user.pw_uid and info.st_nlink == 1,
                        'Unexpected notebook lock')
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            require(host.timer_states(CONTROLLERS) == timers and private_file(DATA / '.env', user) == previous
                    and (DATA / 'config.toml').read_bytes() == raw and host.dash.CONFIG.read_bytes() == dashboard,
                    'Host changed before migration')
            records = file_fingerprints()
            seal(folder, 'records-before.json', encoded(records))
            excluded = True
            for c in CONTROLLERS:
                run('systemctl', 'disable', '--now', q.qualification_timer(c))
                run('systemctl', 'mask', '--runtime', f'nnfx-practice@{c}.service')
                host.service(c, masked=True)
            disabled = {}
            for c, content in originals.items():
                body = encoded(dict(q._document(content), enabled=False))
                replace_plan(q.PLAN_DIRECTORY / (c + '.json'), host.digest(content), body)
                disabled[c] = host.digest(body)
            host.install_code(after, wheel, folder, site)
            replace_private(user, previous, proposed)
            # Read through the installed package and service identity before restoring plans.
            report = json.loads(writer('-c',
                'import os; os.chdir("/var/lib/nnfx-practice"); '
                'from nnfx_practice.preflight import main; raise SystemExit(main(["--access"]))'))
            require_access(report, active)
            seal(folder, 'writer-access.json', encoded(report))
            for c in CONTROLLERS:
                run('systemctl', 'unmask', '--runtime', f'nnfx-practice@{c}.service')
            probe = folder / 'host.json'
            run(PYTHON, '-I', '-B', ROOT / 'tests/check_m09_system.py',
                '--preserve-existing-notebooks', '--output', probe, timeout=600)
            controls = json.loads(probe.read_bytes())
            require(controls['cleanup_errors'] == [] and controls['results']['fixture_checks_passed'] is True
                    and controls['results']['actual_notebook_files_preserved'] is True and not controls['broker_requests'],
                    'Native controls or notebook preservation failed')
            controls_ref = seal(folder, 'controls.json', probe.read_bytes())
            host.refresh_plans(originals, disabled, host.digest(raw), controls_ref)
            config = dict(json.loads(dashboard), trading_files=after)
            host.dash.atomic_file(host.dash.CONFIG, encoded(config), 0o644)
            host.dash.verify_host(config)
            require(file_fingerprints() == records and private_file(DATA / '.env', user) == proposed
                    and (DATA / 'config.toml').read_bytes() == raw, 'Post-migration verification failed')
            quiet_window(datetime.now(UTC), NY)
        host.restore(timers, CONTROLLERS, None)
        excluded = False
        receipt.update(status='passed', records_preserved=True, prior_schedules_restored=True)
    except BaseException as failure:
        receipt['error'] = type(failure).__name__
        if excluded:
            receipt['exclusion_errors'] = []
            for c in CONTROLLERS:
                for args in (('disable', '--now', q.qualification_timer(c)),
                             ('mask', '--runtime', f'nnfx-practice@{c}.service')):
                    try:
                        run('systemctl', *args)
                    except Exception:
                        receipt['exclusion_errors'].append(list(args))
        raise
    finally:
        seal(folder, 'migration.json', encoded(receipt))
    print('Shared token installed. Python 01–03 verified and prior schedules restored. Python 04–05 remain offline.')


if __name__ == '__main__':
    os.umask(0o077)
    release, wheel = verify_release(ROOT)
    source = Path('/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/shared-token/root/.env')
    require(run('findmnt', '-rn', '-M', '/mnt/nnfx-ssd', '-o', 'UUID').strip()
            == '04e74089-e8ef-48cb-8370-dd3074592c2c', 'Unexpected SSD')
    with host.dash.locked():
        deploy(release, wheel, private_file(source, pwd.getpwnam('codexdev')))
