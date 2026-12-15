---
name: multimodel-review-proof
description: "Review the current branch with independent GPT and Claude reviewers. Report only reachable user-facing regressions. Automatically fix reproduced failures and verify neighboring workflows. Invoke /multimodel-review-proof explicitly or add pick to choose models, effort, speed and spare rounds."
disable-model-invocation: true
argument-hint: "[pick | terra:max astra:xhigh spare:2]"
---

# Multi-model review with proof

**Options** `$ARGUMENTS`

Every reviewer reads the same commit independently. Only this Claude session can make fixes. A complete code trace is enough to report a defect. **Reproduce the wrong outcome on the reviewed code before fixing it.** Prefer no finding to an unsupported one. Report incomplete coverage honestly.

Use the helper in this skill only. In all commands below replace `mmr` with the full invocation below, omitting `status` and adding `--repo <path>` before the subcommand if needed.

```bash
python3 ~/.claude/skills/multimodel-review-proof/scripts/mmr.py status
```

## Start or resume

1. Run `mmr status`. Resume an unfinished run using its `Next:` line, saved settings and round files under `~/.claude/multimodel-review-proof/`. If proof was recorded, read `proof.json`, `triage.tsv`, HEAD and the current diff before resuming. Avoid repeating paid passes, editing twice or re-committing a fix.
2. For `pick` or `picker`, follow [the picker instructions](references/panel.md#picker). Otherwise run `mmr options "<options>"` once, using an empty string for defaults. Accept only typed option tokens. Show a validation error and stop on invalid options. Defaults are Terra max and Astra xhigh at standard speed with two spare rounds. Reviewers take `name[:effort][:fast]`. See [reviewer settings](references/panel.md#settings) for all choices and limits.
3. Explain the WIP snapshot before starting. GPT reviewers use the Codex CLI in a read-only sandbox. Claude reviewers run as separate Claude agents. Never change tiers or sign-in on your own. Never use Keychain, request keys, log credentials or commit them.
4. Write a short intent file outside the repo. Use the request, PR, commits and product decisions to name who uses the change, their action, the promised outcome and behavior to preserve. Include relevant supported combinations and failure semantics. Before init, [freeze each promised outcome](references/checks.md#freeze-the-outcome-at-initialization) as `Outcome <key> <effects> | <trigger> => <full result>`. Reuse prior behavior keys. Avoid leading reviewers to a suspected implementation. Ask one focused question only if intent affects correctness and cannot be inferred.
5. Inspect `git status --short`. Exclude unrelated or private work with repeated `--leave-out <path>`. If scope is unclear, ask. Run `mmr init --intent-file <file> --spec "<options>"` with the exact normalized spec from `Init:`, adding any project attribution via `--trailer "<line>"` and `--base <ref>` if specified. The default range starts at the merge base with the default branch. On the base or detached HEAD this creates a separate branch. It saves included uncommitted work in a WIP commit. Report branch and snapshot creation. If empty, ask for a base. On exit 5 exclude sensitive files unconditionally. Confirm inclusion of large files or embedded repos before using `--allow-flagged`. Never push.

New reviews use proof v4. For a follow-up, compare the prior run and its unresolved behaviors before initializing. Reuse its behavior keys. If the branch or checkout changed after a rewrite, pass `--follow-up <prior run directory>` to init. Read [the follow-up rules](references/checks.md#corrections-and-follow-ups) for existing conflicts. Never reset the budget by starting another review. Finish v1–v3 under the saved rules. See [v3 format](references/checks-v3.md).

## One round

1. Run `mmr next --phase code` or the exact phase the helper requests. Add a short `--note` or `--note-file` for measured device or test results. Read any project constraints. Check `Last allowed round` before editing. Exit 3 goes to Done. On exit 6 use [history changes](references/panel.md#history-changes).
   **With exclusions**, follow [reviewing with exclusions](references/panel.md#reviewing-with-exclusions) for the entire run. Read, test and edit in the isolated copy. Run helper commands from the original checkout. In step 5 use `mmr prove --source "<isolated path>"`. In step 6 run `mmr patch`, inspect the patch and use the printed `transfer` command for the single WIP commit. Never apply the patch or commit it separately.
2. Launch the listed reviewers together using the exact `Task names` as descriptions, e.g. `Terra: Code round 3`. For another attempt append `, rerun`. GPT gets background Bash with `mmr codex --reviewer <name>`. Start no Monitor beside it. The helper handles time limits. Never run a reviewer CLI directly. For Claude, use a fresh `multimodel-proof-reviewer` Agent per printed line with the listed model and effort and “Review round file: <prompt path>”. If unavailable use Plan restricted to Read, Grep, Glob and public reference lookups. No edits or shell for a Claude reviewer.
3. Write each Claude answer unchanged to the printed answer file. Run `mmr claude-result --reviewer <name> --seconds <duration_ms divided by 1000>`.
4. Run `mmr barrier`. Edit nothing until it passes. For any failure, warning, requested change of panel or rerun follow [recovery](references/panel.md#recovery). Read each final answer yourself. At close add `--coverage-gap "astra: could not inspect the import handler"` for each omission the helper missed. If an automatic match was clearly a false alarm, give its printed ID and the evidence via `--coverage-cleared "astra/1: second read covered the entire import handler"`. Never clear a real omission on the strength of another reviewer's answer. Incomplete coverage precludes a clean verdict and adds no reruns.
5. Apply the fixer rules below. For v4 read [checks](references/checks.md) and run `mmr preflight` before testing. Earlier versions keep the original ledger and require manual isolation checks. Write `triage.tsv` in the printed round folder. In Final run `mmr ages` before any fix. For each acceptance [plan the guard](#before-editing), reproduce the failure and run the guard **before editing product code**. Complete the ledger and run `mmr prove` once for the batch. Repeat `--test-file tests/example.py` for each changed regression test file, including inline tests. Review those diffs first. Never declare a product edit a test. Stop on any error and correct the evidence or classification. Skip prove if nothing is accepted.
6. Make the smallest correction that delivers the promised outcome. Run the same reproductions, guards and affected tests, named `Tests: Round <N> fix` in the background. Before committing, read your own fix diff against every accepted case and guard. Follow [failed fixes](#failed-fixes) if a check fails. Append actual passing results and run `mmr verify`. It checks the records only. Inspect the test output yourself. Make one WIP commit for the successful batch only, named `WIP multimodel-review-proof round <N>` plus project attribution. Stage only intended paths and never include excluded staged changes. Use the Write tool for files. Respect hooks and stop if a hook refuses a path.
7. Run `mmr close --tests "<exact commands>"`. Include the observed run and guard even in Docs. Use `--known-failures "<test and independent base evidence>"` only for unrelated pre-existing suite failures. If no fix was made, keep HEAD unchanged and use `mmr close`. Follow `Next:`.

## Fixer rules

Evaluate each claim independently of votes, severity and reviewer identity. Merge the same trigger and outcome once, retaining all reviewer names. Split different triggers or outcomes on the same line. Ignore evaluation scores until review ends.

- **Reachability.** Identify who performs which supported action. Start at a real caller, UI, import, saved version or scheduled job. Trace actual values through guards, defaults, retries, fallbacks and read-back to the final effect. Check project constraints against code. A test that directly calls an internal function with unreachable input proves nothing about a user. For external triggers require a matching platform source, documented contract or real observation before trusting a fake. For timing claims show a feasible ordering and check synchronization.
- **Causality.** Compare the same scenario at the base and reviewed revisions. Identify the changed line that introduces, exposes or worsens the outcome. Include a new feature failing its explicit promise. A pre-existing failure with unchanged exposure is outside scope. Blame dates help locate changes. They cannot prove causation.
- **Consequence.** State an observable difference and cite the expectation from intent, a user promise, a supported contract or established behavior. Verify a cheaper explanation first. For shared state, check whether a second entry or recovery path can undo a guard or invalidate an earlier success. Try a simpler supported case if the reviewer's example is wrong. Never estimate how many people have a supported configuration.
- **Scope.** P0 covers loss or corruption, crash, hang or a blocked core task. P1 covers other material wrong results. P2 is a false instruction leading a reader to a specific wrong action. Skip style, speculative robustness, missing assertions, stale internal commentary, invisible redundant work and preferences. A broken test counts only if running it normally actually fails incorrectly or damages data. No optional suggestions appendix.

### Before editing

**For v4, match the whole visible outcome in the original intent.** A partial remedy needs a decision before editing or writing a test that accepts less. After writing triage, run `mmr plan` and fill the round's `checks.json` before `prove`. Record results for every risk, including previous checks. After edits fill the after rows before `verify`. The helper compares test identifiers and outcomes with the frozen records. You must independently confirm the test reached its intended assertion and that the result fulfills the original promise. A missing action, weaker test or silently skipped item cannot count as a fix.

1. **Check the test environment first.** Inspect setup, cleanup and remote writes before a reproduction or suite. Record [isolation](references/checks.md#check-test-isolation-first) before running anything. Use temporary data or a disposable account. Prevent real writes before enqueueing. Force-stopping a job can be too late. A shared helper can still change a real user's saved settings. If isolation cannot be established, skip the unsafe operation and report the coverage gap. A pre-existing test hazard is still relevant to deciding what may safely run.
2. **Predict how this specific edit could break a working case.** Inspect the current and prior answers, including rejected claims. Turn any related claim into a check of what must stay working. A rejection about the base version never exempts the proposed fix from this check. If a scenario already fails, distinguish it from a working neighbor and test that neighbor. Record why the change cannot affect any related path you exclude.
3. **Exercise both sides of a state change.** After a disconnect, check that stale results disappear AND that reconnecting to the same populated account restores search with a blank query. Check another account, empty data and input arriving during reload when relevant. For a recovery rule, also test ordinary damage with the same visible markers. Check final output, including persisted state. If a timing claim depends on a lock, check what gets read before the lock. Use controlled scheduling only if the same order is reachable in normal use.
4. For each predicted failure, run the nearest working case under the exact at-risk precondition. Change one dimension at a time. Reserve simple for pure transformations. Use state for failure, fallback, ordering, lifecycle or persistence. Test all alternatives failing, competing skip reasons and the opposite outcome under the same constraint when applicable. Use concurrent for overlapping operations in both orders. Also rerun earlier affected reproductions and guards. Preserve logs without sensitive data. If the required guard cannot be exercised safely, leave the reproduced defect blocked. If only a trace exists, report it as such.

### Evidence and triage

The reviewer can respond freely. Only the fixer's ledger has a schema. Omit the file only if all answers are clean. Use real tabs, one row per finding. A dash severity accounts for an answer containing only nits or no finding. For v4 follow the [rejection format](references/checks.md#decide-whether-the-change-caused-the-problem). An unchanged claim needs both citations with the same configuration, permissions, data and timing. Never substitute another device where the feature already worked. These are audit records, never actionable findings.

```tsv
reviewers	sev	loc	status	summary	note
terra,astra	P1	src/retry.py:42	accepted	Retry drops the last item	Path: ui/sync.py:18 user resumes an interrupted queue per guide.md:8 Change: src/retry.py:42 new bound skips tail Expected: both delivered once Actual: last item missing Proof: test test_resume failed with 1 of 2 delivered Risk: state persistence | control test_partial completed item => delivered once | recovery test_restart queue reopened => empty queue Guard: resume-queue passed completed item and restart
terra	P1	src/list.py:9	rejected	Empty list crashes	Guarded: Picker blocks empty selection at ui/select.py:17.
astra	-	-	rejected	No actionable claim	Formatting only
```

Use repo-relative `file:line` for loc and at the start of Path and Change. Cite the trigger and the causal change separately even when loc is elsewhere. Use `old@file:line` for a removed line. For an executable-bit change use `Change: mode@bin/viewer lost execute permission` and cite a real caller or launch instruction for Path and loc. Quote paths with spaces as `mode@"bin/my viewer"`. The helper compares the Git modes. Every non-rejection needs Path, Change, Expected, Actual and Proof. Check the substance yourself. The helper validates citations and record consistency. You must verify each actual run and trace.

Use the current IDs printed by the barrier. Link the same behavior even if its line moved. Read [case links and examples](references/panel.md#case-links) before triaging any repeat, correction or withdrawal. Keep all links unchanged between prove and close. Only closing the round changes the current results. The full history stays in `findings.tsv`.

- `accepted` requires `Proof: test <name> failed <specific mismatch>` or `Proof: run <steps> observed <wrong result>`. A passing test, setup error, skipped assertion or mock-only failure does not qualify. Limit the summary, severity and `Actual:` to the demonstrated failure. Put any additional consequence proved only by code in `Inferred: <cited causal path>`. For example, an incorrect sign-out error proves that error. Claiming a remote overwrite requires separate evidence.
- For v4 use the [risk and guard format](references/checks.md#record-the-checks). After testing append `After: pass <reproduction results> Recheck: <same key> passed <observed result>`. Preserve every earlier field. Only for a resumed v2 run keep the free-text Risk and original grouped Guard and Recheck. V1 keeps Guard and After.
- `trace` requires `Proof: trace <complete deterministic chain with citations>` and `Reason: <why the failure could not be run>`. This is report-only. Try a safe focused reproduction before settling for a trace. When a link is missing, reject with the missing evidence and what you checked.
- `choice` requires a proven defect with `Options: <distinct user outcomes and costs>` when the right remedy is a product decision. Never silently replace the promise with a refusal, skipped step or smaller feature.
- `blocked` requires a reproduction and `Reason: <specific barrier to a safe fix>`. Use `open` with `Reason:` for the last permitted round or a late P1. Neither is a clean result.

### Failed fixes

A fix must preserve the guard, not merely turn the failing test green. If it breaks a working flow, withdraw only your own uncommitted change to that fix. Keep all user work intact. Retest independent changes. If a narrow correction cannot satisfy both cases, leave the original defect blocked. Do not weaken tests or broaden the design. If isolation is uncertain, stop and describe the state.

A proven regression caused by this review takes priority regardless of rarity. Carry the original case and every previous guard forward. Allow one targeted `Corrects:` per failed fix within the remaining rounds. If it still conflicts, stop patching that behavior. For a committed fix, record a verified targeted rollback with `Withdraws:` only when safe and still allowed. Otherwise report the conflict as blocked or open. Never undo unrelated changes, use a different ID to restart the loop or mark an unresolved regression clean.

If a transfer, commit hook or tree comparison fails, stop the batch. Inspect the branch, both indexes and the failed command. Preserve all work and report the exact state. Never retry a transfer blindly, change product code to compensate for a transfer error or start a new discovery pass.

## Phases and stopping

- **Code** runs one full sweep followed by at most three fix checks. Inspect the delta and affected callers. The first check can contest a rejection with new decisive evidence. Later checks must not restart discovery. Reopen a settled claim only for a materially new path or result. The third check only reports. Keep remaining findings open and continue to Cleanup.
- **Cleanup** checks isolation again and runs the full suite (`Tests: Full suite`) and records commands, results and any deletions in `cleanup.md` in the run folder. Remove only your own temporary scaffolding. Keep regression tests. Leave documentation changes to Docs. No speculative cleanups. If the suite reveals a new failure attributable to a fix, stop and report it unless a safe, already proven correction is still under review.
- **Docs** checks false instructions changed or made false by this branch. Reproduce the wrong action safely before editing. Keep the correction minimal. Two rounds, plus one spare recheck when the helper permits. A last Docs fix without re-review is reported as unchecked.
- **Final** checks changes since the full sweep and their callers against all recorded cases. No new sweep. A late P1 stays open. A late P0 still needs reproduction. At most one fix round and one verification round. A last Code, Final or Evidence round admits no edits.
- **Evidence** after Code requires new device or test evidence and an actual delta. Use `mmr next --phase evidence --note "<observed result and change>"`. No proactive reruns. Accepting a P0/P1 reopens the bounded fix checks and Final within the same hard cap.

End each phase at its first round without new fixes or once the helper stops it. Ten total rounds by default. Never spend unused rounds looking for more. Carry forward pending choices, blocked items and trace-only reports without presenting them as fixed. If a later change resolves an earlier claim, verify it and explain the resolution explicitly.

## Done

Recheck any inherited conflicts on the final reviewed commit. Read the report's current fixes, corrections, withdrawals and earlier conflicts separately. Name the latest failure and each still-unverified outcome. Never equate accepted attempts with distinct bugs fixed.

On completion or stop, run `mmr archive` for this run's Codex chats, then `mmr report` even if archive fails. Give the result first, phases and counts, exact checks and outcomes, unresolved impact, coverage limits, unchecked docs fixes and the report path. Distinguish reproduced fixes from static traces. Keep rejected candidates in the audit only. If no issues qualify say so without padding. Name any unresolved P0 first.

Show [the reviewer summary](references/panel.md#summary) every time. Count each current case once. Describe rollbacks separately and distinguish observed results from inferred consequences. State full-suite failures, skips and focused reruns separately. Leave WIP commits in place. Offer squash only when the report allows it. After explicit approval run `mmr squash-check` from the original checkout immediately before acting. Use the freshly printed guarded sequence only if it passes. If anything fails, stop and preserve all work. Never push or publish.
