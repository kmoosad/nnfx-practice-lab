"""Read-only notebook views and a fixed, credential-free host request for permanent disable."""

import argparse
from hashlib import sha256
import hmac
import os
import secrets
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, localcontext
import json
from pathlib import Path
import re
import sqlite3
from zoneinfo import ZoneInfo

from flask import Flask, abort, redirect, render_template, request, session, url_for

from . import retirement as r

from .config import ConfigurationError, read_registry
from .ledger import account_report, trade_journal, transaction_key
from .notebook import open_readonly, pair_progress


NEW_YORK = ZoneInfo('America/New_York')
MELBOURNE = ZoneInfo('Australia/Melbourne')


def _instant(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def ny_time(value):
    if value is None:
        return 'Unavailable'
    # datetime truncates nanoseconds; retain the broker's complete fraction in display.
    match = re.search(r'\.([0-9]+)', value)
    fraction = '.' + match[1] if match else ''
    local = _instant(value).astimezone(NEW_YORK)
    return local.strftime('%Y-%m-%d %H:%M:%S') + fraction + local.strftime(' %Z %z')


def ny_short(value):
    if value is None:
        return 'Unavailable'
    return _instant(value).astimezone(NEW_YORK).strftime('%d %b %Y · %H:%M:%S %Z %z')


def melbourne_time(value, *, date_only=False):
    local = _instant(value).astimezone(MELBOURNE)
    day = f'{local.day} {local:%B %Y}'
    if date_only:
        return day
    clock = local.strftime('%I:%M %p').lstrip('0').lower()
    return f'{day} at {clock} Melbourne time ({local:%Z}, UTC{local:%z})'


def duration(value):
    if value is None:
        return 'Unavailable'
    return '<0.1 s' if 0 < value < 0.1 else f'{value:.1f} s'


def session_date(value):
    return date.fromisoformat(value).strftime('%d %b %Y')


def number(value, *, signed=False, grouped=False, missing='Unavailable'):
    if value is None:
        return missing
    value = Decimal(value)
    return format(value, ('+' if signed else '') + (',' if grouped else '') + 'f')


def summary_amount(value, *, signed=True):
    if value is None:
        return 'Unavailable'
    whole, _, fraction = number(value if value else value.copy_abs(), signed=signed and bool(value),
                                grouped=True).partition('.')
    return whole.replace('-', '−') + '.' + fraction.rstrip('0').ljust(4, '0')


def journal_label(value):
    """Readable display labels; the original broker codes remain in record details."""
    if not value:
        return 'Not recorded'
    labels = {
        'qualification': 'Practice trading', 'ordinary': 'Practice trading',
        'practice': 'Practice trading', 'unclassified': 'Run type not recorded',
        'before q0': 'Before practice start', 'not_due': 'Not yet due',
        'due': 'Awaiting stop change', 'unknown': 'Unconfirmed',
        'pending': 'Awaiting confirmation', 'prepared': 'Outcome not confirmed',
        'stop_to_entry': 'Move stop to entry', 'signal_close': 'Close trade on signal',
        'entry': 'Open trade', 'entry_target': 'Set take-profit price',
        'market_order_trade_close': 'Trade close order', 'take_profit_order': 'Take-profit order',
        'stop_loss_order': 'Stop-loss order', 'guaranteed_stop_loss_order': 'Guaranteed stop-loss order',
        'trailing_stop_loss_order': 'Trailing stop-loss order',
        'trading_pl': 'Trading profit / loss', 'cash_adjustment': 'Cash adjustment', 'other_charge': 'Other charge',
    }
    return labels.get(value.casefold(), value.replace('_', ' ').capitalize())


def tone(value):
    if value is None:
        return ''
    return 'win' if Decimal(value) > 0 else 'loss' if Decimal(value) < 0 else ''


def age(value, now, *, compact=False):
    if value is None:
        return 'Unavailable'
    seconds = max(0, int((now - _instant(value)).total_seconds()))
    if compact:
        parts = [(seconds // 86400, 'd'), (seconds % 86400 // 3600, 'h'),
                 (seconds % 3600 // 60, 'm'), (seconds % 60, 's')]
        return ' '.join([f'{amount}{unit}' for amount, unit in parts if amount][:2]) or '0s'
    return f'{seconds // 86400}d {seconds % 86400 // 3600}h {seconds % 3600 // 60}m {seconds % 60}s'


def latest_launch(now):
    """Most recent weekday 16:50 New York, including DST and weekend boundaries."""
    local = now.astimezone(NEW_YORK)
    day = local.date()
    if local.time() < time(16, 50):
        day -= timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return datetime.combine(day, time(16, 50), NEW_YORK)


def _period(transaction_id, binding):
    if transaction_id is None:
        return 'Unclassified'
    key = transaction_key(transaction_id)
    q0 = binding['qualification_transaction_id']
    if q0 is not None and key > transaction_key(q0):
        return 'Practice'
    return 'Before Q0' if q0 else 'Unclassified'


def _pip_location(db, run_id, pair):
    row = db.execute('SELECT sizing_json FROM pair_decisions WHERE run_id = ? AND stage = ? AND pair = ?',
                     (run_id, 'manage_new', pair)).fetchone()
    if row is None or row[0] is None:
        return None
    try:
        evidence = json.loads(row[0])
    except ValueError:
        return None
    if not isinstance(evidence, dict):
        return None
    for read in evidence.get('reads', []):
        if read.get('purpose') != 'instrument_limits':
            continue
        for instrument in read.get('body', {}).get('instruments', []):
            location = instrument.get('pipLocation')
            if instrument.get('name') == pair.replace('-', '_') and type(location) is int and -20 <= location <= 20:
                return location
    return None


def _signal_exit_labels(db):
    # Reconciliation can mark a request confirmed when its leg is found closed.
    # Match the actual closing fill to independent evidence from that request.
    rows = db.execute('''SELECT a.broker_trade_id, d.triggers_json
        FROM broker_attempts a
        JOIN pair_decisions d ON d.run_id = a.run_id AND d.stage = a.stage
            AND d.pair = a.pair AND d.set_id = a.set_id
        JOIN trade_legs l ON l.set_id = a.set_id AND l.leg_no = a.leg_no
            AND l.broker_trade_id = a.broker_trade_id
        JOIN fills f ON f.transaction_id = l.exit_transaction_id AND f.broker_trade_id = l.broker_trade_id
            AND f.effect = 'close' AND f.reason = l.exit_reason
        JOIN broker_transactions fill_tx ON fill_tx.transaction_id = f.transaction_id
        LEFT JOIN broker_transactions order_tx ON order_tx.transaction_id = f.order_id AND order_tx.type = 'MARKET_ORDER'
        WHERE l.broker_state = 'closed' AND l.exit_reason = 'MARKET_ORDER_TRADE_CLOSE'
            AND a.stage = 'manage_open' AND a.purpose = 'signal_close' AND a.outcome = 'confirmed'
            AND d.requested_action = 'close'
            AND ((a.request_id != '' AND a.request_id IN (fill_tx.request_id, order_tx.request_id))
                OR CASE WHEN json_valid(a.response_json) THEN
                    json_extract(a.response_json, '$.body.orderFillTransaction.id') = f.transaction_id
                    OR json_extract(a.response_json, '$.body.orderCreateTransaction.id') = f.order_id
                END)
        GROUP BY a.broker_trade_id HAVING count(*) = 1''')
    labels = {}
    for trade_id, triggers in rows:
        try:
            evidence = json.loads(triggers or 'null')
        except ValueError:
            continue
        match evidence:
            case {'reasons': ['c1']}:
                labels[trade_id] = 'Reverse C1 signal'
            case {'reasons': ['exit']}:
                labels[trade_id] = 'Exit signal'
            case {'reasons': ['c1', 'exit'] | ['exit', 'c1']}:
                labels[trade_id] = 'Exit signal and reverse C1 signal'
    return labels


def _journal(db, binding, boundary):
    rows = db.execute('''SELECT trade_legs.set_id, leg_no, broker_trade_id, planned_units,
                         initial_units, current_units, broker_state, broker_state_at,
                         broker_state_transaction_id, entry_price, entry_at, original_stop,
                         current_stop, intended_target, confirmed_target, stop_to_entry_status,
                         exit_price, exit_at, exit_reason, trade_sets.pair, trade_sets.direction,
                         trade_sets.run_id, trade_sets.establishment_status, run_invocations.mode
                         FROM trade_legs JOIN trade_sets USING (set_id)
                         LEFT JOIN run_invocations USING (run_id) ORDER BY trade_sets.rowid, leg_no''').fetchall()
    signal_exits = _signal_exit_labels(db)
    journal = []
    for row in rows:
        leg = dict(row)
        leg.update(pips=None, trading_pl=None, fills=[], ledger=[], after_snapshot=False)
        leg['pip_location'] = _pip_location(db, row['run_id'], row['pair'])
        if row['broker_trade_id'] is not None:
            leg.update(trade_journal(db, row['broker_trade_id'], leg['pip_location'], boundary=boundary))
        leg['after_snapshot'] = leg['after_snapshot'] or any(
            item['after_snapshot'] for item in (*leg['fills'], *leg['ledger']))
        opening = next((f['transaction_id'] for f in leg['fills'] if f['effect'] == 'open'), None)
        # Legacy component records may lack an invocation; infer only from actual fills.
        leg['period'] = 'Practice' if row['mode'] in ('qualification', 'ordinary') else _period(opening, binding)
        for category, label in (('financing', 'financing'), ('commission', 'commission'), ('other_charge', 'other_charges')):
            amounts = [Decimal(e['amount']) for e in leg['ledger'] if e['category'] == category]
            leg[label] = sum(amounts, Decimal(0)) if amounts else None
        # Final outcomes are deliberately absent on open/partly reduced legs.
        if row['broker_state'] != 'closed':
            leg.update(exit_at=None, exit_price=None, exit_reason=None, pips=None, trading_pl=None)
        leg['exit_label'] = journal_label(leg['exit_reason'])
        if leg['exit_reason'] == 'MARKET_ORDER_TRADE_CLOSE':
            leg['exit_label'] = signal_exits.get(leg['broker_trade_id'], 'Trade close order (trigger unconfirmed)')
        journal.append(leg)
    return journal


def journal_table(view, args):
    """Filter committed trade records for display; account reports stay untouched."""
    rows = [leg for group in view['journal_groups'] for leg in group['legs']]
    filters = {key: args.get(key, '').strip() for key in
               ('q', 'pair', 'status', 'direction', 'period', 'entry_from', 'entry_to')}
    if filters['period'] in ('Qualification', 'Ordinary'):
        filters['period'] = 'Practice'  # Preserve links using historical spellings.
    pairs = sorted({leg['pair'] for leg in rows})
    periods = sorted({leg['period'] for leg in rows})
    error = None
    bounds = {}
    try:
        bounds = {key: date.fromisoformat(filters[key]) if filters[key] else None
                  for key in ('entry_from', 'entry_to')}
        if bounds['entry_from'] and bounds['entry_to'] and bounds['entry_from'] > bounds['entry_to']:
            error = 'The start date must be on or before the end date.'
    except ValueError:
        error = 'Enter valid entry dates in YYYY-MM-DD format.'
    choices = dict(pair=pairs, period=periods, direction=('long', 'short'),
                   status=('open', 'closed', 'not_opened', 'unconfirmed'))
    if any(filters[key] and filters[key] not in values for key, values in choices.items()):
        error = 'Choose an available pair, status, direction or reporting period.'

    def matches(leg):
        values = dict(leg, status=leg['broker_state'] or 'unconfirmed')
        if any(filters[key] and filters[key] != values[key] for key in choices):
            return False
        if bounds['entry_from'] or bounds['entry_to']:
            entered = _instant(leg['entry_at']).astimezone(NEW_YORK).date() if leg['entry_at'] else None
            if entered is None or (bounds['entry_from'] and entered < bounds['entry_from']) or (
                    bounds['entry_to'] and entered > bounds['entry_to']):
                return False
        searchable = ' '.join(str(leg.get(key) or '') for key in
                              ('pair', 'direction', 'set_id', 'broker_trade_id', 'run_id',
                               'exit_reason', 'exit_label', 'period', 'broker_state')).casefold()
        searchable += ' ' + journal_label(leg['exit_reason']).casefold()
        return all(term in searchable for term in filters['q'].casefold().split())

    selected = next((leg for leg in rows if leg['set_id'] == args.get('record_set')
                     and str(leg['leg_no']) == args.get('record_leg')), None)
    return dict(rows=[] if error else [leg for leg in rows if matches(leg)], total=len(rows),
                filters=filters, query={key: value for key, value in filters.items() if value},
                pairs=pairs, periods=periods, error=error, selected=selected,
                record_missing=bool(args.get('record_set') or args.get('record_leg')) and selected is None)


def _read_run(db, run_id):
    """Load the selected run's details only; callers own the read transaction."""
    row = db.execute('''SELECT runs.run_id, status, started_at, ended_at, duration_seconds,
        session_date, last_progress_at, refresh_error, run_invocations.mode
        FROM runs LEFT JOIN run_invocations USING (run_id) WHERE runs.run_id = ?''',
        (run_id,)).fetchone()
    if row is None:
        return None
    run = dict(row)
    run['stages'] = []
    for child in db.execute('''SELECT stage, status, started_at, ended_at, duration_seconds,
        current_step, current_pair, reconciliation_progress_json, expected_pair_count, failure_summary
        FROM stages WHERE run_id = ? ORDER BY CASE stage WHEN 'manage_open' THEN 1 ELSE 2 END''',
        (run_id,)):
        stage = dict(child)
        stage.update(dict(pair_progress(db, run_id, child['stage'])))
        stage['skip_reasons'] = [dict(r) for r in db.execute('''
            SELECT reason, count(*) AS count FROM pair_decisions
            WHERE run_id = ? AND stage = ? AND outcome = 'skipped'
            GROUP BY reason ORDER BY count(*) DESC, reason''', (run_id, child['stage']))]
        stage['reconciled'] = False
        if child['stage'] == 'manage_open' and child['reconciliation_progress_json']:
            try:
                reconciliation = json.loads(child['reconciliation_progress_json'])
            except ValueError:
                reconciliation = None
            if isinstance(reconciliation, dict) and isinstance(reconciliation.get('snapshot_id'), str):
                stage['reconciled'] = db.execute('''SELECT 1 FROM account_snapshots
                    WHERE snapshot_id = ? AND reconciliation_status = 'reconciled' ''',
                    (reconciliation.get('snapshot_id'),)).fetchone() is not None
        run['stages'].append(stage)
    run['decisions'] = [dict(d) for d in db.execute('''SELECT stage, pair, outcome, reason, ended_at
        FROM pair_decisions WHERE run_id = ? AND (outcome = 'failed' OR outcome IS NULL)
        ORDER BY stage, pair_order''', (run_id,))]
    run['needs_attention'] = (run['status'] != 'completed' or not run['ended_at']
        or bool(run['refresh_error']) or bool(run['decisions'])
        or any(s['status'] != 'completed' or not s['ended_at'] or s['failure_summary']
               for s in run['stages']))
    entry_stage = next((s for s in run['stages'] if s['stage'] == 'manage_new'), None)
    entries = db.execute('''SELECT count(DISTINCT s.pair) AS reserved,
        count(DISTINCT s.pair) FILTER (WHERE l.broker_state IN ('open', 'closed')) AS opened
        FROM trade_sets s LEFT JOIN trade_legs l USING (set_id) WHERE s.run_id = ?''',
        (run_id,)).fetchone()
    run['opened_pair_count'] = entries['opened']
    run['no_new_entries'] = bool(entry_stage and entry_stage['status'] == 'completed'
        and entry_stage['ended_at'] and entry_stage['expected_pair_count']
        and entry_stage['finished'] == entry_stage['skipped'] == entry_stage['expected_pair_count']
        and not entries['reserved'])
    return run


def verify_archive(db, status, binding, report):
    if not status or status['phase'] != 'archived':
        return
    r.require(binding['manifest_hash'] == status['manifest_sha256']
              and sha256(binding['manifest_json'].encode()).hexdigest() == binding['manifest_hash']
              and report and r.final_result(report) == status['final']
              and db.execute("SELECT 1 FROM account_snapshots WHERE snapshot_id=? AND purpose='retirement'",
                             (report.snapshot_id,)).fetchone())


def indicator_titles(manifest):
    rules = manifest.get('signal_rules') or {}
    roles = (manifest.get('research_provenance') or {}).get('roles') or {}
    titles = {}
    for role in ('c1', 'c2', 'exit'):
        if (role == 'c2' and 'c2' not in rules and 'c2' not in roles
                and 'c2' not in (manifest.get('output_bindings') or {})):
            titles[role] = 'Not used'
            continue
        title = (roles.get(role) or {}).get('title')
        titles[role] = title.strip() if isinstance(title, str) and title.strip() else 'Unavailable'
    return titles


def read_run(root, experiment, run_id, *, status=None):
    """Read one run from its registered notebook without loading account/history content."""
    view = dict(experiment=experiment, error=None, run=None)
    try:
        with open_readonly(root, experiment) as db:
            db.execute('BEGIN')
            if status and status['phase'] == 'archived':
                verify_archive(db, status, db.execute('SELECT manifest_hash, manifest_json FROM notebook').fetchone(),
                               account_report(db))
            view['run'] = _read_run(db, run_id)
            db.rollback()
    except (OSError, sqlite3.Error, ConfigurationError, ValueError, KeyError, TypeError, AttributeError):
        view['error'] = 'Notebook unavailable: missing, unreadable or incompatible records.'
    return view


def read_view(root, experiment, now, *, detail=False, status=None, index=False, history=False):
    """Materialize one consistent committed view, then release the WAL reader."""
    view = dict(experiment=experiment, error=None)
    try:
        with open_readonly(root, experiment) as db, localcontext(prec=80):
            db.execute('BEGIN')
            binding = db.execute('''SELECT controller_id, notebook_id, strategy_version, manifest_json,
                manifest_hash, lookback_candles, home_currency, qualification_snapshot_id,
                qualification_transaction_id, activation_snapshot_id, activation_transaction_id, activated_at
                FROM notebook''').fetchone()
            view['binding'] = dict(binding)
            view['manifest'] = json.loads(binding['manifest_json'])
            report = account_report(db)
            view['reports'] = {'practice': report}
            view['report'] = report
            verify_archive(db, status, binding, report)
            if index:
                view.update(titles=indicator_titles(view['manifest']), trading_pl=Decimal(status['final']['trading_pl']))
                return view
            boundary = report.boundary if report else None
            # History contains summary metadata only. Stages, pair reasons and
            # reconciliation records are fetched only for the run being viewed.
            view['runs'] = [dict(r) for r in db.execute('''SELECT runs.run_id, status, started_at,
                ended_at, duration_seconds, session_date, run_invocations.mode,
                coalesce(refresh_error, '') != '' AS refresh_failed,
                (status != 'completed' OR ended_at IS NULL OR coalesce(refresh_error, '') != ''
                 OR EXISTS (SELECT 1 FROM stages s WHERE s.run_id = runs.run_id
                    AND (s.status != 'completed' OR s.ended_at IS NULL OR coalesce(s.failure_summary, '') != ''))
                 OR EXISTS (SELECT 1 FROM pair_decisions d WHERE d.run_id = runs.run_id
                    AND (d.outcome = 'failed' OR d.outcome IS NULL))) AS needs_attention
                FROM runs LEFT JOIN run_invocations USING (run_id)
                ORDER BY started_at DESC, runs.rowid DESC''')]
            if history:
                return view
            view['latest_run'] = None
            if view['runs']:
                view['latest_run'] = _read_run(db, view['runs'][0]['run_id'])
                view['runs'][0] = view['latest_run']
            view['issues'] = [dict(r) for r in db.execute('''SELECT issue_id, pair, code, status, set_id, leg_no,
                attempt_id, first_observed_at, last_observed_at, operator_disposition, resolved_at
                FROM issues ORDER BY status, last_observed_at DESC''')]
            refreshes = [dict(r) for r in db.execute('''SELECT snapshot_id, purpose, requested_at, responded_at,
                reconciliation_status, reconciliation_error FROM account_snapshots WHERE purpose != 'sizing_balance'
                ORDER BY requested_at DESC, rowid DESC''')]
            view['refresh_problem'] = next((r for r in refreshes if r['reconciliation_status'] != 'reconciled'
                and (report is None or _instant(r['requested_at']) >= _instant(report.refreshed_at))), None)
            view['refresh_age'] = age(report.refreshed_at if report else None, now)
            view['refresh_age_short'] = age(report.refreshed_at if report else None, now, compact=True)
            view['expected_launch'] = latest_launch(now).astimezone(UTC).isoformat()
            scheduled = not status or status['phase'] not in ('disabled', 'archived')
            view['schedule_stale'] = scheduled and (report is None or _instant(report.refreshed_at) < latest_launch(now))
            view['stale'] = (view['schedule_stale'] or view['refresh_problem'] is not None
                             or bool(view['latest_run'] and view['latest_run']['refresh_error']))
            if detail:
                if report:
                    view['practice_started_at'] = next(r['responded_at'] for r in refreshes
                                                       if r['snapshot_id'] == report.opening_snapshot_id)
                    net_realised = report.realised_profit + report.realised_loss
                    trading_result = net_realised + report.financing + report.commission + report.other_charges
                    view['net_realised'] = net_realised
                    view['trading_result'] = trading_result
                    view['total_trading_pl'] = (trading_result + report.unrealised_pl
                                                if report.unrealised_pl is not None else None)
                    view['reconciled_balance'] = report.opening_balance + trading_result + report.cash_adjustments
                view['journal'] = _journal(db, binding, boundary)
                groups = {}
                for leg in view['journal']:
                    group = groups.setdefault(leg['set_id'], dict(set_id=leg['set_id'], pair=leg['pair'],
                        direction=leg['direction'], establishment_status=leg['establishment_status'], legs=[]))
                    group['legs'].append(leg)
                view['journal_groups'] = list(reversed(groups.values()))
                for group in view['journal_groups']:
                    group['finished'] = all(leg['broker_state'] in ('closed', 'not_opened') for leg in group['legs'])
                    group['entry_at'] = next((leg['entry_at'] for leg in group['legs'] if leg['entry_at']), None)
                activity = [dict(r) for r in db.execute('''SELECT ledger_entries.transaction_id, component_key,
                    amount, category, broker_trade_id, source_field, posted, broker_transactions.broker_at
                    FROM ledger_entries JOIN broker_transactions USING (transaction_id)''')]
                activity.sort(key=lambda r: (transaction_key(r['transaction_id']), r['component_key']))
                for row in activity:
                    row['after_snapshot'] = boundary is not None and transaction_key(row['transaction_id']) > transaction_key(boundary)
                    row['period'] = _period(row['transaction_id'], binding)
                view['activity'] = activity
                view['attempts'] = [dict(r) for r in db.execute('''SELECT attempt_id, run_id, stage, pair, set_id, leg_no,
                    purpose, method, path, prepared_at, responded_at, http_status, request_id, broker_order_id,
                    broker_trade_id, broker_transaction_id, outcome, error FROM broker_attempts ORDER BY prepared_at''')]
            db.rollback()
    except (OSError, sqlite3.Error, ConfigurationError, ValueError, KeyError, TypeError, AttributeError):
        # File paths and exception text do not belong in an operator-facing response.
        view = dict(experiment=experiment, error='Notebook unavailable: missing, unreadable or incompatible records.')
    return view


def dashboard_status(root, experiment):
    if root != r.INSTALLATION:
        return {'phase': 'observing'}
    c = experiment.controller_id
    try:
        status = json.loads((r.STATUS / (c + '.json')).read_bytes())
        state = status['phase']
        r.require(status['controller_id'] == c and status['notebook_id'] == experiment.notebook_id
                  and state in ('active', 'pending', 'disabled', 'archived')
                  and r.HASH.fullmatch(status['manifest_sha256']))
        if state in ('disabled', 'archived'):
            r.require(r.RECEIPT.fullmatch(status['receipt_id']))
            r.timestamp(status['disabled_at'])
            if state == 'archived':
                r.verify_final(status['final'], status['disabled_at'])
            else:
                status['messages'] = [r.BLOCKERS[k] for k in status['blockers']]
        elif (r.REQUESTS / c).exists():
            status['phase'] = 'pending'
        elif state == 'pending':
            status['phase'] = 'unknown'
        return status
    except (OSError, KeyError, TypeError, ValueError):
        return {'phase': 'unknown'}


def create_app(root=None, *, now=None):
    root = Path(root or Path.cwd()).resolve()
    clock = now or (lambda: datetime.now(UTC))
    registry = read_registry(root)
    notebooks = {e.notebook_id: e for e in registry.values()}
    app = Flask(__name__, static_folder=None)
    app.config.update(SECRET_KEY=secrets.token_bytes(32), SESSION_COOKIE_SAMESITE='Strict',
                      SESSION_COOKIE_NAME='nnfx_dashboard', MAX_CONTENT_LENGTH=2048)
    app.jinja_env.filters.update(ny=ny_time, ny_short=ny_short, melbourne=melbourne_time,
                                summary_amount=summary_amount, duration=duration,
                                session_date=session_date, number=number, tone=tone, journal_label=journal_label)

    @app.after_request
    def committed_response(response):
        response.headers['Cache-Control'] = 'no-store'
        response.headers['Content-Security-Policy'] = "frame-ancestors 'none'; form-action 'self'; base-uri 'none'"
        return response

    def csrf(controller_id):
        return hmac.digest(app.secret_key, (session['nonce'] + ':' + controller_id).encode(), 'sha256').hex()

    def views(*, archived=False):
        instant = clock()
        result = []
        for experiment in registry.values():
            status = dashboard_status(root, experiment)
            if (status['phase'] == 'archived') != archived:
                continue
            view = read_view(root, experiment, instant, status=status, index=archived)
            view['status'] = status
            result.append(view)
        if archived:
            result.sort(key=lambda v: r.timestamp(v['status']['final']['refreshed_at']), reverse=True)
        return result

    @app.get('/controllers')
    def controllers():
        session.setdefault('nonce', secrets.token_hex(32))
        return render_template('controllers.html', title='Controller', views=views(), csrf=csrf)

    @app.post('/controllers/<controller_id>/disable')
    def disable(controller_id):
        experiment = registry.get(controller_id)
        if experiment is None:
            abort(404)
        origin = request.headers.get('Origin')
        token = request.form.get('csrf', '')
        if ('nonce' not in session or request.form.get('confirm') != 'disable'
                or not token.isascii() or not hmac.compare_digest(csrf(controller_id), token)
                or request.headers.get('Sec-Fetch-Site', 'same-origin') != 'same-origin'
                or (origin and origin not in ('https://' + request.host, 'http://' + request.host))):
            abort(403)
        status = dashboard_status(root, experiment)
        if status['phase'] == 'active':
            try:
                fd = os.open(r.REQUESTS / controller_id, os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_WRONLY, 0o600)
                os.close(fd)
            except FileExistsError:
                pass
            except OSError:
                abort(503, 'Disable request unavailable. The schedule has not been confirmed stopped.')
        elif status['phase'] not in ('pending', 'disabled'):
            abort(409, 'Cannot request disable for this controller.')
        return redirect(url_for('controllers', requested=controller_id, _anchor=controller_id), code=303)

    @app.get('/archive')
    def archive():
        return render_template('archive.html', title='Archive', views=views(archived=True), archived=True)

    @app.get('/archive/<controller_id>/runs')
    def archive_runs(controller_id):
        experiment = registry.get(controller_id)
        if experiment is None:
            abort(404)
        status = dashboard_status(root, experiment)
        if status['phase'] != 'archived':
            abort(404)
        view = read_view(root, experiment, clock(), status=status, history=True)
        return render_template('archive_runs.html', title='Run history', view=view, status=status, archived=True)

    @app.get('/controllers/<controller_id>/runs/<run_id>')
    def controller_run(controller_id, run_id):
        experiment = registry.get(controller_id)
        if experiment is None:
            abort(404)
        status = dashboard_status(root, experiment)
        view = read_run(root, experiment, run_id, status=status)
        if view['error'] is None and view['run'] is None:
            abort(404)
        return render_template('controller_run.html', title='Run details', view=view,
                               archived=status['phase'] == 'archived'), 503 if view['error'] else 200

    @app.get('/notebooks')
    def notebook_list():
        return render_template('notebooks.html', title='Notebooks', views=views())

    @app.get('/notebooks/<notebook_id>')
    def notebook_detail(notebook_id):
        experiment = notebooks.get(notebook_id)
        if experiment is None:
            abort(404)
        status = dashboard_status(root, experiment)
        view = read_view(root, experiment, clock(), detail=True, status=status)
        return render_template('notebook.html', title=experiment.notebook_name, view=view, status=status,
                               archived=status['phase'] == 'archived',
                               trades=journal_table(view, request.args) if view['error'] is None else None)

    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path.cwd())
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8878)
    args = parser.parse_args()
    # Direct entry point never invokes Flask CLI dotenv discovery or a reloader.
    create_app(args.root).run(host=args.host, port=args.port, debug=False, use_reloader=False, load_dotenv=False)


if __name__ == '__main__':
    main()
