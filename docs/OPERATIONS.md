# Host operations and authority

Use the [README](../README.md#development-and-verification) for development checks.
The [evidence index](VERIFICATION.md) records which host procedures ran and with what authority.

## Installed layout and scheduling

The standalone deployment uses root-owned `/opt/nnfx-practice` code/venv and
`/var/lib/nnfx-practice` registry, copied manifests, private `.env` and notebook data.
It does not depend on this checkout or the research lab. Python 3.12+, SQLite with
`SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE`, New York tzdata, systemd and administrator
installation are required. Ubuntu's matching `python3-venv` provides ensurepip;
the original host needed `python3.14-venv`. Do not repeat its completed install.

Non-login `nnfx-run:nnfx-read` writes; `nnfx-view:nnfx-read` reads notebooks. Executables
are root-owned. Notebook directory mode is 2750, DB/WAL/SHM 0640; private `.env`
is writer-owned 0600. `NNFX_NOTEBOOK_READ_GROUP=nnfx-read` enforces shared-reader
permissions; local notebooks remain private without it. Shared writers retain
WAL/SHM on close with NO_CKPT_ON_CLOSE; normal WAL autocheckpointing continues.

Each `nnfx-practice@<controller>.service` is oneshot, `Restart=no`, with no startup
timeout. The existing `nnfx-practice-qualification@` timer targets that single
service; its name is retained for compatibility. Their calendar is `Mon..Fri *-*-* 16:50:00 America/New_York`,
`AccuracySec=1s`, `RandomizedDelaySec=0`, `Persistent=false`. Timer accuracy is not
a promise of exact Python start time. System services/timers use multi-user/timers
targets without interactive login. A paused timer never replays missed launches.

The [lifecycle contract](IMPLEMENTATION_PLAN.md#practice-lifecycle)
owns account checks and date claims. On version-2 practice schedules, a kernel change
writes a warning with the controller, reviewed kernel and running kernel to the service
journal. Dispatch continues through the usual checks. Changed code or configuration
requires matching evidence. Legacy dated plans require their reviewed boot and kernel.

The Waitress dashboard uses port 8879 and `/opt/nnfx-dashboard/current`; preserve
research listeners 8877/8878. Runtime has no credentials,
systemctl/sudo/system-bus access or outbound connect calls, and no trading routes.
[Retirement installation](CONTROLLER_RETIREMENT.md#installation-and-recovery) adds only a writable
request directory. Trusted-LAN/firewall and tailnet restrictions remain.
See [dashboard access](../README.md#dashboard-access) and [how to archive a controller and its notebook](CONTROLLER_RETIREMENT.md#archive-a-controller-and-its-notebook).
[Completed cleanup](VERIFICATION.md#host-cleanup) records the retired preview/M09/M10
units and closed port 8880. Preserve their source, captures and unit copies.
The proposed production snapshot/HTTPS 8444 was never installed. Use the [development setup](../README.md#development-and-verification) for new task data.

## Maintenance and evidence collection

Use the same notebook exclusion lock as the master. For initialization or
disposition, pause the practice timer and any remaining legacy timer, preserving
their prior states independently; runtime-mask the exact controller service and
require inactive/failed state with no pending launch before any broker read or
notebook write. Busy lock, unstable timer, mask failure, active service or pending
job defers maintenance. Never stop a running controller to make it proceed.

Hold exclusion through reads, writes, notebook close, removal of only the operation's
own mask and timer restoration. Initially paused stays paused; restoration never
enables a timer at boot. Failures remain visible; unmask failure leaves schedules
stopped. Abrupt death can leave a runtime mask/stopped timers. Before operator
recovery, establish process exit, released notebook and inactive service/no jobs;
review the retained failure and restore only recorded prior state. No automatic
recovery or retry of uncertain mutations.

The [host adapter](../nnfx_practice/host.py) exposes `disposition` with controller,
`--issue-id`, `--operator-id`, `--explanation` and deployed `--root`. Run under
`nnfx-run` with its read-group setting and the installed interpreter. It reconciles
using account-scoped GET authority and records one evidenced disposition, without
orders or initialization of a missing notebook. [Design](DETAILED_DESIGN.md#failure-and-disposition)
owns what proof may resolve an issue. Dashboard controls cannot perform maintenance.

### On-demand USB backup

After the day's controllers finish, run `./deploy/nnfx-backup` from the checkout. With the
operator grant installed, `codexdev` uses sudo to run the [helper](../deploy/nnfx-practice-backup)
as root. Its grant permits only `/usr/local/sbin/nnfx-practice-backup ""`.
It runs the protected reader under `/usr/local/lib/nnfx-retirement` with a clean environment.
Keep deployments and manual maintenance idle during capture.
The command checks service activity and pending jobs and defers during the weekday
16:35–17:10 New York maintenance exclusion. It holds all notebook locks while taking
private copies, then uses SQLite backup and integrity checks on those copies.

Use GNU tar, zstd, findmnt and Python 3.12+. Allow space under `/var/tmp` for the copied
databases and WALs, snapshots, recovery files and compressed archive. For initial setup,
verify that `findmnt -rn -M /mnt/nnfx-usb -o UUID` reports
`0f0f923f-0fae-465f-a7cc-393b755aae3d`. On that writable ext4 mount provision
`/mnt/nnfx-usb/backups/practice-recovery` owned by the executing account, mode `0700`.
For another deployment, `./deploy/nnfx-backup --help` lists data, settings, application and
destination options. Explicit arguments or either override (`NNFX_BACKUP_ROOT`, `NNFX_BACKUP_UUID`) run as the caller.

The command prints the completed local archive path, copies it to a USB `.partial` file
and reads it back to compare size and SHA-256. It publishes `nnfx-practice-backup-<UTC>.tar.zst`
without overwriting an earlier backup. A transfer failure retains the printed local copy.

**Manual restore rehearsal.** Check the saved file with `zstd -t "$archive"`. Extract with
`tar --zstd -xf "$archive" -C "$directory"` into an empty, private directory. Under `data/`
are the registry, strategy manifests, standalone notebooks, date claims and raw captures.
Run `python3 -m sqlite3 "$file" 'PRAGMA integrity_check'` on each extracted notebook and
confirm its controller, Q0 and latest runs. `code/` contains the installed controller source
and package metadata. `source.json` records its code identity. The plans in `settings/qualification/`
give the original paths and SHA-256 values for the documents saved as `evidence/<sha256>.json`.

For a host rebuild, provision credentials separately and restore service accounts, ownership,
permissions, dashboard release and system units through the installed-layout procedure.
Keep controllers offline until the latest retirements, protected bindings, subsequent claims
and broker activity since capture have been reconciled. Resuming practice execution requires
the applicable account and schedule authority.

### Read-only collection

The administrator [qualification collector](../tests/collect_m10_automatic.py) holds the
controller lock, copies DB/WAL to a private temporary directory and reads that copy.
Even SQLite mode=ro can update writable original SHM read marks. The collector
records before/after hashes, distinguishes SHM from DB/WAL changes and preserves
an inspectable failure export. It reads no original notebook with SQLite and sends
no broker/control action. It exports records, source variants, raw captures and
all date claims, including claims without run rows; collection never grants execution authority.

**The collector CLI supports only `practice-a`.** It has no controller selector.
Use current reviewed source with administrator access. Pass a new directory under
`$NNFX_TASK_DATA/evidence` to `--output` for its private report and temporary copy.
The resulting report is readable by the checkout owner. Preserve Q0 and every claim.

## Host checks and unattended evidence

[check_m09_system.py](../tests/check_m09_system.py) is the administrator, installed-
interpreter broker-free probe. `--preserve-existing-notebooks` is required on this
populated deployment; it compares actual notebook/sidecar bytes and metadata
without opening or repairing them. It creates separately named synthetic units,
notebooks under `/var/lib/nnfx-practice/var/verification/<fixture-prefix>` and worker
copies under `/opt/nnfx-practice/verification/<fixture-prefix>`. Actual credential
and notebook paths are denied to fixtures. Set `--output` to a new report in the task evidence directory.
Native host fixture paths are part of this probe, not ordinary development storage.

The probe covers real writer dispatch, no overlap/restart/catch-up, independent
controllers, maintenance read/write exclusion and prior-state restoration, viewer
sandbox and WAL visibility during/after writes. Cleanup removes temporary units
and exact-unit grants; any cleanup error fails the check. Success requires
`fixture_checks_passed=true`, no error/cleanup errors and preserved actual files.
It deliberately does not claim full host qualification, private provisioning,
startup, unattended window or traded dashboard agreement.

[check_m10_prerequisites.py](../tests/check_m10_prerequisites.py) is read-only host
inspection, not a fixture or execution pass. It fixes its output to the source
checkout's `var/verification/m10`; `--output` cannot redirect outside that directory.
Run it from the reviewed SSD worktree. The older user-systemd probe cannot replace actual system-manager
verification.

The retired [observer](../tests/check_m09_observation.py) and unarmed M10 deployment
probe describe earlier host layouts. Preserve their source and
[dated evidence](VERIFICATION.md#python-01-account-and-host-evidence), including its unattended
limits; do not replay them against the populated single-mode deployment.

## Dashboard deployment authority

Owner authorized the narrow command on 20 November 2026; its installation was
verified. This grants neither general administrator nor trading permission.
The dashboard sudo rule for `codexdev` grants the root-owned command
`/usr/local/sbin/nnfx-dashboard-deploy` **without arguments**, accepting bounded
JSON on stdin. No shell/Python/source script, generic service operation, timer,
dependency install or caller-selected path/executable/environment is granted.

[prepare_dashboard_update.py](../deploy/prepare_dashboard_update.py) prepares the
reviewed data payload with `--output` in the SSD task directory. The installed helper copies data into
a protected release; only restricted `nnfx-view` executes submitted dashboard code.
Its fixed allowlist is `nnfx_practice/dashboard.py` plus the templates in
[dashboard_deploy.py](../deploy/dashboard_deploy.py). Strategy, broker/controller,
startup and dependency files cannot pass this interface. Root never imports/tests
submitted application code. [Deployer checks](../tests/test_dashboard_deploy.py)
cover this interface offline.

Releases are root-owned and immutable to login/service users. An atomic `current`
link switch and restart affect only `nnfx-practice-dashboard.service`, without
unit changes or manager reload. Preserve credential/control/network/LAN restrictions
and pinned qualified trading files. Reject stale releases, unknown/duplicate fields,
oversized input, unsafe ownership/modes/links/paths, non-allowlisted changes,
concurrent deployment, `practice-a` runs/pending jobs and weekdays 16:35–17:10 New York.
Review deployers as able to submit Disable via the viewer after installation.

Bounded fixed localhost GETs permit no proxy/redirect. Failed restart/page or
preservation checks restore the prior link/restart; receipts include hashes,
release identities and rollback outcome. Failed rollback needs administrator
attention. Receipts stay under `/var/lib/nnfx-dashboard-deploy`; old releases remain.
The helper does not open credentials, notebooks or protected plans.

The completed one-time installer validated protected ancestors/sudo rule and
could tighten only the two existing root:root 0775 application-package directories
to 0755. Those mode changes survive later failure; other unsafe paths are refused.
Setup and optional update are separate outcomes. Revoking its exact sudoers file
removes access without changing either service. New dependencies/service bindings,
qualified trading upgrades or allowlist expansion require separate administrator review.

The installed helper's activity/job checks cover `practice-a` only. This is a
conservative dashboard-deployment policy; its expansion was dropped by the owner
on 28 November. Preserve this scope and the existing dashboard sudo grant during the retirement upgrade.

## Controller releases

Use the [controller deployment procedure](CONTROLLER_DEPLOYMENT.md) for shared Python
updates, supervisor upgrades, verification and recovery.

## Single practice mode upgrade

The 28 November [lifecycle](IMPLEMENTATION_PLAN.md#practice-lifecycle) upgrade preserved
strategies, bindings, trading rules and schedules. Do not repeat it or trigger a trade.

The administrator used the [upgrade script](../deploy/single_practice_mode.py) from a
frozen USB release with a tested wheel and matching hashes to change shared trading code
and protected plans. [Verification](VERIFICATION.md#single-practice-mode-installation)
records preparation, installation and failed attempts.

Outside the dispatch window, require all three controllers idle with no pending
jobs. Preserve their enabled/active timer states, exclude launches and hold every
notebook lock. Archive the old code, plans, unit and dashboard configuration before
replacement. Never stop a running controller or open original notebooks with SQLite.

Preflight uses the frozen installed-code baseline matched to all protected plans;
older dashboard-only trading pins may predate that shared release. Pin the current
dashboard configuration and active release separately. Tighten only the two known
root:root package directories from 0775 to 0755 before the unchanged strict host
check, recording their prior modes. Other owners, modes or symlinks are rejected.
Preflight receipts identify the archive even when no service change has begun.

Install the verified package, retire the unused ordinary timer template and update
the dashboard release without widening its runtime permissions or deployer allowlist.
Run isolated native host controls and refresh only the code/control references in
all three protected practice plans; retain their authority, binding, start date,
schedule, run prefix and claim namespace. Verify notebook/sidecar/claim hashes,
credentials/configuration, ledger/history and next scheduled times remain unchanged.
Restore original timer states only after all checks pass. Preserve failed attempts;
a failure leaves trading safely excluded for administrator investigation.

Protocol references: [account endpoints](https://developer.oanda.com/rest-live-v20/account-ep/),
[orders](https://developer.oanda.com/rest-live-v20/order-df/) and
[transactions/protection](https://developer.oanda.com/rest-live-v20/transaction-df/).
They do not replace intended-account evidence.

## Completed procedures are not retries

Do not rerun the full installer, original M10 migration/dated armer/no-entry
continuation, GBP-CAD incident helpers, dashboard permission setup or Python 02/03
installers/bootstrap, or the completed single-mode upgrade. Receipts and failure archives remain available via
[verification](VERIFICATION.md). Existing Q0, claims, history and bindings must not
be deleted to make old guards pass. Python 03's installer specifically assumes
Python 02 has not attempted setup; that assumption no longer holds.

Future experiments/upgrades need reviewed preservation of existing notebooks,
private bindings, protected plan/replay identities and schedules, plus refreshed
host controls for changed shared code. Inspect a failed bootstrap's protected
receipt before recovery; its exclusive attempt prevents replay. Setup captures
candles and Q0, never a trading run or ordinary activation.
