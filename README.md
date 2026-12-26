# NNFX Practice Lab

Forward-test manually selected NNFX strategies on independent OANDA practice
accounts. Each controller records actual broker results in its SQLite notebook. The
Flask/Jinja dashboard shows active and archived notebooks. To finish a test,
[archive the controller and its notebook](docs/CONTROLLER_RETIREMENT.md#archive-a-controller-and-its-notebook).
See [installation status](docs/STATUS.md).

Use the map for feature work, the [current handoff](docs/STATUS.md#current-handoff) for
operating work and the [feature brief](docs/IMPLEMENTATION_PLAN.md#feature-brief-template)
for a new increment. [Working guidance](AGENTS.md#read-for-the-task) lists document owners.

## Code-and-test map

Bold links pair representative implementations with their tests. Run the applicable
[development check](#development-and-verification). The [acceptance checklist](docs/ACCEPTANCE.md)
links individual scenarios to coverage.

| Feature area | Authoritative requirement | Implementation entry point | Tests |
| --- | --- | --- | --- |
| Bindings and storage | [Configuration/records](docs/DETAILED_DESIGN.md#configuration-and-records) | [config](nnfx_practice/config.py), [access](nnfx_practice/preflight.py), [notebook](nnfx_practice/notebook.py) | [bindings](tests/test_m01.py), [access](tests/test_m04.py) |
| Candles and strategies | [Calculation contract](docs/ARCHITECTURE.md#candle-and-signal-inputs) | [candles](nnfx_practice/candles.py), [strategy](nnfx_practice/strategy.py) | [selected strategy](tests/test_m03_selected.py), [anchored history](tests/test_python03.py), [C2 entries](tests/test_c2.py), [Vector/Eye replays](tests/check_vector_eye_hilbert.py) |
| Broker reconciliation | [Snapshot import](docs/DETAILED_DESIGN.md#reconciliation-procedure) · [repeated transactions](docs/DETAILED_DESIGN.md#repeated-transaction-policy) | [broker](nnfx_practice/broker.py), [reconciliation](nnfx_practice/reconciliation.py), **[transaction comparison](nnfx_practice/transaction_records.py)** | [reads and reconciliation](tests/test_m02.py), **[transaction variants](tests/test_transaction_import.py)** |
| Open-trade management | [Management rules](PROJECT_BRIEF.md#manage-open-trades) | [manage_open](nnfx_practice/manage_open.py) | [management checks](tests/test_m05.py) |
| Sizing and entry | [Sizing/protection](docs/DETAILED_DESIGN.md#sizing-and-two-leg-entry) | [sizing](nnfx_practice/sizing.py), [entry](nnfx_practice/entry.py) | [entry checks](tests/test_m06.py) |
| Master and disposition | [State rules](docs/DETAILED_DESIGN.md#state-rules) | [master](nnfx_practice/master.py), [disposition](nnfx_practice/disposition.py) | [run and disposition](tests/test_m07.py) |
| Practice lifecycle | [Retirement](docs/CONTROLLER_RETIREMENT.md) / [Lifecycle](docs/IMPLEMENTATION_PLAN.md#practice-lifecycle) / [connection pacing](docs/ARCHITECTURE.md#runtime-and-deployment) | [disable](deploy/retire_controller.py), [finalise](nnfx_practice/finalise.py), [guarded practice](nnfx_practice/qualification.py), [initialization](nnfx_practice/lifecycle.py) | [retirement](tests/test_retirement.py), [single mode](tests/test_practice_mode.py), [scheduled trading](tests/test_m10_automatic.py) |
| Ledger and dashboard | [Accounting](docs/DETAILED_DESIGN.md#monetary-records) / [presentation](docs/ARCHITECTURE.md#notebook-dashboard) | [ledger](nnfx_practice/ledger.py), **[dashboard](nnfx_practice/dashboard.py)** | **[dashboard views](tests/test_m08.py)**, [ledger checks](tests/test_m02.py) |
| Host and releases | [Operations](docs/OPERATIONS.md) / [updates](docs/CONTROLLER_DEPLOYMENT.md) | [host](nnfx_practice/host.py), [controller releases](deploy/controller_deploy.py), [retirement installer](deploy/install_retirement.py), [backup](deploy/nnfx-backup) | [host fixtures](tests/test_m09.py), [releases](tests/test_controller_deploy.py), [installation](tests/test_retirement_install.py), [backup and restore](tests/test_practice_backup.py) |
| Independent experiments | [Python 02](docs/PYTHON_02.md) / [03](docs/PYTHON_03.md) / [04](docs/PYTHON_04.md) / [05](docs/PYTHON_05.md) | Installers [02](deploy/add_python02.py), [03](deploy/add_python03.py), [04](deploy/add_python04.py), [05](deploy/add_python05.py) · [04/05 initialization](deploy/initialize_python04_05.py) | Setup [02](tests/test_python02_deployment.py), [03](tests/test_python03_deployment.py), [04](tests/test_python04_deployment.py), [05](tests/test_python05.py) |

## Development and verification

Use Python 3.12+, SQLite 3.37+, New York tzdata and the
[project dependencies](pyproject.toml). Native shared-WAL checks require
`SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE`. These examples were checked against source only.
Run entries 2–6 from the worktree in the setup shell. Entries 7–8 use its isolated
configuration root. Repeat setup when a new evidence directory is needed.

1. **Set up the task workspace.** Substitute your existing SSD worktree name.
   Use a suitable checkout interpreter or create the task environment shown below.
   A new environment requires `uv` and access to the dependencies.

   ```sh
   task=your-task
   dev=/mnt/nnfx-ssd/data/development
   test "$(findmnt -rn -M /mnt/nnfx-ssd -o UUID)" = 04e74089-e8ef-48cb-8370-dd3074592c2c || exit 1
   cd "$dev/worktrees/nnfx-practice-lab/$task" || exit 1
   parent="$dev/data/nnfx-practice-lab"
   export NNFX_TASK_DATA="$parent/$task"
   test -w "$parent" || exit 1
   test ! -e "$NNFX_TASK_DATA" || test -w "$NNFX_TASK_DATA" || exit 1
   umask 077
   mkdir -p "$NNFX_TASK_DATA/tmp" "$NNFX_TASK_DATA/evidence" "$NNFX_TASK_DATA/root" || exit 1
   evidence=$(mktemp -d "$NNFX_TASK_DATA/evidence/check.XXXXXX") || exit 1
   export TMPDIR="$NNFX_TASK_DATA/tmp" UV_CACHE_DIR="$NNFX_TASK_DATA/cache/uv"
   export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD" NNFX_PYTHON="$PWD/.venv/bin/python"
   # For a new environment with Python 3.12+:
   # python3 -m venv --without-pip "$NNFX_TASK_DATA/venv"
   # export NNFX_PYTHON="$NNFX_TASK_DATA/venv/bin/python"
   # uv pip install --python "$NNFX_PYTHON" -r pyproject.toml
   ```

2. **Offline suite.** Run discovery against temporary notebooks. For a fresh worktree,
   copy the [legacy helper](docs/PYTHON_04.md#verification) from the existing checkout to the
   same relative path for two history tests. All offline unittest commands finish with `OK` on success.

   ```sh
   "$NNFX_PYTHON" -m unittest discover -v
   ```

3. **Offline trading and reconciliation.** Exercise imports, management, sizing,
   entry and run ordering with scripted broker replies.

   ```sh
   "$NNFX_PYTHON" -m unittest tests.test_m02 tests.test_transaction_import \
     tests.test_m05 tests.test_m06 tests.test_m07 tests.test_retirement -v
   ```

4. **Offline dashboard.** Exercise controller and journal views and retain synthetic pages and rows.

   ```sh
   NNFX_M08_EVIDENCE_DIR="$evidence/dashboard" "$NNFX_PYTHON" -m unittest tests.test_m08 -v
   ```

5. **Offline strategy bindings and signals.** Exercise the three historical strategies
   and the C2 entry filter on controlled inputs. For historical numerical comparisons and prerequisites,
   see [strategy comparison evidence](docs/VERIFICATION.md#strategy-comparisons).

   ```sh
   "$NNFX_PYTHON" -m unittest tests.test_m03_selected tests.test_python02 tests.test_python03 tests.test_c2 \
     tests.test_vector_eye_hilbert tests.test_python04_deployment tests.test_python05 -v
   ```

6. **Local dashboard service.** Provide an isolated registry and compatible fixture
   notebook under the task root. View `/controllers`, `/notebooks` and `/archive` on localhost
   port 8881. Expect HTTP 200 and check the fixture data. Stop with Ctrl-C.

   ```sh
   "$NNFX_PYTHON" -m nnfx_practice.dashboard --root "$NNFX_TASK_DATA/root" --port 8881
   ```

7. **Read-only practice access and account preflight.** Put one `PRACTICE_TOKEN` in the
   root's mode-0600 `.env`. Remove all per-account tokens. `--access` checks each active
   account summary, including ID and currency. For full preflight set `controller`, `platform`,
   `division` and non-secret `profile_ref` from the authorized profile.
   [Registry](config.example.toml) · [Private settings](.env.example)

   ```sh
   cd "$NNFX_TASK_DATA/root" || exit 1
   "$NNFX_PYTHON" -m nnfx_practice.preflight --access > "$evidence/access.json"
   "$NNFX_PYTHON" -m nnfx_practice.preflight "${controller:?}" --platform "${platform:?}" \
     --division "${division:?}" --profile-reference "${profile_ref:?}" \
     > "$evidence/account.json"
   ```

8. **Practice candle preflight (read-only network access).** Use the controller from entry 7.
   Its root also needs the selected `strategies/<version>/manifest.json` and qualified count.
   Launch at 16:50 New York time on a weekday. Expect 28 valid windows. Both preflights
   report `status: passed` and exit 0 on success, 1 for incomplete checks or 2 for configuration errors.

   ```sh
   cd "$NNFX_TASK_DATA/root" || exit 1
   "$NNFX_PYTHON" -m nnfx_practice.preflight "${controller:?}" --candles > "$evidence/candles.json"
   ```

[Host checks](docs/OPERATIONS.md#host-checks-and-unattended-evidence) require separate systemd
and administrator access. [Actual execution evidence](docs/ACCEPTANCE.md#account-and-execution-evidence)
requires intended-account orders, fills and transactions.

## On-demand backup

Run `./deploy/nnfx-backup` from the reviewed release after the controllers finish. It captures
all registered SQLite notebooks and their recovery files, then verifies the compressed archive
on the practice USB destination. [Setup, archive contents and manual restore](docs/OPERATIONS.md#on-demand-usb-backup)

## Dashboard access

Connect through Tailscale to [Controller](https://thinkbook-server.tail57730c.ts.net:8443/controllers),
[Notebooks](https://thinkbook-server.tail57730c.ts.net:8443/notebooks),
[Archive](https://thinkbook-server.tail57730c.ts.net:8443/archive)
or the [Python 01 journal](https://thinkbook-server.tail57730c.ts.net:8443/notebooks/notebook-a).
To end an experiment, follow [the archive steps](docs/CONTROLLER_RETIREMENT.md#archive-a-controller-and-its-notebook).
Disabling stops the schedule. The experiment moves to Archive after manual reconciliation.

The [indicator lab](https://thinkbook-server.tail57730c.ts.net/) has its own root.
Recorded setup forwards HTTPS 8443 to practice port 8879 and HTTPS 443 to lab
port 8878; trusted-LAN practice access is [port 8879](http://192.168.51.10:8879/controllers).
These are saved deployment addresses, not a new availability check.
