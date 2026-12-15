#!/usr/bin/env python3
"""Replay observed failure patterns with synthetic results, then exercise real Git and CLI runs."""
import copy
import json
import sys
import unittest
from pathlib import Path

import test_review_safety as fixture
from test_mmr import HEADER, PREFLIGHT

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import proof_gate as gate


# The bad edit made the primary reproduction pass in every one of these cases.
# Values are normalized observations, not app data or full device logs.
REGRESSIONS = [
    ("rebuild", "ordinary-damage", "damage refused", "repair succeeded"),
    ("search", "same-account-blank-query", "search finds app", "empty list"),
    ("config", "hidden-cloud-only", "cloud source", "no apps"),
    ("config", "overlap-device-first", "device source", "cloud source"),
    ("config", "mixed-config", "all selected", "silent partial"),
    ("keys", "language-changed-while-stopped", "startup completed", "startup ANR"),
    ("schedule", "selected-only", "retry offered", "no retry"),
    ("schedule", "permission-revoked", "history preserved", "history cleared"),
    ("restore", "no-shell-mkdir-fails", "handled failure", "process died"),
    ("cleanup", "two-rotations", "restart once", "same process"),
    ("archive", "shortened-after-write", "size 20 written 6434", "size 20 written 20"),
    ("library", "check-during-metadata", "damage excluded", "protected"),
    ("library", "reopen-after-damage", "damaged", "verified"),
    ("library", "remote-rebuild-reopen", "phone available", "phone missing"),
    ("library", "slow-read-request", "page notified", "notification lost"),
    ("library", "reinsert-after-remote-rebuild", "metadata rechecked", "damage retained"),
    ("library", "reinsert-after-damage", "damage retained", "reported sound"),
]


class Contracts(unittest.TestCase):
    def sample(self, name="restore", trigger="hidden-cloud-only", want="cloud selected"):
        f = dict(guard=name+" passed control", actual="wrong source", expected="right source",
                 proof="run original observed wrong source",
                 risk=f"state | control {trigger} => {want} | recovery grant-again => device available")
        data = {"promise": "Keep backups available",
                "before": [["repro", "original", "wrong source"], [trigger, "run "+trigger, want],
                           ["grant-again", "run grant-again", "device available"]]}
        data["after"] = copy.deepcopy(data["before"])
        data["after"][0][2] = f["expected"]
        return f, data

    def validate(self, f, data, closing=True):
        return gate.inspect_case(f, data, "Keep backups available", {}, closing)

    def test_observed_regressions(self):
        for name, trigger, expected, broken in REGRESSIONS:
            with self.subTest(name=name, trigger=trigger):
                f, data = self.sample(name, trigger, expected)
                self.validate(f, data)
                data["after"][1][-1] = broken
                with self.assertRaisesRegex(ValueError, "missed its promised outcome"):
                    self.validate(f, data)

    def test_predicted_risk_cannot_be_checked_with_a_different_path(self):
        for index, value in ((0, "visible"), (1, "run visible-cloud-only"), (2, "nothing selected")):
            f, data = self.sample()
            data["before"][1][index] = value
            data["after"][1][index] = value
            with self.assertRaises(ValueError):
                self.validate(f, data)
        for field in ("before", "after"):
            for mutation in ("drop", "repeat", "switch", "placeholder"):
                f, data = self.sample()
                rows = data[field]
                if mutation == "drop":
                    rows.pop()
                if mutation == "repeat":
                    rows.append(rows[-1])
                if mutation == "switch":
                    rows[0][1] = "unrelated"
                if mutation == "placeholder":
                    rows[1][2] = "passed"
                with self.assertRaises(ValueError):
                    self.validate(f, data)

    def test_promise_setup_and_timing(self):
        f, data = self.sample()
        for key, bad in (("promise", "Hide the feature"), ("before", [["repro", "original", "setup error"], *data["before"][1:]])):
            with self.assertRaises(ValueError):
                self.validate(f, {**data, key: bad})
        with self.assertRaises(ValueError):
            self.validate(f, data, False)
        with self.assertRaises(ValueError):
            self.validate(dict(f, risk=f["risk"].split(" | recovery")[0]), data)
        f["risk"] = f["risk"].replace("state", "concurrent")
        for role, scenario in [("competing", "read-during-check"), ("reverse", "check-during-read")]:
            with self.assertRaises(ValueError):
                self.validate(f, data)
            f["risk"] += f" | {role} {scenario} => damaged"
            for field in ("before", "after"):
                data[field].append([scenario, "run "+scenario, "damaged"])
        self.validate(f, data)
        data["after"][-1][-1] = "protected"
        with self.assertRaises(ValueError):
            self.validate(f, data)


class Lifecycle(unittest.TestCase):
    # Reuse only the Git sandbox and fake Claude replies. Always initialize a fresh run.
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
    docs = fixture.ReviewSafety.docs

    def begin(self, *args):
        self.intent.write_text("Display up to ten labels. Keep single selections working.\n"
                               "Outcome labels pure | two labels => a, b\n"
                               "Outcome labels pure | three labels => a, b, c")
        fixture.ReviewSafety.start(self, *args, legacy=False)
        self.assertEqual(self.state()["proof_version"], 4)
        self.reply("[P1] labels.py:2 selection is truncated")

    def show(self, args):
        return self.call(sys.executable, "labels.py", *args.split(), cwd=self.source if self.state()["left_out"] else None)

    def plan(self, n, *flags, suffix=""):
        self.mmr(*PREFLIGHT)
        inputs = " ".join("abc"[:n])
        self.cmd = "python3 labels.py " + inputs
        self.note = (f"Path: labels.py:1 select {inputs} Change: labels.py:2 output truncated "
                     f"Expected: {inputs.replace(' ', ', ')} Actual: {self.show(inputs)} "
                     f"Proof: run {self.cmd} observed {self.show(inputs)} "
                     "Reason: pure CLI formatting Risk: simple pure | control single selection => a Guard: labels passed prints a" + suffix)
        self.row(self.note)
        self.mmr("plan")
        self.path = self.rd / "checks.json"
        self.form = json.loads(self.path.read_text())
        case = self.form["labels"]
        case["constraint"] = "same invocation"
        case["vary"]["single selection"] = "one input"
        case["before"][0][1] = self.cmd
        case["before"][1][1] = "single python3 labels.py a"
        self.measure("before")
        self.mmr("prove", *flags)

    def measure(self, when):
        case = self.form["labels"]
        if when == "after":
            case["cleanup"] = "checked temporary files only"
        case[when] = [[name, cmd, self.show(cmd.split("labels.py ")[1])] for name, cmd, _ in case["before"]]
        self.path.write_text(json.dumps(self.form))

    def fix(self, n, suffix="", excluded=False):
        self.plan(n, *(["--source", str(self.source)] if excluded else []), suffix=suffix)
        good = fixture.GOOD.replace("defaults.limit", str(n))
        self.put("labels.py", good, self.source if excluded else None)
        self.measure("after")
        self.row(self.note + " After: pass labels displayed Recheck: labels passed prints a")
        self.mmr("verify")
        if excluded:
            self.git("add", "labels.py", cwd=self.source)
            fixture.ReviewSafety.transfer(self, self.mmr("patch"))
        else:
            self.commit("WIP multimodel-review-proof round 1")
        self.mmr("close", "--tests", self.cmd + " && python3 labels.py a")

    def test_mismatch_before_commit_and_at_close(self):
        self.put("labels.py", fixture.BAD)
        self.begin()
        self.plan(2)
        self.row(self.note + " After: pass two labels Recheck: labels passed prints a")
        # A shortcut produces the right answer for two but breaks the single-label workflow.
        self.put("labels.py", "import sys\nprint('a, b')\n")
        self.measure("after")
        self.assertIn("missed", self.mmr("verify", fails=True))
        self.put("labels.py", fixture.GOOD)
        self.measure("after")
        self.mmr("verify")
        self.commit("fix")
        bad = copy.deepcopy(self.form)
        bad["labels"]["after"][1][-1] = "a, b"
        self.path.write_text(json.dumps(bad))
        self.mmr("close", "--tests", self.cmd, fails=True)
        for stage in ("before", "after"):
            bad["labels"][stage][1] = ["single selection", "single alternative", "a"]
        self.path.write_text(json.dumps(bad))
        self.assertIn("changed pre-fix", self.mmr("close", "--tests", self.cmd, fails=True))
        self.path.write_text(json.dumps(self.form))
        self.mmr("close", "--tests", self.cmd)

    def test_exclusions_use_the_same_gate(self):
        self.put("labels.py", fixture.BAD)
        self.commit("truncate")
        self.put("README.md", "personal edits")
        self.begin("--leave-out", "README.md")
        self.fix(2, excluded=True)
        self.assertEqual((self.repo / "README.md").read_text(), "personal edits")

    def test_follow_ups_keep_budget_across_branch_rename_and_restart(self):
        self.put("labels.py", fixture.BAD)
        self.begin()
        self.fix(2)
        first = self.run_dir
        self.git("branch", "-m", "renamed")
        self.begin("--new", "--follow-up", str(first))
        self.assertIn("labels", self.state()["prior_cases"])
        self.fix(3)
        self.assertEqual(len(self.form["labels"]["before"]), 4)
        self.assertIn("| 1 | 1 | 1 | 0 |", self.mmr("report"))
        self.begin("--new")
        self.assertTrue(self.state()["prior_cases"]["labels"]["corrected"])
        self.row(self.note)
        self.assertIn("spent", self.mmr("plan", fails=True))
        # A late standalone block cannot use Updates because its parent belongs to
        # a different review. Carry it into the next run even if both reviewers are quiet.
        self.row("Behavior: labels " + self.note.split(" Reason:")[0] + " Reason: spent in prior review", "blocked")
        self.assertIn("not clean", self.mmr("close"))
        self.assertIn("labels", (self.run_dir / "findings.tsv").read_text().splitlines()[-1].split("\t"))
        fixture.ReviewSafety.start(self, "--new", legacy=False)
        self.reply()
        self.assertIn("blocked", self.mmr("close"))
        self.docs()
        self.assertIn("unverified earlier conflict", self.mmr("report"))
        old = self.state()["prior_cases"]["labels"]
        self.assertTrue(old["locked"])
        self.assertTrue(old["corrected"])
        self.assertEqual(len(old["tests"]), 4)
        form = self.run_dir / "follow-up.json"
        record = {"commit": self.git("rev-parse", "HEAD"), "status": "verified",
                  "evidence": "Rechecked all labels and confirmed history", "checks": old["tests"]}
        for key, bad in (("commit", "wrong"), ("checks", {}), ("evidence", "passed")):
            form.write_text(json.dumps({"labels": {**record, key: bad}}))
            self.assertIn("unverified earlier conflict", self.mmr("report"))
        form.write_text(json.dumps({"labels": record}))
        self.assertIn("verified separately", self.mmr("report"))

    def test_in_run_loop_and_reopened_conflict(self):
        self.put("labels.py", fixture.BAD)
        self.begin()
        self.fix(2)
        self.next()
        self.reply("[P1] labels.py:2 third label")
        self.fix(3, " Corrects: R1-1")
        self.next()
        self.reply("[P1] labels.py:2 fourth label")
        self.row(self.note.replace("Corrects: R1-1", "Corrects: R2-1"))
        self.mmr("prove", fails=True)
        self.row(self.note.split(" Reason:")[0] + " Updates: R2-1 Reason: repeated failure", "blocked")
        self.mmr("close")
        self.begin("--new")
        self.assertTrue(self.state()["prior_cases"]["labels"]["locked"])
        self.row(self.note.split(" Corrects:")[0])
        self.assertIn("blocked", self.mmr("plan", fails=True))
        self.assertIn("unverified", self.mmr("report"))
        self.assertIn("prior/", (self.rd / "prompt.md").read_text())


if __name__ == "__main__":
    unittest.main()
