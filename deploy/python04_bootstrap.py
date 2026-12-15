"""Read-only setup, guarded Q0 and a future timer for one C2 account."""

import argparse
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import pwd
import stat
import subprocess
from zoneinfo import ZoneInfo

from nnfx_practice import qualification as q
from nnfx_practice.broker import PracticeBroker
from nnfx_practice.candles import capture_daily_candles
from nnfx_practice.config import Experiment, load_binding
from nnfx_practice.control import controller_exclusion
from nnfx_practice.notebook import open_notebook, open_readonly
from nnfx_practice.preflight import check_account, check_candles
from nnfx_practice.strategy import select_strategy


PYTHON04 = Experiment('practice-d', 'notebook-d', 'Python 4 - Vector Trend', 'vector_eye_hilbert_v1', 'PRACTICE_D')
PYTHON05 = Experiment('practice-e', 'notebook-e', 'Python 5 - Vector Trend', 'vector_eye_bandpass_v1', 'PRACTICE_E')
TARGETS = {item.controller_id: item for item in (PYTHON04, PYTHON05)}
PYTHON = Path('/opt/nnfx-practice/.venv/bin/python')
NY = ZoneInfo('America/New_York')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def encoded(document):
    return (json.dumps(document, indent=2, allow_nan=False) + '\n').encode()


def seal(folder, name, body):
    path = folder / name
    with path.open('xb') as stream:
        stream.write(body)
        stream.flush()
        os.fchown(stream.fileno(), 0, pwd.getpwnam('nnfx-run').pw_gid)
        os.fchmod(stream.fileno(), 0o640)
        os.fsync(stream.fileno())
    return dict(path=str(path), sha256=sha256(body).hexdigest(), status='passed')


def run(*args, timeout=120):
    result = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError('Practice setup failed. Inspect the protected receipt before recovery.')
    return result.stdout


def writer(*args, timeout=120):
    return run('runuser', '-u', 'nnfx-run', '--', 'env', 'NNFX_NOTEBOOK_READ_GROUP=nnfx-read',
               PYTHON, '-I', '-B', *args, timeout=timeout)


def opening_capture(broker):
    """Observe the current session at the actual setup time. Never evaluate signals."""
    binding = broker.binding
    manifest = binding.manifest
    require(binding.connection.lookback_candles == manifest.lookback_candles == 5000,
            'Expected the qualified Vector Trend history')
    account = check_account(broker, division='OANDA Australia', platform='native-v20',
                            profile_reference='Owner-confirmed Python 04/05 practice profiles, 13 December 2026')
    require(account['status'] == 'passed' and account['home_currency'] == 'AUD'
            and account['execution_review']['existing_activity'] is False
            and account['execution_review']['hedging_enabled'] is False, 'Expected a clear practice account')
    q._check_indicator_precisions(account, json.loads(manifest.body)['instrument_display_precisions'])
    started = broker.now()
    session = datetime.fromisoformat(started).astimezone(NY).date()
    pairs = {pair: capture_daily_candles(broker, pair, session_date=session).metadata
             for pair in q.PERMITTED_PAIRS}
    valid = sum(item['validation'] == 'valid' for item in pairs.values())
    capture = {k: account[k] for k in ('source', 'host', 'controller_id', 'notebook_id',
                                       'account_binding_sha256', 'home_currency', 'account')}
    capture.update(phase='candles', timing='before_first_dispatch', started_at=started,
                   session_date=session.isoformat(), manifest_sha256=manifest.hash,
                   lookback_candles=manifest.lookback_candles, pairs=pairs, valid_windows=valid,
                   status='passed' if valid == len(q.PERMITTED_PAIRS) else 'incomplete')
    return dict(capture=capture, account_preflight=account)


def writer_step(target, action, expected):
    """Only the service writer loads credentials and creates the new notebook."""
    require(os.getuid() == pwd.getpwnam('nnfx-run').pw_uid, 'Expected the practice writer')
    binding = load_binding(q.DATA_ROOT, target.controller_id)
    select_strategy(binding)
    require(binding.experiment == target, 'Unexpected practice experiment')
    details = dict(account_binding_sha256=q.account_identity(binding), manifest_sha256=binding.manifest.hash)
    require(details == expected, 'Private binding or manifest differs from the reviewed identity')
    if action == 'prepare':
        require(not binding.experiment.notebook_path(q.DATA_ROOT).exists(), 'Notebook already exists')
        with open_notebook(q.DATA_ROOT, binding, create=True) as db:
            require(db.execute('SELECT qualification_snapshot_id FROM notebook').fetchone()[0] is None,
                    'Unexpected existing opening record')
        return details
    info = (q.DATA_ROOT / '.env').lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and stat.S_IMODE(info.st_mode) == 0o600
            and info.st_uid == os.getuid() and info.st_gid == os.getgid(), 'Invalid private configuration')
    details.update(uid=os.getuid(), private_uid=info.st_uid, private_gid=info.st_gid,
                   private_mode=stat.S_IMODE(info.st_mode))
    if action == 'opening':
        with controller_exclusion(q.DATA_ROOT, binding):
            with open_readonly(q.DATA_ROOT, target) as db:
                row = db.execute('SELECT qualification_snapshot_id, imported_through_transaction_id FROM notebook').fetchone()
                require(tuple(row) == (None, None) and not db.execute('SELECT 1 FROM runs LIMIT 1').fetchone(),
                        'Existing notebook history requires review')
            with PracticeBroker(binding) as broker:
                return dict(binding=details, **opening_capture(broker))
    with PracticeBroker(binding) as broker:
        return dict(binding=details, capture=check_candles(broker))


def check_capture(context, details, capture):
    for item in (details, capture):
        require(all(item.get(key) == context[key] for key in ('account_binding_sha256', 'manifest_sha256')),
                'Scheduled check does not match the selected binding')
    require(capture.get('status') == 'passed' and capture.get('valid_windows') == 28
            and capture.get('session_date') == datetime.fromisoformat(context['capture_at']).astimezone(NY).date().isoformat()
            and set(capture['pairs']) == set(q.PERMITTED_PAIRS)
            and all(row['validation'] == 'valid' for row in capture['pairs'].values()),
            'Scheduled partial-candle coverage is incomplete')
    account = capture['account']['evidence']['body']['account']
    require(account.get('trades') == [] and account.get('orders') == []
            and account.get('openTradeCount') == 0 and account.get('pendingOrderCount') == 0,
            'Initial account activity requires owner review')


def check_slot(context, now):
    slot = datetime.fromisoformat(context['capture_at'])
    local = slot.astimezone(NY)
    require(local.weekday() < 5 and (local.hour, local.minute, local.second, local.microsecond) == (16, 50, 0, 0)
            and slot <= now < slot + timedelta(minutes=1), 'Outside the single approved setup minute')


def replace_plan(previous, plan):
    controller = TARGETS[plan['controller_id']].controller_id
    path = q.PLAN_DIRECTORY / (controller + '.json')
    require(sha256(q.sealed_bytes(path)).hexdigest() == previous, 'Practice plan changed')
    candidate = seal(path.parent, controller + '.next', encoded(plan))
    os.replace(candidate['path'], path)
    fd = os.open(path.parent, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    return candidate['sha256']


def initialize(context, folder, record, *, opening=None):
    plan = context['pending_plan']
    controller = TARGETS[plan['controller_id']].controller_id
    timer = q.qualification_timer(controller)
    q.host_controls(controller, 'initialize')
    q.schedule_controls(controller, running=False)
    require(subprocess.run(['runuser', '-u', 'nnfx-view', '--', 'test', '-r', str(q.DATA_ROOT / '.env')],
                           capture_output=True).returncode == 1, 'Dashboard can access credentials')
    observed = opening
    if observed is None:
        observed = json.loads(writer(str(Path(__file__).resolve()), '--controller', controller, '--writer', 'capture',
                                     context['account_binding_sha256'], context['manifest_sha256'], timeout=600))
    capture = observed['capture']
    record['capture'] = seal(folder, 'candles.json', encoded(capture))
    record['capture']['status'] = capture['status']
    check_capture(context, observed['binding'], capture)
    private = dict(private_checks_passed=True, binding=observed['binding'],
                   viewer=dict(uid=pwd.getpwnam('nnfx-view').pw_uid, credential_readable=False))
    clear = dict(status='passed', account_binding_sha256=context['account_binding_sha256'],
                 explanation='Setup account read found no trades or orders. Initialization checks again.')
    expected = sha256(encoded(plan)).hexdigest()
    evidence = dict(plan['evidence'], candle_preflight=record['capture'],
                    private_connection=seal(folder, 'private.json', encoded(private)),
                    initial_account_resolution=seal(folder, 'clear.json', encoded(clear)))
    initial = dict(plan, enabled=True, version=1, boot_id=q.host_identity()[0], evidence=evidence,
                   initialization_only=True)
    if opening is not None:
        require(capture.get('timing') == 'before_first_dispatch', 'Expected an opening capture')
        evidence['account_preflight'] = seal(folder, 'opening-account.json', encoded(opening['account_preflight']))
        initial['dispatch_at'] = context['capture_at']
    automatic = dict(initial, version=2, schedule=q.SCHEDULE, initialization_only=False,
                     automatic_schedule_authority=context['automatic_schedule_authority'])
    q.validate_evidence(automatic, q._evidence(automatic))
    q.automatic_authority(automatic)
    initial_hash = replace_plan(expected, initial)
    try:
        writer('-m', 'nnfx_practice.host', 'practice-initialize', controller)
        record['q0_initialized'] = True
    except BaseException:
        replace_plan(initial_hash, dict(initial, enabled=False))
        raise
    automatic_hash = replace_plan(initial_hash, automatic)
    try:
        run(PYTHON, '-I', '-B', '-m', 'nnfx_practice.host', 'practice-check', controller)
        run('systemctl', 'enable', '--now', timer)
        q.schedule_controls(controller)
        require(run('systemctl', 'is-enabled', timer).strip() == 'enabled', 'Timer enablement uncertain')
        if opening is not None:
            state = q._command('systemctl', 'show', timer, '--property=SubState,NextElapseUSecRealtime')
            first = datetime.fromisoformat(automatic['dispatch_at']).astimezone(UTC)
            require(state['SubState'] == 'waiting'
                    and state['NextElapseUSecRealtime'] == first.strftime('%a %Y-%m-%d %H:%M:%S UTC'),
                    'Unexpected first scheduled dispatch')
            record['next_launch'] = state['NextElapseUSecRealtime']
    except BaseException:
        replace_plan(automatic_hash, dict(automatic, enabled=False))
        run('systemctl', 'disable', '--now', timer)
        raise
    record.update(status='scheduled', first_dispatch=automatic['dispatch_at'])


def bootstrap(target, path):
    require(os.geteuid() == 0, 'Expected the installed administrator-owned service')
    context = q._document(q.sealed_bytes(path))
    folder = path.parent
    plan = context['pending_plan']
    require(plan['controller_id'] == target.controller_id and plan['notebook_id'] == target.notebook_id
            and plan['enabled'] is False and plan['manifest_sha256'] == context['manifest_sha256']
            and plan['account_binding_sha256'] == context['account_binding_sha256']
            and q.manifest_for_hash(plan['manifest_sha256'])['strategy_version'] == target.strategy_version
            and plan['code_sha256'] == q.code_identity() and plan['kernel'] == q.host_identity()[1]
            and plan['config_sha256'] == sha256((q.DATA_ROOT / 'config.toml').read_bytes()).hexdigest()
            and context['helper_sha256'] == sha256(Path(__file__).read_bytes()).hexdigest()
            and q.sealed_bytes(q.PLAN_DIRECTORY / (target.controller_id + '.json')) == encoded(plan),
            'Reviewed practice setup has changed')
    now = datetime.now(UTC)
    check_slot(context, now)
    record = dict(status='started', started_at=now.isoformat(), trading_run_invoked=False)
    seal(folder, 'attempt.json', encoded(record))
    try:
        initialize(context, folder, record)
    except BaseException as failure:
        record.update(status='blocked', error=type(failure).__name__)
        raise
    finally:
        seal(folder, 'outcome.json', encoded(record))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--controller', choices=TARGETS, required=True)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--context', type=Path)
    action.add_argument('--writer', nargs=3, metavar=('ACTION', 'ACCOUNT_HASH', 'MANIFEST_HASH'))
    args = parser.parse_args()
    if args.writer:
        name, account_hash, manifest_hash = args.writer
        require(name in ('prepare', 'capture', 'opening'), 'Unknown writer action')
        expected = dict(account_binding_sha256=account_hash, manifest_sha256=manifest_hash)
        print(json.dumps(writer_step(TARGETS[args.controller], name, expected), allow_nan=False))
    else:
        bootstrap(TARGETS[args.controller], args.context)
