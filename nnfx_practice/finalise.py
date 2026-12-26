"""GET-only retirement writer, invoked by the installed helper holding notebook exclusion."""

from hashlib import sha256
import fcntl
import json
import os
import stat
import sys

from . import qualification as q
from .broker import BrokerError, PracticeBroker, money
from .config import ConfigurationError, load_binding
from .ledger import account_report, transaction_key
from .lifecycle import require_clear
from .notebook import open_notebook
from .preflight import _account_state
from .reconciliation import reconcile_snapshot
from .retirement import final_result, phase, require, verify_final


def complete_legs(db):
    if db.execute('''SELECT 1 FROM trade_sets s WHERE expected_leg_count !=
                      (SELECT count(*) FROM trade_legs l WHERE l.set_id=s.set_id)''').fetchone():
        return False
    for leg in db.execute('SELECT * FROM trade_legs'):
        if leg['broker_state'] == 'not_opened':
            # An unsent leg has no intent. Every sent entry needs confirmed no-fill proof.
            if leg['broker_trade_id'] is not None or db.execute('''
                    SELECT 1 FROM broker_attempts WHERE set_id=? AND leg_no=? AND purpose='entry'
                    AND (outcome NOT IN ('rejected','cancelled') OR broker_transaction_id IS NULL)
                    ''', (leg['set_id'], leg['leg_no'])).fetchone():
                return False
            continue
        fills = list(db.execute("""SELECT transaction_id, effect, price, units FROM fills
                                  WHERE broker_trade_id=? AND effect IN ('reduce','close')""",
                                (leg['broker_trade_id'],)))
        if (leg['broker_state'] != 'closed' or not leg['initial_units'] or not leg['exit_price']
                or [r['transaction_id'] for r in fills if r['effect'] == 'close'] != [leg['exit_transaction_id']]
                or any(r['price'] is None for r in fills)
                or sum(abs(money(r['units'])) for r in fills) != abs(money(leg['initial_units']))):
            return False
    return True


def covered(db, boundary):
    if db.execute('SELECT imported_through_transaction_id FROM notebook').fetchone()[0] != boundary:
        return False
    if db.execute("""SELECT 1 FROM broker_transactions WHERE
            (length(ltrim(transaction_id, '0')), ltrim(transaction_id, '0')) > (?, ?)""",
                  transaction_key(boundary)).fetchone():
        return False
    for row in db.execute("""SELECT broker_state_json FROM account_snapshots
            WHERE reconciliation_status='reconciled' AND broker_state_json LIKE '%deferred_transaction_count%'"""):
        evidence = json.loads(row[0])
        deferred = evidence.get('deferred_transaction_ids', [])
        if (len(deferred) != evidence.get('deferred_transaction_count')
                or any(transaction_key(i) > transaction_key(boundary) for i in deferred)):
            return False
    return True


def assess(db, snapshot):
    account = snapshot.account
    _account_state(account)
    positions = account.get('positions')
    count = account.get('openPositionCount')
    if not isinstance(positions, list) or type(count) is not int or count < 0:
        raise BrokerError('Incomplete position counts')
    try:
        opened = sum((money(p['long']['units']), money(p['short']['units'])) != (0, 0) for p in positions)
    except (TypeError, KeyError):
        raise BrokerError('Incomplete position details') from None
    if opened != count:
        raise BrokerError('Positions differ from the reported count')
    blockers = []
    if snapshot.trades:
        blockers.append('trades')
    if snapshot.orders:
        blockers.append('orders')
    if count or money(account['unrealizedPL']):
        blockers.append('positions')
    if db.execute("SELECT 1 FROM issues WHERE status='open'").fetchone():
        blockers.append('issues')
    if db.execute("SELECT 1 FROM broker_attempts WHERE outcome IN ('prepared','pending','unknown')").fetchone():
        blockers.append('attempts')
    try:
        require_clear(db, snapshot)
    except ConfigurationError:
        if not blockers:
            blockers.append('unresolved')
    if not blockers and not complete_legs(db):
        blockers.append('fills')
    if not covered(db, snapshot.boundary):
        blockers.append('boundary')
    return blockers


def reconcile(db, broker):
    blockers = []

    def checked(identifier, snapshot):
        blockers.extend(assess(db, snapshot))

    try:
        identifier = reconcile_snapshot(db, broker, purpose='retirement', on_reconciled=checked)
    except BrokerError:
        return {'blockers': ['snapshot']}
    if blockers:
        return {'blockers': blockers}
    report = account_report(db)
    if not report or report.snapshot_id != identifier:
        return {'blockers': ['boundary']}
    return {'final': final_result(report)}


def write(controller, digest, lock_fd):
    root = q.DATA_ROOT
    binding = load_binding(root, controller, allow_disabled=True)
    lock = binding.experiment.notebook_path(root).with_suffix('.lock')
    info = os.fstat(lock_fd)
    require(stat.S_ISREG(info.st_mode) and os.path.samestat(info, lock.lstat()))
    # A second open must conflict, while flock on the inherited description must succeed.
    from .control import controller_exclusion, MaintenanceDeferred
    try:
        with controller_exclusion(root, binding):
            raise ConfigurationError('Missing inherited exclusion')
    except MaintenanceDeferred:
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    raw = q.sealed_bytes(q.PLAN_DIRECTORY / (controller + '.json'))
    plan = q._document(raw)
    require(sha256(raw).hexdigest() == digest and phase(plan, binding.experiment) == 'disabled'
            and plan['host'] == q.PRACTICE_HOST and plan['code_sha256'] == q.code_identity()
            and plan['config_sha256'] == sha256((root / 'config.toml').read_bytes()).hexdigest()
            and plan['manifest_sha256'] == binding.manifest.hash
            and plan['account_binding_sha256'] == q.account_identity(binding))
    with open_notebook(root, binding, allow_disabled=True) as db, PracticeBroker(binding) as broker:
        result = reconcile(db, broker)
    if 'final' in result:
        verify_final(result['final'], plan['retirement']['disabled_at'])
    return result


if __name__ == '__main__':
    try:
        _, controller, digest, fd = sys.argv
        print(json.dumps(write(controller, digest, int(fd))))
    except Exception:
        sys.exit(1)  # Never return writer diagnostics, broker payloads or secrets to the caller.
