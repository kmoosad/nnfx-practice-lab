# Project status

Handoff reviewed 27 December 2026 (Melbourne).

## Current handoff

- [Controller retirement](#controller-retirement) is installed. All five schedules are unchanged.
- Python 01, 04 and 05 failed reconciliation with HTTP 401 on
  [25 December at 08:50 Melbourne](PRACTICE_RUNS_2026-12-25.md). Python 02 and 03 completed.
  Check the next regular runs for fresh snapshots and Python 01’s four stop-loss fills.
- [Connection pacing and diagnostics](PRACTICE_RUNS_2026-12-25.md#deployment) from `99d30af`
  are installed. Check the 26 December 08:50 Melbourne runs for any new HTTP errors.
  Preserve failures and claims. Never replay setup or dispatch.
- Continue the [scheduled dashboard review](IMPLEMENTATION_PLAN.md#operating-checklist) and address errors.
- Compare Python 02 and 03's first scheduled runs (due 1 December at 08:50 Melbourne) with setup
  using saved history. The 2 December journal check verified figures only. Preserve gaps without
  triggering a run. [Collection covers practice-a only](OPERATIONS.md#read-only-collection).
- Following the 10 December failures, the installed kernel mismatch check now warns.
  [47 offline checks passed](/mnt/nnfx-usb/development/data/nnfx-practice-lab/ssd-evidence-20261212/controller-kernel-check/evidence/focused.log).
  Preserve Q0, claims and failures. A journal check for the warning is pending.

## Controller retirement

The administrator installed [retirement](CONTROLLER_RETIREMENT.md) from `7ef7181` with the
[one-time installer](CONTROLLER_DEPLOYMENT.md#install-retirement-on-the-five-controller-host)
from `7cd3aca`. The dashboard started at 08:15 Melbourne on 27 December. The administrator
reported successful native checks and history preservation. Protected receipts require
administrator access. Do not repeat installation.

The [supervisor preflight](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/controller-retirement/evidence/release/verified-preflight.log)
passed for all five controllers. [Host checks](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/controller-retirement/evidence/release/post-install.log)
verified both runtime copies, the dashboard release, restrictions and five enabled watchers.
The five timers retained their [original next launch](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/controller-retirement/evidence/release/live-check.log)
of 08:50 Melbourne on 29 December. [Package and HTTPS checks](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/controller-retirement/evidence/release/all-live-links.log)
verified 85 installed files against the wheel record, navigation, five journals, all 71 previous run links and the
empty Archive. HTTPS used the server’s Tailscale address with certificate checks. MagicDNS
returned that address but the host’s default resolver did not. Both [before](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/controller-retirement/evidence/release/recovery.log)
and [after](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/controller-retirement/evidence/release/post-install-backup.log)
backups passed USB read-back.

[727 passing offline tests](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/controller-retirement/evidence/release/suite.log)
covered manual and protective fills, retained history after reuse, interrupted retirement,
mixed deployments and installer rollback. [Chromium](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/controller-retirement/evidence/build/browser.log)
exercised confirmation, clipboard fallback and archive links at 320–1440 px on fixtures.
Deployment verification did not retire or dispatch a controller. It did not test reboot,
manual finalisation against OANDA or reuse of an operating account.

## Controller deployment review

The old helper refused the expanded registry. The [registry-based helper](CONTROLLER_DEPLOYMENT.md)
from `0430890` was installed and [verified on 25 December](PRACTICE_RUNS_2026-12-25.md#deployment).
[697 offline tests](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/registry-controller-deploy-20261225/evidence/full-1.log)
passed. The [release rehearsal](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/registry-controller-deploy-20261225/evidence/target-rehearsal.log)
used both installed package copies with simulated controls, bindings, plans and notebooks.
The [archive and request checksums](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/registry-controller-deploy-20261225/evidence/SHA256SUMS)
identify separate artifacts. The upgraded helper deployed the two approved controller modules only.
All five plans passed preflight again. The next scheduled reconciliation remains unobserved.

## Checkout and deployment

After the [token update](SHARED_TOKEN.md#protected-token-on-15-december-2026) and
[Python 04 and 05 setup](PYTHON_04.md#initialization-before-the-first-dispatch), all five
[completed the runs scheduled for 08:50 Melbourne on 16 December](PRACTICE_RUNS_2026-12-25.md#scheduled-runs).
Both one-time setup timers were disabled after initialization.

On 16 December the [dashboard deployment](/var/lib/nnfx-dashboard-deploy/20261216T122820015584.json)
installed only the controller template from `be417f6`. All five “Previous run history” lists
now start collapsed. [Live checks](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/collapse-run-history/evidence/deployment/after.json)
confirmed unchanged history and warning counts, seven healthy pages and unchanged controller
and timer states. All [77 offline checks](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/collapse-run-history/evidence/deployment/checks.log)
passed. [Chromium checks](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/collapse-run-history/evidence/browser.log)
covered taps and clicks on fixture pages at phone and desktop widths.

On 15 December the [five-controller release](PYTHON_04.md#combined-installation) installed both
C2 strategies and the dashboard. All three existing schedules matched their prior times.
The two new controllers had separate one-time setup timers.

The [on-demand SQLite backup](OPERATIONS.md#on-demand-usb-backup) recovered two fixture notebooks,
including WAL-only commits and session evidence. The [focused checks](/mnt/nnfx-usb/development/data/nnfx-practice-lab/ssd-evidence-20261212/practice-backup/backup-tests.log)
used isolated data. The optional [operator command](OPERATIONS.md#on-demand-usb-backup) has
[offline checks](/mnt/nnfx-usb/development/data/nnfx-practice-lab/ssd-evidence-20261212/practice-backup/operator-checks.log).
Installing the grant and confirming an operating USB backup are pending.

The original three experiments share one practice mode. On 28 November at
21:50 Melbourne, installation preserved schedules, notebook history and original opening
balances (Q0). Native host fixtures and dashboard checks passed without a broker request
or test trade. The owner retired M10's completion review. Earlier approvals and unobserved
acceptance scenarios retain their recorded status. [Installation evidence](VERIFICATION.md#single-practice-mode-installation)
· [Delivery decision](../PROJECT_BRIEF.md#delivery-sequence) · [Host cleanup](VERIFICATION.md#host-cleanup)

On 2 December the dashboard-only release distinguished reviewed pairs from new openings
and explained blocked entries. Its 19-column journal showed verified exit reasons and
trading P/L including open trades. All three summaries and balance breakdowns matched their
saved figures. [Release and page checks](VERIFICATION.md#2-december-dashboard-release)

## Experiments

| Notebook / controller | Selected strategy and retained observations |
| --- | --- |
| Python 01 · `notebook-a` / `practice-a` | [T3/Bandpass, 386 candles](VERIFICATION.md#strategy-comparisons). The [28 November run](VERIFICATION.md#python-01-account-and-host-evidence) finished both stages. The [GBP-CAD issue](VERIFICATION.md#gbp-cad-incident-and-recovery) was resolved with leg 1 closed and leg 2 unsent. |
| Python 02 · `notebook-b` / `practice-b` | [DRM/adaptive BandPass, 512 candles](PYTHON_02.md). |
| Python 03 · `notebook-c` / `practice-c` | [Eye Trend Zones/Age Adaptive Supertrend, 5,000 raw candles with fixed research origin](PYTHON_03.md). |
| Python 04 · `notebook-d` / `practice-d` | [Vector Trend / Eye Trend Zones / Hilbert Channel](PYTHON_04.md). [Offline evidence and account limits](PYTHON_04.md#verification). |
| Python 05 · `notebook-e` / `practice-e` | [Vector Trend / Eye Trend Zones / historical Adaptive BandPass](PYTHON_05.md). [Setup and schedule](PYTHON_05.md#installation). |

Python 02 and 03 each recorded Q0 on 28 November before their first trading timer expiry.
On 2 December both journals showed 0.0000 AUD trading P/L. [Setup observations](VERIFICATION.md#python-02-and-python-03-scheduled-setup-verification)
· [Completed procedures and replay guards](OPERATIONS.md#completed-procedures-are-not-retries)
