# Retire a practice controller and reuse its account

Design for review on `controller-retirement`. No implementation, deployment, trading or
account changes are authorised by this document. The current
[brief](../PROJECT_BRIEF.md#notebook-and-observational-dashboard) and
[operating rules](OPERATIONS.md#installed-layout-and-scheduling) remain in force.

## Owner decisions

1. You decide when to finish. Outside operating hours, with the controller idle,
   choose **Disable permanently** on Controller. Anyone with demo dashboard access
   can do this. No login, busy check or timing gate.
2. Disable stops scheduling with zero OANDA calls. No automatic entries, exits, stop
   changes or checks follow. Close trades at OANDA yourself. Broker orders can still fill.
3. The [Codex prompt](#codex-prompt) reconciles, archives and releases in one step when
   clear. Otherwise it reports blockers and keeps the account reserved. Repeat manually
   after resolution. No resume, scheduled retry or second approval.
4. Keep disabled experiments on **Controller** and **Notebooks** until finalisation
   succeeds. Then move them to **Archive**, a third top-level menu item. One row per
   experiment links to its trading journal and run history.
5. You adjust the balance at OANDA after archiving. Future reuse follows reviewed setup
   with a new controller, new notebook and the existing opening balance calculation.

## Proposed architecture

### Separate experiment history from account ownership

Keep `config.toml` as the catalogue of all experiments. Removing a row would hide its
[dashboard links](../nnfx_practice/dashboard.py) and [backup](../deploy/practice_backup.py).
Editing the catalogue also changes the digest pinned by [every plan](../nnfx_practice/qualification.py).
Disable leaves that file and all unrelated schedules and plans alone.

Keep controller and notebook IDs unique forever. Retain the existing
[immutable binding](../nnfx_practice/schema.sql). Use the controller ID for runs and
claims, and notebook ID for journals. The broker account number can recur in old notebooks.

| State | Permitted work | Account assignment |
| --- | --- | --- |
| Active | Existing scheduled practice run | Reserved |
| Disabled | Manual finalisation and existing issue procedure | Reserved |
| Archived | Read-only history | Released by this controller |
| Incomplete or contradictory evidence | Inspect and recover | Hold |

The protected plan records the original plan, binding digest, disable receipt ID and
time, timer outcome and final receipt. Existing enabled plans stay active.
`enabled=false` alone cannot distinguish retirement from setup or deployment.
Only the protected plan authorises release. Publish a read-only summary on transition
and recovery. Read it outside the registry cache on every request. Report missing
or inconsistent status as unknown. Never release an account on a missing receipt.

[Private settings](../nnfx_practice/config.py) currently reject duplicate account IDs
across all experiments. Check the actual private account ID across all unarchived
assignments, including pending setup and disabled controllers. The existing binding digest
includes controller and notebook IDs and cannot detect conflicting assignments by itself.
Exclude verified archives before loading private settings, preflight or renewing plans.
Keep disabled bindings available for reconciliation, evidenced issue resolution and
release checks only. No notebook schema change or new account database is proposed.

### Dashboard action

Replace the blanket “Read-only dashboard” label. Keep notebooks read-only. On each
active controller card, offer a single action with no typed confirmation.

- Show **Disable permanently**. A confirm/cancel dialog names the notebook and controller
  and explains that open trades become your responsibility. Display the last saved update
  time. Retain the decision time without attributing it to a person.
- Submit one POST for the existing registry ID. Keep all GETs observational. Use standard
  [cross-site request protection](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)
  for the form. There is no new account or run validation on click.
- Show **Pending** until the host confirms. If the outcome is unknown, say so. On success
  show **Disabled · awaiting reconciliation** on both main lists with the disable time and
  **Copy Codex prompt**. Keep selectable text available if copying fails. Retain
  warnings, omit scheduled refresh reminders and require finalisation even when flat.

### Narrow host action

Give `nnfx-view` one writable request directory under `/run`, outside practice data.
Use a [systemd path unit](https://www.freedesktop.org/software/systemd/man/latest/systemd.path.html)
per provisioned controller. Creating its fixed marker wakes a matching administrator-installed
one-shot helper. The instance determines the target. Consume the marker once without
reading contents or accepting a command, arbitrary path or service name. No new listener.

The viewer cannot read credentials, write plans or notebooks, use systemctl, contact
OANDA, start runs or release accounts. Review the new disable power for dashboard
deployers too. Any viewer could end an experiment deliberately or by mistake.

Acquire deployment then notebook locks without waiting. Never interrupt a run.
On lock failure leave the action unconfirmed. Publish pending status, atomically
persist `enabled=false` and retirement intent, then
[stop and disable](https://www.freedesktop.org/software/systemd/man/latest/systemctl.html)
the exact timer. Verify inactive and disabled before reporting success. Preserve the
first disable time on repeats. After revocation keep execution blocked on failure
and recover from the receipt.

[Dispatch](../nnfx_practice/qualification.py) currently claims the date before
[the master](../nnfx_practice/master.py) takes its lock. Acquire that lock once before
claiming the date and hold it through notebook close. Recheck the protected plan under lock. Preserve permit
revocation checks before sending changes. Apply the same state rules to setup, maintenance
and legacy aliases so no stale operation can reopen the experiment.

## Manual reconciliation and finalisation

Use a dedicated local operation, separate from the dashboard, available to Codex under
a reviewed, narrowly scoped host grant. Under the same locks, match the controller,
notebook and disable receipt. Return an existing archive before any private lookup.
Otherwise verify the disabled plan, stopped schedule and original binding.
Use the practice writer with the default GET-only [PracticeBroker](../nnfx_practice/broker.py).
No trading permit, date claim, master run, setup, candles or strategy execution.
The privileged helper owns the locks and plan. The writer inherits exclusion for this
operation and returns the committed snapshot reference. It cannot edit the plan.

Use [reconcile_snapshot](../nnfx_practice/reconciliation.py) with a retirement purpose.
Import the full interval through a fresh matching account snapshot. Retain partial
reductions, closing fills, broker reasons, financing and charges. A close order alone
does not identify the operator. Preserve the [journal attribution rules](ARCHITECTURE.md#notebook-overview-and-journal).

Use the existing snapshot transaction and callback to assess the following evidence.

- Use [account checks](../nnfx_practice/preflight.py) for ID, currency and matching lists
  and counts. Require zero open trades, open positions and pending orders in the
  [OANDA account record](https://developer.oanda.com/rest-live-v20/account-df/).
- Reuse [require_clear](../nnfx_practice/lifecycle.py) for terminal sets, resolved legs,
  no open issues and no prepared, pending or unknown attempts. Also require complete
  closing evidence or confirmed non-opening for each leg. An empty list cannot prove closure.
- Ledger and balance agree. The cursor matches the snapshot boundary. No known newer
  activity, deferred transaction or unexplained amount remains.

Commit valid observations even when a trade remains open. If reconciliation fails, retain
the last good figures and the failure. Report blockers without clearing issues. Existing
[evidenced disposition](DETAILED_DESIGN.md#failure-and-disposition) stays separate.

After the writer commits a clear snapshot and closes the notebook, seal the archive
receipt in the protected plan while holding both locks. This releases the account for
reviewed setup. Keep the original disable receipt ID and add the final
snapshot ID, transaction boundary, binding, currency and time. A crash before sealing
keeps the account reserved. Repeating the prompt after sealing returns the receipt
without broker access, even if the account has since been reassigned.

## Archive and reuse

Leave the SQLite notebook in place, read-only to the application, with committed WAL
data readable. Preserve its original opening snapshot (Q0), activation history, manifest,
raw captures, claims including orphans, run and stage records, signal operands, sizing,
attempts, failures, dispositions, transaction variants, broker IDs, fills and ledger.

### Archive page

Add **Archive** beside **Controller** and **Notebooks** in the [primary navigation](../nnfx_practice/templates/base.html).
It opens `/archive` directly. Only a sealed archive receipt moves an experiment off
both main lists. A failed or incomplete reconciliation leaves the prompt and reason
visible there. The move changes visibility only.

Show one row per experiment, newest final snapshot first. Stack on phones. Sample data below.

| Experiment | C1 | C2 | Exit | Disabled | Final trading P/L | History |
| --- | --- | --- | --- | --- | --- | --- |
| Python 4 - Vector Trend | Vector Trend | Eye Trend Zones [EyeAlgo] | [blackcat] L2 Ehlers Hilbert Channel Breakout Trading System | 18 Jan 2027 | +240.0000 AUD | Trading journal · Run history |

Use the [controller card](../nnfx_practice/templates/controllers.html) name
(`notebook_name`). Keep IDs for links. Read full indicator titles from the original
notebook manifest (`research_provenance.roles`). Show “Not used” for strategies without
C2 and “Unavailable” for missing expected titles. Keep final timestamps and zones in details only.
Show [final P/L](../nnfx_practice/ledger.py) after financing and charges, excluding cash
adjustments. Retain real errors and omit missed-run warnings. Flag mismatched or missing
records in their row. Never substitute another experiment’s data.

- **Trading journal** opens the existing `/notebooks/<notebook_id>` with filters and fills.
- **Run history** opens `/archive/<controller_id>/runs` with all runs, newest first,
  including failures and unfinished runs. Fetch details on demand at the original
  `/controllers/<controller_id>/runs/<run_id>`. Never load all trade or run details on the index.
- Keep Archive selected on these pages. Return to the matching archive row from journal
  or history and to the run list from run details. Show no trading or retirement actions.
  An empty Archive says “No archived experiments yet.” If everything is archived,
  link both empty main pages to Archive and adapt [health checks](../deploy/dashboard_deploy.py)
  that require cards. Preserve journal and run URLs, including saved filters.

### Account reuse

Provision a fresh controller, notebook ID and file, connection key, run prefix,
claims and plan under exclusion. Check prior release and exclusive ownership. Update
current plan digests for the new registry. Preserve archives. Follow
[normal initialisation](IMPLEMENTATION_PLAN.md#practice-lifecycle) for account checks,
balance and cursor. Never replay [old setup](OPERATIONS.md#completed-procedures-are-not-retries).

The example grows from 10,000 to 10,240 AUD after charges without transfers. Resetting
to 10,000 AUD leaves +240 AUD archived. The new notebook starts at zero P/L and
imports only after its opening cursor.

## Installation and recovery

The [release supervisor](CONTROLLER_DEPLOYMENT.md) expects every plan to be enabled.
Validate complete membership, check retired plans and timers separately, and restore
only eligible schedules. Keep disabled bindings usable for finalisation after an update.
Check that archived plans remain sealed at their original digests.
Include receipts, original and current plans, evidence and every notebook in
[backup](OPERATIONS.md#on-demand-usb-backup).
On restore reconcile the latest retirement decisions, assignments, claims and broker
activity before enabling schedules. Never undo retirement during rollback.

Existing [dashboard](OPERATIONS.md#dashboard-deployment-authority) and controller grants
do not cover the new units, writable request directory or finalisation helper. Prepare
a separately reviewed administrator installation with updated service checks, deployment
pins and compatible readers, release and recovery tools before exposing Disable. Preserve
the five current bindings, schedules, Q0s and claims. Do not test by retiring an
operating controller.

## Build sequence and acceptance

| Order | Deliverable | Focused checks |
| --- | --- | --- |
| 1 | Lifecycle and private ownership | [Bindings](../tests/test_m01.py) cover all five existing experiments, duplicates, missing state and multiple historical uses of one account. |
| 2 | Disable helper and dispatch exclusion | [Permits](../tests/test_m10_integration.py), [claims](../tests/test_m10_automatic.py) and [host](../tests/test_m09.py) cover duplicate requests, lock conflicts, interruption, reboot and stale permits. No broker calls, new claims or changes to other controllers. |
| 3 | Manual finalisation and reuse | [Import](../tests/test_m02.py) and [lifecycle](../tests/test_m07.py) cover manual and protective fills, partial closes, pending orders, uncertainty, failed GETs, deferred activity, crash boundaries and the balance example. Assert GET only and repeat after reassignment without a broker call. |
| 4 | Releases, backup and restore | [Supervisor](../tests/test_controller_deploy.py) and [backup](../tests/test_practice_backup.py) rehearse mixed states and all archived. Recover WAL-only records and evidence without reactivation. |
| 5 | Dashboard and prompt | [Views](../tests/test_m08.py) and [deployment](../tests/test_dashboard_deploy.py) cover cancel, confirmation, cross-site requests, prompt IDs, controller names, legacy and C2 titles, mobile and desktop, old links, returning to the correct row, empty lists, archived `notebook-a` and all archived. |

Before build, review this proposal against the owner's 95% confidence threshold.
At build, replace superseded rules in the brief, architecture, detailed design, working
guidance, operations and acceptance checklist. Record [evidence by class](ACCEPTANCE.md#account-and-execution-evidence).
Follow offline tests with isolated system-manager checks. Only a separately authorised
practice reconciliation can establish actual account agreement.

## Codex prompt

After installation the dashboard fills the three IDs from the confirmed disable
receipt. Never insert user notes or private configuration.

```text
Finalise NNFX practice controller <controller_id>, notebook <notebook_id>,
using disable receipt <receipt_id>. I manage trades and orders at OANDA.

Use only the installed retirement procedure. Match all three IDs. If already archived,
report the saved result without contacting OANDA. Otherwise verify the original binding,
stopped schedule and revoked trading authority. Stop if unavailable or mismatched.

I authorise practice GETs and recording confirmed facts in this notebook. Reconcile to
a fresh broker snapshot. Never run the controller, change orders or trades, clear issues,
replay claims, restart schedules or assign the account. Keep private IDs and tokens hidden.

If any trade, order, uncertain outcome, missing fill, discrepancy or other blocker remains,
keep it disabled and reserved. Report what remains. Otherwise archive the final result
and release the account for reviewed reuse. Report snapshot time and boundary, balances,
trading P/L after charges, cash adjustments, journal link and release status.
```
