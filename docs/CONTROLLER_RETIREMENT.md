# Retire a practice controller and reuse its account

The [brief](../PROJECT_BRIEF.md#notebook-and-practice-dashboard) defines the owner’s decision.
[Status](STATUS.md#controller-retirement) distinguishes offline verification from deployment.

## Archive a controller and its notebook

You archive the controller and notebook together as one experiment. **Disable is permanent.**
Anyone with demo dashboard access can confirm it without a login. Wait until the controller
is idle outside operating hours. The dashboard checks neither the time nor whether a run is active.

1. Open the [dashboard](../README.md#dashboard-access) and select **Controller**. Choose
   **Disable permanently** on the experiment’s card. Check the name, controller ID and
   notebook ID. Confirm **Disable permanently** only if they match. Otherwise choose **Cancel**.
2. Reload while **Pending**. Wait for **Disabled · awaiting reconciliation** on
   **Controller** or **Notebooks**. If you see **Disable status unknown** or the request
   stays pending, ask the administrator to [verify the stop](#installation-and-recovery) before continuing.
3. At OANDA, select the matching practice account. Close any remaining trades and cancel
   pending orders yourself. Disable stops scheduled entries, exits and stop changes
   without contacting OANDA. Existing orders can still fill. Wait for release before
   resetting the practice balance.
4. On either list, choose **Copy Codex prompt** for that experiment. On a Mac, if copying
   fails, expand **Show Codex prompt**, select all the text in the box and press **⌘C**.
   Send the full [prompt](#codex-prompt) in a Codex chat for `nnfx-practice-lab` on
   `thinkbook-server`, even if there were no open trades. Codex reads OANDA records and
   updates the notebook without placing or changing orders.
5. If all checks pass, Codex archives the experiment and releases the account in one
   step. **If blocked**, the experiment stays on both lists and the account remains reserved.
   Resolve trades or orders at OANDA. Have missing fills, discrepancies or notebook issues
   reviewed separately. Repeat the prompt after resolution. There is no automatic retry.
6. Once Codex confirms release, open **Archive** in the top menu. The experiment now
   appears here and leaves both active lists. Find it by name and IDs.
   Check C1, C2, Exit and **Final trading P/L** after reconciliation. **Disabled** shows
   the original disable date. Open **Trading journal** for the notebook and **Run history**
   for the controller’s runs.

For [account reuse](#account-reuse), adjust the balance manually at OANDA after release.
Request the usual reviewed setup with a new controller and notebook. Keep the original
files and registry entry intact.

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

The [dashboard](../nnfx_practice/dashboard.py) opens notebooks read-only. The confirmation
dialog shows the last saved update and needs no typing. Save the disable time without
attributing it to a person.

- Submit `POST /controllers/<controller_id>/disable` for a registry ID. Keep GETs observational. Use standard
  [cross-site request protection](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)
  for the form. There is no new account or run validation on click.
- Follow the [operator steps](#archive-a-controller-and-its-notebook) for confirmation,
  pending and unknown states. Show the disable time and prompt on both main lists.
  Retain warnings and omit scheduled refresh reminders.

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

The [one-time administrator installation](CONTROLLER_DEPLOYMENT.md#install-retirement-on-the-five-controller-host)
[completed on 27 December](STATUS.md#controller-retirement). Do not repeat it. Preserve the original plans,
bindings, schedules, notebooks, Q0, claims and recovery evidence.

The administrator reviews the [viewer restrictions](../deploy/nnfx-practice-dashboard.service)
and [deployment allowlist](../deploy/dashboard_deploy.py). Viewer deployers can request Disable.
The [helper](../deploy/retire_controller.py) and updated backup reader run from the verified
root-only release at `/usr/local/lib/nnfx-retirement`. [Tmpfiles](../deploy/nnfx-practice-disable.conf)
creates the viewer's request directory with mode 0700 on boot. Each registered controller
needs an enabled [path](../deploy/nnfx-practice-disable@.path) and its fixed
[service](../deploy/nnfx-practice-disable@.service). Check the writer can enumerate protected
plans. The viewer sees only summaries in `/etc/nnfx-practice/retirement` (root:nnfx-read 0750).
The [finalisation wrapper](../deploy/nnfx-practice-finalise) is root-owned mode 0755.
The only added sudo rule is validated with `visudo` and installed mode 0440.

```text
codexdev ALL=(root) NOPASSWD: NOSETENV: /usr/local/sbin/nnfx-practice-finalise ""
```

After provisioning another experiment, enable its path unit, publish status and restart
the dashboard. Receipt transitions do not need restarts. As administrator, rebuild public
status from the sealed plan or complete an interrupted revocation with this command.

```sh
/usr/bin/python3 -ISB /usr/local/lib/nnfx-retirement/deploy/retire_controller.py sync "$controller_id"
```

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

Use the [dashboard prompt](../nnfx_practice/templates/prompt.html) with its original `controller_id`, `notebook_id` and `receipt_id`.
Never paste credentials or private account numbers. The wrapper accepts only those three
fields as JSON on stdin, up to 512 bytes.
