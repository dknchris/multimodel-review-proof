# Proof v3

Use this only to resume a v3 run. `mmr status` prints the saved proof version. Finish v1 and v2 in their original format. No extra model calls, credentials or test runners are required. Claude runs each check and reads the output. The helper compares the recorded values and identities. It cannot judge whether a test exercises the promised behavior.

## Choose cases before writing a fix

Write the user's original promise in `intent.md` at initialization. Treat it as fixed for the run. Read it independently of the proposed remedy. If retry should rerun the selected schedule, asserting that the wrong schedule no longer ran is insufficient. Check for an available retry, the intended selection, the refusal path and preserved history. A suppressed action, blank screen, silently skipped item or deleted test cannot establish success. When the intended outcome is ambiguous, use `choice`.

For each acceptance identify a stable behavior key such as `schedule-retry`. Reuse it across edits and sessions. One acceptance per key per round. Use separate keys for genuinely independent outcomes. Compare related prior and rejected claims, including cases with new locations. Record a specific control for every risk. Hold the vulnerable precondition fixed while varying the other input.

| Mode | Required observations beyond the original failure |
|---|---|
| `simple` | `control` for the closest working case the edit could break |
| `state` | `control` and `recovery` for changes to shared, stored or cached state, lifecycle, partial failure and retries |
| `concurrent` | Both state checks plus `competing` and `reverse` for competing operations and the other relevant ordering or boundary |

Use the strongest applicable mode. Add as many cases of each role as needed. Realistic examples include a language change while stopped and while running, a second rotation during processing, and a hidden list with cloud-only, device-first and overlapping settings. Vary the writer count independently of file size. For shared storage, compare reopening and physical reconnection, including another handle recording damage or a repair. Check changes during a read and progress continuing beyond a wait deadline. Control timing only where production permits the order. Check persisted state and what the user sees after re-entry. A fault that fails to reach its target assertion is a setup failure. If a required guard cannot be demonstrated safely, leave the case blocked.

## Record the checks

1. Write the normal `triage.tsv` row. Keep `Actual` and `Expected` as concrete, comparable values. Put citations and explanations in the surrounding fields. Use one line for the note. For example

```text
Path: ui.py:8 user restores a mixed config while apps are hidden Change: restore.py:12 fallback ignores source priority Expected: device selected Actual: cloud selected Proof: run mixed-hidden observed cloud selected Risk: state | control cloud-only hidden apps => cloud selected | recovery grant-again visible apps => device selected Guard: config-restore passed hidden cloud-only and grant checks
```

Each risk segment uses `role test-id scenario => expected value`. Start the scenario with an exact, distinct test identifier or named manual run. Use meaningful IDs. Avoid literal pipes and arrows in case descriptions. Record genuine passing guards before writing `passed`. The primary test name or steps are the text between `test` and `failed`, or `run` and `observed`, in Proof.

2. Run `mmr plan` after the barrier. It creates the round's `checks.json` form from accepted rows and earlier checks. Fill in an exact relevant excerpt from the frozen intent as `promise`. In each `before` row keep the scenario name and add the exact test and observed value. Keep `after` empty. For the example above

```json
{
  "config-restore": {
    "promise": "Restore from the preferred source while keeping cloud-only restores available.",
    "before": [
      ["repro", "mixed-hidden", "cloud selected"],
      ["cloud-only hidden apps", "cloud-only on hidden list", "cloud selected"],
      ["grant-again visible apps", "grant-again after permission return", "device selected"]
    ],
    "after": []
  }
}
```

Use actual values from test output or the device. Keep supporting logs or a sanitized description of manual steps in the run folder. Use one consistent representation of variable data, for example `restart once` as established by comparing two process IDs. Never fill from the desired values, store sensitive logs, or execute commands from history automatically. Confirm prior test commands are still applicable and safe. A test used as the reproduction must reach its target assertion and fail on that outcome.

3. Run `mmr prove` before product edits, using the normal source and test-file options. If a value differs, investigate and reclassify the case. Do not change a promised outcome to fit a proposed implementation. When a plan needs repair, edit the existing form. The helper never overwrites it.

4. After editing, repeat the same operations and record `after` rows with the same scenario and test identifiers and the actual new values. The reproduction must now equal Expected. Every other outcome must match its own target. Compare the primary action, selected target, side effects and failures directly with the quoted promise. For the example, verify the mixed selection became `device selected` and the other two results stayed unchanged. Append `After: pass mixed-hidden selected the device Recheck: config-restore passed cloud-only and grant checks` to the note. Run `mmr verify` before committing. Close and isolated transfers repeat the checks. If a fix is withdrawn before commit, remove only that acceptance from checks.json, record its failure as blocked and recheck all surviving changes.

## Corrections and follow-ups

Use the current local ID for links within this review. Reuse the behavior key for earlier sessions. The helper loads branch history for the same Git repository and recognizes unmerged predecessor commits. For a handoff after a branch rename, squash or rebase with different ancestry, add `--follow-up <prior run directory>` to init. Identify the predecessor from the session or project history. Check the imported list before editing. Keep exclusions consistent. If the history is unavailable, report the missing coverage and defer edits to that behavior.

The form includes earlier checks as `prior/...` rows. Rerun them. A prior test can also be today's failure when its command, new failure and original target match. If old evidence predates this format, use its printed key and translate the original reproduction and every grouped guard into individual controls. Carry the same or stronger mode. Never assign a fresh key or call a repeat distinct to refresh the correction limit. A post-review correction consumes the same allowance. If an earlier correction is spent, block further edits and preserve the new reproduction. A safe targeted rollback in the original run may leave the original defect blocked. Document its observed outcome separately.

If a correction from an earlier session has failed, use `blocked` and start the note with `Behavior: schedule-retry Path: ...` using the printed key. Include the new failure, proof and reason. Only use `Updates` for IDs within the current run. A fresh run retains the block even if reviewers find nothing new.

For a previously blocked conflict, inspect any independently implemented repair. The run's `follow-up.json` keeps earlier conflicts unverified until checked. For each verified repair, set `commit` to the full reviewed tip, `status` to `verified`, and `evidence` to the specific check of the latest failure and its result. In `checks`, map each earlier test ID to `[test, observed value]` from this run. For old records without structured tests use an empty object and detail all results in evidence. New changes require rechecking on the new tip. Leave unresolved entries open. A verification never replenishes the correction allowance.
