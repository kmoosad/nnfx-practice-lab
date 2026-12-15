# Python 04 experiment

The owner selected [research result 044aee7c-49e1-4d44-962d-8aa6165e7a00](http://192.168.51.10:8877/c2/results/044aee7c-49e1-4d44-962d-8aa6165e7a00)
and confirmed the OANDA Australia native v20 practice setup and future automatic practice schedule
on 13 December 2026 (Melbourne). The four pair totals and 342 closed legs match the supplied result.
The research total of 8,746 rounded pips belongs to the historical simulation.

| Binding | Selection |
| --- | --- |
| Dashboard name | Python 4 - Vector Trend |
| Controller / notebook | `practice-d` / `notebook-d` |
| Account | Python 4 ending 005, AUD, private prefix `PRACTICE_D` |
| Strategy | `vector_eye_hilbert_v1` with 5,000 raw candles |
| C1 | Vector Trend fires `buySignal` for long and `sellSignal` for short |
| C2 | Eye Trend Zones [EyeAlgo] confirms long with `tDir < 0` and short with `tDir > 0` |
| Exit | [blackcat] L2 Ehlers Hilbert Channel Breakout Trading System closes shorts on `shortExit` and longs on `longExit` |

The [registry entry](../deploy/python04-experiment.toml) and [manifest](../strategies/vector_eye_hilbert_v1/manifest.json)
bind the selection. Use provisional C1 and Exit events at the scheduled partial candle as approved
on 10 December. Each stage uses its own capture. Evaluate the current integer `tDir` at source
precision on the entry capture. No flip is required. Zero, missing or opposite direction expires
that opportunity. A failed calculation fails the pair. Opposite C1 and Exit signals remain
independently actionable. Preserve [practice trading rules](../PROJECT_BRIEF.md#trading-sequence)
for all 28 pairs, fresh entries after closes, sizing ATR, stops, targets and margin.

[Anchored history](ARCHITECTURE.md#candle-and-signal-inputs) begins at 1 January 2013 22:00 UTC.
A missing origin blocks the calculation. The package reuses the same Eye Trend Zones conversion
as Python 03 and reads a different output. Vector Trend's minimum tick depends on the verified
display precision for each instrument.

## Verification

The [offline replay](../tests/check_vector_eye_hilbert.py) reproduced the [packaged report](../strategies/vector_eye_hilbert_v1/qualification.json)
on 13 December. It checked 8,288 completed candles, 57 synthetic partial snapshots and four
historical broker partials. Of the saved C1 candidates, 172 passed C2 and 55 were opposite.
The last remaining event had no next research candle. Those four broker partials predate this
account setup and cannot qualify its scheduled captures.

Run `python -m tests.check_vector_eye_hilbert` with the lab interpreter and both projects on
`PYTHONPATH`. Pass the lab checkout to `--lab`. Verify the historical USB mount before using
[exported evidence](/mnt/nnfx-usb/development/data/nnfx-practice-lab/ssd-evidence-20261212/c2-entry-confirmation/vector-eye-hilbert)
for `--evidence` and [extended captures](/mnt/nnfx-usb/development/data/nnfx-practice-lab/python-03/reference)
for `--extended`. Put `--output` under the [SSD task root](../README.md#development-and-verification).

All [643 offline tests](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/python-04/evidence/final-suite.log)
passed from the frozen release. Two legacy tests require the checkout's untracked
`var/verification/m10-review-20261120/collect_review.py` helper. Include that file when staging
a test copy. [Offline unit validation](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/python-04/evidence/unit-check.log)
passed with two unrelated XFS warnings. Actual system-manager checks require installation.
The [wheel check](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/python-04/evidence/wheel.json)
loaded all four strategies and served three local views with an empty practice notebook.
[Setup checks](../tests/test_python04_deployment.py) use synthetic accounts and broker replies.
The [first account check](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/python-04/evidence/account.json)
returned HTTP 401. On 13 December at 13:02 and 13:03 Melbourne, the updated token returned HTTP 403
for both [account details](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/python-04/evidence/account-recheck-20261213T020207Z.json)
and [account summary](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/python-04/evidence/summary-recheck-20261213T020339Z.json).

At 13:12 Melbourne the owner-requested copy from Python 03's prepared settings left only
the account ID different. It matches the screenshot ending 005. The saved Python 01–03
settings shared one token. The [Python 04 preflight](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/python-04/evidence/account-python03-settings-20261213T021201Z.json)
and [both Python 03 and 04 summaries](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/python-04/evidence/python03-settings-comparison-20261213T021221Z.json)
returned HTTP 401. The [first shared token check](SHARED_TOKEN.md#practice-access-on-13-december-2026)
returned HTTP 403 for Python 04 on both reads.

The [updated SSD token](SHARED_TOKEN.md#updated-token-on-13-december-2026) confirmed the full
ID, AUD, a clear netting account, instrument precisions and conversions. All 28 prices were
untradeable on Sunday. The next [combined check](#combined-installation) passed.

## Installation and scheduling

The [installer](../deploy/add_python04.py) needs administrator access. The current controller
deployer covers three controllers and cannot add strategy files, accounts, systemd units or
grants. Review its scope before any later use. Keep the dashboard-only grant unchanged.
The individual Python 04 and 05 archives predate the shared token. Never run them.

## Combined installation

On 15 December 2026 the owner requested both daily practice schedules after checks.
The [Python 04](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/python-04-05-20261215/evidence/python04-20261215T123550Z.json)
and [Python 05](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/python-04-05-20261215/evidence/python05-20261215T123550Z.json)
practice GETs verified the two intended AUD accounts with hedging disabled, no trades
or orders, and all 28 instruments, prices, precisions and conversions. The owner confirmed
the OANDA Australia native v20 profiles. The installer repeats these checks with the
protected token before excluding launches.

The [Hilbert](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/python-04-05-20261215/evidence/python04-replay.json)
and [BandPass](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/python-04-05-20261215/evidence/python05-replay.json)
replays matched the packaged reports byte for byte. The [663 offline tests](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/python-04-05-20261215/evidence/full-suite.log)
include [combined installation and failure tests](../tests/test_python05.py).
The [wheel check](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/python-04-05-20261215/evidence/wheel-views.json)
opened all seven dashboard pages using five empty synthetic notebooks.
[Unit verification](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/python-04-05-20261215/evidence/units.log)
passed with two unrelated XFS warnings. The [host inspection](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/python-04-05-20261215/evidence/host-20261215T122840Z.json)
matched both copies of all 71 installed files, the dashboard release and the three active
schedules. Neither new schedule was active. These checks provide no execution evidence.

### Installation observed on 15 December 2026

At 23:38 Melbourne the administrator reported successful installation, awaiting scheduled
candle checks and Q0. The protected evidence directory is
`/etc/nnfx-practice/qualification/evidence/python04-python05-5fe35c1b7432`.
[Independent host inspection](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/python-04-05-20261215/evidence/post-installation.json)
matched all 83 files across installed source, wheel and dashboard. All seven dashboard
routes returned HTTP 200 and both journals showed the selected C2 and Exit combinations.
Python 01–03 regained their prior timer states and next launches. Both new helpers matched
the reviewed source. The operator could inspect public units and settings, without reading
the administrator receipts, protected credentials or original notebook files.

The original setup timers targeted 16 December at 08:50 Melbourne (15 December at 16:50
New York). They would have made 17 December the first eligible trading session. The owner
subsequently approved [earlier initialization](#initialization-before-the-first-dispatch).

### Administrator command

The [verified archive](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/python-04-05-20261215/python04-05.tar.gz)
targeted the prior three-controller installation with five private bindings.
The administrator completed this command. Retain it for audit only. Never run it again.

```bash
sudo /bin/bash -euo pipefail -c '
umask 077
test "$(findmnt -rn -M /mnt/nnfx-ssd -o UUID)" = 04e74089-e8ef-48cb-8370-dd3074592c2c
cd "$(mktemp -d /root/nnfx-0405.XXXXXXXX)"
runuser -u codexdev -- cat /mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/python-04-05-20261215/python04-05.tar.gz > release.tar.gz
echo "8b2b542775dccacfc13e0f1f7014aee543fcb0033b279644e69eef20ba3e1a35  release.tar.gz" | sha256sum --check -
tar --no-same-owner --no-same-permissions -xzf release.tar.gz
installer="$PWD/release/deploy/add_python04.py"
cd /
/usr/bin/python3 -I -B "$installer" --both
'
```

Both plans use the same final registry hash. The installer preserves the private file,
locks existing notebooks, backs up prior state, briefly excludes launches, runs isolated
host fixtures and verifies the dashboard. Only code, registry hash and host evidence change
in existing plans. Confirm Python 01–03 timers were restored with the same next launch.

The original [setup service](../deploy/python04_bootstrap.py) was scheduled for 16:50
New York. Setup cannot place orders. Check the protected `installation.json` and each
`python04/` and `python05/` subdirectory for `attempt.json` and `outcome.json`. Preserve
all records and claims. Failure can leave timers stopped or services masked. Inspect
receipts and host state before administrator recovery. Never force a dispatch or retry setup.

## Initialization before the first dispatch

The owner approved recording Python 04 and 05 opening balances before 08:50 Melbourne on
16 December 2026 so both can trade in that session. The [one-time procedure](../deploy/initialize_python04_05.py)
applies only to the pending plans of the installed 15 December release. It checks the
current New York session and excludes the maintenance window from 16:35. It verifies the
original authority, disabled plans, idle services and unused setup timers.

The service writer checks the registered account, instrument precision, prices, loss
conversions and 28 current 5,000-candle windows. The [read-only check](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/initialize-04-05-20261216/evidence/early-open-check.json)
used staged private settings and the installed application. It recorded actual capture
times. Both accounts must pass with protected settings before either setup timer changes.
The [64 focused tests](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/initialize-04-05-20261216/evidence/focused.log)
and [668 offline tests](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/initialize-04-05-20261216/evidence/full-suite.log)
cover account and timer checks, replay rejection and the timing of each first permit.
The [opening package](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/initialize-04-05-20261216/evidence/opening-package.json)
contains only the two deployment scripts. No running application, strategy, shared
credential or Python 01–03 plan changes are required.

For each account the procedure retires its setup timer, preserves the original context,
seals the revised authority and records a fresh, clear opening snapshot (Q0) and transaction
boundary under maintenance. Only successful initialization and permit inspection allow
the weekday timer. The controller still requires a fresh date claim and fresh candle
reads for trading decisions. Setup observations never supply signals or sizing inputs.

On 16 December 2026 the administrator completed the procedure for both accounts.
The [dashboard and systemd check](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/initialize-04-05-20261216/evidence/observed-20261215T130438Z.json)
confirmed opening records and transaction boundaries at 00:04:33 and 00:04:36 Melbourne
for Python 04 and 05 respectively. Both setup timers were disabled without firing.
All five weekday timers were enabled and waiting for 08:50 Melbourne, with Python 01–03
unchanged. Neither new controller had run. The check did not read protected receipts.
Never repeat setup. Inspect the original evidence directory for each account's
`attempt.json` and `outcome.json` and inspect both sets of timers before recovery.
