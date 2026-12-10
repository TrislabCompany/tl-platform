"""Run: python -m unittest discover -s .github/scripts -p 'test_*.py'"""

import unittest

import precheck


class PrecheckTest(unittest.TestCase):
    def test_only_the_checks_of_the_changed_files_run(self):
        self.assertEqual([name for name, _ in precheck.checks(["modules/a/main.tf"])], ["tofu fmt"])

    def test_a_missing_tool_is_not_a_pass(self):
        self.assertIsNone(precheck.run(["no-such-tool-here"])[0])


if __name__ == "__main__":
    unittest.main()
