# Shared practice token

On 13 December 2026 the owner chose one OANDA practice login token for all controllers.
Use one `PRACTICE_TOKEN` in the owner-only `.env` beside the registry. Keep each distinct
account ID, home currency and qualified history count under its existing prefix.
[Example](../.env.example) · [Binding contract](DETAILED_DESIGN.md#configuration-and-records)

## Read-only verification

Rotate only `PRACTICE_TOKEN` in the operating file `/var/lib/nnfx-practice/.env`.
Keep owner `nnfx-run:nnfx-read`, mode 0600 and the
[maintenance safeguards](OPERATIONS.md#maintenance-and-evidence-collection).
Never put the value on the command line or share it with the dashboard.

From the operating data directory, the service writer can run
`/opt/nnfx-practice/.venv/bin/python -I -B -m nnfx_practice.preflight --access`.
Keep each report in a new private evidence file. The check
validates all configured account IDs before sending one practice summary GET per account.
It checks the returned ID, currency, transaction boundary and balance format. Reports omit
the account numbers, token, balances and response bodies. A failed check for any account
makes the overall result incomplete. An access pass alone cannot qualify a new controller.
Keep full account and scheduled candle preflights separate.

The [SSD task directory](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/shared-token)
contains the private migration input and a separate five-account verification registry.
The installer copied the private settings once. The schedules read the protected operating
file on each launch. Editing the SSD file, checkout or earlier account files has no effect
on the operating file.

## Operating migration

The [one-time installer](../deploy/migrate_shared_token.py) has been used. Never replay it.
Keep the [credential-free archive](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/shared-token/migration.tar.gz)
for review. Its SHA-256 is `d9ec827568aaf6ce614d704b88426ded5fdd474d93fb9266e8aa614b007b24f3`.

The migration checks the three registered accounts before excluding launches and taking
protected backups. It installs one token and all five sets of account fields in
`/var/lib/nnfx-practice/.env`, owned by `nnfx-run:nnfx-read` with mode 0600.
It verifies the installed writer's read access to Python 01–03 and the broker-free host
fixtures before restoring the prior schedules. Python 04 and 05 stay unregistered.
Their pending fields must match exactly when each account is added.

### Administrator command

Retired after the installation on 13 December. For an audit use the administrator's
protected `writer-access.json` and `migration.json` receipts. Do not launch a trading run
to check connectivity.
The `python04.env` and `python05.env` inputs under the SSD task's `private` directory contain
no token. Keep them out of release archives. Rebuild each addition against the then-current
installed baseline. Never replay the completed Python 02 or 03 installers.

## Evidence

On 13 December the [focused tests](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/shared-token/evidence/focused-final.log)
and [655-test offline suite](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/shared-token/evidence/full-suite.log)
passed, including rotation, wrong-account responses, redaction and both controller additions.
The [five-controller registry check](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/shared-token/evidence/registry-offline.json)
matched both installer inputs and preserved all binding identities across two synthetic
tokens. All summary replies in this check were fixtures.
The [three-controller review build](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/shared-token/three-dist/verification.json)
changed only `config.py` and `preflight.py` among 71 application files. Its
[207 focused tests](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/shared-token/evidence/three-tests.log)
used the installed application baseline in isolation.

## Practice access on 13 December 2026

At 13:27 Melbourne, the [summary check](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/shared-token/evidence/access-20261213T022730Z.json)
and [account details check](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/shared-token/evidence/account-details-20261213T022758Z.json)
used the owner-supplied shared token and the same five bindings. Python 01–03 returned
HTTP 200 for both GETs and matched the configured IDs and AUD currency. Python 04 ending
005 and Python 05 ending 006 returned HTTP 403 on both GETs. The cause remains unknown.
The [unsent support note](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/shared-token/evidence/oanda-support.txt)
retains the four request IDs. These checks used staged settings. They provide no evidence of
scheduled controller recovery or trade execution.

The [13:36 check](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/shared-token/evidence/access-verified-20261213T023642Z.json)
verified in memory that the outgoing Authorization header matched the single configured
token on all five practice summary GETs. The response codes were unchanged.
The [migration tests](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/shared-token/evidence/migration.log)
used simulated services and the [updated 660-test offline suite](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/shared-token/evidence/full-migration.log)
passed. The installed code, dashboard and enabled schedules matched the pre-migration baseline.

The owner approved credential replacement on 13 December. At 14:32 Melbourne, the server
denied `codexdev` permission to run the [administrator command](#administrator-command)
before the installer started. The installed source and package still matched the original
71 files. No service, protected setting, schedule or trading state changed in this attempt.

The [14:32 summary check](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/shared-token/evidence/access-verified-20261213T033240Z.json)
used the same shared token for all five accounts. The [14:33 connectivity check](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/shared-token/evidence/connectivity-20261213T033346Z.json)
confirmed account, instrument and pricing HTTP 200 responses for Python 01–03.
All 28 instruments and quote-loss conversions validated on each. None of the 28 prices
per account passed tradeability during the Sunday test. Python 04 and 05 returned HTTP
403 for summary and details. Their market data was not requested. All five checks used
staging and none qualified execution.

## Installed state on 13 December 2026

The administrator migration was observed at 14:34–14:35 Melbourne. Temporary fixture
units ran and disappeared. The [installed source and wheel](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/shared-token/evidence/installed-20261213T033507Z.json)
matched the 71 reviewed files, including the shared-token loader. The
[host checks](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/shared-token/evidence/after-controls-20261213T033600Z.json)
confirmed unchanged dashboard release, current trading pins and restored Python 01–03 timers
for 15 December at 08:50 Melbourne. Python 04 and 05 remained disabled.

The [installed package check](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/shared-token/evidence/post-migration-access-20261213T033529Z.json)
used the verified five-account migration input at 14:35. Python 01–03 matched the account
IDs and AUD currency with HTTP 200. Python 04–05 returned HTTP 403. The
[updated support note](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/shared-token/evidence/oanda-support-post-migration.txt)
contains the earlier request IDs and remains unsent. The operator could not read the protected
credential file or receipts directly. The next scheduled run still needs review.

## Updated token on 13 December 2026

The owner updated the private SSD file after migration. At 14:47 Melbourne, the installed
package and that file [passed five summary checks](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/shared-token/evidence/updated-token-access-20261213T034742Z.json).
Each full ID and AUD currency matched. The [14:48 checks](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/shared-token/evidence/updated-token-connectivity-20261213T034803Z.json)
returned HTTP 200 for details, instruments and pricing on all five accounts. All 28 instruments
and loss conversions validated on each account. Python 04 and 05 had hedging disabled,
no open trades or pending orders, and the expected display precisions.

The earlier HTTP 403 responses did not recur. OANDA marked all 28 prices per account
untradeable on Sunday. Repeat the account checks with tradeable prices before proceeding
with Python 04 or 05. These read-only checks did not inspect the operating token, change
schedules, record opening balances or establish execution readiness.

### Protected token on 15 December 2026

The 08:50 Melbourne runs of Python 01–03 recorded HTTP 401 and failed reconciliation.
Each blocked new entries before checking any pair. At 23:23 the owner's terminal showed
five matching HTTP 200 summaries in AUD and confirmed replacement and readback of the
protected token. The [later summary checks](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/python-04-05-20261215/evidence/access-20261215T122747Z.json)
used the SSD settings. Scheduled recovery still requires a successful controller run.

### Confirm the scheduled token

The administrator completed this step on 15 December with three registered controllers
and five private bindings. Retain the block for audit only. It is specific to that registry.
The [helper](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/shared-token/sync_token.py)
passes the settings through a private pipe. Never run the source half separately.

```bash
sudo /bin/bash -euo pipefail -c '
cd /
d=/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/shared-token
test "$(findmnt -rn -M /mnt/nnfx-ssd -o UUID)" = 04e74089-e8ef-48cb-8370-dd3074592c2c
py=/opt/nnfx-practice/.venv/bin/python
s=$(runuser -u codexdev -- cat "$d/sync_token.py")
test "$(printf "%s\n" "$s" | sha256sum)" = "fa9079ef385f822bba69f977ad8aa1024373ec9296206ec45132969680fdd98e  -"
runuser -u codexdev -- "$py" -I -B -c "$s" source | runuser -u nnfx-run -- "$py" -I -B -c "$s" sync
'
```

The writer requires unchanged account settings and five matching practice summaries.
With idle controllers and notebook locks held, it leaves an identical token alone or
atomically replaces only the token and verifies the file. Neither path starts a controller.
Look for `Scheduled token already matches` or `Scheduled token updated and verified`.
An access message alone is insufficient. The [fixture checks](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/shared-token/evidence/sync-token-fixture.log)
covered success, unchanged settings, access failures, mismatched identities, lock contention
and a failed write. They did not change the operating file.
