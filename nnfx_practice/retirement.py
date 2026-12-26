"""Retirement receipts. Only protected plans confer authority, never dashboard status."""

from dataclasses import asdict
from datetime import datetime
from decimal import Decimal, localcontext
from pathlib import Path
import re

from .config import ConfigurationError


INSTALLATION = Path('/var/lib/nnfx-practice')
STATUS = Path('/etc/nnfx-practice/retirement')
REQUESTS = Path('/run/nnfx-practice-disable')
RECEIPT = re.compile('[0-9a-f]{32}')
HASH = re.compile('[0-9a-f]{64}')
AMOUNT = re.compile(r'-?[0-9]{1,80}(?:\.[0-9]{1,80})?')
FIELDS = ('opening_balance', 'balance', 'cash_adjustments', 'trading_pl')


def require(condition):
    if not condition:
        raise ConfigurationError('Incomplete or conflicting retirement evidence')


def timestamp(value):
    require(isinstance(value, str))
    try:
        result = datetime.fromisoformat(value)
    except ValueError:
        raise ConfigurationError('Invalid receipt timestamp') from None
    require(result.tzinfo is not None)
    return result


def final_result(report):
    with localcontext(prec=80):
        return dict(snapshot_id=report.snapshot_id, boundary=report.boundary,
                    refreshed_at=report.refreshed_at, currency=report.home_currency,
                    opening_balance=format(report.opening_balance, 'f'), balance=format(report.balance, 'f'),
                    cash_adjustments=format(report.cash_adjustments, 'f'),
                    trading_pl=format(report.net_posted - report.cash_adjustments, 'f'))


def verify_final(final, disabled_at):
    require(isinstance(final, dict) and set(final) == {
        'snapshot_id', 'boundary', 'refreshed_at', 'currency', *FIELDS})
    require(all(isinstance(v, str) for v in final.values()))
    require(RECEIPT.fullmatch(final['snapshot_id']) and re.fullmatch('[0-9]{1,32}', final['boundary'])
            and re.fullmatch('[A-Z]{3}', final['currency'])
            and timestamp(final['refreshed_at']) >= timestamp(disabled_at)
            and all(AMOUNT.fullmatch(final[k]) for k in FIELDS))
    with localcontext(prec=80):
        opening, balance, cash, trading = (Decimal(final[k]) for k in FIELDS)
        require(opening + trading + cash == balance)


def phase(plan, experiment):
    """Validate both sides of the transition before excluding an assignment."""
    require(isinstance(plan, dict) and plan.get('controller_id') == experiment.controller_id
            and plan.get('notebook_id') == experiment.notebook_id)
    if 'retirement' not in plan:
        return 'active'
    receipt = plan['retirement']
    require(isinstance(receipt, dict) and receipt.get('experiment') == asdict(experiment)
            and plan.get('enabled') is False and isinstance(receipt.get('receipt_id'), str)
            and RECEIPT.fullmatch(receipt['receipt_id']))
    timestamp(receipt.get('disabled_at'))
    original = receipt.get('original_plan')
    require(isinstance(original, dict) and original.get('enabled') is True and 'retirement' not in original
            and original.get('version') == 2 and not original.get('initialization_only'))
    for key in ('controller_id', 'notebook_id', 'account_binding_sha256', 'manifest_sha256', 'run_id'):
        require(key in original and original[key] == plan.get(key))
    for key in ('manifest_sha256', 'account_binding_sha256', 'code_sha256', 'config_sha256'):
        require(all(isinstance(p.get(key), str) and HASH.fullmatch(p[key]) for p in (original, plan)))
    state = receipt.get('phase')
    require(state in ('revoked', 'disabled', 'archived'))
    blockers = receipt.get('blockers', [])
    require(isinstance(blockers, list) and all(isinstance(k, str) and k in BLOCKERS for k in blockers)
            and (not blockers or state == 'disabled'))
    require(receipt.get('timer_stopped') is (state != 'revoked'))
    if state == 'archived':
        verify_final(receipt.get('final'), receipt['disabled_at'])
    else:
        require('final' not in receipt)
    return state


def check_catalogue(root, registry):
    """A registry edit cannot hide an existing plan from private ownership checks."""
    if Path(root).resolve() != INSTALLATION:
        return
    from . import qualification as q
    try:
        registered = {key + '.json' for key in registry}
        require(all(p.name in registered for p in q.PLAN_DIRECTORY.iterdir() if p.suffix == '.json'))
    except FileNotFoundError:
        # Before the first plan, assignment() still checks for notebooks and claims.
        return
    except OSError:
        raise ConfigurationError('Cannot verify the protected controller catalogue') from None


def assignment(root, experiment):
    # Development databases are independent of the host's protected plan directory.
    if Path(root).resolve() != INSTALLATION:
        return 'active', None
    from . import qualification as q
    path = q.PLAN_DIRECTORY / (experiment.controller_id + '.json')
    # Existing notebooks always require protected state. A newly registered account
    # may still be in preflight, before its first plan, notebook or dispatch.
    if (not path.exists() and not path.is_symlink() and not experiment.notebook_path(root).exists()
            and not (root / 'var/qualification' / experiment.controller_id).exists()):
        return 'active', None
    plan = q._document(q.sealed_bytes(path))
    return phase(plan, experiment), plan.get('account_binding_sha256')


def require_writable(root, experiment, *, allow_disabled=False):
    state, _ = assignment(root, experiment)
    if state != 'active' and not (allow_disabled and state == 'disabled'):
        raise ConfigurationError('Controller has been permanently disabled')
    return state


# Only these messages may cross the writer boundary and reach the public dashboard.
BLOCKERS = {
    'trades': 'Open trades remain at OANDA.',
    'positions': 'Open positions or unrealised P/L remain at OANDA.',
    'orders': 'Pending orders remain at OANDA.',
    'issues': 'The notebook has open issues requiring separate review.',
    'attempts': 'Prepared, pending or uncertain broker requests still need evidence.',
    'unresolved': 'Unresolved legs, attempts or notebook issues need review.',
    'fills': 'Closing fills or proof of non-opening are incomplete.',
    'boundary': 'Transaction history is incomplete or newer activity was observed.',
    'snapshot': 'Account evidence is incomplete or disagrees with the ledger. Review the latest refresh.',
    'failure': 'Finalisation could not be verified. Check the installation and binding before retrying.',
}


def public_status(plan, experiment):
    state = phase(plan, experiment)
    summary = dict(controller_id=experiment.controller_id, notebook_id=experiment.notebook_id,
                   phase=state, manifest_sha256=plan['manifest_sha256'])
    if state == 'active':
        require(plan.get('enabled') is True and plan.get('version') == 2 and not plan.get('initialization_only'))
    else:
        receipt = plan['retirement']
        if state == 'revoked':
            summary['phase'] = 'unknown'
        else:
            summary.update(disabled_at=receipt['disabled_at'], receipt_id=receipt['receipt_id'])
            if state == 'archived':
                summary['final'] = receipt['final']
            else:
                summary['blockers'] = receipt.get('blockers', [])
    return summary
