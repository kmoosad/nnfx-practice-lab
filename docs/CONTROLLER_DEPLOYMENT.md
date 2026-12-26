# Controller deployment

[Host operations](OPERATIONS.md#installed-layout-and-scheduling) owns the service layout.
Check [status](STATUS.md#current-handoff) for the installed helper version before use.

## Authority and scope

On 10 December 2026 the owner authorized `codexdev` to deploy reviewed controller updates
on request through the no-argument command `sudo -n /usr/local/sbin/nnfx-controller-deploy`.
The practice writer has broker access, so treat a release as a change to its executable code.
Keep the exact sudo rule and the [dashboard grant](OPERATIONS.md#dashboard-deployment-authority)
separate. Neither an arbitrary command nor a path to an executable is a deployment input.

The [request builder](../deploy/controller_update.py) accepts top-level controller Python
modules under `nnfx_practice`. Dashboard code, strategy packages, account provisioning,
unit files, credentials, database migrations and dependency changes have separate procedures.
The request contains the installed release hash and module contents. A caller cannot select
controllers, pass a registry or specify a service name.

## Upgrade the supervisor

The original three-controller helper was [upgraded on 25 December](PRACTICE_RUNS_2026-12-25.md#deployment).
Future supervisor upgrades require an administrator. The
[installer](../deploy/install_controller_deployer.py) requires the existing launcher,
protected state and exact sudo rule. It refuses a pending recovery. Build a fresh archive
in the [SSD verification shell](../README.md#development-and-verification) after review.

```sh
"$NNFX_PYTHON" -m unittest -v tests.test_controller_deploy tests.test_m09_system tests.test_m10_integration
"$NNFX_PYTHON" deploy/install_controller_deployer.py --build "$evidence/controller-deployer.pyz"
sha256sum "$evidence/controller-deployer.pyz"
```

Copy the archive as the checkout owner into a new private administrator staging area via
the administrator's shell redirection. Verify that private copy against the reviewed SHA-256.
Run it as administrator with `/usr/bin/python3 -ISB` and a clean environment. Never execute
a checkout-owned file directly as root. The installer freezes trusted imports in a new
release under `/usr/local/lib/nnfx-controller-deploy`. It verifies all current plans and
bindings and runs [isolated native controls](OPERATIONS.md#host-checks-and-unattended-evidence).
It switches the launcher atomically while holding the deployment and notebook locks.
The previous launcher is retained beside the new supervisor. The upgrade preserves the
existing sudo policy, operating code and schedules. A controller release is a separate step.

## Install retirement on the five-controller host

The [one-time migration](../deploy/install_retirement.py) was [completed on 27 December](STATUS.md#controller-retirement).
**Do not rerun it.** The procedure below records the upgrade from the 25 December installation.
It includes the new supervisor. An ordinary supervisor upgrade or a separate
dashboard push cannot install the host components. Preserve a verified
[recovery archive](OPERATIONS.md#on-demand-usb-backup) and work outside the dispatch window.
Keep other deployment sessions closed. Build from the reviewed checkout on the SSD.

```sh
"$NNFX_PYTHON" -m unittest -v tests.test_controller_deploy tests.test_retirement_install
"$NNFX_PYTHON" deploy/install_controller_deployer.py --retirement --build "$evidence/retirement.pyz"
sha256sum "$evidence/retirement.pyz"
```

The administrator checks the [permission changes](CONTROLLER_RETIREMENT.md#installation-and-recovery)
and uses a private copy as above. In a root shell, set `archive` to the absolute SSD path
and `expected` to the independently reviewed SHA-256. Run once.

```sh
(
  set -eu
  dir=$(mktemp -d /root/nnfx-retirement.XXXXXXXX)
  cd "$dir"
  runuser -u codexdev -- cat "$archive" > install.pyz
  echo "$expected  install.pyz" | sha256sum -c -
  env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin HOME=/root LC_ALL=C /usr/bin/python3 -ISB "$dir/install.pyz"
)
```

The installer checks the launcher, current dashboard, service pins, reader access and five
enabled timers. It stages the full viewer, then uses the installed controller supervisor
to update source, wheel and evidence under exclusion. The new supervisor checks installed
bindings, history and synthetic host controls before publishing the remaining changes.
The marker directory stays read-only to the viewer until page checks and timer comparisons pass.

Verify the five waiting path units, the five unchanged next launches, all five controller
cards and notebook links, and the empty Archive. Do not click Disable to test production.
A failed controller update follows [recovery](#recovery). A later activation failure attempts
to restore the former viewer, helper commands, units and grants while retaining the verified
controller update. Preserve output, staged release, previous files and receipts. Inspect actual
state as administrator before recovery, especially after interruption. Never rerun blindly.

## Deploy an approved release

Use the exact reviewed sources. For an update to the broker and qualification modules, use
a checkout containing both the request builder and the approved versions of these files.

```sh
"$NNFX_PYTHON" deploy/controller_update.py --output "$evidence/update.json" \
    nnfx_practice/broker.py nnfx_practice/qualification.py
sudo -n /usr/local/sbin/nnfx-controller-deploy < "$evidence/update.json"
```

Use `--remove MODULE` only for explicit approved deletions. The [supervisor](../deploy/controller_deploy.py)
checks the protected source and wheel, a nonempty registry, exact plan membership, authorization,
strategy manifests, isolated private bindings, idle services and independent timers. It refuses
unexpected loaded controller units, pending jobs and busy notebooks. Defer on weekdays from
16:23 through 17:10 New York to allow for checks before the dispatch window.

A matching release ends after preflight. Otherwise the supervisor saves the original state,
excludes launches, updates both installed copies and the wheel record, runs native controls
and inspects each updated plan. It updates the dashboard deployer's trading file hashes.
It checks history, claims, bindings and plan membership before restoring each previous timer
state and verifying the next launch. Only the code and host evidence references change in
the final plans. A separately provisioned controller joins the next release through its
registered binding and approved recurring plan. No account is initialized or dispatched.

### Retired controllers

After the [retirement upgrade](CONTROLLER_RETIREMENT.md#installation-and-recovery), keep every
registry row, sealed plan and notebook in scope. Disabled and archived timers must already be
disabled and inactive. Finish interrupted revocation before rollout. Renew only current code
and control references in disabled plans, retaining the original plan and revocation. Archived
plans remain byte-identical and skip private binding and current code checks. Restore only the
previously eligible schedules. Never use an older backup to reverse a retirement.

## Recovery

Keep setup evidence and release receipts under `/etc/nnfx-practice/upgrades/controller-*`.
On failure, preserve the output and inspect the receipt before further action. During a
failed write, the supervisor attempts to exclude every controller in the original snapshot
and records any exclusion errors. The `/var/lib/nnfx-controller-deploy/pending` marker
blocks subsequent upgrades. An administrator must reconcile both installed copies,
the wheel record, archived plans, dashboard configuration, history and timers against the
receipt before clearing it. Never retry blindly, erase a claim or trigger a catch-up run.
