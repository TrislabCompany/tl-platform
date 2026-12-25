"""Tests of acceptance.py. Run: python -m unittest discover -s .github/scripts"""
import pathlib
import re
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import acceptance as A  # noqa: E402

STEPS = {"1.1.1": {"paths": ["src/Login/**"], "acceptance": ["login"]},
         "1.1.2": {"paths": ["src/Quotes/"], "acceptance": ["quotes"]},
         "1.1.3": {"paths": ["src/Bills"], "acceptance": []}}
MERGED = [("Step: 1.1.1 final", "1.1.1-login"), ("Step: 1.1.2", "1.1.2-part"), ("text", "spec-m1-x"),
          ("Step: 1.1.3 final", "9.9.9-other-branch")]


def pull(body, branch, *files):
    return {"body": body, "branch": branch, "files": list(files)}


class Choose(unittest.TestCase):
    def plan(self, p=None, conf=None):
        return A.choose(STEPS, conf or {}, MERGED, p)

    def test_main_runs_the_done_steps_only(self):
        self.assertEqual(self.plan()["blocking"], ["1.1.1"])
        self.assertEqual(self.plan(conf={"finished_before": ["1.0.1"]})["blocking"], ["1.0.1", "1.1.1"])

    def test_a_final_pull_request_blocks_on_its_step(self):
        p = self.plan(pull("x\r\nStep: 1.1.2 final\r\n", "1.1.2-quotes", "src/Quotes/a.cs"))
        self.assertEqual((p["blocking"], p["trial"], p["must_have_tests"]), (["1.1.2"], [], "1.1.2"))

    def test_an_earlier_pull_request_only_tries(self):
        p = self.plan(pull("Step: 1.1.2", "1.1.2-quotes", "src/Quotes/a.cs"))
        self.assertEqual((p["blocking"], p["trial"], p["must_have_tests"]), ([], ["1.1.2"], None))

    def test_a_step_without_acceptance_needs_no_test(self):
        self.assertIsNone(self.plan(pull("Step: 1.1.3 final", "1.1.3-bills", "src/Bills/a.cs"))["must_have_tests"])

    def test_the_paths_of_a_done_step_bring_its_tests(self):
        p = self.plan(pull("Step: 1.1.2 final", "1.1.2-quotes", "src/Quotes/a.cs", "src/login/b.cs"))
        self.assertEqual(p["blocking"], ["1.1.1", "1.1.2"])

    def test_a_shared_file_brings_nothing(self):
        p = self.plan(pull("", "agent-docs-1", "src/Login/shared.md"), {"shared": ["src/Login/shared.md"]})
        self.assertEqual((p["blocking"], p["trial"], p["build"]), ([], [], False))

    def test_a_change_of_the_tests_runs_what_is_live_and_builds(self):
        p = self.plan(pull("", "spec-m1-x", "tests/acceptance/New.cs"))
        self.assertEqual((p["blocking"], p["build"]), (["1.1.1"], True))

    def test_a_step_that_disagrees_with_the_branch_does_not_count(self):
        self.assertEqual(A.step_of("Step: 1.1.2 final", "1.1.3-x"), (None, False))


class CarryOut(unittest.TestCase):
    def go(self, answers, **plan):
        plan = {"blocking": [], "trial": [], "must_have_tests": None, "build": True, **plan}
        self.asked = []

        def runner(root, steps, evidence):
            self.asked.append(steps)
            return answers[tuple(steps)]
        return A.carry_out(None, plan, pathlib.Path("e"), runner)[0]

    def test_green_and_red(self):
        own = {"blocking": ["1", "2"], "must_have_tests": "2"}
        self.assertEqual(self.go({("2",): (True, 3), ("1",): (True, 1)}, **own), 0)
        self.assertEqual(self.go({("2",): (False, 3), ("1",): (True, 1)}, **own), 1)
        self.assertEqual(self.go({("2",): (True, 3), ("1",): (False, 1)}, **own), 1)

    def test_a_final_step_without_tests_is_red(self):
        self.assertEqual(self.go({("2",): (True, 0)}, blocking=["2"], must_have_tests="2"), 1)

    def test_a_trial_never_blocks(self):
        self.assertEqual(self.go({("2",): (False, 3)}, trial=["2"]), 0)

    def test_tests_that_do_not_build_are_red(self):
        self.assertEqual(self.go({(): (False, 0)}), 1)
        self.assertEqual(self.go({}, build=False), 0)
        self.assertEqual(self.asked, [])


class Files(unittest.TestCase):
    def test_the_backlog_is_read(self):
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d)
            (root / "docs/plan/1.1-a").mkdir(parents=True)
            (root / "docs/plan/README.md").write_text("---\nshared: [a.md]\n---\n# x\n", encoding="utf-8")
            (root / "docs/plan/1.1-a/1.1.1-x.md").write_text("---\r\nstep: 1.1.1\r\npaths: [src]\r\n---\r\n", encoding="utf-8")
            (root / "docs/plan/1.1-a/notes.md").write_text("no fields", encoding="utf-8")
            steps, conf = A.backlog(root)
            self.assertEqual((list(steps), steps["1.1.1"]["paths"], conf["shared"]), (["1.1.1"], ["src"], ["a.md"]))

    def test_the_grep_takes_the_whole_number(self):
        found = re.compile(A.playwright_grep(["1.2.3"]))
        self.assertTrue(found.search("makes a quote @step-1.2.3"))
        for other in ("@step-1.2.30", "@step-1.2.3.4", "@step-1x2.3"):
            self.assertFalse(found.search(other), other)

    def test_the_tests_are_counted(self):
        with tempfile.TemporaryDirectory() as d:
            (pathlib.Path(d) / "a.trx").write_text('<T xmlns="http://microsoft.com/x"><R><Counters total="4" /></R></T>', encoding="utf-8")
            self.assertEqual(A.trx_total(pathlib.Path(d)), 4)
            self.assertEqual(A.playwright_total(pathlib.Path(d) / "none.json"), 0)


if __name__ == "__main__":
    unittest.main()
