# Project status

Handoff reviewed 10 December 2026 (Melbourne). The latest
dashboard release evidence below is from 2 December.

## Current handoff

- Continue the [scheduled dashboard review](IMPLEMENTATION_PLAN.md#operating-checklist) and address errors.
- Compare Python 02 and 03's first scheduled trading runs (due 1 December at 08:50 Melbourne)
  with their setup records. The 2 December journal check verified figures for both notebooks.
  Their first-run outcomes still need a run-level review. The collection command covers
  `practice-a` only. Use saved controller history and retain gaps without triggering a run.
  [Collection limits](OPERATIONS.md#read-only-collection)
- All three services exited with code 2 at 08:50 Melbourne on 10 December, after the
  host kernel changed. The service error text was unavailable. The branch makes a
  scheduled kernel mismatch a journal warning. [47 offline checks passed](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/controller-kernel-check/evidence/focused.log).
  Deployment and confirmation from a scheduled run are pending. Preserve Q0, claims and failures.

## Checkout and deployment

The [on-demand SQLite backup](OPERATIONS.md#on-demand-usb-backup) recovered two fixture notebooks,
including WAL-only commits and session evidence. The [focused checks](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/practice-backup/backup-tests.log)
used isolated data. The optional [operator command](OPERATIONS.md#on-demand-usb-backup) has
[offline checks](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/practice-backup/operator-checks.log).
Installing the grant and confirming an operating USB backup are pending.

The checkout implements one practice mode for all three experiments. On 28 November at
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

Python 02 and 03 each recorded Q0 on 28 November before their first trading timer expiry.
On 2 December both journals showed 0.0000 AUD trading P/L. [Setup observations](VERIFICATION.md#python-02-and-python-03-scheduled-setup-verification)
· [Completed procedures and replay guards](OPERATIONS.md#completed-procedures-are-not-retries)
