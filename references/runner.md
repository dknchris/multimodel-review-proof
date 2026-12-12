# Panel operation

## Settings

- GPT options are `terra`, `astra`, `sol` and `luna`. Claude options are `opus`, `fable`, `sonnet` and `haiku`. Use the exact models resolved by the helper. Unspecified effort is xhigh for Astra and Claude, max for other GPTs. Options are low, medium, high, xhigh and max. Add `:fast` only to chosen GPT reviewers. Every rerun and retry keeps it, so never add `--standard-tier` on your own.
- Run GPT reviewers with one CLI. Without a runner option the helper prefers Freehand with the existing ChatGPT sign-in and otherwise chooses Codex. It must never use a new sign-in automatically or substitute an API key. Announce any sign-in check first and tell the owner whether it worked. Honor any prior refusal of Freehand project trust. Forward all “Tell the owner” messages. Codex uses a read-only sandbox with apps, plugins and delegation off. Freehand relies on reviewer instructions for read-only behavior. Never edit either CLI's settings yourself.
- `spare:2` through `spare:6` add room for evidence and an extra docs check. GPT reviewers stop after 10 minutes of silence or 60 minutes total.

## Picker

With `show_widget`, call `read_me` with modules `["interactive"]` once, then run `mmr picker`. Send everything after `Widget code:` unchanged as `widget_code` with title `multimodel_review_proof_options`. End the turn and wait. When the button sends “Start the review with <options>.”, parse only the option tokens and run `mmr options "<options>"` for this skill. If loading failed use `mmr picker --offline`.

In a terminal use AskUserQuestion to choose reviewers (multi-select Terra, Astra, Opus, Fable or type others), GPT fast mode (none by default), effort (defaults, high, medium, or custom), and spare rounds. Convert to typed options, ignore fast choices for unselected reviewers, and check with `mmr options`. When Freehand is available offer Freehand (full access) and Codex (read-only). If the user changes runner, include their runner token and check options again.

## Reviewing with exclusions

With `--leave-out`, the helper creates one local detached copy at `<run>/review-source`. It shares Git objects and has its own files and index. It mirrors local tags when preparing a round. Excluding either end of a staged Git rename excludes the pair. Confirm the printed exclusion list before launching reviewers. Keep using the original checkout for all `mmr` commands, including after resuming.

If `status` requests `mmr resume-source`, wait for active reviewers and run it before continuing. It preserves existing answers and sets aside old proof. Check earlier claims against the isolated copy. Repeat any needed failures and guards there before `prove`. Record limitations for unverifiable earlier reads. If the original branch moved or either checkout has unfinished edits, preserve them and stop to report the state. Never restart paid passes just to migrate a run.

1. Use the printed isolated path for reviewer reads, the failing run, all fixes, guards and the full suite. Check that the failure occurs there. Reject a failure seen only in the owner's checkout. If required dependencies are unavailable, report a complete trace when possible and record any inspection gap. Never copy excluded overrides to make a test fail.
2. Write the round ledger as usual. For accepted cases run `mmr prove --source "<isolated path>"` before product edits. Declare new or edited tests in that copy with `--test-file`. Leave the isolated HEAD unchanged.
3. After the fix and guard pass, append `After: pass` and `Recheck:` with actual results and run `mmr verify`. Stage only the intended paths in the isolated copy. Review its staged diff and run `mmr patch`. Inspect `verified.patch` and run the printed `transfer` command once, adding `--trailer "<line>"` for any required attribution. This checks the candidate tree in a temporary index, applies it at the original repository root, checks the staged and working paths and makes one path-only WIP commit. Never use a saved Git command from an older run. Stop on any disagreement or hook error.
4. Use `mmr close --tests "<commands>"` normally. It compares the committed tree with the verified staged tree and advances the isolated checkout for subsequent checks. If there is no accepted fix, leave both checkouts unchanged and skip the transfer. For a resumed round inspect `proof.json`, `transfer.json` if present, both indexes and original HEAD before acting. Never apply a patch twice.

## Case links

Compare the supported action, failure and cause with the current cases printed by `barrier`. Use the latest ID even if the file moved. Only one row per current case in a round. Merge reviewer names. For another trigger on the same line, give `Distinct: <different action or result>`. Never use this to relabel a failed fix.

| Situation | What to record in the note |
| --- | --- |
| A reviewer repeats a pending issue | Keep the original issue open once. If the reply adds material evidence, write the complete updated case with `Updates: R1-6` and its existing status. Otherwise account for the repeat using a dash-severity row referring to that ID. |
| A prior pending issue now has a safe, reproduced fix | Use `accepted` and `Resolves: R1-6`. Only this field permits multiple comma-separated IDs. Reproduce and recheck every linked case. |
| The fix is incomplete or breaks the same behavior | Use `accepted` and `Corrects: R1-1` once. Run the earlier reproduction, its guards and the new failure. Carry the results forward. Stop if they conflict again. |
| A verified rollback is the only safe option | Reproduce the new regression, then use `accepted` with `Withdraws: R1-4 Reason: <why the original is blocked>` before editing. Reverse only your own affected change. Verify the regression is gone, recheck the original problem, retain the test and report the remaining limit. This records a rollback and blocks the original automatically. Never add a second blocked row for it. |
| The same accepted case is failing again and no safe edit is possible | Use `blocked` with `Updates: R2-1`, the new reproduction and the conflict under `Reason:`. This removes the earlier success from current results. For a different issue with no run, record a separate trace. |

Use exactly one relationship per row. A rejection cannot retire a case. A rollback or recurring conflict ends edits to that case for the run. Keep the skipped or failed tests visible. Never claim they passed or silently weaken a test. Report each unresolved outcome once and use the append-only audit for the sequence of attempts.

## Recovery

Retry only missing or failed passes at the same commit, on the same speed tier as before. Never rerun a readable review for its format.

- Missing, `crash`, empty or `malformed` gets one rerun. `limit` does not spend the rerun. Tell the owner the reset time if supplied. Ask whether to wait or stop. Never retry before the reset or without direction if no time was supplied.
- For `garbled`, the helper retries a garbled GPT pass twice by itself. For Claude use a fresh Agent and record the result each time, up to two retries. After the third garbled answer start nothing more. A second crash, third usage limit, timeout or stall also needs a decision.
- Offer three choices with buttons. On an explicit choice use `mmr drop --reviewer <name> --reason "<reason>"`, `mmr replace --reviewer <name> --with <new-spec> --reason "<reason>"`, or `mmr stop --reason "<reason>"`. Start only missing replacement passes. An additional garbled retry needs explicit direction and `--after-garbled` on `gpt` or `claude-result`.
- Exit 4 for a failed Freehand start means pause and explain. Offer retry after the owner restores their existing sign-in, an explicit switch with `mmr runner codex --reason "<reason>"`, or stop. No automatic switch. Never use Keychain.
- Barrier exit 7 means the checkout changed. Touch nothing. Show what changed and ask whether to wait for restoration or stop. Use `mmr barrier --allow-changes` only if the owner confirms their own unrelated changes. Never treat a changed target as the original proof snapshot.
- Run the barrier again after recovery. On stop, go to Done.

## History changes

If a merge brings in new work, ask before `mmr next --phase <phase> --allow-merges`. For a reset, rebase or squash use `--allow-rewrite` only after the owner confirms the rewritten range is the same work. Otherwise stop the current run, report, and start with `mmr init --new` for a new range only when requested.

## Summary

Run `mmr summary`. Default winner is the reviewer with the most unique accepted P0/P1 cases. If you override it, explain why and use `--winner <name>`. The ranking never decides whether a finding qualifies. In a widget session read the interactive module if needed, then pass the code after `Widget code:` unchanged with title `multimodel_review_proof_summary`. Retry with `mmr summary --offline` if the widget fails. In a terminal reproduce the exact table from `mmr report`. Name the winner in one line. Keep raw counts separate from confirmed regressions.
