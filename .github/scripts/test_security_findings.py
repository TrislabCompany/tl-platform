"""Tests of security_findings.py. Run: python -m unittest discover -s .github/scripts"""
import datetime as dt
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import security_findings as S  # noqa: E402

TODAY = dt.date(2026, 12, 19)


class Accepted(unittest.TestCase):
    def test_an_entry_with_a_reason(self):
        text = "# reason: only our own ids; expires: 2027-01-31\ncs/sql-injection src/My File.cs\n"
        self.assertEqual(S.accepted(text, TODAY), ({("cs/sql-injection", "src/My File.cs")}, []))

    def test_what_is_refused(self):
        for text in ("cs/x a.cs", "# reason: x; expires: 2026-12-18\ncs/x a.cs", "# reason: ; expires: 2027-01-31\ncs/x a.cs",
                     "# reason: x; expires: 2027-02-30\ncs/x a.cs", "# reason: x; expires: 2027-01-31\ncs/x",
                     "# reason: x; expires: 2027-01-31\n\ncs/x a.cs"):
            ok, problems = S.accepted(text, TODAY)
            self.assertEqual((ok, len(problems)), (set(), 1), text)

    def test_a_reason_covers_one_entry(self):
        ok, problems = S.accepted("# reason: x; expires: 2027-01-31\ncs/x a.cs\ncs/y b.cs", TODAY)
        self.assertEqual((len(ok), len(problems)), (1, 1))


class Findings(unittest.TestCase):
    def test_the_severity_comes_from_the_rule(self):
        where = [{"physicalLocation": {"artifactLocation": {"uri": "a.js"}, "region": {"startLine": 3}}}]
        sarif = {"runs": [{"tool": {"driver": {}, "extensions": [{"rules": [
            {"id": "js/a", "properties": {"security-severity": "9.3"}}, {"id": "js/b"}]}]},
            "results": [{"ruleId": "js/b", "message": {"text": "b"}, "locations": where},
                        {"ruleId": "js/a", "message": {"text": "a\n a"}, "locations": where}]}]}
        self.assertEqual(S.findings(sarif), [(9.3, "js/a", "a.js", 3, "a a"), (0.0, "js/b", "a.js", 3, "b")])


if __name__ == "__main__":
    unittest.main()
