# Proof v4

Use `mmr status` to identify the version. Existing v3 runs use the [original form](checks-v3.md). Never restart a review to switch formats. Claude evaluates evidence. The helper compares what Claude records and never executes a command from a record.

## Freeze the outcome at initialization

Write readable intent before starting the review. Add one line for each distinct promised outcome or essential behavior to preserve. Derive these from the request, product contract and existing workflows, independently of any proposed edit.

```text
Outcome cache-warning lifecycle | delete fails during rotation with listable files => dialog names the files after rotation
Outcome backup-skip order | privileged parts unavailable on a device-only schedule => access reason saved and error notification posted
Outcome remove-folder fallback | shell unavailable and local deletion possible => folder removed
```

Use `Outcome <stable-key> <effects> | <trigger and constraints> => <whole observable result>`. Use a lowercase key of 2–80 letters, digits or hyphens starting with a letter. Reuse it across review rounds. A key may have several outcomes. Keep the result short enough to compare exactly. Include what users see, the selected item and required side effects. For a list of failed files, “warning shown” is insufficient. If only a weaker fix is feasible, surface `choice` or `blocked` before editing tests or code. Never change intent to fit a fix.

## Check test isolation first

Before any reproduction or control, inspect setup, execution, delayed jobs, cleanup and destinations. Verify that every write stays inside temporary fixtures or a disposable environment. After the barrier, record this once for the round before running checks.

```bash
mmr preflight --mode temporary --target "isolated test directory" --writes isolated --protect "temporary home and local fake job sink"
```

Use `temporary` for a local fixture and `disposable` for a dedicated test account, device or emulator. Use `disabled` for no writes or `isolated` for writes contained entirely in the fixture. The helper records this declaration. It does not create a sandbox. A debug build, restored preferences or stopping a real job after enqueueing cannot prevent writes. For a scheduler, use a disposable schedule, disposable sources and an isolated destination or intercept the real dispatch boundary before any enqueue. Verify the assertion still reaches the real behavior. If containment is uncertain, skip the unsafe run, report the gap, and use `trace` for a complete path or `blocked` for an already reproduced case. Apply this same inspection to full suites, even when no fix is accepted.

## Decide whether the change caused the problem

For an unchanged outcome, use one shared configuration, permissions, data, action and timing for both revisions. Compare the original base to the reviewed commit. Also compare the parent of a review fix when judging a new regression. Give the same normalized result only if both the consequence and its reachability are unchanged.

```text
Unchanged | offline desktop | folder readable | open empty folder | empty list | empty list | ui/list.py:5 empty branch | ui/list.py:8 same empty branch
```

The two citations refer to the base and reviewed revisions respectively. Compare a shell-blocked device with the same shell-blocked device. If an old path could never run there, identical behavior on a different device cannot disprove new exposure. A changed outcome requires investigation. A complete untested path belongs in `trace`. Other rejections begin with `Guarded:`, `Unsupported:`, `Duplicate:`, `Scope:` or `No impact:` and give the specific guard, missing link, prior ID, scope exclusion or absent consequence with evidence. Never use those labels to bypass the comparison.

## Choose cases before writing a fix

Use `Risk: <mode> <effects> | <role> <test-id> <scenario> => <observed target>`. Combine all effects from the frozen outcome, the particular fix and earlier rounds with commas, without spaces. Add as many independent checks as needed.

| Effect | Minimum mode | Required cases |
|---|---|---|
| `pure` | `simple` | Only a stateless transformation, including straightforward text changes. Explain why in `Reason:` and provide a `control`. |
| `persistence` or `lifecycle` | `state` | `control` and `recovery` for a state change, persistence, restart, retry or rotation. Check the actual result after re-entry. |
| `failure` | `state` | Also `opposite` for the alternate success or failure outcome under the same conditions. |
| `fallback` | `state` | Also `exhausted` with every alternative unavailable. Verify the failure reaches the caller and data stays intact. |
| `order` | `state` | Also `conflict` with both reasons present. Verify which reason wins and what is persisted or notified. |
| `concurrent` | `concurrent` | Also `competing` and `reverse` for the two reachable orders. Verify what survives a write between scan and action. |

Every state case needs control and recovery. Concurrent cases need both plus the two ordering cases. `fallback` covers the corresponding failure and `order` covers conflicting reasons. Add `failure` for a separate failure path. Use `exhausted repro` or `conflict repro` only when the primary reproduced defect itself exercises that exact case. Keep the complementary working path as a separate control. For example, a total failure that is already broken must be a reproduction, never a passing guard. Choose the strongest relevant mode. Keep identifiers unique and specify real parameters, timing and observable effects. A failing setup, wrong configuration or substitute that bypasses the changed code is insufficient.

## Record the checks

1. After preflight, run the reproduction and all controls on the reviewed tip. Use exact normalized outcomes. Keep sanitized supporting evidence in the round folder. An example accepted note for the `remove-folder` outcome above follows.

```text
Path: ui.py:8 user removes a folder without a shell Change: files.py:12 misses local delete Expected: folder removed Actual: folder remains Proof: test remove-local failed folder remains Risk: state fallback | control local-file => file removed | recovery retry-local => folder removed after retry | exhausted deny-local => error reported and folder kept Guard: remove-folder passed file, retry and denial
```

2. Run `mmr plan`. It prepares `checks.json`. If there are several matching outcomes choose the applicable full line. Record the fixed constraint, the input varied for each neighboring case, and the actual results. In each row use the scenario name, exact test identifier or labeled steps, and observed value. The primary identifier must match `Proof`. A control's identifier is its first word. Keep `after` and `cleanup` empty.

```json
{
  "remove-folder": {
    "promise": "Outcome remove-folder fallback | shell unavailable and local deletion possible => folder removed",
    "constraint": "no shell and the same local filesystem",
    "vary": {"local-file": "regular file", "retry-local": "retry after granting access", "deny-local": "deny deletion"},
    "before": [
      ["repro", "remove-local", "folder remains"],
      ["local-file", "local-file", "file removed"],
      ["retry-local", "retry-local", "folder removed after retry"],
      ["deny-local", "deny-local", "error reported and folder kept"]
    ],
    "after": [],
    "cleanup": ""
  }
}
```

For an unexpected regression outside the enumerated outcomes, cite the relevant original intent verbatim in `promise`. The generated `baseline` requires `[full base or range-start SHA, exact repro identifier, full expected result, "file:line explanation"]`. Establish that result on the earlier code under identical conditions by run or complete trace. A new feature with no prior implementation needs its own frozen promise. Never use a new key or a weaker baseline to evade a promised outcome.

3. Run `mmr prove` before product edits with the normal source and test-file options. Check failures and repair the plan without rerunning reviewers. The helper preserves an existing form. Never populate observations from targets. Hold the vulnerable condition fixed and change one relevant input at a time. A distinct name alone proves nothing.

4. Repeat all checks after editing. Record the same identifiers and measured outcomes in `after`. Record observed cleanup and any pending jobs in `cleanup`. With disposable devices or accounts, start it with the exact writes mode and a pipe, for example `isolated | jobs drained and disposable storage cleared` or `disabled | dispatch intercepted and no jobs queued`. If anything escaped the fixture, stop and report it. Inspect the whole result against the original product promise, even when the tests pass. Append `After: pass <result> Recheck: <key> passed <observations>` to the note. Run `mmr verify` before committing. Close and isolated transfer validate again. If a fix is withdrawn before commit, remove only that acceptance from the form, record its failure as blocked and rerun all surviving checks.

## Corrections and follow-ups

Use the current local ID for links within this review. Reuse the behavior key for earlier sessions. The helper loads branch history for the same Git repository and recognizes unmerged predecessor commits. For a handoff after a branch rename, squash or rebase with different ancestry, add `--follow-up <prior run directory>` to init. Identify the predecessor from the session or project history. Check the imported list before editing. Keep exclusions consistent. If the history is unavailable, report the missing coverage and defer edits to that behavior.

The form includes earlier checks as `prior/...` rows. Rerun them. A prior test can also be today's failure when its command, new failure and original target match. If old evidence predates this format, use its printed key and translate the original reproduction and every grouped guard into individual controls. Carry the same or stronger mode. Never assign a fresh key or call a repeat distinct to refresh the correction limit. A post-review correction consumes the same allowance. If an earlier correction is spent, block further edits and preserve the new reproduction. A safe targeted rollback in the original run may leave the original defect blocked. Document its observed outcome separately.

If a correction from an earlier session has failed, use `blocked` and start the note with `Behavior: schedule-retry Path: ...` using the printed key. Include the new failure, proof and reason. Only use `Updates` for IDs within the current run. A fresh run retains the block even if reviewers find nothing new.

For a previously blocked conflict, inspect any independently implemented repair. The run's `follow-up.json` keeps earlier conflicts unverified until checked. For each verified repair, set `commit` to the full reviewed tip, `status` to `verified`, and `evidence` to the specific check of the latest failure and its result. In `checks`, map each earlier test ID to `[test, observed value]` from this run. For old records without structured tests use an empty object and detail all results in evidence. New changes require rechecking on the new tip. Leave unresolved entries open. A verification never replenishes the correction allowance.
