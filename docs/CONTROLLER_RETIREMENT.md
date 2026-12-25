# Retire a practice controller and reuse its account

Design for review on `controller-retirement`. No implementation, deployment, trading or
account changes are authorised by this document. The current
[brief](../PROJECT_BRIEF.md#notebook-and-observational-dashboard) and
[operating rules](OPERATIONS.md#installed-layout-and-scheduling) remain in force.

## Owner decisions

1. You decide when the experiment is finished. Outside operating hours, with the
   controller idle, choose **Disable permanently** on Controllers. Anyone with existing
   demo dashboard access can do this. No login, role, busy check, time gate or scheduled retry.
2. Disable stops the schedule and makes **no OANDA calls**. There are no further entries,
   automatic exits, stop moves, order changes or scheduled reconciliations. You close
   remaining trades at OANDA. Existing broker-held orders can still fill.
3. Run the [Codex prompt](#codex-prompt) once you have finished. It reconciles and, if
   clear, archives and releases the account in one operation. If blocked, it reports what
   remains and keeps the account reserved. Run it again after resolving the blocker.
   There is no resume or second approval step.
4. Both dashboard pages keep the complete history under **Archived**. Highlight the
   final reconciled result after closure and record the disable time separately.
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

Store irreversible transitions in the existing protected per-controller plan. Save
the original plan, binding digest, disable receipt ID and time, timer outcome and final
receipt. Existing enabled plans without retirement data keep their current meaning.
`enabled=false` alone cannot distinguish retirement from setup or deployment.
Publish a read-only summary for the viewer after each transition. Derive it from
the protected plan, the sole authority. A missing retirement receipt cannot release
an account. Read status on each page load, outside the registry cache. Rebuild the
summary from the protected plan on recovery. A missing or inconsistent summary
displays “Status unknown” and never implies that retirement succeeded.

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
  time. Record the action and time without claiming to know who confirmed it.
- Submit one POST for the existing registry ID. Keep all GETs observational. Use standard
  [cross-site request protection](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)
  for the form. There is no new account or run validation on click.
- Show **Pending** until the host confirms. If the outcome is unknown, say so. On success
  show **Disabled · awaiting reconciliation** on both main lists with the disable time and
  copyable prompt, prefilled with controller, notebook and disable receipt IDs. Keep
  actual warnings visible. Stop expecting scheduled updates.
  Even an apparently flat account needs the prompt.

### Narrow host action

Give `nnfx-view` one writable request directory under `/run`, outside practice data.
Use a [systemd path unit](https://www.freedesktop.org/software/systemd/man/latest/systemd.path.html)
per provisioned controller. Creating its fixed marker wakes a matching administrator-installed
one-shot helper. The instance determines the target. Consume the marker once without
reading contents or accepting a command, arbitrary path or service name. No new listener.

The dashboard still cannot access credentials, write notebooks or plans, invoke systemctl,
contact OANDA, start trading or release an account. Its new authority is limited to
requesting permanent disable. Existing dashboard code deployers would gain this same
ability. Include that change in the host review. Anyone with access could end another
person's experiment, intentionally or by mistake.

Use the existing deployment and notebook locks in that order. Idle operation is the
owner's precondition. Add no run detection, waiting or interruption. A lock failure
leaves the action unconfirmed. Publish pending status before revoking authority so
a crash cannot leave a stale success message. Under exclusion, atomically persist
`enabled=false` with retirement intent, then
[stop and disable](https://www.freedesktop.org/software/systemd/man/latest/systemctl.html)
the selected controller's recurring timer. Record success only after confirming it is inactive and
disabled. Repeated requests preserve the first disable time. A partial failure after
revocation keeps execution blocked and requires forward recovery from the receipt.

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

Keep original URLs, filters and run details under **Archived** on Controllers and
Notebooks. Show the final [practice result](../nnfx_practice/ledger.py) through the
sealed snapshot, including charges. Keep cash adjustments separate. Replace schedule
freshness with the final update time. A receipt mismatch or missing archive must show
an error. Never substitute the next controller's data.

For reviewed reuse, allocate a new controller ID, notebook ID and file, connection key,
run prefix, claim directory and protected plan. Under exclusive provisioning check the
prior release and uniqueness of the new assignment. Refresh catalogue digests for current
plans when registering the new binding. Keep historical evidence unchanged. Follow
[normal initialisation](IMPLEMENTATION_PLAN.md#practice-lifecycle), including account
checks and recording the actual balance and transaction cursor together. Never rerun
[completed setup scripts](OPERATIONS.md#completed-procedures-are-not-retries).

**Acceptance example.** An experiment starts at 10,000 AUD and finishes at 10,240 AUD
after charges, with no cash movements. You adjust the account to 10,000 AUD. The next
notebook opens at 10,000 AUD with zero trading result. The archived result stays +240 AUD.
The adjustment between experiments belongs to neither result. Only transactions after
the new opening cursor enter the new ledger.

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
| 5 | Dashboard and prompt | [Views](../tests/test_m08.py) and [deployment](../tests/test_dashboard_deploy.py) cover cancel, confirmation, cross-site requests, prompt IDs, mobile and desktop, old links, archived `notebook-a` and all archived. |

Before build, review this proposal against the owner's 95% confidence threshold.
At build, replace superseded rules in the brief, architecture, detailed design, working
guidance, operations and acceptance checklist. Record [evidence by class](ACCEPTANCE.md#account-and-execution-evidence).
Follow offline tests with isolated system-manager checks. Only a separately authorised
practice reconciliation can establish actual account agreement.

## Codex prompt

Proposed dashboard text after installation. Fill the three values from validated IDs
and the confirmed disable receipt. Never insert user notes or private configuration.

```text
Finalise the disabled NNFX practice controller <controller_id>, notebook <notebook_id>,
using disable receipt <receipt_id>. I handle trade closures and orders myself at OANDA.

Verify the installed retirement procedure and receipt for these IDs. If already
archived, report the saved result without contacting OANDA or changing any assignment.
Otherwise confirm the original binding, stopped schedule and revoked trading authority.
If the procedure is unavailable or anything is mismatched, stop and tell me.

Use the reviewed retirement operation for this binding only. I authorise read-only
OANDA practice requests and recording confirmed facts in this notebook. Do not run
the trading controller, place or change orders, close trades, clear issues, replay
claims, restart schedules or assign the account. Keep credentials and account IDs private.

Reconcile through a fresh broker snapshot. If there are open trades, pending orders,
uncertain outcomes, missing fills, a balance discrepancy or any other blocker, keep it
disabled and reserved. Show what remains and what I need to check at OANDA.
If all checks pass, archive the verified result and release the account for reviewed reuse.
Report the final snapshot time and transaction boundary, opening and closing balances,
trading result after financing and charges, cash adjustments, journal link and whether
this controller has released the account.
```
