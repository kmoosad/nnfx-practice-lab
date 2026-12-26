"""Fixed administrator copy only. A path trigger disables, a separate local grant finalises."""

from contextlib import ExitStack
from dataclasses import asdict
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from deploy import controller_deploy as host
from nnfx_practice import qualification as q, retirement as r
from nnfx_practice.notebook import utc_text


def publish(status):
    host.dash.protected_parents(r.STATUS)
    host.dash.protected(r.STATUS, directory=True)
    path = r.STATUS / (status['controller_id'] + '.json')
    temporary = r.STATUS / ('.status-' + uuid4().hex)
    host.write_new(temporary, host.encoded(status), uid=0, gid=0, mode=0o644)
    os.replace(temporary, path)
    host.sync_directory(r.STATUS)


def replace(path, raw, plan, experiment):
    r.phase(plan, experiment)
    result = host.encoded(plan)
    host.replace_plan(path, host.update.digest(raw), result)
    return result


def disable(path, raw, plan, experiment):
    c = experiment.controller_id
    state = r.phase(plan, experiment)
    if state == 'active':
        status = r.public_status(plan, experiment)
        publish(dict(status, phase='pending'))
        receipt = dict(original_plan=plan, experiment=asdict(experiment), phase='revoked', timer_stopped=False,
                       disabled_at=utc_text(datetime.now(UTC)), receipt_id=uuid4().hex)
        plan = dict(plan, enabled=False, retirement=receipt)
        raw = replace(path, raw, plan, experiment)
    if plan['retirement']['phase'] == 'revoked':
        # Never stop the service. Revocation survives interruption before timer confirmation.
        host.ctl('disable', '--now', q.qualification_timer(c))
        q.schedule_controls(c, running=False)
        plan['retirement'].update(phase='disabled', timer_stopped=True)
        replace(path, raw, plan, experiment)
    else:
        q.schedule_controls(c, running=False)
    return plan


def writer(c, raw, fd):
    # No shell, inherited credentials or output from the unprivileged writer in logs.
    result = subprocess.run(
        [host.PYTHON, '-IB', '-m', 'nnfx_practice.finalise', c, host.update.digest(raw), str(fd)],
        user='nnfx-run', group='nnfx-read', extra_groups=[], umask=0o027, cwd='/',
        env={'PATH': '/usr/bin:/bin', 'NNFX_NOTEBOOK_READ_GROUP': 'nnfx-read'},
        pass_fds=(fd,), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    r.require(result.returncode == 0 and len(result.stdout) <= 4096)
    return q._document(result.stdout)


def finalise(path, raw, plan, experiment, fd):
    c = experiment.controller_id
    q.schedule_controls(c, running=False)
    receipt = plan['retirement']
    try:
        result = writer(c, raw, fd)
        if set(result) == {'final'}:
            r.verify_final(result['final'], receipt['disabled_at'])
            q.schedule_controls(c, running=False)
            receipt.pop('blockers', None)
            receipt.update(phase='archived', final=result['final'])
        else:
            reasons = result['blockers']
            r.require(isinstance(reasons, list) and reasons and all(k in r.BLOCKERS for k in reasons))
            receipt.update(blockers=reasons)
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError):
        receipt.update(blockers=['failure'])
    replace(path, raw, plan, experiment)
    return plan


def operate(action, controller, *, notebook_id=None, receipt_id=None):
    r.require(isinstance(controller, str) and re.fullmatch('[a-z0-9][a-z0-9_-]{0,63}', controller))
    r.require(action in ('consume', 'sync', 'finalise'))
    if action != 'consume':
        return _operate(action, controller, notebook_id, receipt_id)
    # Keep Pending visible until publication. Consume once even on contention.
    # Never follow, open or interpret a viewer-provided object.
    marker = r.REQUESTS / controller
    marker.lstat()
    try:
        return _operate(action, controller, None, None)
    finally:
        marker.unlink(missing_ok=True)


def _operate(action, controller, notebook_id, receipt_id):
    with host.dash.locked(), ExitStack() as locks:
        r.require(not os.path.lexists(host.STATE / 'pending'))
        path = q.PLAN_DIRECTORY / (controller + '.json')
        raw = q.sealed_bytes(path)
        plan = q._document(raw)
        with host.writer_files():
            host.dash.protected(host.DATA / 'config.toml')
            experiment = host.read_registry(host.DATA)[controller]
        state = r.phase(plan, experiment)
        if action == 'finalise':
            r.require(state in ('disabled', 'archived') and notebook_id == experiment.notebook_id
                      and receipt_id == plan['retirement']['receipt_id'])
        if state != 'archived':
            fd = host.lock_notebook(locks, experiment)
            if action == 'consume' or (action == 'sync' and state == 'revoked'):
                try:
                    plan = disable(path, raw, plan, experiment)
                except Exception:
                    publish(dict(controller_id=controller, notebook_id=experiment.notebook_id, phase='unknown'))
                    raise
            elif action == 'finalise':
                plan = finalise(path, raw, plan, experiment, fd)
            elif state == 'disabled':
                q.schedule_controls(controller, running=False)
        elif action == 'sync':
            q.schedule_controls(controller, running=False)
        status = r.public_status(plan, experiment)
        publish(status)
        return status


def request(raw):
    r.require(0 < len(raw) <= 512)
    obj = q._document(raw)
    r.require(set(obj) == {'controller_id', 'notebook_id', 'receipt_id'}
              and all(isinstance(value, str) for value in obj.values()) and r.RECEIPT.fullmatch(obj['receipt_id']))
    return operate('finalise', obj['controller_id'], notebook_id=obj['notebook_id'], receipt_id=obj['receipt_id'])


def main():
    r.require(os.geteuid() == 0)
    os.umask(0o077)
    os.chdir('/')
    if len(sys.argv) == 1:
        result = request(sys.stdin.buffer.read(513))
        result.update(released=result['phase'] == 'archived', journal='/notebooks/' + result['notebook_id'],
                      blockers=[r.BLOCKERS[k] for k in result.get('blockers', [])])
        print(json.dumps(result))
    else:
        r.require(len(sys.argv) == 3 and sys.argv[1] in ('consume', 'sync'))
        operate(*sys.argv[1:])


if __name__ == '__main__':
    try:
        main()
    except Exception:
        sys.exit('Retirement unconfirmed. Inspect the protected plan and schedule before proceeding.')
