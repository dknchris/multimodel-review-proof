# multimodel-review-proof

A Claude Code skill that reviews a Git branch with independent GPT and Claude reviewers. Each finding must show how a supported action reaches a changed line and produces a wrong result. Only the Claude session running the review edits code.

- **Report with a trace.** A complete path from a user action to a wrong outcome can establish a regression even when you cannot run the affected environment.
- **Fix after reproduction.** Claude needs a failing test or an observed failure on the reviewed code. It predicts what the proposed edit could break, runs a check of that working case and verifies the same check after editing. A rejected claim can suggest an important test.
- **Stop when fixes conflict.** If a correction breaks a working case, Claude gets one targeted follow-up within the remaining rounds. A recurring conflict stays open in the report.

This skill can run alongside [multimodel-review](https://github.com/dknchris/multimodel-review). They have separate commands, reviewer agents and review histories.

![The picker with Terra at max effort, Astra at xhigh, standard speed and ten available rounds.](assets/picker.png)

*Open the picker with `/multimodel-review-proof pick`.*

## Install

You'll need Claude Code, Git and Python 3.9 or newer. Panels with GPT reviewers also need the Codex CLI with access to the selected models.

```bash
mkdir -p ~/.claude/skills ~/.claude/agents
git clone https://github.com/dknchris/multimodel-review-proof.git ~/.claude/skills/multimodel-review-proof
cp ~/.claude/skills/multimodel-review-proof/agents/multimodel-proof-reviewer.md ~/.claude/agents/
```

To update a Git installation, pull the skill and refresh the separate reviewer file.

```bash
git -C ~/.claude/skills/multimodel-review-proof pull --ff-only &&
  cp ~/.claude/skills/multimodel-review-proof/agents/multimodel-proof-reviewer.md ~/.claude/agents/
```

## Use

Open Claude Code in the repository you want to review. Check the working tree first. The skill saves included uncommitted changes in a local WIP commit, then reviews the branch from its merge base with the default branch. You can exclude unrelated files before the review starts. Fixes stay in local commits. The skill never pushes them.

| Command | What happens |
| --- | --- |
| `/multimodel-review-proof` | Starts with GPT-6.1 Terra at max effort and GPT-6.3 Astra at xhigh |
| `/multimodel-review-proof fast` | Starts the same two reviewers on the priority tier without opening the picker |
| `/multimodel-review-proof astra opus fast spare:4` | Requests priority for Astra, keeps Opus unchanged and allows four spare rounds |
| `/multimodel-review-proof terra astra:fast` | Runs Terra at standard speed and requests priority for Astra |
| `/multimodel-review-proof pick` | Lets you choose the reviewers, effort, speed and spare rounds |
| `/multimodel-review-proof pick fast` | Opens the picker with the individual GPT fast switches on |
| `/multimodel-review-proof astra:xhigh opus` | Runs Astra through Codex alongside a fresh Claude Opus reviewer |
| `/multimodel-review-proof terra:max astra:xhigh spare:3` | Keeps the default panel and allows three spare rounds |

### Reviewers

Write each reviewer as `name[:effort][:fast]`. Effort can be `low`, `medium`, `high`, `xhigh` or `max`. Standard speed is the default. Use `fast` anywhere in the command for every selected GPT reviewer, or add `:fast` to individual GPT names. Fast mode requests Codex priority and uses more of your plan. It leaves reasoning effort and Claude reviewers unchanged. The review remembers these choices across rounds, retries and resumes.

| Reviewer | Model | Default effort |
| --- | --- | --- |
| `terra` | GPT-6.1 Terra | max |
| `astra` | GPT-6.3 Astra | xhigh |
| `sol` | GPT-6.2 Sol | max |
| `luna` | GPT-6 Luna | max |
| `opus` | Claude Opus 5.5 | xhigh |
| `fable` | Claude Fable 5.2 | xhigh |
| `sonnet` | Claude Sonnet 5.5 | xhigh |
| `haiku` | Claude Haiku 5.5 | xhigh |

All GPT reviewers use the Codex CLI in a read-only sandbox with apps, plugins and delegation disabled. Each Claude reviewer runs as a separate Claude Code agent. A Claude-only panel works without Codex.

## What qualifies

Suppose a user selects two labels for export and receives only the first. A reviewer must show where the interface permits both labels, which branch change drops one and what the exported file contains. If the same action also failed on the base revision, the reviewer must show how this branch made the failure worse or newly reachable.

| Evidence | Decision |
| --- | --- |
| Only an internal caller can supply the alleged input, and the real interface rules it out | Reject the claim |
| The complete code path proves the loss, but the required device is unavailable | Report the trace and explain what prevented reproduction |
| A normal export loses the second label on this branch, and a one-label export works | Fix the two-label case and verify both exports before committing |
| Fixing two labels repeatedly breaks one-label exports | Stop patching that behavior and record the conflict |

P0 covers data loss, corruption, crashes, hangs and blocked core tasks. P1 covers other material wrong results. P2 requires an incorrect instruction that leads a reader to a specific wrong action. Reviewers skip style preferences, speculative edge cases and missing tests alone.

If your project has constraints that reviewers need, mention a file such as `docs/review-constraints.md` in the root `AGENTS.md` or `CLAUDE.md`. Reviewers check the constraints against the implementation.

## How a review ends

| Phase | Limit | Purpose |
| --- | --- | --- |
| Code | 4 rounds | Review the full change once, then check fixes and affected callers. The last check only reports. |
| Cleanup | Full suite | Run the tests and keep regression coverage. |
| Docs | 2 rounds | Check instructions whose behavior changed and verify corrections. |
| Final | 2 rounds | Check changes since the full sweep against earlier cases. Late P1s stay open. |
| Spare | 2 by default | Reserve room for new device or test evidence and an extra docs check. Choose `spare:2` through `spare:6`. |

The default limit is ten review rounds. Each phase ends early when there are no new fixes. If a reviewer missed part of the change, the report flags incomplete coverage. Run the command again to resume an interrupted review.

The final report separates observed failures from consequences inferred from code. Current case IDs link repeated findings and corrections. A verified rollback puts the original problem back on the blocked list and removes the attempted fix from the success count. Each attempt remains in the audit under `~/.claude/multimodel-review-proof/`.

For example, a search fix that clears results on disconnect must also preserve search after reconnecting. Claude checks that stale results disappear and that a valid result can be found again. Before running tests it checks for setup or teardown that could change real accounts. When isolation is unavailable it records a coverage limit.

The reviewer summary shows overlap and unique findings. Counts never determine whether a claim qualifies. Existing run histories remain readable. Reviews started with older versions retain their original evidence requirements and historical counts.

![Sample reviewer summary comparing Astra, Terra and Opus across seven rounds.](assets/summary.png)

*The screenshot uses sample data. See the [review rules](SKILL.md) and [panel guide](references/panel.md) for the exact workflow.*

## Checking the fixes

New runs use proof v4. Claude freezes the complete outcome in the review intent and records isolation with `preflight` before testing. Comparisons use the same configuration and access on both revisions. Changes to fallback, ordering, error handling and lifecycle require checks under the relevant failure conditions. The helper generates a form with `plan`, freezes the evidence with `prove` and compares the same observations in `verify` and `close`. Claude still needs to read the actual results. Shared state and concurrent operations require recovery and ordering checks. Follow-up reviews carry the earlier tests and correction budget. See [the check format and examples](references/checks.md). Older active reviews keep their original proof rules.

## Test

From the skill directory, run all four suites. They use temporary Git repositories and simulated reviewers, so they consume no model usage.

```bash
python3 tests/test_mmr.py
python3 tests/test_review_safety.py
python3 tests/test_contracts.py
python3 tests/test_v4.py
```

For an optional visual regression check, run `node tests/picker.cjs` with Playwright and Chromium installed. It opens the picker offline, checks the Rounds divider and narrow layouts, and submits individual speed choices to the same parser used by the slash command.

## License

[MIT](LICENSE)
