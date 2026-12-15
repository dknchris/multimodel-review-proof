#!/usr/bin/env python3
"""Proof v4. Small offline models of observed failures plus real Git lifecycle checks."""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

import test_review_safety as fixture
from test_mmr import PREFLIGHT

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import proof_gate as gate


def example(key, effects, trigger, outcome, failure, guards, mode="state"):
    intent = f"Outcome {key} {effects} | {trigger} => {outcome}"
    evidence = dict(guard=f"{key} passed all controls", actual=failure, expected=outcome,
                    proof=f"run primary observed {failure}",
                    risk=f"{mode} {effects}" + "".join(
                        f" | {role} {test} => {want}" for role, test, want in guards))
    form = gate.form_v4(evidence, intent, {}, False)[-1]
    form["constraint"] = trigger
    form["vary"] = {test: "vary " + test for _, test, _ in guards}
    form["before"] = [["repro", "primary", failure]] + [[test, test, want] for _, test, want in guards]
    return evidence, form, intent


def prove(trial, old=None):
    evidence, form, intent = trial
    return gate.inspect_v4(evidence, form, intent, old or {}, False, False, {"base"})


def after(trial, outcome, **observations):
    evidence, source, intent = trial
    form = copy.deepcopy(source)
    form["cleanup"] = "only temporary fixtures present"
    form["after"] = [[key, test, observations.get(key, before)] for key, test, before in form["before"]]
    form["after"][0][2] = outcome
    return gate.inspect_v4(evidence, form, intent, {}, True, False, {"base"})


class RegressionTests(unittest.TestCase):
    def schedule(self):
        return example("skip", "order", "denied access", "error posted", "no notification",
                       [("control", "mixed", "partial run"), ("recovery", "grant", "tasks queued"),
                        ("conflict", "disconnected", "cloud offline")])

    def test_schedule_requires_both_reasons_and_preserves_priority(self):
        # Moving the permission check before the cloud check fixes one notification.
        # It changes the saved reason for disconnected cloud-only schedules.
        def run(early, disconnected):
            if early:
                return "access denied"
            return "cloud offline" if disconnected else "access denied"

        trial = self.schedule()
        evidence, form, intent = trial
        for risk in ("simple pure | control grant => tasks queued",
                     "state order | control mixed => partial run | recovery grant => tasks queued"):
            with self.assertRaises(ValueError):
                gate.form_v4(dict(evidence, risk=risk, reason="local calculation"), intent, {}, False)
        before = prove(trial)
        with self.assertRaisesRegex(ValueError, "disconnected missed"):
            after(trial, "error posted", disconnected=run(True, True))
        self.assertEqual(before, after(trial, "error posted", disconnected=run(False, True)))

    def test_failure_reporting_when_no_strategy_can_delete(self):
        trial = example("remove", "fallback", "shell unavailable", "removed", "retained",
                        [("control", "file", "file removed"), ("recovery", "retry", "removed on retry"),
                         ("exhausted", "denied", "exception with retained file")])
        ev, _, intent = trial
        with self.assertRaisesRegex(ValueError, "exhausted"):
            gate.form_v4(dict(ev, risk=ev["risk"].split(" | exhausted")[0]), intent, {}, False)
        before = prove(trial)
        with self.assertRaisesRegex(ValueError, "denied missed"):
            after(trial, "removed", denied="retained without exception")
        self.assertEqual(before, after(trial, "removed", denied="exception with retained file"))
        # A correction can itself be the double failure. That case cannot
        # simultaneously be a control that already passed before editing.
        ev["risk"] = ev["risk"].split(" | exhausted")[0] + " | exhausted repro"
        gate.form_v4(ev, intent, {}, False)

    def test_rotation_cannot_accept_unnamed_warning(self):
        trial = example("cache", "lifecycle", "failed delete during rotation", "dialog names files", "no warning",
                        [("control", "upright", "dialog names files"), ("recovery", "rotated", "no warning on success")])
        ev, form, intent = trial
        with self.assertRaisesRegex(ValueError, "complete frozen outcome"):
            gate.form_v4(dict(ev, expected="warning shown"), intent, {}, False)
        with self.assertRaisesRegex(ValueError, "repro missed"):
            after(trial, "toast without names")
        self.assertEqual(prove(trial), after(trial, "dialog names files"))
        form["promise"] = "dialog names files"
        with self.assertRaisesRegex(ValueError, "in full"):
            prove(trial)

    def test_scan_then_write_both_orders(self):
        # This is a synthetic exposure check using our own marker in a temporary
        # folder. It is not evidence of data loss in the original application.
        trial = example("sync", "concurrent", "shell blocked", "stale entry removed", "entry remains",
                        [("control", "unchanged", "kept"), ("recovery", "rerun", "up to date"),
                         ("competing", "during", "marker present"), ("reverse", "later", "marker present")],
                        "concurrent")

        def restore(recursive, write_first):
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "extra"
                path.mkdir()
                snapshot = list(path.iterdir())
                marker = path / "late"
                if write_first:
                    marker.touch()
                for item in (list(path.iterdir()) if recursive else snapshot):
                    item.unlink()
                if not write_first:
                    marker.touch()
                return "marker present" if marker.exists() else "marker missing"

        with self.assertRaisesRegex(ValueError, "during missed"):
            after(trial, "stale entry removed", during=restore(True, True), later=restore(True, False))
        self.assertEqual(prove(trial), after(trial, "stale entry removed",
                                            during=restore(False, True), later=restore(False, False)))
        ev, _, intent = trial
        with self.assertRaisesRegex(ValueError, "reverse"):
            gate.form_v4(dict(ev, risk=ev["risk"].split(" | reverse")[0]), intent, {}, False)

    def test_failure_state_and_simple_classification(self):
        ev, _, intent = self.schedule()
        minimal = dict(ev, risk="simple pure | control single => one")
        with self.assertRaisesRegex(ValueError, "Reason"):
            gate.form_v4(minimal, "Plain text", {}, False)
        for effect in sorted(gate.EFFECTS - {"pure"}):
            unsafe = dict(minimal, risk=minimal["risk"].replace("pure", effect), reason="only one line")
            with self.subTest(effect=effect), self.assertRaises(ValueError):
                gate.form_v4(unsafe, "Plain text", {}, False)
        risk = "state failure | control idle => quiet | recovery retry => success"
        with self.assertRaisesRegex(ValueError, "opposite"):
            gate.form_v4(dict(ev, risk=risk), "Plain text", {}, False)
        gate.form_v4(dict(ev, risk=risk + " | opposite denied => error"), "Plain text", {}, False)

    def test_new_key_needs_independent_baseline_and_prior_effects_survive(self):
        ev, _, intent = self.schedule()
        with self.assertRaisesRegex(ValueError, "include the effects"):
            gate.form_v4(ev, intent, {"effects": ["fallback"]}, False)
        other = dict(ev, guard="other passed guards")
        form = gate.form_v4(other, intent, {}, False)[-1]
        self.assertIn("baseline", form)
        trial = self.schedule()
        form.update(trial[1])
        form["baseline"] = ["base", "primary", "error posted", "schedule.py:3 records error"]
        prove((other, form, intent))
        for i, bad in enumerate(["other", "different", "only logged", "unknown"]):
            record = copy.deepcopy(form)
            record["baseline"][i] = bad
            with self.assertRaises(ValueError):
                prove((other, record, intent))

    def test_disposable_job_outcome_must_match_declared_isolation(self):
        for note in ("stopped after enqueue", "isolated | temporary output", "disabled | unknown"):
            with self.assertRaisesRegex(ValueError, "destinations"):
                gate.disposable_cleanup(note, "disabled")
        gate.disposable_cleanup("disabled | dispatch intercepted before enqueue and queue empty", "disabled")
        gate.disposable_cleanup("isolated | jobs drained and disposable directory cleared", "isolated")

    def test_prior_test_cannot_have_two_different_expected_outcomes(self):
        trial = self.schedule()
        old = {"tests": {"prior/r1/repro": ["primary", "no notification"]}}
        trial[1]["before"].append(["prior/r1/repro", "primary", "no notification"])
        with self.assertRaisesRegex(ValueError, "conflicting values"):
            prove(trial, old)

    def test_no_missing_constraints_or_phantom_cleanup(self):
        for key, bad in (("constraint", ""), ("vary", {}), ("cleanup", "already cleaned")):
            trial = self.schedule()
            trial[1][key] = bad
            with self.assertRaises(ValueError):
                prove(trial)
        with self.assertRaises(ValueError):
            gate.outcomes("Outcome bad fake | trigger => value")


class ReviewFlow(unittest.TestCase):
    setUp = fixture.ReviewSafety.setUp
    call = fixture.ReviewSafety.call
    git = fixture.ReviewSafety.git
    put = fixture.ReviewSafety.put
    commit = fixture.ReviewSafety.commit
    mmr = fixture.ReviewSafety.mmr
    state = fixture.ReviewSafety.state
    next = fixture.ReviewSafety.next
    reply = fixture.ReviewSafety.reply
    row = fixture.ReviewSafety.row

    def begin(self):
        self.put("labels.py", fixture.BAD)
        self.intent.write_text("Outcome labels pure | select two labels => a, b")
        fixture.ReviewSafety.start(self, legacy=False)
        self.reply("[P1] labels.py:2 final label missing")

    def test_unchanged_requires_same_configuration_result_and_citations(self):
        self.begin()
        good = ("Unchanged | CLI without network | read access | one label | one printed | one printed | "
                "labels.py:2 single label | labels.py:2 single label")
        for bad in ["Every device with a working shell already does this",
                    "Pre-existing: other devices already do this",
                    good.replace("one printed", "lost label", 1), good.replace("labels.py:2", "gone.py:9", 1),
                    good.replace("read access", "unknown"), good.replace("labels.py:2", "labels.py:50")]:
            self.row(bad, "rejected")
            self.mmr("close", fails=True)
        self.row(good, "rejected")
        self.mmr("close")

    def test_preflight_and_cleanup_are_bound_to_the_review(self):
        self.begin()
        note = ("Path: labels.py:1 select two Change: labels.py:2 truncates "
                "Expected: a, b Actual: a Proof: run two observed a "
                "Risk: simple pure | control single => a Reason: local formatting Guard: labels passed single")
        self.row(note)
        self.assertIn("preflight", self.mmr("plan", fails=True))
        self.mmr(*PREFLIGHT[:6], "shared", *PREFLIGHT[7:], fails=True)
        self.mmr(*PREFLIGHT[:-1], "unknown", fails=True)
        self.mmr(*PREFLIGHT)
        self.mmr("plan")
        path = self.rd / "checks.json"
        data = json.loads(path.read_text())
        case = data["labels"]
        case.update(constraint="same CLI", vary={"single": "input length"},
                    before=[["repro", "two", "a"], ["single", "single", "a"]])
        path.write_text(json.dumps(data))
        self.mmr("prove")
        self.mmr(*PREFLIGHT, fails=True)
        self.put("labels.py", fixture.GOOD)
        self.row(note + " After: pass both Recheck: labels passed single")
        case["after"] = [["repro", "two", "a, b"], ["single", "single", "a"]]
        path.write_text(json.dumps(data))
        self.assertIn("cleanup", self.mmr("verify", fails=True))
        case["cleanup"] = "temporary directory checked"
        path.write_text(json.dumps(data))
        self.mmr("verify")
        isolation = self.rd / "isolation.json"
        plan = json.loads(isolation.read_text())
        isolation.write_text(json.dumps(dict(plan, target="another directory")))
        self.assertIn("changed pre-fix", self.mmr("verify", fails=True))
        isolation.write_text(json.dumps(plan))
        self.mmr("verify")
        self.commit("test successful correction")
        self.mmr("close", "--tests", "python3 labels.py a b")
        self.assertIn("Checked outcomes", self.mmr("report"))


if __name__ == "__main__":
    unittest.main()
