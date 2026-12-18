#!/usr/bin/env python3
"""Regression tests with local Git repositories, real CLI fixtures and supplied reviewer replies."""
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest

from test_mmr import FAKE, GIT_ID, HEADER, MMR, load_module, mmr_tsv

CLEAN = "NO BLOCKING ISSUES."
GOOD = "import sys, defaults\nprint(', '.join(sys.argv[1:defaults.limit+1]))\n"
BAD = GOOD.replace("defaults.limit+1", "2")
CASE = ("Path: labels.py:1 user selects two labels Change: labels.py:2 bound truncates selection "
        "Expected: a, b per CLI guide Actual: a ")
BEFORE = ("Proof: run python3 labels.py a b observed only a Risk: changing bounds can drop a single label "
          "Guard: single label passed prints a")
AFTER = " After: pass both labels Recheck: single label passed prints a"
TESTS = "python3 labels.py a b && python3 labels.py a"


class ReviewSafety(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="review-test-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = self.root / "original"
        self.repo.mkdir()
        self.intent = self.root / "intent.md"
        self.intent.write_text("Display up to ten labels. Keep single selections working.")
        self.env = {**GIT_ID, "PATH": os.environ["PATH"], "HOME": str(self.root), "TMPDIR": str(self.root),
                    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0",
                    "PYTHONDONTWRITEBYTECODE": "1", "MMRP_RUNS_HOME": str(self.root / "runs"),
                    "MMR_CODEX_BIN": str(self.root / "codex"), "FAKE_MODE_FILE": str(self.root / "mode")}
        (self.root / "mode").write_text("clean")
        self.git("init", "-q", "-b", "main")
        self.put("labels.py", GOOD)
        self.put("defaults.py", "limit=10\n")
        self.put("README.md", "Launch ./viewer to see OK.\n")
        self.put("viewer", "#!/bin/sh\necho OK\n")
        (self.repo / "viewer").chmod(0o755)
        self.commit("base")
        self.git("switch", "-qc", "feature")

    def call(self, *args, cwd=None, fails=False):
        r = subprocess.run(args, cwd=cwd or self.repo, env=self.env, capture_output=True, text=True, timeout=45)
        self.assertEqual(r.returncode != 0, fails, (args, r.stdout, r.stderr))
        self.assertNotIn("Traceback", r.stderr)
        return (r.stdout + r.stderr).strip()

    def git(self, *args, **kw):
        return self.call("git", *args, **kw)

    def mmr(self, *args, **kw):
        return self.call(sys.executable, MMR, "--repo", str(self.repo), *args, **kw)

    def put(self, name, data, cwd=None):
        ((cwd or self.repo) / name).write_text(data)

    def commit(self, msg):
        self.git("add", "-A")
        self.git("commit", "-qm", msg)

    def start(self, *extra, spec="opus sonnet", legacy=True):
        info = self.mmr("init", "--base", "main", "--intent-file", str(self.intent), "--spec", spec, *extra)
        self.run_dir = Path(info.split("Run: ")[1].splitlines()[0])
        self.source = self.run_dir / "review-source"
        # These fixtures exercise in-flight v2 ledgers, including their original
        # prove/verify and transfer formats. test_contracts starts fresh runs.
        if legacy:
            state = self.state()
            state["proof_version"] = 2
            (self.run_dir / "run.json").write_text(json.dumps(state))
        self.next()

    def next(self, phase="code", *extra):
        self.mmr("next", "--phase", phase, *extra)
        n = self.state()["rounds"]
        self.rd = self.run_dir / "rounds" / f"{n:02d}"

    def state(self):
        return json.loads((self.run_dir / "run.json").read_text())

    def reply(self, first=CLEAN, second=CLEAN):
        for name, reply in [("opus", first), ("sonnet", second)]:
            self.put(name + ".answer.md", reply, self.rd)
            self.mmr("claude-result", "--reviewer", name, "--seconds", "1")
        return self.mmr("barrier")

    def row(self, note, status="accepted", loc="labels.py:2", sev="P1"):
        self.put("triage.tsv", HEADER + f"opus\t{sev}\t{loc}\t{status}\tMissing output\t{note}\n", self.rd)

    def docs(self):
        self.put("cleanup.md", "Checks passed.", self.run_dir)
        self.next("docs")
        self.reply()
        self.mmr("close")
        self.next("final")
        if self.state()["open_round"]:
            self.reply()
            self.mmr("close")

    def transfer(self, printed, cwd=None, fails=False, extra=()):
        # Exercise exactly the helper command offered to the fixer, including its absolute repo.
        args = shlex.split(printed.splitlines()[-1])
        self.assertEqual(Path(args[0]).resolve(), Path(sys.executable).resolve())
        self.assertEqual(Path(args[1]).resolve(), Path(MMR).resolve())
        self.assertEqual(args[2:5], ["--repo", str(self.repo.resolve()), "transfer"])
        return self.call(*args, *extra, cwd=cwd, fails=fails)

    def test_isolated_reproduction_and_transfer(self):
        self.put("labels.py", BAD)
        self.put("defaults.py", "limit=1\n")
        self.git("add", "defaults.py")
        self.start("--leave-out", "defaults.py")
        self.reply("[P1] labels.py:2 CLI loses the second label")
        self.row(CASE + BEFORE)
        self.assertIn(str(self.source), (self.rd / "prompt.md").read_text())
        self.assertIn("--source", self.mmr("prove", fails=True))
        self.mmr("prove", "--source", str(self.repo), fails=True)
        self.assertFalse((self.rd / "proof.json").exists())
        self.assertEqual(self.call(sys.executable, "labels.py", "a", "b", cwd=self.source), "a")
        self.assertEqual(self.call(sys.executable, "labels.py", "a", cwd=self.source), "a")
        self.put("defaults.py", "limit=0\n", self.source)
        self.mmr("prove", "--source", str(self.source), "--test-file", "defaults.py", fails=True)
        self.put("defaults.py", "limit=10\n", self.source)
        self.put("test_labels.py", "# regression fixture\n", self.source)
        self.mmr("prove", "--source", str(self.source), "--test-file", "test_labels.py")
        self.put("labels.py", GOOD, self.source)
        self.assertEqual(self.call(sys.executable, "labels.py", "a", "b", cwd=self.source), "a, b")
        self.assertEqual(self.call(sys.executable, "labels.py", "a", cwd=self.source), "a")
        self.row(CASE + BEFORE + AFTER)
        self.mmr("patch", fails=True)  # Unstaged edits would escape the patch.
        self.git("add", "labels.py", "test_labels.py", cwd=self.source)
        self.put("defaults.py", "limit=5\n", self.source)
        self.git("add", "defaults.py", cwd=self.source)
        self.mmr("patch", fails=True)
        self.put("defaults.py", "limit=10\n", self.source)
        self.git("add", "defaults.py", cwd=self.source)
        printed = self.mmr("patch")
        self.transfer(printed, extra=("--trailer", "Reviewed-by: Fixture"))
        self.assertIn("Reviewed-by: Fixture", self.git("show", "-s", "--format=%B"))
        self.assertEqual(self.git("show", "--format=", "--name-only"), "labels.py\ntest_labels.py")
        self.transfer(printed, fails=True)
        self.put("test_labels.py", "# changed\n", self.source)
        self.git("add", "test_labels.py", cwd=self.source)
        self.assertIn("differs", self.mmr("close", "--tests", TESTS, fails=True))
        self.put("test_labels.py", "# regression fixture\n", self.source)
        self.git("add", "test_labels.py", cwd=self.source)
        self.mmr("close", "--tests", TESTS)
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "defaults.py")
        self.assertEqual(self.git("show", ":defaults.py"), "limit=1")
        self.assertEqual(self.git("show", "HEAD:defaults.py"), "limit=10")
        self.next()
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=self.source), self.git("rev-parse", "HEAD"))
        self.assertEqual(self.call(sys.executable, "labels.py", "a", "b", cwd=self.source), "a, b")
        self.reply()
        self.mmr("close")
        self.docs()
        self.assertIn("staged changes", self.mmr("report"))
        self.mmr("squash-check", fails=True)

    def prepare_isolated_fix(self):
        self.put("labels.py", BAD)
        self.put("README.md", "unrelated\n")
        self.git("add", "README.md")
        self.start("--leave-out", "README.md")
        self.reply("[P1] labels.py:2 Drops one label")
        self.row(CASE + BEFORE)
        self.assertEqual(self.call(sys.executable, "labels.py", "a", "b", cwd=self.source), "a")
        self.mmr("prove", "--source", str(self.source))
        self.put("labels.py", GOOD, self.source)
        self.git("add", "labels.py", cwd=self.source)
        self.row(CASE + BEFORE + AFTER)
        self.assertEqual(self.call(sys.executable, "labels.py", "a", "b", cwd=self.source), "a, b")
        self.assertEqual(self.call(sys.executable, "labels.py", "a", cwd=self.source), "a")

    def test_transfer_rejects_drift_before_mutation(self):
        self.prepare_isolated_fix()
        printed = self.mmr("patch")
        head, index = self.git("rev-parse", "HEAD"), self.git("write-tree")
        patch = self.rd / "verified.patch"
        saved = patch.read_bytes()
        patch.write_bytes(saved.replace(b"defaults.limit+1", b"3"))
        self.transfer(printed, fails=True)
        # Even a freshly exported patch that Git could apply must produce the tested tree.
        record = self.rd / "transfer.json"
        original = json.loads(record.read_text())
        record.write_text(json.dumps(dict(original, sha256=hashlib.sha256(patch.read_bytes()).hexdigest())))
        self.assertIn("projected patch differs", self.transfer(printed, fails=True))
        record.write_text(json.dumps(original))
        patch.write_bytes(saved)
        self.git("switch", "-qc", "other")
        self.transfer(printed, fails=True)
        self.git("switch", "-q", "feature")
        self.put("labels.py", "print('changed after test')\n", self.source)
        self.git("add", "labels.py", cwd=self.source)
        self.transfer(printed, fails=True)
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual(self.git("write-tree"), index)
        self.assertEqual((self.repo / "labels.py").read_text(), BAD)
        self.assertEqual((self.repo / "README.md").read_text(), "unrelated\n")

    def test_transfer_keeps_hooks_and_does_not_retry_a_refused_commit(self):
        self.prepare_isolated_fix()
        printed = self.mmr("patch")
        head = self.git("rev-parse", "HEAD")
        hook = self.repo / ".git" / "hooks" / "pre-commit"
        hook.write_text("#!/bin/sh\necho refused >&2\nexit 1\n")
        hook.chmod(0o755)
        self.assertIn("refused", self.transfer(printed, fails=True))
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual(self.git("show", ":README.md"), "unrelated")
        self.assertEqual((self.repo / "labels.py").read_text(), GOOD)
        index = self.git("write-tree")
        self.transfer(printed, fails=True)
        self.assertEqual((head, index), (self.git("rev-parse", "HEAD"), self.git("write-tree")))

    def test_transfer_from_nested_checkout_preserves_same_named_excluded_file(self):
        sub = self.repo / "example files"
        sub.mkdir()
        self.put("labels.py", "original sample\n", sub)
        self.commit("include example")
        self.put("labels.py", BAD)
        self.put("labels.py", "unrelated work\n", sub)
        path = "example files/labels.py"
        self.git("add", path)
        self.start("--leave-out", path)
        self.reply("[P1] labels.py:2 Drops one label")
        self.row(CASE + BEFORE)
        self.mmr("prove", "--source", str(self.source))
        self.put("labels.py", GOOD, self.source)
        self.git("add", "labels.py", cwd=self.source)
        self.row(CASE + BEFORE + AFTER)
        self.transfer(self.mmr("patch", cwd=sub), cwd=sub)
        self.assertEqual(self.git("show", "--name-only", "--format="), "labels.py")
        self.assertEqual(self.git("diff", "--cached", "--name-only"), path)
        self.assertEqual(self.git("show", ":" + path), "unrelated work")
        self.assertEqual(self.call(sys.executable, "labels.py", "a", "b"), "a, b")
        self.mmr("close", "--tests", TESTS)

    def test_exact_transfer_across_user_git_preferences(self):
        conf = self.root / "preferences"
        conf.write_text("[diff]\n    context = 0\n[apply]\n    whitespace = fix\n")
        self.env["GIT_CONFIG_GLOBAL"] = str(conf)
        good = ('import sys\nif "--preview" in sys.argv:\n    print("Summary")\n'
                'else:\n    print("Full")\n')
        bad = good.replace("Summary", "Full")
        self.put("view.py", good)
        self.commit("preview and full report")
        self.put("view.py", bad)
        self.put("README.md", "owner edits\n")
        self.start("--leave-out", "README.md")
        self.reply("[P1] view.py:3 Full report shown in preview")
        note = ("Path: view.py:2 launch --preview Change: view.py:3 prints full report "
                "Expected: Summary Actual: Full Proof: run python3 view.py --preview observed Full "
                "Risk: default mode could change Guard: python3 view.py passed prints Full")
        self.row(note, loc="view.py:3")
        def pair(cwd):
            return [self.call(sys.executable, "view.py", *opts, cwd=cwd) for opts in (["--preview"], [])]
        self.assertEqual(pair(self.source), ["Full", "Full"])
        self.mmr("prove", "--source", str(self.source))
        self.put("view.py", good, self.source)
        self.put("expected.out", "Summary  \nFull  \n", self.source)
        self.git("add", "view.py", "expected.out", cwd=self.source)
        self.row(note + " After: pass preview Summary Recheck: python3 view.py passed prints Full", loc="view.py:3")
        self.assertEqual(pair(self.source), ["Summary", "Full"])
        self.transfer(self.mmr("patch"))
        self.assertEqual(pair(self.repo), ["Summary", "Full"])
        self.assertEqual((self.repo / "expected.out").read_bytes(), b"Summary  \nFull  \n")
        self.assertEqual(self.git("rev-parse", "HEAD^{tree}"), self.git("write-tree", cwd=self.source))
        self.mmr("close", "--tests", "python3 view.py --preview && python3 view.py")

    def test_excluded_rename_destination_preserves_both_paths(self):
        self.put("labels.py", GOOD + "# receipt\n")
        self.commit("unrelated feature")
        self.git("mv", "defaults.py", "billing defaults.py")
        before = self.git("rev-parse", "HEAD"), self.git("write-tree")
        self.start("--leave-out", "billing defaults.py")
        self.assertEqual(before, (self.git("rev-parse", "HEAD"), self.git("write-tree")))
        self.assertEqual(set(self.state()["left_out"]), {"defaults.py", "billing defaults.py"})
        self.assertEqual(self.call(sys.executable, "labels.py", "a", "b", cwd=self.source), "a, b")
        self.assertNotIn("defaults.py", (self.rd / "diff.patch").read_text().split("@@")[0])

    def test_excluded_rename_source_and_an_included_edit(self):
        self.git("mv", "README.md", "Guide.md")
        self.put("labels.py", BAD)
        self.start("--leave-out", "README.md")
        self.assertEqual(self.git("show", "--name-only", "--format="), "labels.py")
        self.assertIn("R100\tREADME.md\tGuide.md", self.git("diff", "--cached", "--name-status", "-M"))

    def test_review_preserves_tagged_builds(self):
        self.git("tag", "-a", "v2.0", "-m", "release")
        self.put("labels.py", BAD)
        self.put("README.md", "other work\n")
        self.start("--leave-out", "README.md")
        self.assertEqual(self.git("describe", "--tags", "--abbrev=0", cwd=self.source), "v2.0")
        self.assertEqual(self.git("remote", cwd=self.source), "")
        self.reply()
        self.mmr("close")
        self.git("tag", "new-tag")
        self.put("cleanup.md", "Fixture checked", self.run_dir)
        self.next("docs")
        self.assertEqual(self.git("tag", cwd=self.source), self.git("tag"))

    def test_resume_earlier_open_round_preserves_replies_and_invalidates_old_proof(self):
        self.put("labels.py", BAD)
        self.put("README.md", "unrelated\n")
        self.start("--leave-out", "README.md")
        self.reply("[P1] labels.py:2 Drops one label")
        self.row(CASE + BEFORE)
        self.mmr("prove", "--source", str(self.source))
        # Simulate the on-disk state of a round opened before source isolation.
        old = json.loads((self.rd / "round.json").read_text())
        old.pop("source")
        self.put("round.json", json.dumps(old), self.rd)
        self.source.rename(self.root / "prior-copy")
        self.put("prompt.md", "Review this diff.", self.rd)
        answers = {p.name: p.read_bytes() for p in self.rd.glob("*.final.md")}
        self.assertIn("resume-source", self.mmr("status"))
        self.mmr("resume-source")
        self.assertEqual(self.state()["rounds"], 1)
        self.assertEqual(self.state()["open_round"], 1)
        self.assertEqual(answers, {p.name: p.read_bytes() for p in self.rd.glob("*.final.md")})
        self.assertIn(str(self.source), (self.rd / "prompt.md").read_text())
        self.assertFalse((self.rd / "proof.json").exists())
        self.assertTrue(list(self.rd.glob("superseded-*-proof.json")))
        self.assertIn("Earlier review", self.mmr("barrier"))
        self.row(CASE + BEFORE + AFTER)
        self.mmr("patch", fails=True)
        self.row(CASE + BEFORE)
        self.assertEqual(self.call(sys.executable, "labels.py", "a", "b", cwd=self.source), "a")
        self.mmr("prove", "--source", str(self.source))
        self.put("labels.py", GOOD, self.source)
        self.git("add", "labels.py", cwd=self.source)
        self.row(CASE + BEFORE + AFTER)
        self.transfer(self.mmr("patch"))
        self.mmr("close", "--tests", TESTS)
        self.assertIn("Earlier review", self.mmr("report"))

    def test_midround_tag_change_requires_fresh_evidence_without_editing_owner_files(self):
        self.put("labels.py", BAD)
        self.put("README.md", "unrelated\n")
        self.start("--leave-out", "README.md")
        self.reply("[P1] labels.py:2 Drops one label")
        self.row(CASE + BEFORE)
        self.git("tag", "v3")
        self.mmr("prove", "--source", str(self.source), fails=True)
        self.put("labels.py", "work in progress\n")
        self.mmr("resume-source", fails=True)
        self.assertEqual((self.repo / "labels.py").read_text(), "work in progress\n")
        self.put("labels.py", BAD)
        self.mmr("resume-source")
        self.assertEqual(self.git("describe", "--tags", "--exact-match", cwd=self.source), "v3")
        self.mmr("prove", "--source", str(self.source))

    def test_lost_copy_is_recoverable_without_repeating_reviewers(self):
        self.put("labels.py", BAD)
        self.put("README.md", "other work\n")
        self.start("--leave-out", "README.md")
        self.reply()
        self.source.rename(self.root / "parked-copy")
        self.assertIn("resume-source", self.mmr("status"))
        self.mmr("resume-source")
        self.assertIn("Earlier review", self.mmr("barrier"))
        self.mmr("close")
        self.assertEqual(self.state()["rounds"], 1)
        self.assertTrue((self.root / "parked-copy" / "labels.py").exists())

    def test_local_override_cannot_prove_a_false_regression(self):
        self.put("labels.py", GOOD.replace("defaults.limit+1", "1+defaults.limit"))
        self.put("defaults.py", "limit=1\n")
        self.start("--leave-out", "defaults.py")
        self.assertEqual(self.call(sys.executable, "labels.py", "a", "b"), "a")
        self.assertEqual(self.call(sys.executable, "labels.py", "a", "b", cwd=self.source), "a, b")
        self.reply("[P1] labels.py:2 Selection truncated")
        self.row(CASE + BEFORE)
        self.mmr("prove", fails=True)
        self.assertFalse((self.rd / "proof.json").exists())
        self.row("The reviewed defaults.py:1 keeps ten. The failure only occurs with local edits.", "rejected")
        self.mmr("close")
        self.assertEqual(self.git("status", "--porcelain"), "M defaults.py")

    def install_fake_codex(self):
        self.put("codex", FAKE, self.root)
        (self.root / "codex").chmod(0o755)

    def test_fast_shortcut_survives_normalization_and_retry(self):
        self.install_fake_codex()
        self.put("labels.py", BAD)
        spec = self.mmr("options", "fast").split('Init: --spec "')[1].split('"')[0]
        self.start(spec=spec, legacy=False)
        self.assertEqual(self.state()["fast"], ["terra", "astra"])
        self.assertEqual(self.state()["effort"], {"terra": "max", "astra": "xhigh"})
        self.put("mode", "limit clean clean", self.root)
        for who, failure in [("terra", True), ("terra", False), ("astra", False)]:
            self.mmr("codex", "--reviewer", who, fails=failure)
            args = (self.root / "mode.args").read_text()
            self.assertEqual(args.count('service_tier="priority"'), 1)
            self.assertIn('model_reasoning_effort="' + self.state()["effort"][who] + '"', args)
            self.assertIn("astra (xhigh, fast)", self.mmr("status"))
        self.mmr("barrier")
        self.mmr("close")
        self.assertIn("terra (max, standard), astra (xhigh, standard)", self.mmr("options", ""))

    def test_fast_in_mixed_panel(self):
        self.install_fake_codex()
        self.put("labels.py", BAD)
        self.start(spec="opus:medium fast sol:high luna spare:4", legacy=False)
        self.assertEqual(self.state()["fast"], ["sol", "luna"])
        self.assertEqual(self.state()["max_rounds"], 12)
        self.assertIn("opus (medium)", self.mmr("status"))
        for who in ("sol", "luna"):
            self.mmr("codex", "--reviewer", who)
            self.assertIn('service_tier="priority"', (self.root / "mode.args").read_text())
        self.put("opus.answer.md", CLEAN, self.rd)
        self.mmr("claude-result", "--reviewer", "opus", "--seconds", "1")
        self.mmr("barrier")
        self.mmr("close")

    def test_isolated_codex_reviewers(self):
        self.install_fake_codex()
        self.put("labels.py", BAD)
        self.put("defaults.py", "limit=1\n")
        self.start("--leave-out", "defaults.py", spec="terra astra:fast sol luna", legacy=False)
        self.assertNotIn("runner", self.state())
        for who, model in [("terra", "gpt-6.1-terra"), ("astra", "gpt-6.3-astra"),
                           ("sol", "gpt-6.2-sol"), ("luna", "gpt-6-luna")]:
            self.mmr("codex", "--reviewer", who)
            args = (self.root / "mode.args").read_text()
            self.assertIn("-C " + str(self.source), args)
            self.assertIn("-s read-only", args)
            self.assertIn("-m " + model, args)
            self.assertIn('model_reasoning_effort="xhigh"' if who == "astra"
                          else 'model_reasoning_effort="max"', args)
            self.assertEqual("service_tier" in args, who == "astra")
            self.assertNotIn("runner", json.loads((self.rd / f"{who}.a1.meta.json").read_text()))
        self.mmr("barrier")
        self.mmr("close")

    def test_no_backend_selection(self):
        for option in ["runner:codex", "runner:freehand"]:
            self.assertIn("Unknown reviewer", self.mmr("options", "astra " + option, fails=True))
        self.mmr("runner", "codex", "--reason", "fixture", fails=True)
        self.assertNotIn("runner:", self.mmr("options", "astra opus"))
        self.assertNotIn("runner:", self.mmr("picker", "--offline"))

    def test_missing_codex_preserves_wip_and_panel(self):
        self.put("labels.py", BAD)
        head = self.git("rev-parse", "HEAD")
        status = self.git("status", "--porcelain")
        failure = self.mmr("init", "--base", "main", "--intent-file", str(self.intent),
                           "--spec", "astra opus", fails=True)
        self.assertIn("Codex CLI not found", failure)
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual(self.git("status", "--porcelain"), status)
        self.start(legacy=False)
        state = self.state()
        swap = ("replace", "--reviewer", "sonnet", "--with", "astra", "--reason", "fixture")
        self.assertIn("Codex CLI not found", self.mmr(*swap, fails=True))
        self.assertEqual(self.state(), state)
        self.install_fake_codex()
        self.assertIn("mmr.py codex --reviewer astra", self.mmr(*swap))
        self.mmr("codex", "--reviewer", "astra")
        self.put("opus.answer.md", CLEAN, self.rd)
        self.mmr("claude-result", "--reviewer", "opus", "--seconds", "1")
        self.mmr("barrier")
        self.mmr("close")

    def test_complete_and_recovered_reads_keep_clean_credit(self):
        self.put("labels.py", BAD)
        self.start()
        first = CLEAN + "\nCoverage limitations: None identified. I read the full diff and its callers."
        second = (CLEAN + "\nI could not read the diff in a single request, so I read all hunks "
                  "in smaller chunks and checked every caller. No coverage gaps.")
        self.assertNotIn("Incomplete coverage", self.reply(first, second))
        self.mmr("close")
        self.docs()
        self.assertIn("Result: Converged", self.mmr("report"))
        self.assertEqual([r["clean"] for r in load_module().summary_data(self.run_dir, self.state())["rows"]], [2, 2])

    def test_verified_correction_keeps_unrelated_gap_and_original_answer(self):
        self.put("labels.py", BAD)
        self.start()
        first = CLEAN + "\nI could not open the file at first. The second attempt succeeded."
        second = CLEAN + "\nCoverage limitations: None identified. Could not inspect the source for the generated parser."
        self.reply(first, second)
        self.mmr("close", "--coverage-cleared", "opus/9: confirmation", fails=True)
        self.mmr("close", "--coverage-cleared", "opus/1: reviewer confirmed successful second read",
                 "--coverage-gap", "opus: missing native library")
        self.assertEqual((self.rd / "opus.final.md").read_text().strip(), first)
        self.docs()
        report = self.mmr("report")
        self.assertIn("incomplete coverage", report)
        self.assertIn("generated parser", report)
        self.assertIn("missing native library", report)
        self.assertIn("successful second read", report)
        self.assertTrue(list(load_module().coverage_limits("Coverage limits: None except the generated parser.")))

    def test_coverage(self):
        self.put("labels.py", BAD)
        self.start()
        limit = CLEAN + "\nCoverage limit: could not read the diff or labels.py."
        self.assertIn("Incomplete coverage", self.reply(limit, limit))
        self.mmr("close", "--coverage-gap", "unknown: no reader", fails=True)
        self.mmr("close", "--coverage-gap", "opus: renderer unavailable")
        self.docs()
        report = self.mmr("report")
        self.assertIn("Result: Finished with incomplete coverage", report)
        self.assertNotIn("Result: Converged", report)
        self.assertIn("renderer unavailable", report)
        self.assertIn("could not read the diff or labels.py", report)
        self.assertEqual(mmr_tsv(self.run_dir / "rounds.tsv")[0]["clean"], "no")
        summary = load_module().summary_data(self.run_dir, self.state())
        self.assertIn("incomplete coverage", summary["note"])
        self.assertEqual([r["clean"] for r in summary["rows"]], [1, 1])
        self.assertEqual(self.state()["rounds"], 2)

    def test_coverage_is_distinct_from_product_errors(self):
        self.put("labels.py", BAD)
        self.start()
        finding = "[P1] labels.py:2 A customer could not open the file."
        self.assertNotIn("Incomplete coverage", self.reply(finding, CLEAN + "\nCoverage limits: none"))
        self.row("labels.py:2 prints the result and never opens a file.", "rejected")
        self.mmr("close", "--coverage-gap", "sonnet: generated parser not available")
        self.docs()
        report = self.mmr("report")
        self.assertIn("Result: Finished with incomplete coverage", report)
        self.assertIn("Round 1, sonnet: generated parser not available", report)
        self.assertNotIn("Round 1, opus:", report)
        limits = load_module().coverage_limits
        self.assertEqual(list(limits("## Coverage limits\n- Missing native sources")),
                         ["Coverage limits Missing native sources"])
        self.assertTrue(list(limits(CLEAN + " I couldn't inspect the diff.")))

    def test_mode_only_regression(self):
        viewer = self.repo / "viewer"
        self.assertEqual(self.call("./viewer"), "OK")
        viewer.chmod(0o644)
        self.commit("drop executable mode")
        self.call("sh", "-c", "./viewer", fails=True)
        self.assertEqual(self.call("sh", "viewer"), "OK")
        self.start()
        self.reply("[P0] viewer:1 Documented launch fails")
        note = ("Path: README.md:1 user launches ./viewer Change: mode@viewer loses execute permission "
                "Expected: OK Actual: Permission denied Proof: run ./viewer observed Permission denied "
                "Risk: the interpreter path could break Guard: sh viewer passed prints OK")
        for ref in ("mode@README.md", "mode@absent", "viewer:1", "mode@../viewer"):
            self.row(note.replace("mode@viewer", ref), loc="viewer:1", sev="P0")
            self.mmr("prove", fails=True)
        self.row(note, loc="viewer:1", sev="P0")
        self.mmr("prove")
        viewer.chmod(0o755)
        self.assertEqual(self.call("./viewer"), "OK")
        self.assertEqual(self.call("sh", "viewer"), "OK")
        self.commit("WIP multimodel-review-proof round 1")
        self.row(note + " After: pass both launch modes Recheck: sh viewer passed prints OK", loc="viewer:1", sev="P0")
        self.mmr("close", "--tests", "./viewer && sh viewer")
        self.assertIn("mode@viewer", self.mmr("report"))

    def test_mode_only_can_be_listed_without_a_fix(self):
        self.git("switch", "-q", "main")
        self.git("mv", "viewer", "launch viewer")
        self.put("README.md", "Run './launch viewer' to see OK.\n")
        self.commit("product with a space in its name")
        self.git("switch", "-qc", "update")
        (self.repo / "launch viewer").chmod(0o644)
        self.commit("dropped executable bit")
        self.start()
        self.reply("[P0] README.md:1 Launch fails")
        self.call("sh", "-c", "'./launch viewer'", fails=True)
        self.row('Path: README.md:1 launch viewer Change: mode@"launch viewer" lost execute permission '
                 'Expected: OK Actual: Permission denied Proof: run documented launch observed Permission denied '
                 'Reason: build system owns generated launcher', "blocked", loc="README.md:1", sev="P0")
        self.mmr("close")
        self.docs()
        report = self.mmr("report")
        self.assertIn("1 unresolved", report)
        self.assertIn("Permission denied", report)
        self.assertNotIn("squash-check", report)

    def test_resolution_and_guards(self):
        self.put("labels.py", BAD)
        self.commit("wrong limit")
        self.start()
        self.reply("[P1] labels.py:2 The second label is dropped")
        self.row(CASE + "Proof: trace only argv[1] is joined Reason: device unavailable", "trace")
        self.mmr("close")
        self.docs()
        self.assertIn("1 unresolved", self.mmr("report"))
        self.put("viewer.py", "import labels\n")
        self.commit("owner added a viewer")
        self.assertEqual(self.call(sys.executable, "viewer.py", "a", "b"), "a")
        self.assertEqual(self.call(sys.executable, "labels.py", "a", "b"), "a")
        self.assertEqual(self.call(sys.executable, "labels.py", "a"), "a")
        self.next("evidence", "--note", "Two labels printed as a single label")
        self.reply("[P1] labels.py:2 R1-1 reproduced")
        for ids in ("R1-2", "R1-1,R1-1", "R3-1"):
            self.row(CASE + BEFORE + " Resolves: " + ids)
            self.mmr("prove", fails=True)
        note = CASE + BEFORE + " Resolves: R1-1"
        self.row(note)
        self.mmr("prove")
        self.assertIn("1 unresolved", self.mmr("report"))
        self.put("labels.py", GOOD)
        self.assertEqual(self.call(sys.executable, "viewer.py", "a", "b"), "a, b")
        self.assertEqual(self.call(sys.executable, "labels.py", "a", "b"), "a, b")
        self.assertEqual(self.call(sys.executable, "labels.py", "a"), "a")
        self.commit("WIP multimodel-review-proof round 3")
        self.row(CASE + BEFORE + AFTER)
        self.mmr("close", "--tests", TESTS, fails=True)
        self.row(note + AFTER)
        self.mmr("close", "--tests", TESTS)
        self.next()
        prompt = (self.rd / "prompt.md").read_text()
        self.assertNotIn("device unavailable", prompt)
        self.assertIn("Resolves: R1-1", prompt)
        self.reply()
        self.mmr("close")
        self.next("final")
        self.reply()
        self.mmr("close")
        report = self.mmr("report")
        self.assertIn("Result: Converged", report)
        self.assertNotIn("awaiting reproduction", report)
        self.assertNotIn("unresolved", report)
        self.assertIn("Resolves: R1-1", report)
        self.assertEqual([r["status"] for r in mmr_tsv(self.run_dir / "findings.tsv")], ["trace", "accepted"])
        self.assertTrue(all(r["listed"] == 0 for r in load_module().summary_data(self.run_dir, self.state())["rows"]))

    def test_delta_keeps_earlier_guards(self):
        self.put("labels.py", BAD)
        self.start()
        for n, guard in enumerate(["single label", "empty input"], 1):
            labels = ["a", "b"] if n == 1 else ["a", "b", "c", "d"]
            expected = ", ".join(labels)
            wrong = ", ".join(labels[:-1])
            neighbor = ["a"] if n == 1 else []
            self.assertEqual(self.call(sys.executable, "labels.py", *labels), wrong)
            self.assertEqual(self.call(sys.executable, "labels.py", *neighbor), ", ".join(neighbor))
            self.reply("[P1] labels.py:2 CLI output wrong")
            command = "python3 labels.py " + " ".join(labels)
            note = (f"Path: labels.py:1 user selects {len(labels)} labels Change: labels.py:2 bound drops last "
                    f"Expected: {expected} per guide Actual: {wrong} Proof: run {command} observed {wrong} "
                    f"Risk: the bound can break {guard} Guard: {guard} passed correct output")
            if n == 2:
                note += " Distinct: four labels instead of two"
            self.row(note)
            self.mmr("prove")
            self.put("labels.py", GOOD if n == 2 else GOOD.replace("defaults.limit", "3"))
            self.assertEqual(self.call(sys.executable, "labels.py", *labels), expected)
            self.assertEqual(self.call(sys.executable, "labels.py", *neighbor), ", ".join(neighbor))
            self.assertEqual(self.call(sys.executable, "labels.py", "a", "b"), "a, b")
            self.assertEqual(self.call(sys.executable, "labels.py", "a"), "a")
            self.commit(f"WIP multimodel-review-proof round {n}")
            self.row(note + f" After: pass {expected} Recheck: {guard} passed correct output")
            self.mmr("close", "--tests", TESTS if n == 1 else command + " && python3 labels.py && " + TESTS)
            self.next()
        prompt = (self.rd / "prompt.md").read_text()
        for term in ["R1-1", "Guard: single label", "R2-1", "Guard: empty input"]:
            self.assertIn(term, prompt)

    def test_specific_guard_and_separate_impact(self):
        self.put("labels.py", BAD)
        self.start()
        self.reply("[P1] labels.py:2 Missing second label")
        full = CASE + BEFORE + " Inferred: export.py:8 may save the incomplete list"
        for note in (full.replace("Risk:", "Risk of"), full.replace("passed", "failed"),
                     full.replace("single label passed prints a", "works"), full + AFTER,
                     full + " Corrects: R9-1", full + " Withdraws: R9-1 Reason: failed"):
            self.row(note)
            self.mmr("prove", fails=True)
        self.assertFalse((self.rd / "proof.json").exists())
        self.row(full)
        self.mmr("prove")
        self.put("labels.py", GOOD)
        for bad in (AFTER.split(" Recheck:")[0], AFTER.replace("single label", "unrelated"),
                    AFTER.replace("passed", "failed"), AFTER.replace("prints a", "todo")):
            self.row(full + bad)
            self.mmr("verify", fails=True)
        self.row(full + AFTER)
        self.mmr("verify")
        self.commit("fix both labels")
        self.row(full.replace("drop a single", "drop the last") + AFTER)
        self.mmr("close", "--tests", TESTS, fails=True)
        self.row(full + AFTER)
        self.mmr("close", "--tests", TESTS)
        report = self.mmr("report")
        self.assertIn("Observed", report)
        self.assertIn("Inferred", report)
        self.assertIn("may save", report)
        self.assertIn("single label passed", report)

    def test_withdrawal_and_repeat_are_not_extra_fixes(self):
        self.put("labels.py", BAD)
        self.start()
        self.reply("[P1] labels.py:2 drop b", "[P1] labels.py:2 drop c")
        trace = ("sonnet\tP1\tlabels.py:2\ttrace\tThird label missing\t" + CASE.replace("a, b per", "a, b, c per")
                 + "Proof: trace CLI truncates the list Reason: external device unavailable")
        self.row(CASE + BEFORE)
        first = (self.rd / "triage.tsv").read_text()
        self.put("triage.tsv", first + trace + "\n", self.rd)
        self.mmr("prove")
        self.put("labels.py", GOOD + "if len(sys.argv)==1: raise SystemExit('empty')\n")
        self.assertEqual(self.call(sys.executable, "labels.py", "a", "b"), "a, b")
        self.assertEqual(self.call(sys.executable, "labels.py", "a"), "a")
        self.commit("fix two but break empty")
        self.put("triage.tsv", first.rstrip() + AFTER + "\n" + trace + "\n", self.rd)
        self.mmr("close", "--tests", TESTS)
        self.next()
        self.reply("[P1] labels.py:2 empty input now fails", "[P1] labels.py:2 drop c again")
        self.assertEqual(self.call(sys.executable, "labels.py", fails=True), "empty")
        note = ("Path: labels.py:1 CLI with no labels Change: labels.py:3 raises on empty input "
                "Expected: empty output Actual: error Proof: run python3 labels.py observed error empty "
                "Risk: rollback may drop single input Guard: single label passed prints a "
                "Withdraws: R1-1 Reason: serving both cases needs a different design")
        self.row(note)
        rollback = (self.rd / "triage.tsv").read_text()
        repeated = trace.replace("Third label missing", "Third label still missing") + " Updates: R1-2\n"
        for bad in (rollback + trace + "\n", rollback + repeated.replace("R1-2", "R1-1"),
                    rollback.replace("R1-1", "R1-2") + repeated,
                    rollback.replace(" Reason: serving", " serving") + repeated,
                    rollback + repeated + repeated.replace("still", "also")):
            self.put("triage.tsv", bad, self.rd)
            self.mmr("prove", fails=True)
        self.put("triage.tsv", rollback + repeated, self.rd)
        self.mmr("prove")
        self.assertIn("## Reproduced and fixed", self.mmr("report"))
        self.put("labels.py", BAD)
        self.assertEqual(self.call(sys.executable, "labels.py"), "")
        self.assertEqual(self.call(sys.executable, "labels.py", "a"), "a")
        self.assertEqual(self.call(sys.executable, "labels.py", "a", "b"), "a")
        self.commit("withdraw unsafe change")
        close = rollback.rstrip() + " After: pass empty input, two labels blocked Recheck: single label passed prints a\n"
        self.put("triage.tsv", close.replace("Withdraws:", "Corrects:") + repeated, self.rd)
        self.mmr("close", "--tests", TESTS, fails=True)
        self.put("triage.tsv", close + repeated, self.rd)
        self.mmr("close", "--tests", "python3 labels.py && " + TESTS)
        report = self.mmr("report")
        self.assertNotIn("## Reproduced and fixed", report)
        self.assertNotIn("## Fixed in code older", report)
        self.assertIn("Withdrawn", report)
        self.assertIn("Third label still missing", report)
        self.assertNotIn("Third label missing", report)
        self.assertEqual(len(mmr_tsv(self.run_dir / "findings.tsv")), 4)
        module = load_module()
        summary = module.summary_data(self.run_dir, self.state())
        self.assertIsNone(summary["winner"])
        self.assertIn("0 findings accepted, 2 listed", summary["note"])
        self.assertIn("withdrawn", summary["note"])
        self.next()
        prompt = (self.rd / "prompt.md").read_text()
        self.assertIn("Withdrawn", prompt)
        self.assertIn("Third label still missing", prompt)
        self.assertNotIn("Third label missing", prompt)
        self.reply()
        self.mmr("close")
        self.docs()
        self.assertIn("2 unresolved", self.mmr("report"))

    def test_only_one_correction_and_no_guard_amnesia(self):
        self.put("labels.py", BAD)
        self.start()
        for n in (1, 2):
            self.reply("[P1] labels.py:2 truncated output")
            note = CASE + BEFORE if n == 1 else (
                CASE.replace("two labels", "three labels").replace("a, b per", "a, b, c per")
                .replace("Actual: a ", "Actual: a, b ") +
                "Proof: run python3 labels.py a b c observed a, b Risk: widening drops pairs "
                "Guard: pair passed a, b Corrects: R1-1")
            if n == 2:
                self.row(note.split(" Corrects:")[0])
                self.mmr("prove", fails=True)
            self.row(note)
            self.mmr("prove")
            self.put("labels.py", GOOD.replace("defaults.limit", str(n+1)))
            self.commit("extend output")
            self.row(note + (AFTER if n == 1 else " After: pass three labels Recheck: pair passed a, b"))
            self.mmr("close", "--tests", TESTS + " && python3 labels.py a b c")
            self.next()
        prompt = (self.rd / "prompt.md").read_text()
        self.assertIn("Guard: pair", prompt)
        self.assertIn("Guard: single label", prompt)
        self.assertIn("1 finding accepted", load_module().summary_data(self.run_dir, self.state())["note"])
        self.reply("[P1] labels.py:2 truncated output again")
        for case in ("R1-1", "R2-1"):
            self.row(CASE + BEFORE + " Corrects: " + case)
            self.mmr("prove", fails=True)
        self.row(CASE + BEFORE + " Updates: R2-1 Reason: another reversal would break the guard", "blocked")
        self.mmr("close")
        self.assertNotIn("## Reproduced and fixed", self.mmr("report"))

    def test_withdrawn_resolution_reopens_each_original_only_once(self):
        self.put("labels.py", BAD)
        self.start()
        m = load_module()
        history = self.run_dir / "findings.tsv"
        def entry(i, status, **extra):
            return dict(id=i, status=status, reviewers="opus", sev="P1", loc="labels.py:2",
                        summary="Missing " + i, note=extra.pop("note", "old evidence"), **extra)
        rows = [entry("R1-1", "trace"), entry("R1-2", "choice"),
                entry("R2-1", "accepted", resolves="R1-1,R1-2"),
                entry("R3-1", "accepted", corrects="R2-1"),
                entry("R4-1", "accepted", withdraws="R3-1", note="Reason: changes unaffected input")]
        m.write_tsv_rows(history, m.FINDING_COLS, rows)
        current = m.current_findings(self.run_dir)
        self.assertEqual([(f["id"], f["status"]) for f in current], [("R1-1", "blocked"), ("R1-2", "blocked")])
        self.assertEqual(len(mmr_tsv(history)), 5)
        self.reply("[P1] labels.py:2 R1-1 again")
        self.row(CASE + BEFORE + " Resolves: R1-1")
        self.assertIn("blocked", self.mmr("prove", fails=True))

    def test_older_proof_can_finish_under_original_rules(self):
        self.put("labels.py", BAD)
        self.start()
        state = self.state()
        state.pop("proof_version")
        self.put("run.json", json.dumps(state), self.run_dir)
        self.reply("[P1] labels.py:2 missing label")
        legacy = CASE + "Proof: run python3 labels.py a b observed only a Guard: single label still prints a"
        self.row(legacy)
        self.mmr("prove")
        old = json.loads((self.rd / "proof.json").read_text())
        old.pop("proof_version")
        self.put("proof.json", json.dumps(old), self.rd)
        self.put("labels.py", GOOD)
        self.commit("complete existing review")
        self.row(legacy + " After: pass both cases")
        self.mmr("close", "--tests", TESTS)
        self.assertIn("single label still prints a", self.mmr("report"))

    def test_squash_is_rechecked(self):
        self.put("labels.py", BAD)
        self.start()
        self.reply(CLEAN, CLEAN + "\nCoverage limits: none.")
        self.mmr("close")
        self.docs()
        report = self.mmr("report")
        self.assertIn("Result: Converged", report)
        self.assertIn("squash-check", report)
        self.assertNotIn("git reset --soft", report)
        head = self.git("rev-parse", "HEAD")
        recipe = self.mmr("squash-check")
        self.assertIn("git reset --soft", recipe)
        self.assertIn("git symbolic-ref -q HEAD", recipe)
        self.assertIn("git diff --cached --quiet", recipe)
        self.git("switch", "-qc", "other")
        self.mmr("squash-check", fails=True)
        self.git("switch", "-q", "feature")
        self.put("unrelated.txt", "mine\n")
        self.git("add", "unrelated.txt")
        self.assertIn("staged changes", self.mmr("squash-check", fails=True))
        self.assertEqual(head, self.git("rev-parse", "HEAD"))
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "unrelated.txt")
        self.commit("WIP multimodel-review-proof round 1")
        self.assertIn("differs", self.mmr("squash-check", fails=True))
        self.assertNotIn("squash-check", self.mmr("report"))


if __name__ == "__main__":
    unittest.main()
