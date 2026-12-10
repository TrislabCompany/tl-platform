"""Run: python -m unittest discover -s .github/scripts -p 'test_*.py'"""

import importlib.util
import pathlib
import unittest

PATH = pathlib.Path(__file__).resolve().parents[2] / "observability" / "claude-code" / "setup.py"
SPEC = importlib.util.spec_from_file_location("claude_telemetry_setup", PATH)
setup = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(setup)


class SetupTest(unittest.TestCase):
    def test_on_keeps_other_settings_and_sends_no_content(self):
        result = setup.apply({"theme": "dark", "env": {"A": "1"}}, "finsimple", "2", "linux")
        self.assertEqual(result["theme"], "dark")
        self.assertEqual(result["env"]["A"], "1")
        self.assertEqual(result["env"]["OTEL_LOG_USER_PROMPTS"], "0")
        self.assertEqual(result["env"]["OTEL_RESOURCE_ATTRIBUTES"], "host=linux,lane=finsimple,stage=2")

    def test_off_removes_only_what_on_added(self):
        before = {"theme": "dark", "env": {"A": "1"}}
        self.assertEqual(setup.apply(setup.apply(before, "main"), None), before)
        self.assertEqual(setup.apply(setup.apply({}, "main"), None), {})


if __name__ == "__main__":
    unittest.main()
