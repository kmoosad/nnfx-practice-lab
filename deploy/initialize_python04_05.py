"""One-time advance of the two pending December 2026 practice setups.

Use the installed application, a verified administrator-owned copy of this
file and its bootstrap sibling. Only the two setup timers are retired.
The regular trading services are never started by this command.
"""

from datetime import UTC, datetime, timedelta
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

from nnfx_practice import qualification as q


if __name__ == '__main__':
    if os.getuid() != 0 or len(sys.argv) != 1 or not sys.flags.isolated or not __debug__:
        sys.exit('Use the administrator command with the installed isolated interpreter')
    here = Path(__file__).resolve().parent
    q.sealed_bytes(here / 'python04_bootstrap.py')
    sys.path.insert(0, str(here))
    import python04_bootstrap as setup
else:
    from deploy import python04_bootstrap as setup


FIRST = datetime(2026, 12, 15, 21, 50, tzinfo=UTC)
RELEASE = 'python04-python05-5fe35c1b7432'
CODE = '7633a8d0fe253fd89ace3ecaf44119a1a9d95222417248e3779fbec9eed561f9'
ACCOUNTS = {'python04': setup.PYTHON04, 'python05': setup.PYTHON05}
APPROVAL = ('Owner approved initialization before dispatch for Python 04 and 05 with first '
            'practice trading on 16 December 2026 at 08:50 Melbourne. Use fresh candles at '
            'each weekday 16:50 New York dispatch. No change to strategies or sizing.')
require = setup.require


def check_time(now):
    local = now.astimezone(setup.NY)
    require(local.date() == FIRST.astimezone(setup.NY).date() and now < FIRST - timedelta(minutes=15),
            'Outside the approved session or too close to the first dispatch')


def state(unit):
    keys = ('LoadState,ActiveState,SubState,UnitFileState,Job,DropInPaths,Unit,NextElapseUSecRealtime,'
            'LastTriggerUSec,ExecMainStartTimestamp,NeedDaemonReload')
    return q._command('systemctl', 'show', unit, '--property=' + keys)


def check_timer(name, waiting):
    timer = state(name + '.timer')
    service = state(name + '.service')
    for unit in (timer, service):
        require(unit['LoadState'] == 'loaded' and unit['Job'] in ('', '0') and not unit['DropInPaths']
                and unit['NeedDaemonReload'] == 'no', 'Units changed or have pending jobs')
    require(timer['Unit'] == name + '.service' and not timer['LastTriggerUSec']
            and service['ActiveState'] == 'inactive' and not service['ExecMainStartTimestamp'],
            'Unexpected or previously triggered setup')
    if waiting:
        require(timer['ActiveState'] == 'active' and timer['SubState'] == 'waiting'
                and timer['UnitFileState'] == 'enabled'
                and timer['NextElapseUSecRealtime'] == FIRST.strftime('%a %Y-%m-%d %H:%M:%S UTC'),
                'Unexpected initial setup schedule')
    else:
        require(timer['ActiveState'] == 'inactive' and timer['UnitFileState'] == 'disabled',
                'Initial setup timer still armed')


def pending(name, folder):
    target = ACCOUNTS[name]
    controller = target.controller_id
    context = q._document(q.sealed_bytes(folder / 'context.json'))
    plan = context['pending_plan']
    require(context['capture_at'] == FIRST.isoformat()
            and plan['dispatch_at'] == (FIRST + timedelta(days=1)).isoformat()
            and plan['version'] == 1 and plan['enabled'] is False and plan['mode'] == 'practice'
            and plan['controller_id'] == controller and plan['notebook_id'] == target.notebook_id
            and plan['host'] == q.PRACTICE_HOST and plan['kernel'] == q.host_identity()[1]
            and plan['account_binding_sha256'] == context['account_binding_sha256']
            and plan['manifest_sha256'] == context['manifest_sha256']
            and q.manifest_for_hash(plan['manifest_sha256'])['strategy_version'] == target.strategy_version
            and plan['code_sha256'] == CODE == q.code_identity()
            and plan['config_sha256'] == sha256((q.DATA_ROOT / 'config.toml').read_bytes()).hexdigest()
            and q.sealed_bytes(q.PLAN_DIRECTORY / (controller + '.json')) == setup.encoded(plan),
            'Pending plan, installation or approved slot differs')
    require(not any(os.path.lexists(folder / file) for file in ('attempt.json', 'outcome.json', 'candles.json'))
            and not os.path.lexists(q.DATA_ROOT / 'var/qualification' / controller),
            'Existing setup attempt or claim requires review')
    q.automatic_authority(dict(plan, schedule=q.SCHEDULE,
                               automatic_schedule_authority=context['automatic_schedule_authority']))
    q.host_controls(controller, 'initialize')
    q.schedule_controls(controller, running=False)
    check_timer('nnfx-' + name + '-prepare', True)
    return context


def observe(name, context, helper):
    controller = ACCOUNTS[name].controller_id
    observed = json.loads(setup.writer(str(helper), '--controller', controller, '--writer', 'opening',
                                       context['account_binding_sha256'], context['manifest_sha256'], timeout=600))
    capture = observed['capture']
    setup.check_capture(context, observed['binding'], capture)
    require(capture['timing'] == 'before_first_dispatch' and capture['lookback_candles'] == 5000
            and all(p['received_count'] == 5000 for p in capture['pairs'].values()),
            'Opening capture is incomplete')
    return observed


def advance(name, folder, context, observed):
    old_timer = 'nnfx-' + name + '-prepare'
    require(pending(name, folder) == context, 'Setup changed during preflight')
    check_time(datetime.now(UTC))
    record = dict(status='started', started_at=datetime.now(UTC).isoformat(), trading_run_invoked=False,
                  original_dispatch=context['pending_plan']['dispatch_at'], authority=APPROVAL)
    setup.seal(folder, 'attempt.json', setup.encoded(record))
    try:
        setup.run('systemctl', 'disable', '--now', old_timer + '.timer')
        check_timer(old_timer, False)
        prior = q._document(q.sealed_bytes(context['automatic_schedule_authority']['path']))
        authority = dict(prior, statement=prior['statement'] + ' ' + APPROVAL, first_dispatch=FIRST.isoformat())
        revised = dict(context, automatic_schedule_authority=setup.seal(
            folder, 'opening-authority.json', setup.encoded(authority)))
        setup.initialize(revised, folder, record, opening=observed)
    except BaseException as error:
        record.update(status='inspect', error=type(error).__name__)
        raise
    finally:
        setup.seal(folder, 'outcome.json', setup.encoded(record))
    print(name, 'opening balance recorded, first practice run', record['next_launch'], flush=True)


def main():
    os.umask(0o077)
    os.environ.update(LC_ALL='C', TZ='UTC', PATH='/usr/sbin:/usr/bin:/sbin:/bin')
    check_time(datetime.now(UTC))
    base = q.PLAN_DIRECTORY / 'evidence' / RELEASE
    lock = Path('/var/lib/nnfx-dashboard-deploy/lock')
    with lock.open('rb') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        contexts = {name: pending(name, base / name) for name in ACCOUNTS}
        # Make only the verified GET-only writer helper readable by the service user.
        source = q.sealed_bytes(Path(setup.__file__).resolve())
        helper = setup.seal(base, 'opening-helper.py', source)['path']
        observations = {}
        for name, context in contexts.items():
            print(name, 'checking all 28 pairs with the protected practice account', flush=True)
            observations[name] = observe(name, context, helper)
        for name, context in contexts.items():
            advance(name, base / name, context, observations[name])


if __name__ == '__main__':
    main()
