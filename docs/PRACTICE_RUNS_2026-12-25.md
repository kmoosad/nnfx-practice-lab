# Practice controller failures on 25 December 2026

Python 01, 04 and 05 received HTTP 401 during account reconciliation. Python 02 and 03
completed at the same launch. The deployed fix spaces out new connections across controllers.
The cause of the three 401 responses remains unconfirmed.

## Scheduled runs

The [service results](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/fix-controller-401-20261225/evidence/systemd.txt)
and [saved dashboard history](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/fix-controller-401-20261225/evidence/history.json)
cover 24 December at 16:50 New York, 25 December at 08:50 Melbourne. All five services started
at 21:50:00 UTC. The notebook run starts were 1.4 ms apart from first to last.

| Python | Step 3.1 | Entry checks | Service exit | Last successful refresh, New York |
| --- | --- | --- | --- | --- |
| 01 | HTTP 401 | Blocked, 0/28 | 2 | 23 Dec 16:50:22 |
| 02 | Reconciled | 28/28 | 0 | 24 Dec 16:50:23 |
| 03 | Reconciled | 28/28 | 0 | 24 Dec 16:50:38 |
| 04 | HTTP 401 | Blocked, 0/28 | 2 | 23 Dec 16:50:33 |
| 05 | HTTP 401 | Blocked, 0/28 | 2 | 23 Dec 16:50:51 |

All three failed after about 5.62 seconds. They stopped before checking exit signals or
refreshing the sizing balance. The journals recorded zero order or trade-change attempts
across all five runs. The [master](../nnfx_practice/master.py) copies a fatal stage error
into the refresh field and exits. Repeated dashboard warnings can describe one failed GET.

All five completed the six scheduled sessions on 15–18 and 21–22 December New York,
including the first Python 04 and 05 runs. On 23 December only
[Python 02](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/fix-controller-401-20261225/evidence/python02-23.txt)
failed, with a connection or read error after 15.1 seconds. It recovered at the next launch.

## Practice read-only comparison

At 08:29 UTC on 25 December the installed client used [staged settings](SHARED_TOKEN.md#read-only-verification).
All 83 installed package files matched the five-controller release. All five binding digests
matched that release before the requests. The [read-only comparison](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/fix-controller-401-20261225/evidence/impact.json)
found HTTP 200 and matching IDs and currencies on all five account reads. Every transaction
ID between the latest saved boundary and the new account snapshot was present.

| Python | Saved → observed transaction | Open trades saved → observed | Changes since snapshot |
| --- | --- | --- | --- |
| 01 | 2654 → 2662 | 17 → 13 | Four stop-loss fills, two cancellations and two financing records |
| 02 | 902 → 903 | 5 → 5 | One financing record |
| 03 | 1689 → 1689 | 0 → 0 | None |
| 04 | 11 → 13 | 2 → 2 | Two financing records |
| 05 | 4 → 4 | 0 → 0 | None |

The [trade ID comparison](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/fix-controller-401-20261225/evidence/a-closures.json)
matched the four missing Python 01 trades to CAD-JPY fills 2656 and 2657 at 13:27 UTC
and USD-CAD fills 2659 and 2660 at 14:54 UTC on 24 December. All four stops executed
before the failed run. Each open trade across the accounts had one pending stop linked by ID.
These observations do not establish what signals the missed checks would have produced.

## Diagnosis and limits

[OANDA limits new connections to two per second](https://developer.oanda.com/rest-live-v20/development-guide/).
The deployed controllers each open their own HTTPS connection at reconciliation with no
coordination. The simultaneous starts make a connection burst plausible. OANDA documents
[HTTP 401 for authentication and account errors](https://developer.oanda.com/rest-live-v20/troubleshooting-errors/).
It does not specify 401 as the result of exceeding the connection limit.

Two successful runs on the shared login weigh against a persistent login-wide failure.
The operator could not inspect the operating credential, system journal or protected captures.
The later staged checks cannot establish which GET failed or explain the broker response.
For an administrator review, match the failed run IDs in the history above to
`/var/lib/nnfx-practice/var/qualification/<controller>/<run-id>.jsonl`. Check the relative
path, response time, HTTP status, RequestID and broker error privately. Preserve every claim.

## Branch verification

An [offline five-process check](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/fix-controller-401-20261225/burst.py)
used synthetic bindings, mocked permits and sockets and one simulated 401 per client.
The [installed code](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/fix-controller-401-20261225/evidence/installed.json)
started five connections within 0.72 ms. With [connection pacing](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/fix-controller-401-20261225/evidence/paced.json),
the fifth start followed the first by 2.22 seconds, with at most two starts in any second.
These measurements cover client calls to connect, excluding real network latency.

The [295 focused checks](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/fix-controller-401-20261225/evidence/focused.log)
cover the shared lock, timeout, reconnection, persistent sockets, revocation, failure
records, trading guards and replay prevention. All [673 offline tests](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/fix-controller-401-20261225/evidence/complete-suite.log)
passed after staging the [legacy helper](PYTHON_04.md#verification) required by two history tests.
HTTP errors on GETs now identify the endpoint and include a numeric RequestID when available.
A 401 still stops account work.

## Deployment

On 25 December, the original helper rejected the expanded registry before any write.
The [upgraded helper](CONTROLLER_DEPLOYMENT.md) retained its no-argument sudo rule.
The [launcher and module checks](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/registry-controller-deploy-20261225/evidence/deployment-i1ZrztQB/verified.json)
matched the approved installer and both files from `99d30af`. The
[unchanged-file preflight](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/registry-controller-deploy-20261225/evidence/deployment-i1ZrztQB/preflight.log)
passed for all five controllers before the update.

From 22:30:26 to 22:31:31 Melbourne, the helper installed `broker.py` and `qualification.py`.
It [reported successful native checks and deployment](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/registry-controller-deploy-20261225/evidence/deployment-i1ZrztQB/deploy.log).
The operator could not read the protected [receipt](/etc/nnfx-practice/upgrades/controller-35a5ae9e1aac4c1eb8ad7b12cb19c4d6/receipt.json)
directly. The [post-deployment preflight](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/registry-controller-deploy-20261225/evidence/deployment-i1ZrztQB/verified-preflight.log)
confirmed all five plans, services and schedules. Both installed copies matched all 83
expected files. The wheel record and dashboard deployer's trading file hashes matched.

The [before](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/registry-controller-deploy-20261225/evidence/deployment-i1ZrztQB/before.json)
and [after](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/registry-controller-deploy-20261225/evidence/deployment-i1ZrztQB/after.json)
checks covered seven local dashboard pages. The dashboard process, run history, starting
records, request counts, transaction boundaries and trade counts were unchanged.
Systemd cleared previous invocation IDs and timestamps for the two inactive services.
All five schedules retained their [next launch](/mnt/nnfx-ssd/data/development/data/nnfx-practice-lab/registry-controller-deploy-20261225/evidence/deployment-i1ZrztQB/summary.json)
at 08:50 Melbourne on 26 December. No controller was replayed.

The deployment did not test broker responses. Check the next scheduled reconciliation,
both stages, fresh snapshots and the four Python 01 fills using the
[account evidence criteria](ACCEPTANCE.md#account-and-execution-evidence).
