"""Root-owned controller rollout. The caller supplies only bounded application file data."""
import fcntl
import json
import os
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from pathlib import Path
import pwd
import stat
import sys
from uuid import uuid4

# The installer copies this entire toolchain to an administrator-owned directory.
# These imports must never resolve against the mutable trading installation.
TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
from deploy import controller_update as update, dashboard_deploy as dash
from deploy.single_practice_mode import SERVICE_KEYS, TIMER_KEYS, command, properties, updated_plan
from deploy.upgrade_m10 import file_fingerprints, quiet_window
from nnfx_practice import qualification as q
from nnfx_practice.config import read_registry
from nnfx_practice.retirement import phase as retirement_phase
from tests.arm_m10_qualification import replace_plan, write_new
from tests.check_m09_system import writer_files

CODE = Path('/opt/nnfx-practice')
DATA = Path('/var/lib/nnfx-practice')
PYTHON = CODE / '.venv/bin/python'
STATE = Path('/var/lib/nnfx-controller-deploy')
ARCHIVES = Path('/etc/nnfx-practice/upgrades')
WRITER = ('/usr/bin/systemd-run', '--quiet', '--pipe', '--wait', '--collect',
           '-p', 'User=nnfx-run', '-p', 'Group=nnfx-read', '-p', 'PrivateNetwork=yes',
           '-p', 'ProtectSystem=strict', '-p', 'ProtectHome=yes', '-p', 'NoNewPrivileges=yes')
INSPECT = (*WRITER, '-p', f'InaccessiblePaths={DATA}/.env {DATA}/var/notebooks {DATA}/var/qualification')


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def encoded(obj):
    return (json.dumps(obj, indent=2) + '\n').encode()


def ctl(*args):
    command('/usr/bin/systemctl', '--no-ask-password', *args)


def service(c, *, masked=False):
    s = properties(f'nnfx-practice@{c}.service', SERVICE_KEYS)
    require(s['LoadState'] == ('masked' if masked else 'loaded') and s['ActiveState'] in ('inactive', 'failed')
            and s['MainPID'] == '0' and s['Job'] in ('', '0') and not s['DropInPaths'],
            'Controller busy, masked or modified: ' + c)
    return s


def timer(c):
    return properties(q.qualification_timer(c), TIMER_KEYS)


def check_units(controllers):
    # An unexpected loaded instance could also be using the shared package.
    units = command('/usr/bin/systemctl', '--no-legend', '--no-pager', '--plain', '--all', '--full',
                    'list-units', 'nnfx-practice@*.service', 'nnfx-practice-qualification@*.timer',
                    'nnfx-practice@*.timer')
    allowed = {name for c in controllers for name in (
        f'nnfx-practice@{c}.service', f'nnfx-practice@{c}.timer', q.qualification_timer(c))}
    for row in units.splitlines():
        if row.strip():
            require(row.split()[0] in allowed, 'Unregistered loaded controller unit')


def timer_contract(c, t):
    require(t['LoadState'] == 'loaded' and t['Job'] in ('', '0') and not t['DropInPaths']
            and t['ActiveState'] in ('inactive', 'active') and t['UnitFileState'] in ('enabled', 'disabled')
            and t['Unit'] == f'nnfx-practice@{c}.service' and t['Persistent'] == 'no'
            and t['AccuracyUSec'] == '1s' and t['RandomizedDelayUSec'] == '0'
            and t['TimersCalendar'].count('OnCalendar=') == 1
            and 'OnCalendar=' + q.SCHEDULE + ' ;' in t['TimersCalendar'], 'Unexpected schedule for ' + c)
    triggers = properties(f'nnfx-practice@{c}.service', ['TriggeredBy']).get('TriggeredBy', '').split()
    for trigger in triggers:
        if trigger != q.qualification_timer(c):
            other = properties(trigger, ['ActiveState', 'Job'])
            require(other['ActiveState'] == 'inactive' and other['Job'] in ('', '0'), 'Another trigger is active')


def restore(timers):
    for c, t in timers.items():
        if t['UnitFileState'] == 'enabled':
            ctl('enable', q.qualification_timer(c))
        if t['ActiveState'] == 'active':
            ctl('start', q.qualification_timer(c))


def exclude(controllers):
    errors = []
    for c in controllers:
        for args in (('disable', '--now', q.qualification_timer(c)), ('mask', '--runtime', f'nnfx-practice@{c}.service')):
            try:
                ctl(*args)
            except Exception:
                errors.append(list(args))
    return errors


def install_bytes(path, raw):
    info = path.stat()
    dash.atomic_file(path, raw, stat.S_IMODE(info.st_mode))
    # Python can cache same-length modules by whole-second mtime.
    if path.suffix == '.py' and int(path.stat().st_mtime) == int(info.st_mtime):
        timestamp = (int(info.st_mtime) + 1) * 10**9
        os.utime(path, ns=(timestamp, timestamp))


def host_fixture(archive, new):
    expected = archive / 'expected-files.json'
    report = archive / 'native-host-controls.json'
    dash.atomic_file(expected, encoded(new), 0o644)
    # Isolated system Python imports the supervisor and its libraries from the fixed installation.
    harness = ('import sys; sys.path.insert(0, sys.argv.pop(1)); '
               'from tests.check_m09_system import main; sys.exit(main())')
    command('/usr/bin/python3', '-ISB', '-c', harness, TOOLS, '--preserve-existing-notebooks',
            '--expected-code', expected, '--output', report, timeout=660)
    raw = report.read_bytes()
    controls = json.loads(raw)
    require(controls.get('broker_requests') == 0 and controls.get('cleanup_errors') == []
            and controls['results'].get('fixture_checks_passed') is True
            and controls['results'].get('actual_notebook_files_preserved') is True
            and controls['deployed_source_hashes'] == new, 'Native host checks failed')
    return dict(path=str(report), sha256=update.digest(raw), status='passed')


def registry_snapshot():
    """Discover scope from the installed registry and the complete set of sealed plans."""
    path = DATA / 'config.toml'
    with writer_files():
        # The registry is root-owned, but its parent belongs to the writer.
        dash.protected(path)
        before = path.lstat()
        raw = path.read_bytes()
        registry = read_registry(DATA)
        after = path.lstat()
        require(os.path.samestat(before, after) and before.st_ctime_ns == after.st_ctime_ns
                and raw == path.read_bytes(), 'Registry changed during discovery')
        fd = os.open(DATA / '.env', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as private:
            info = os.fstat(fd)
            require(stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid() and info.st_nlink == 1
                    and stat.S_IMODE(info.st_mode) == 0o600, 'Unexpected private settings file')
            private_hash = update.digest(private.read())
    require(registry and all(q._RUN.fullmatch(c) for c in registry), 'Invalid controller registry')
    dash.protected_parents(q.PLAN_DIRECTORY)
    dash.protected(q.PLAN_DIRECTORY, directory=True)
    names = {path.name for path in q.PLAN_DIRECTORY.iterdir() if path.suffix == '.json'}
    require(names == {c + '.json' for c in registry}, 'Registry and protected plan set differ')
    return registry, update.digest(raw), private_hash


def lock_notebook(locks, experiment):
    c = experiment.controller_id
    writer = pwd.getpwnam('nnfx-run')
    with writer_files():
        notebook = experiment.notebook_path(DATA)
        require(notebook.is_file(), 'Missing registered notebook: ' + c)
        fd = os.open(notebook.with_suffix('.lock'), os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK)
        locks.callback(os.close, fd)
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == writer.pw_uid,
                'Unexpected notebook lock')
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    return fd


def renew(plan, experiment, code_id, ref):
    state = retirement_phase(plan, experiment)
    if state == 'archived':
        return plan
    require(state in ('active', 'disabled'), 'Recover unfinished retirement before deployment')
    if state == 'disabled':
        # Preserve the revocation and original evidence while renewing current code controls.
        return {**plan, 'code_sha256': code_id,
                'evidence': {**plan['evidence'], 'm09_controller_controls': ref}}
    return updated_plan(plan, experiment.controller_id, code_id, ref)


def validate_plan(plan, experiment, code_id, registry_hash):
    c = experiment.controller_id
    if retirement_phase(plan, experiment) == 'archived':
        return
    renew(plan, experiment, code_id, {})
    require(plan['code_sha256'] == code_id and plan['config_sha256'] == registry_hash
            and plan['notebook_id'] == experiment.notebook_id, 'Plan or registry baseline changed')
    require(plan.get('host') == q.PRACTICE_HOST and plan.get('schedule') == q.SCHEDULE
            and not plan.get('initialization_only'), 'Expected recurring practice authority')
    # Read only data covered by the protected trading release. A future strategy
    # can be provisioned independently of the supervisor's frozen Python imports.
    version = experiment.strategy_version
    manifest = q._document(q.sealed_bytes(CODE / 'strategies' / version / 'manifest.json'))
    require(manifest.get('strategy_version') == version, 'Strategy differs from registry')
    q.validate_manifest_evidence(plan, q._evidence(plan), manifest)
    q.automatic_authority(plan)


def verify_bindings(controllers):
    # Use the installed runtime only as the isolated writer. Never capture private values.
    program = """
from nnfx_practice.config import load_binding
from nnfx_practice import qualification as q
import sys
for c in sys.argv[1:]:
    plan = q._document(q.sealed_bytes(q.PLAN_DIRECTORY / (c + '.json')))
    b = (load_binding(q.DATA_ROOT, c, allow_disabled=True) if 'retirement' in plan
         else load_binding(q.DATA_ROOT, c))
    q.validate_strategy(b)
    if (q.account_identity(b) != plan['account_binding_sha256']
        or b.manifest.hash != plan['manifest_sha256']
        or b.experiment.notebook_id != plan['notebook_id']):
        sys.exit(1)
print('verified')
"""
    try:
        result = command(*WRITER, '-p', f'InaccessiblePaths={DATA}/var/notebooks {DATA}/var/qualification',
                         '--', PYTHON, '-IB', '-c', program, *controllers)
    except Exception:
        # Discard output and command diagnostics from the private settings check.
        raise ValueError('Installed binding inspection failed') from None
    require(result.strip() == 'verified', 'Installed account, notebook or strategy binding changed')


def check_scope(snapshot, plans):
    require(registry_snapshot() == snapshot, 'Registry or private settings changed')
    check_units(plans)
    for c, raw in plans.items():
        require(q.sealed_bytes(q.PLAN_DIRECTORY / (c + '.json')) == raw, 'Protected plan changed: ' + c)


def check_window():
    now = datetime.now(UTC)
    quiet_window(now, q.NY)
    quiet_window(now + timedelta(minutes=12), q.NY)


def deploy(base, files, *, verify_setup=False, publish=None):
    q.CODE_ROOT = CODE  # Hash installed bytes; execute only the fixed verifier.
    check_window()
    for directory in (STATE, ARCHIVES):
        dash.protected_parents(directory)
        dash.protected(directory, directory=True)
    pending = STATE / 'pending'
    with dash.locked(), ExitStack() as locks:
        require(not os.path.lexists(pending), 'An incomplete rollout requires administrator recovery')
        config_raw = dash.CONFIG.read_bytes()
        config = json.loads(config_raw)
        dash.verify_host(config)
        old = config['trading_files']
        require(base == update.identity(old), 'Stale controller baseline; prepare the update again')
        # Locate the installed pure-Python wheel without running its interpreter as root.
        site, = (CODE / '.venv/lib').glob('python*/site-packages')
        dash.protected_parents(site)
        dash.protected(site, directory=True)
        for directory in (CODE, site):
            for name in old:
                dash.protected_parents(directory / name)
                dash.protected(directory / name)
            require(update.hashes(directory) == old, 'Installed source/package differs from protected baseline')
            for name in files.keys() - old.keys():
                path = directory / name
                dash.protected_parents(path)
                require(not os.path.lexists(path), 'Unexpected existing module')
        old_files = {name: (CODE / name).read_bytes() for name in files if name in old}
        require(all(data is not None or name in old for name, data in files.items()), 'Unknown module removal')
        changes = {name: data for name, data in files.items() if old_files.get(name) != data}
        new = old.copy()
        for name, body in changes.items():
            if body is None:
                del new[name]
            else:
                new[name] = update.digest(body)
        new_id = update.identity(new)
        record, = site.glob('nnfx_practice-*.dist-info/RECORD')
        dash.protected_parents(record)
        dash.protected(record)
        old_record = record.read_bytes()
        new_record = update.updated_record(old_record, old_files, changes)
        snapshot = registry_snapshot()
        registry, registry_hash, _ = snapshot
        controllers = tuple(sorted(registry))
        original, plans = {}, {}
        for c in controllers:
            original[c] = q.sealed_bytes(q.PLAN_DIRECTORY / (c + '.json'))
            plans[c] = q._document(original[c])
            validate_plan(plans[c], registry[c], base, registry_hash)

        states = {c: retirement_phase(plans[c], registry[c]) for c in controllers}
        check_units(controllers)
        before_timers = {c: timer(c) for c in controllers}
        before_services = {c: service(c) for c in controllers}
        writer = pwd.getpwnam('nnfx-run')
        for c in controllers:
            timer_contract(c, before_timers[c])
            q.host_controls(c, 'inspect')
            if states[c] != 'active':
                require(before_timers[c]['ActiveState'] == 'inactive' and before_timers[c]['UnitFileState'] == 'disabled',
                        'Retired schedule must remain stopped')
            lock_notebook(locks, registry[c])
        renewable = tuple(c for c in controllers if states[c] != 'archived')
        verify_bindings(renewable)
        check_scope(snapshot, original)
        if verify_setup:
            require(not changes, 'Installation verification only accepts the installed code')
            archive = ARCHIVES / ('controller-setup-' + uuid4().hex)
            archive.mkdir(mode=0o700)
            print('Verifying the candidate supervisor with synthetic system services. Evidence: ' + str(archive), flush=True)
            with writer_files():
                history = file_fingerprints()
            try:
                ref = host_fixture(archive, old)
                for c in controllers:
                    preview = renew(plans[c], registry[c], base, ref)
                    validate_plan(preview, registry[c], base, registry_hash)
                    require(q.sealed_bytes(q.PLAN_DIRECTORY / (c + '.json')) == original[c]
                            and timer(c) == before_timers[c], 'Controller plan or schedule changed during verification')
                    current = service(c)
                    require(all(current[k] in ('', before_services[c][k]) for k in ('ExecMainStartTimestamp', 'InvocationID')),
                            'Unexpected invocation during verification')
                with writer_files():
                    require(file_fingerprints() == history, 'Notebook history changed during verification')
                check_scope(snapshot, original)
                require(dash.CONFIG.read_bytes() == config_raw, 'Deployment configuration changed')
                check_window()
                if publish is not None:
                    publish()  # Candidate passed under the same deployment and notebook locks.
            except Exception as error:
                if hasattr(error, 'command_details'):
                    dash.atomic_file(archive / 'failed-command.json', encoded(error.command_details), 0o600)
                raise
            print(f'Verified native controls and preserved {len(controllers)} controllers.')
            return
        if not changes:
            print(f'Already installed. Plans, services and schedules passed preflight for {len(controllers)} controllers.')
            return
        with writer_files():
            before_history = file_fingerprints()
        previous_release = dash.active_release()
        archive = ARCHIVES / ('controller-' + uuid4().hex)
        archive.mkdir(mode=0o750)
        os.chown(archive, 0, writer.pw_gid)
        archive.chmod(0o750)
        def save(name, data):
            write_new(archive / name, data, uid=0, gid=0, mode=0o600)
        save('old-record', old_record)
        save('old-dashboard-config.json', config_raw)
        save('history-before.json', encoded(before_history))
        for name in changes.keys() & old_files.keys():
            save(Path(name).name, old_files[name])
        (archive / 'plans').mkdir(mode=0o700)
        for c in controllers:
            save('plans/' + c + '.json', original[c])
        sync_directory(archive / 'plans')
        receipt = dict(archive=str(archive), base=base, target=new_id, modules=sorted(changes),
                       additions=sorted(changes.keys() - old_files.keys()),
                       controllers=controllers, registry_sha256=registry_hash,
                       timers=before_timers, services=before_services)
        def phase(label):
            receipt.update(phase=label, at=datetime.now(UTC).isoformat())
            dash.atomic_file(archive / 'receipt.json', encoded(receipt), 0o640)
        phase('prepared')
        sync_directory(archive)
        sync_directory(archive.parent)
        check_window()
        check_scope(snapshot, original)
        for c in controllers:
            require(timer(c) == before_timers[c] and service(c) == before_services[c],
                    'Service or timer changed during preparation: ' + c)
        write_new(pending, encoded({'archive': str(archive)}), uid=0, gid=0, mode=0o600)
        sync_directory(STATE)
        try:
            for c in controllers:
                ctl('disable', '--now', q.qualification_timer(c))
                ctl('mask', '--runtime', f'nnfx-practice@{c}.service')
                service(c, masked=True)
            disabled = original.copy()
            for c in renewable:
                disabled[c] = encoded(dict(plans[c], enabled=False))
                replace_plan(q.PLAN_DIRECTORY / (c + '.json'), update.digest(original[c]), disabled[c])
            check_scope(snapshot, disabled)
            phase('excluded')
            for directory in (CODE, site):
                for name, raw in changes.items():
                    path = directory / name
                    if raw is None:
                        path.unlink()
                    elif name in old:
                        install_bytes(path, raw)
                    else:
                        write_new(path, raw, uid=0, gid=0, mode=0o644)
                sync_directory(directory / 'nnfx_practice')
                require(update.hashes(directory) == new, 'Installed file verification failed')
            install_bytes(record, new_record)
            sync_directory(record.parent)
            for c in controllers:
                ctl('unmask', '--runtime', f'nnfx-practice@{c}.service')
                service(c)
            phase('running native host checks')
            print('Running isolated host checks. Recovery archive: ' + str(archive), flush=True)
            ref = host_fixture(archive, new)
            check_scope(snapshot, disabled)
            installed = original.copy()
            for c in renewable:
                plan = renew(plans[c], registry[c], new_id, ref)
                validate_plan(plan, registry[c], new_id, registry_hash)
                installed[c] = encoded(plan)
                replace_plan(q.PLAN_DIRECTORY / (c + '.json'), update.digest(disabled[c]), installed[c])
                check = command(*INSPECT, '--', PYTHON, '-IB', '-m', 'nnfx_practice.host', 'practice-check', c)
                require(json.loads(check).get('plan_valid') is True, 'Installed plan inspection failed')
            require(dash.CONFIG.read_bytes() == config_raw and dash.active_release() == previous_release,
                    'Dashboard baseline changed concurrently')
            refreshed = {**config, 'trading_files': new}
            dash.atomic_file(dash.CONFIG, encoded(refreshed), 0o644)
            sync_directory(dash.CONFIG.parent)
            dash.verify_host(refreshed)
            verify_bindings(renewable)
            with writer_files():
                require(file_fingerprints() == before_history, 'Notebook history changed')
            check_scope(snapshot, installed)
            receipt.update(controls=ref, history_preserved=True, bindings_preserved=True,
                           dashboard_release=previous_release)
            quiet_window(datetime.now(UTC), q.NY)
            restore(before_timers)
            for c in controllers:
                require(timer(c) == before_timers[c], 'Timer settings or next launch changed')
                s = service(c)
                require(all(s[k] in ('', before_services[c][k]) for k in ('ExecMainStartTimestamp', 'InvocationID')),
                        'Unexpected controller invocation')
            check_scope(snapshot, installed)
            receipt['schedules_restored'] = True
            phase('completed')
            sync_directory(archive)
            pending.unlink()
            sync_directory(STATE)
        except BaseException as error:
            receipt['exclusion_errors'] = exclude(controllers)
            receipt['failure_type'] = type(error).__name__
            if hasattr(error, 'command_details'):
                save('failed-command.json', encoded(error.command_details))
            phase('failed')
            raise RuntimeError('Rollout failed; administrator recovery receipt: ' + str(archive / 'receipt.json')) from None
    print('Controller update verified. Receipt: ' + str(archive / 'receipt.json'))


def verify_installation(publish):
    name = 'nnfx_practice/qualification.py'
    installed = json.loads(dash.CONFIG.read_bytes())['trading_files']
    deploy(update.identity(installed), {name: (CODE / name).read_bytes()}, verify_setup=True, publish=publish)


def main():
    require(os.geteuid() == 0 and len(sys.argv) == 1, 'Expected the administrator-installed no-argument helper')
    os.umask(0o077)
    os.chdir('/')
    base, files = update.request(sys.stdin.buffer.read(update.MAX_INPUT + 1))
    deploy(base, files)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, RuntimeError, OSError, KeyError) as failure:
        sys.exit(str(failure))
