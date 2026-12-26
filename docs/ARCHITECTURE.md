# Architecture and presentation

The owner approved this architecture under the [project brief](../PROJECT_BRIEF.md).

## Runtime and deployment

Use one Python master process per controller, calling Manage Open Trades and
Manage New Trades sequentially. A child is a recorded stage, not another worker.
The master owns its run identity, binding, broker client and notebook connection.
Independent accounts can run concurrently with separate SQLite notebooks and systemd
services. Avoid queues, a reconciliation daemon and research framework dependencies.

The target is Ubuntu `thinkbook-server`: a private Python environment, per-controller
oneshot service/timer templates and a separate Flask/Jinja/Waitress dashboard.
The timer owns the New York schedule, DST and missed launches. [Operations](OPERATIONS.md#installed-layout-and-scheduling)
owns host settings, permissions, maintenance and deployment. Observe clock, dispatch and wakefulness.

Reuse HTTPS connections with bounded timeouts. After claiming the date, scheduled processes
pace new connections across accounts for [OANDA’s two-per-second limit](https://developer.oanda.com/rest-live-v20/development-guide/).
Each holds an exclusive lock on `var/qualification` for 550 ms and releases it before connecting.
Allow five seconds to acquire the lock. Keep requests on established connections independent.
Qualify traffic against broker limits. Timing observations inform schedule review only.
[Design](DETAILED_DESIGN.md#configuration-and-records) owns account pinning and durable records.

## Numbered workflow

```mermaid
flowchart TD
    T[1. Per-controller timer] --> M[2. Master and child records]
    M --> R[3.1 Reconcile registered sets and due stops]
    R --> O[3.2–3.6 Surviving pairs: capture, signals, close, confirm]
    O --> B[4.1 One realised sizing balance]
    B -->|available| E[4.2 Notebook eligibility for next pair]
    E -->|eligible| C[4.3 Fresh capture: C1, ATR and bound C2 filter]
    C --> N[4.4 Size, margin check and protected entry]
    N --> P{4.5 More pairs?}
    E -->|blocked| P
    P -->|yes| E
    P -->|no| F[5. Reconciled reporting and run outcome]
    B -->|failed| F
```

`master` owns steps 2, 4.1 and 5; `manage_open` owns 3.1–3.6; `manage_new` owns
4.2–4.5. Step 3.1 loads registered sets with both expected legs and unresolved
evidence. Follow the [brief's sequence](../PROJECT_BRIEF.md#trading-sequence) and
[design commit/failure rules](DETAILED_DESIGN.md#run-and-commit-contracts).
The diagram abbreviates invalid-input/no-event skips; it requires neither an
entry for every capture nor final broker work after a fatal failure.

## Configuration and reuse boundaries

The [design](DETAILED_DESIGN.md#configuration-and-records) owns registry fields,
private configuration, immutable bindings and SQLite storage. New strategies follow
the [separate-account rule](../PROJECT_BRIEF.md#strategy-selection) with a single shared
practice token. Use New York dates/offsets for display and sessions.
Decimal arithmetic surrounds the lab's unchanged numerical calculations.

Package only the manually selected lab conversions, pure helpers and exact
transitive dependencies with manifests/provenance. Runtime never imports the
sibling checkout or operating database. Offline identical-input comparison may
read them. [Calculation contracts](#candle-and-signal-inputs) own
ATR, event and history details. [Python 02](PYTHON_02.md), [Python 03](PYTHON_03.md),
[Python 04](PYTHON_04.md) and [Python 05](PYTHON_05.md) own experiment-specific integration decisions.

## Candle and signal inputs

Qualify the shortest sufficient rolling count for warm-up, prior events and ATR,
including sensitivity to recursive initialization. Anchored mode follows its bound origin.
Both stages use one capture function: daily mid prices, `smooth=false`,
`dailyAlignment=17`, `alignmentTimezone=America/New_York`, exact bound `count`.
Require ordered, nonduplicate, aligned valid OHLC; all preceding bars completed;
final candle incomplete and due to end at 17:00 on the run's New York date.
A response at/after rollover, completed-only/next-session response or wrong count
is unavailable; no padding, shortened window or older-candle fallback. Resolve
sessions with New York DST/weekends, not fixed UTC-day subtraction. A valid capture
continues to supply that stage's actions even if execution later crosses rollover.

Record request/response times, received count, signal start, intended session and
validation result. Calculations stay in memory; retained practice candles
are separate evidence. Each stage calculates independently under the
[entry rule](../PROJECT_BRIEF.md#manage-new-trades). A broker closure not yet reconciled
can leave the pair conservatively skipped for this run.

Results distinguish `long`, `short`, `no_event`, `unavailable` and errors. Save
current/prior operands and rule IDs. Preserve lab equality/missing-value/transition
helpers and reject invalid simultaneous directions without invented precedence.
Evaluate C1/Exit independently; one valid opposite event remains actionable when
the other or ATR is unavailable. Retain true-range candidate order, nine-decimal
half-away-from-zero comparisons, first full-precision winner on ties and `math.fsum`
simple ATR(14). Lift only the research fixed-length guard. ATR needs at least 15
bars; use a round-trippable decimal string only at the sizing boundary.

The optional manifest `history_initialization` has `mode=anchored`, exact UTC
`start`, `calendar=new_york_weekdays`. Raw capture still requires the exact count.
Only this mode accepts completed Friday/Saturday-start bars in raw history; remove
them from the indicator suffix starting at the mandatory origin. Require at least
15 retained bars; the final partial never receives that exception. Record
`indicator_history_start`, `indicator_candle_count`, `excluded_non_session_candles`.
All selected indicators and sizing ATR use the same suffix. Missing origin fails; no persistent
candle/state store is introduced. Other strategies retain rolling initialization.

For a new strategy, evaluate its frozen C2 direction over the entire qualified history
through the Stage 2 partial candle for each candidate. Replay includes bars without events.
Use the definition's precision, operand types, current gates and any approved remembered
direction. Discard the replay after the decision. A calculation error fails that pair.
The C2 calculation is independent of open-trade management.
[Selected package contract](IMPLEMENTATION_PLAN.md#c2-strategy-selection-and-qualification)

[Lab ATR standard](/home/codexdev/projects/nnfx-indicator-lab/docs/standards/ASSESSMENT.md#true-range-and-atr)
and [signal helpers](/home/codexdev/projects/nnfx-indicator-lab/nnfx/signals.py) are source references;
selected manifests pin the exact versions used at runtime.

## Notebook dashboard

The brief owns [journal fields and pip rules](../PROJECT_BRIEF.md#notebook-and-practice-dashboard);
[design accounting](DETAILED_DESIGN.md#monetary-records) owns totals, Q0 and cutoffs.
Use server-rendered navigation. [Permanent disable](CONTROLLER_RETIREMENT.md#dashboard-action)
is the only POST. Disabled controllers stay on both lists without missed-run reminders until archived.

| GET view | Contract |
| --- | --- |
| `/archive` and `/archive/<controller_id>/runs` | [Archived experiments](CONTROLLER_RETIREMENT.md#archive-page) and all runs. Journal and run detail URLs remain stable. |
| `/controllers` | Account freshness/issues, latest master and two stages, committed progress and metadata-only previous history. |
| `/controllers/<controller_id>/runs/<run_id>` | Details loaded on demand from that registered controller's notebook; unknown IDs cannot select another notebook. |
| `/notebooks` | Notebook/journal link, account figures at one reporting snapshot, linked controller and immutable strategy/rules. |
| `/notebooks/<id>` | Account figures, every recorded trade leg in one filtered table, full selected records/fills, issues, requests, activity and strategy/lifecycle details. |

### Controller presentation

The owner accepted the account-first layout and wording changes on 20 November.
Lead with notebook name, secondary controller identity, account freshness and open
issues, then latest run and two stacked stages. Empty issues use one line. Keep
failed/stale refreshes, latest failed checks and unfinished decisions visible.

Stage 1 reports reconciliation and how many pairs with existing trades were
reviewed. Stage 2 reports pairs checked out of 28 and shows “New trades opened”
when a pair in this run has a broker-confirmed open or closed leg. Count each
such pair once, including a partially opened set. A subsequent close preserves
the opening count. Progress in each stage counts committed final pair outcomes,
including failed and unavailable checks. Entry `skipped` means “with no entry”
and includes the recorded reason. Management `skipped` means “exit check(s)
unavailable”. Completed empty management says “No open trades to manage”
and omits a zero-only outcome line.

“No new entries” requires a completed entry stage, all expected pairs skipped and
no set recorded for that run. “Account records matched to broker” requires the
stage's referenced snapshot to be reconciled. These labels describe saved records,
not current service liveness. For an occupied or blocked pair, explain when the
controller skipped entry and why an open or unconfirmed trade or an unresolved
pair issue can prevent entry. The combined reason alone does not identify which
condition applied.

Place “Previous run history” immediately after latest “Run and reconciliation
details”, before account-data details. Start collapsed. Show the prior-run count
in the heading and, when nonzero, the number with errors or unfinished records.
On expansion, show an empty message or list earlier runs with dates, status,
duration, invocation mode and error/unfinished indicators. Each link opens a
separate tab/window according to browser preference. Do not embed or prefetch
historical stages, decision reasons or reconciliation records in the controller request.

Latest and historical details retain full IDs, exact timestamps/durations,
current/last steps and pairs, reconciliation and resolved issues in native
expandable sections. Readable duration rounding never changes stored values.
Plain labels accompany exact issue codes and operator responses.

### Notebook overview and journal

Use account-first order: name/journal link, freshness/warnings/open-issue count,
then balance and separate realised profit/loss at the common reporting snapshot.
Latest saved-run status and controller link follow. Keep strategy version, count
and indicator names visible; put full rules/parameters, snapshot identities/times
and historical activation records in details. Apply the accounting contract above.

Balance is neutral, without a profit-style plus sign. Signed result text uses
green/red for positive/negative, neutral zero and thousands separators without
dropping significant monetary digits. Above the journal's two-column account summary,
show the Melbourne date of the notebook's original practice start and the Melbourne
date, time and zone of its saved reconciled update. Use the notebook's currency.
Show saved balance, realised profit and loss, their net, financing, commission and
other charges. Add those signed charges to net realised P/L, then add the saved
unrealised P/L across all open trades for the prominent final total. Display at
least four decimal places. Missing unrealised P/L leaves the total unavailable.
The expandable balance breakdown adds the after-charges trading result and cash
adjustments to the opening balance. Cash adjustments affect balance only.

The owner specified one trade table and filters on 25 November. Include open,
closed, confirmed-not-opened and unconfirmed/planned legs. Default to newest sets
first, adjacent Trade 1/Trade 2 rows with their shared set ID. Preserve all brief
table fields plus initial/current units, stop-to-entry status and original/current
protection evidence. Commission, other charges and reporting period appear in trade
details. Planned legs have no invented fills or IDs.

For a closed leg, show the Exit signal, reverse C1 signal or both from the saved
management decision when its close request matches the final broker fill by request,
returned order or returned fill ID. An unmatched market close or missing trigger
shows “Trade close order (trigger unconfirmed)”. Protective fills keep the broker's
reason. The full record retains the original broker code.

Read-only GET filters combine search, pair, status, direction, reporting period
and inclusive New York entry dates. Show matching/total counts; clear restores
all records. Invalid choices/ranges show an error, not unfiltered output. Filters
never recalculate account summaries. Search understands displayed exit labels
and original broker codes. Stored and searched text is escaped.

Allow horizontal scrolling on all screen sizes; pin pair/leg identity horizontally and
headers vertically. Closed protection is inactive; it must not be labelled as a
missing active stop or an unconfirmed planned target. Open/unconfirmed protection
and failed/unknown stop-to-entry outcomes retain warnings.

Each row links, with selected filters preserved, to its full record and fills
below the table. Resolve selections only inside the selected notebook. The
selected record opens as a native disclosure with identifiers, exact broker times,
original/current protection, final exit evidence, charges and raw reason/stop codes
beside readable labels. Distinguish still open, not opened, unconfirmed and missing
values. Explain the reporting period, paired trades, units and filters versus totals in expandable
help; headings reflect journal sections.

Entry/exit table dates use day, abbreviated month and year on one line; the second
shows 24-hour New York time, timezone abbreviation and UTC offset. Omit fractional
seconds from table text only: preserve the full broker timestamp in the time
element, tooltip and expanded record. Browser timezone never alters trading dates.

Activity and request outcomes follow trades in disclosures. Show a top warning
for activity newer than the account snapshot and expand that activity by default;
uncertain/unsuccessful requests also expand. Posted amounts stay separate from
informational allocations. Strategy, original starting balance and historical
activation records follow. Presentation never changes accounting or eligibility.

### Freshness, isolation and accessibility of records

Display the accounting contract's common snapshot/time, with newer confirmed
activity visible and labelled separately. Missing snapshots show unavailable
figures. Show refresh age, latest run and failed/unfinished refresh. A scheduled
weekday launch for an active controller without a later snapshot makes the view stale, without catch-up
or broker polling.

Use short consistent read transactions, read-only SQLite with committed WAL
visibility, registry-allowlisted notebook IDs and a trusted-LAN listener. GETs
never create/migrate notebooks; missing, incompatible or unreadable notebooks show
an explicit error. The service has no private `.env`, broker client,
notebook write connection, controller invocation or trading/configuration/disposition route.
Deployment permissions are separate from its runtime identity; the full
[deployment authority contract](OPERATIONS.md#dashboard-deployment-authority)
remains restricted to the reviewed dashboard allowlist.

## Integration evidence boundary

Use the [design's sizing/order contracts](DETAILED_DESIGN.md#sizing-and-two-leg-entry)
and [account/execution evidence requirements](ACCEPTANCE.md#account-and-execution-evidence).
[Verification](VERIFICATION.md) retains dated preflight and strategy results.
