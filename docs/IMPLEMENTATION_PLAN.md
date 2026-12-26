# Implementation plan

The owner approved this plan on 16 November 2026 after three review fixes.
The [delivery decision](../PROJECT_BRIEF.md#delivery-sequence) governs subsequent work.

## Feature brief template

Paste into the task prompt and link only the affected sections.

```text
Outcome: <observable improvement for this increment>
Requirements: <authoritative document/section links>
Implementation and tests: <entry points from the README map>
Scope: <included work and explicit boundaries>
Constraints: <trading, persistence, account or authority constraints>
Acceptance (up to five): <observable criteria, referencing existing rules>
Verification: <focused checks, required evidence class and success signal>
Unresolved decisions: <material questions, or none>
```

## C2 strategy selection and qualification

[Python 04](PYTHON_04.md) records the first selection and approval to act on provisional
C1 and Exit events. Apply the [practice entry rule](../PROJECT_BRIEF.md#manage-new-trades)
to the C1 and C2 observations from the same partial daily candle.

For each future package, bind the result, baseline, plan, C2 verification and exact direction
definition with their artifact hashes. Register the package and its data in the wheel. Expose
`calculate_c2(candles, *, pair, parameters)` over the qualified history. Check the baseline events,
ATR, C2 operand, direction and entry outcomes against the lab, including the partial-candle timing.
[Package validation](../nnfx_practice/c2.py) · [Strategy registry](../nnfx_practice/strategy.py)

Review installation separately. Existing permits bind the shared code and registry. Qualify an
isolated deployment, the intended account’s instrument precision and its 28-pair candle
coverage before initializing the new controller and notebook. The owner approved
[initialization before the first dispatch](PYTHON_04.md#initialization-before-the-first-dispatch)
for Python 04 and 05. These accounts may verify the current session before 16:50 New York.
Trading still requires fresh stage-specific captures during the scheduled run.
[Host authority](OPERATIONS.md#installed-layout-and-scheduling) ·
[Evidence classes](ACCEPTANCE.md#account-and-execution-evidence)

## Operating checklist

1. Review the dashboard Tuesday–Saturday at 09:30 Melbourne and address errors promptly,
   as agreed on 20 November.
2. Compare Python 02 and 03's first trading runs with their
   [setup records](VERIFICATION.md#python-02-and-python-03-scheduled-setup-verification).
   The [current handoff](STATUS.md#current-handoff) records the evidence still needed.

Return account incompatibilities, unsupported monetary shapes and unresolved outcomes
to review. Reuse evidence only while its code, configuration, strategy and account
conditions apply. Recheck affected behaviour after changes.

## Practice lifecycle

The [28 November decision](../PROJECT_BRIEF.md#delivery-sequence) applies to existing and
new experiments. New experiments may proceed offline while awaiting their own strategy
selection, calculation checks and [account qualification](ACCEPTANCE.md#account-and-execution-evidence).

1. **Initialize once.** Under maintenance, validate the immutable binding,
   strategy/count and account-specific prerequisites. Commit a reconciled opening
   snapshot and import boundary together before orders. The existing Q0 is that
   starting balance. Reopening reconciles forward and never replaces it.
2. **Run the existing controller.** Retain the weekday 16:50 New York trigger,
   partial-candle calculations, sizing, management, broker guards and raw captures.
   Verify the protected account/code/configuration/strategy/host authority and
   claim the New York date under notebook exclusion before network activity. No catch-up, daily
   arming, forced signals, duplicate claims or automatic failure retries.
3. **Report one history.** Practice totals cover postings after Q0 through the
   last reconciled snapshot. There is no new balance boundary or activation step.
   Keep transfers separate. Final trading P/L includes financing and charges.
4. [Retire permanently](CONTROLLER_RETIREMENT.md) from Controller while idle. Close manually at
   OANDA, then use the displayed prompt. After verified archive and release, apply step 1
   to a new reviewed experiment. Never reset the prior notebook.

Existing `qualification` plan, timer, directory and invocation names remain
compatibility identifiers for this single path. Keep all old claims, exports,
failures and Q0/A0 fields unchanged; the schema and immutable triggers remain.
Read-only legacy interval queries can reproduce archived qualification/ordinary
results. They cannot authorize execution or create another A0. An existing
historical A0 does not truncate the unified practice report.

Native broker mutations still require the verified practice permit; the default
transport is GET-only. Initialization requires its read-only permit before private
configuration, service operations or notebook writes. Offline fixtures do not
establish account authority. An ordinary plan or invocation is rejected.

The [upgrade procedure](OPERATIONS.md#single-practice-mode-upgrade) refreshes
protected code/control identities for all installed accounts while preserving
notebooks, bindings, claims, evidence and each schedule's original state.

## Handover and evidence discipline

For an explicitly requested milestone, record completed and unfinished work, prerequisites,
checks, stopping point and continuing authority in the handover. Stop for the agreed review before the next
milestone. Routine work follows the [working guidance](../AGENTS.md#authority-and-proportionate-work).

For each scenario and variation, retain evidence class, date, code/configuration/strategy
identities, input location, run/set IDs, non-secret broker IDs, expected and actual result
and pass, fail or blocked reason. Preserve failures. The [acceptance checklist](ACCEPTANCE.md#account-and-execution-evidence)
defines the observations needed to verify a scenario.

## Delivery history

Architecture, design and planning reviews are complete. M01–M08 were reported ready for
review. Counts below apply to the recorded revisions. From an isolated worktree, open the
[original checkout’s receipts](/home/codexdev/projects/nnfx-practice-lab/docs/IMPLEMENTATION_PLAN.md#delivery-history)
for its local `var/` links. [Review decisions and account authority](VERIFICATION.md#approved-decisions-and-offline-milestones)

| Delivery / date — original dependency | Recorded result and source |
| --- | --- |
| M01, 16 Nov — Approved plan | 16 offline checks; original digest/results in Git; [fixtures](../tests/support.py). |
| M02, 17 Nov — M01 | 37 combined checks; [suite](../tests/test_m02.py). |
| M03 plumbing, 17 Nov — M01–M02; manual selection | 48 checks + 8 original-lab probes; source `cd64da9`; [reference probes](../tests/check_m03_lab_reference.py). |
| M04 preflight — M02/account; M03 for candles | [Intended-account and scheduled-candle evidence](VERIFICATION.md#python-01-account-and-host-evidence). |
| M05, 18 Nov — M01–M03 | 102 suite/40 management checks; [evidence/traces](../var/verification/m05/evidence.json), [log](../var/verification/m05/discovery.log). |
| M06, 18 Nov — M01–M03; account findings | 171 suite/69 entry checks; [evidence](../var/verification/m06/evidence.json), [log](../var/verification/m06/discovery.log). |
| M07, 18 Nov — M01–M06 | 264 suite checks; [evidence/row exports](../var/verification/m07/evidence.json), [package](../var/verification/m07/package-check.json). |
| M08, 19 Nov — M01–M02 records; M07 outcomes | 294 suite/30 dashboard checks; [manifest/pages](../var/m08/verification.json), [visual review](../var/m08/visual-checks.json). |
| M09, 19 Nov — M07; M08 for dashboard | 319 offline tests; [manifest](../var/verification/m09/verification.json). User-manager controller passed; dashboard failed 218/CAPABILITIES: [report](../var/verification/m09/nnfx-m09-probe-2194936/host-results.json). Later system checks preserved security restrictions. |
| M10 integration, 19–20 Nov | Prerequisite/service/initialization/arming fixtures: 327/347/383/392/406 checks; [integration record](../var/verification/m10-integration/verification-final.json), [arming suite](../var/verification/m10-arming/final-suite.log). Simulated fills cannot qualify execution. |
| Automatic qualification, 20 Nov | 427 baseline/460 isolated tests, 43-file wheel; [frozen verification](../var/prepared/m10-automatic/var/verification/m10-automatic/verification.json). Owner required isolation from concurrent dashboard work. |
