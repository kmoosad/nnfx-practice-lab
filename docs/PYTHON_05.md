# Python 05 experiment

On 13 December 2026 (Melbourne) the owner confirmed the exact
[8,686-pip historical result](http://192.168.51.10:8877/c2/results/7a0bcda2-04dc-403d-9312-9e3aa966209b)
and automatic OANDA practice trading after the account and setup checks. The lab later
reversed the two Exit assignments. Keep the historical mapping for this experiment.
The screenshot matches the four pair totals and 343 closed legs. These are simulation results.

| Binding | Selection |
| --- | --- |
| Practice profile | Python 5 ending 006, AUD, native v20 netting, OANDA Australia Pty Ltd |
| Controller / notebook | `practice-e` / `notebook-e` · Python 5 - Vector Trend |
| Private prefix / strategy | `PRACTICE_E` / `vector_eye_bandpass_v1` |
| C1 | Vector Trend · `buySignal` long, `sellSignal` short |
| C2 | Eye Trend Zones [EyeAlgo] · current `tDir < 0` confirms long, `tDir > 0` confirms short |
| Exit | [blackcat] L2 Ehlers Adaptive BandPass Filter · `doLongExit` closes shorts, `doShortExit` closes longs |

The [registry](../deploy/python05-experiment.toml) selects the [package](../strategies/vector_eye_bandpass_v1/__init__.py)
and [manifest](../strategies/vector_eye_bandpass_v1/manifest.json). It shares Python 04's Vector
and Eye calculations and Python 02's BandPass conversion. The [adapter](../strategies/vector_eye_bandpass_v1/exit.py)
passes unchanged timestamps and values to the anchored event reader. All roles and sizing ATR
use the [anchored weekday history](ARCHITECTURE.md#candle-and-signal-inputs) from 1 January 2013
22:00 UTC within 5,000 raw candles. Missing origin blocks the calculation.

Apply the [practice rules](../PROJECT_BRIEF.md#trading-sequence) to all 28 pairs. Each stage uses
its own provisional daily candle. C2 filters a fresh C1 entry on the same capture without requiring
a direction change. Zero, opposite or missing C2 expires the opportunity. C2 never blocks an
opposite C1 or Exit closure.

## Verification

The [offline replay](../tests/check_vector_eye_hilbert.py) matched all outputs, events, ATR,
C2 directions and saved decisions over 8,288 completed candles. Of 228 C1 candidates, 172
passed, 55 were opposite and one lacked a next evaluation candle. It compared 60 simulated
partial snapshots and four archived OANDA partials against the frozen conversions.
[Packaged report](../strategies/vector_eye_bandpass_v1/qualification.json)

Reproduce with the lab interpreter and both checkouts on `PYTHONPATH`. Use
`python -m tests.check_vector_eye_hilbert --exit bandpass` with the lab checkout as `--lab`,
the [exported references](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/python-05/reference) as
`--evidence`, and the [historical partials](/mnt/nnfx-usb/development/data/nnfx-practice-lab/python-03/reference)
as `--extended` after checking the USB mount. Choose a fresh SSD path for `--output`.

The [651 offline tests](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/python-05/evidence/final-suite.log)
include [account isolation, historical exits and scheduled permits](../tests/test_python05.py).
The [wheel check](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/python-05/evidence/wheel.json)
loaded five strategies and served three views with a private empty notebook. [Unit validation](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/python-05/evidence/unit-check.log)
passed with two unrelated XFS warnings. [Host timer inspection](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/python-05/evidence/timer-states.json)
found A–C enabled and E disabled. No new units were installed.

The [intended-account GET](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/python-05/evidence/account.json)
returned HTTP 401 with the checkout token. The [first shared token check](SHARED_TOKEN.md#practice-access-on-13-december-2026)
returned HTTP 403 for both account reads. The [updated SSD token](SHARED_TOKEN.md#updated-token-on-13-december-2026)
confirmed the full ID, AUD, a clear netting account, instrument precisions and conversions.
All 28 prices were untradeable on Sunday. The [15 December check](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/python-04-05-20261215/evidence/python05-20261215T123550Z.json)
passed on all 28 pairs with the verified release. Keep credentials and account IDs private.

## Installation

The owner approved Python 04 and 05 for automatic practice trading after checks.
The [15 December installation](PYTHON_04.md#installation-observed-on-15-december-2026)
registered both controllers and scheduled their one-time checks for 16 December at
08:50 Melbourne. Never repeat the installation. The original Python 05 archive predates
the shared token and must stay retired. The [standalone installer](../deploy/add_python05.py)
targets a single addition with no other controller awaiting setup.

With owner approval, [Python 05 recorded its opening balance](PYTHON_04.md#initialization-before-the-first-dispatch)
at 00:04 Melbourne on 16 December after the account and history checks passed.
The weekday timer replaced the setup timer for the 08:50 Melbourne launch.
The regular 16:50 New York trading run collects fresh signal and sizing data.
Preserve all receipts, failures and claims. Never launch a trading service to test setup.
