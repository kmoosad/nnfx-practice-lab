# Working guidance

## Development worktrees

Reuse a suitable checkout and preserve existing work. Create new worktrees under
`/mnt/nnfx-ssd/data/development/worktrees/nnfx-practice-lab/<task>`.
Before creating a worktree or task data, confirm that `findmnt -rn -M /mnt/nnfx-ssd -o UUID`
returns `04e74089-e8ef-48cb-8370-dd3074592c2c` and the destination is writable.
Stop if either check fails. Keep task databases, artifacts and working data separate
on that SSD. For historical USB evidence, verify that `/mnt/nnfx-usb` is mounted and
use the recorded paths. [Development setup](README.md#development-and-verification)

## Read for the task

For a feature or fix, start with the affected row in the [README code-and-test map](README.md#code-and-test-map).
It links the contract, implementation and focused tests. Use this table for other tasks.

| Task | Authoritative document |
| --- | --- |
| Find deployed state, open work or the current handoff | [Status](docs/STATUS.md) |
| Decide product scope, strategy selection or trading behaviour | [Project brief](PROJECT_BRIEF.md) |
| Change workflow, candle/signal inputs or dashboard presentation | [Architecture](docs/ARCHITECTURE.md) |
| Change persistence, sizing, order handling, reconciliation or accounting | [Detailed design](docs/DETAILED_DESIGN.md) |
| Plan an increment, check delivery dependencies or review the operating checklist | [Implementation plan](docs/IMPLEMENTATION_PLAN.md) |
| Verify a scenario or locate a prior observation | [Acceptance criteria and variations](docs/ACCEPTANCE.md) · [dated evidence](docs/VERIFICATION.md) |
| Maintain the host, schedules or deployment | [Operations and authority](docs/OPERATIONS.md) |
| Integrate or review a selected experiment | [Python 01 selection](docs/VERIFICATION.md#strategy-comparisons) · [Python 02](docs/PYTHON_02.md) · [Python 03](docs/PYTHON_03.md) |

## Authority and proportionate work

User instructions take precedence. Use existing approvals within their scope. Plan routine
fixes briefly and run focused checks. Trace affected consumers and deepen verification for
changes to trading, persistence, broker interactions or cross-component contracts. Resolve
material open decisions before implementation. A change to an accepted rule needs a
decision. Deployment and account support need corresponding evidence. Only an explicitly
requested new milestone uses the [milestone review procedure](docs/IMPLEMENTATION_PLAN.md#handover-and-evidence-discipline).

Use the simplest design that supports independent practice account/controller/notebook
bindings. Keep credentials in private configuration, outside Git, logs, notebooks and
examples. Match broker checks to the intended account. The dashboard reads notebooks and can request
[permanent retirement](docs/CONTROLLER_RETIREMENT.md). Only the separate manual procedure
can reconcile and release an account. Preserve archived plans, notebooks and claims.

Use the manually selected lab implementation, signal rules and ATR. Preserve the brief's
partial candle, entry direction, sizing balance, margin and risk rules. Inspect original
calculations when needed. Reuse lab code through the packaged strategy and its dependencies. The research
framework stays in the sibling application. Changes there require separate scope. [Trading rules](PROJECT_BRIEF.md#trading-sequence)

Use confirmed broker status, fills and transactions for notebook facts. Retain broker IDs,
signal operands, sizing and failed or uncertain outcomes. Keep affected pairs blocked under
the [failure rules](PROJECT_BRIEF.md#simple-failure-handling). Apply the
[acceptance evidence classes](docs/ACCEPTANCE.md#account-and-execution-evidence) to each claim.

## Documentation maintenance

When behaviour changes, replace the superseded statement in its authoritative document.
Update the README map when a requirement owner, implementation or test moves. Record only
decisions and findings that affect future work. Add durable instructions for consequential
constraints or recurring problems.

Project budgets count physical lines and UTF-8 bytes, including blank lines. Maximum lines
are 300 for AGENTS, 200 for README, 150 for STATUS and 250 for other maintained prose.
Each has a 16 KiB ceiling (1 KiB = 1,024 bytes). Raw evidence, third-party documents and
legal notices are outside these limits. Remove duplication first and report essential exceptions.

Keep the README map within 10 rows and 400 words, and its command guide within eight entries
and 400 words of explanation. The single STATUS handoff and the plan's feature template each
fit within 15 lines and 200 words. For prose-only changes, check sizes, links, anchors,
ownership and approval boundaries without running the application suite. For behaviour
changes, retain focused verification and link its limits from status.
