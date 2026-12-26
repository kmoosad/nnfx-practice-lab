# Retire a practice controller and reuse its account

The [brief](../PROJECT_BRIEF.md#notebook-and-practice-dashboard) defines the owner’s decision.
[Status](STATUS.md#controller-retirement) distinguishes offline verification from deployment.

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

## Architecture

### Separate experiment history from account ownership

Keep every experiment in `config.toml` for the dashboard and [backup](../deploy/practice_backup.py).
Private ownership checks reject orphaned plans. Disable leaves the registry and unrelated plans
and timers unchanged.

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

[Private settings](../nnfx_practice/config.py) check the actual account ID across unarchived
assignments, including pending setup and disabled controllers. The existing binding digest
includes controller and notebook IDs and cannot detect conflicting assignments by itself.
Exclude verified archives before loading private settings, preflight or renewing plans.
Keep disabled bindings available for reconciliation, evidenced issue resolution and
release checks only. The [receipt checks](../nnfx_practice/retirement.py) require a matching
binding and original plan, a confirmed timer stop and a balanced final snapshot for an archive.
Preflight can precede the first plan for a new registration without a notebook or claims.
Existing notebooks require protected plans. Keep the current SQLite schema.

### Dashboard action

The [dashboard](../nnfx_practice/dashboard.py) opens notebooks read-only. Each active
controller card has one action, with no typed confirmation.

- Show **Disable permanently**. A confirm/cancel dialog names the notebook and controller
  and explains that open trades become your responsibility. Display the last saved update
  time. Retain the decision time without attributing it to a person.
- Submit `POST /controllers/<controller_id>/disable` for a registry ID. Keep GETs observational. Use standard
  [cross-site request protection](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)
  for the form. There is no new account or run validation on click.
- Show **Pending** until the host confirms. If the outcome is unknown, say so. On success
  show **Disabled · awaiting reconciliation** on both main lists with the disable time and
  **Copy Codex prompt**. Keep selectable text available if copying fails. Retain
  warnings, omit scheduled refresh reminders and require finalisation even when flat.

### Narrow host action

Each [systemd path unit](https://www.freedesktop.org/software/systemd/man/latest/systemd.path.html)
watches one fixed marker in `/run/nnfx-practice-disable`. Its instance selects the controller.
The helper consumes the marker once without opening it or accepting a path or command.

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

[Dispatch](../nnfx_practice/qualification.py) takes the notebook lock before claiming the date.
It rechecks the protected plan under lock and holds exclusion through
[master](../nnfx_practice/master.py) completion and notebook close. Preserve permit
revocation checks before sending changes. Apply the same state rules to setup, maintenance
and legacy aliases so no stale operation can reopen the experiment.

## Manual reconciliation and finalisation

Use a dedicated local operation, separate from the dashboard, available to Codex under
a reviewed, narrowly scoped host grant. Under the same locks, match the controller,
notebook and disable receipt. Return an existing archive before any private lookup.
Otherwise verify the disabled plan, stopped schedule and original binding.
Use the [writer](../nnfx_practice/finalise.py) with the default GET-only [PracticeBroker](../nnfx_practice/broker.py).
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

**Archive** appears beside **Controller** and **Notebooks** in the [primary navigation](../nnfx_practice/templates/base.html).
It opens `/archive` directly. Only a sealed archive receipt moves an experiment off
both main lists. A failed or incomplete reconciliation leaves the prompt and reason
visible there. The move changes visibility only.

Show one row per experiment, newest final snapshot first. Stack on phones. The figures below are synthetic.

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

Resetting 10,240 AUD to 10,000 after release leaves +240 AUD archived in this example.
The new notebook starts at zero P/L and imports only after its opening cursor.

## Installation and recovery

This is a separate administrator change. Existing release grants cannot install the new
privileges. Do not use an operating account as a test. Rehearse under synthetic identities
with isolated paths and timers first. Use the [supervisor upgrade](CONTROLLER_DEPLOYMENT.md)
as the source of the frozen administrator package. Preserve every original plan, approved
binding, schedule, notebook, Q0, claim, deployed file digest and rollback receipt.

1. Under deployment and notebook exclusion, stage the reviewed writer, dashboard and
   [supervisor](../deploy/controller_deploy.py) together. Update both installed code copies,
   matching control evidence, current plan hashes and dashboard pins. Review the updated
   [service sandbox](../deploy/nnfx-practice-dashboard.service), [health probes](../deploy/dashboard_deploy.py) and dashboard deployers’ new ability to request disable.
   Recheck independent schedules and all five existing bindings before restoring eligible timers.
2. Point `/usr/local/lib/nnfx-retirement` at the verified, root-only supervisor release.
   The [helper](../deploy/retire_controller.py) imports from this fixed tree. Never run a
   checkout or the trading environment as root. Install [tmpfiles](../deploy/nnfx-practice-disable.conf)
   under `/etc/tmpfiles.d/` and apply that file. Install the [path](../deploy/nnfx-practice-disable@.path)
   and [oneshot](../deploy/nnfx-practice-disable@.service) templates under `/etc/systemd/system/`.
   Reload the manager. The request directory belongs to `nnfx-view` with mode 0700.
3. Create `/etc/nnfx-practice/retirement` as `root:nnfx-read` mode 0750. Verify the writer can
   list and read protected plans. Run this as administrator for each controller to rebuild
   public status from the plan and finish interrupted revocation.

   ```sh
   /usr/bin/python3 -ISB /usr/local/lib/nnfx-retirement/deploy/retire_controller.py sync "$controller_id"
   ```

   Enable and start `nnfx-practice-disable@<controller_id>.path` for provisioned controllers.
   Check the fixed marker path, service instance, timer target and boot persistence.
4. Install the [no-argument wrapper](../deploy/nnfx-practice-finalise) root-owned mode 0755
   at `/usr/local/sbin/nnfx-practice-finalise`. Review and validate the only additional
   sudoers entry with `visudo` before installing it mode 0440.

   ```text
   codexdev ALL=(root) NOPASSWD: NOSETENV: /usr/local/sbin/nnfx-practice-finalise ""
   ```

5. Verify the viewer cannot access private settings, plans, commands or the broker. Check
   all three pages and prior deep links before exposing Disable. Restart the dashboard
   after adding a registry row. Receipt transitions alone do not require a restart.

If disable is unconfirmed, inspect the marker, watcher, protected plan and timer. A failed
lock consumes the request without interrupting the controller. An enabled original plan
needs a fresh confirmation. A revoked plan needs administrator `sync`. Never re-enable
it. If sealing succeeded but publication failed, repeat the prompt to republish the receipt.
A crash before sealing requires another manual reconciliation.

The [backup](OPERATIONS.md#on-demand-usb-backup) includes original and current evidence,
receipts, plans and every notebook. After restore reconcile subsequent decisions, account
assignments, claims and activity before scheduling. Regenerate the summaries from protected
plans. Never undo retirement during rollback.

See [acceptance](ACCEPTANCE.md#permanent-retirement-and-account-reuse) for test coverage.
Only a separately authorised practice reconciliation establishes account agreement.

## Codex prompt

The [dashboard template](../nnfx_practice/templates/prompt.html) fills the three identifiers.
Use **Copy Codex prompt** on either main page. **Show Codex prompt** offers selectable text
if clipboard access is unavailable. The wrapper accepts at most 512 bytes of JSON on stdin,
with exactly `controller_id`, `notebook_id` and `receipt_id` from the confirmed disable.
No private account ID, credentials or custom paths are required.
