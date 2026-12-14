"""Run: python -m unittest discover -s .github/scripts -p 'test_*.py'"""

import importlib.util
import json
import pathlib
import re
import subprocess
import tempfile
import unittest

PATH = pathlib.Path(__file__).resolve().parents[2] / "observability" / "claude-code" / "setup.py"
SPEC = importlib.util.spec_from_file_location("claude_telemetry_setup", PATH)
setup = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(setup)

STACK = PATH.parents[1]
CHECK_SPEC = importlib.util.spec_from_file_location("claude_telemetry_check", STACK / "check.py")
check = importlib.util.module_from_spec(CHECK_SPEC)
CHECK_SPEC.loader.exec_module(check)


class SetupTest(unittest.TestCase):
    def test_on_keeps_other_settings_and_sends_no_content(self):
        result = setup.apply({"theme": "dark", "env": {"A": "1"}}, "finsimple", "2", "linux")
        self.assertEqual(result["theme"], "dark")
        self.assertEqual(result["env"]["A"], "1")
        self.assertEqual(result["env"]["OTEL_LOG_USER_PROMPTS"], "0")
        self.assertEqual(result["env"]["OTEL_LOG_ASSISTANT_RESPONSES"], "0")
        self.assertEqual(result["env"]["OTEL_LOG_TOOL_DETAILS"], "1")
        self.assertEqual(result["env"]["OTEL_RESOURCE_ATTRIBUTES"], "host=linux,lane=finsimple,stage=2")

    def test_off_removes_only_what_on_added(self):
        before = {"theme": "dark", "env": {"A": "1"}}
        self.assertEqual(setup.apply(setup.apply(before, "main"), None), before)
        self.assertEqual(setup.apply(setup.apply({}, "main"), None), {})


class PrivacyTest(unittest.TestCase):
    def deleted(self, processor: str) -> set:
        config = (STACK / "otel-collector.yaml").read_text(encoding="utf-8")
        block = re.search(rf"^  {processor}:\n((?:    .*\n)+)", config, re.MULTILINE).group(1)
        return set(re.findall(r"key: ([\w.]+), action: delete", block))

    def test_the_collector_deletes_what_the_check_sends(self):
        self.assertEqual(self.deleted("attributes/privacy"), set(check.DROPPED))
        self.assertEqual(self.deleted("resource/privacy"), set(check.DROPPED_FROM_RESOURCE))
        self.assertFalse(set(check.KEPT) & set(check.DROPPED))

    def test_every_pipeline_filters(self):
        config = (STACK / "otel-collector.yaml").read_text(encoding="utf-8")
        pipelines = re.findall(r"processors: \[(.*)\]", config)
        self.assertEqual(len(pipelines), 3)
        for processors in pipelines:
            self.assertIn("resource/privacy, attributes/privacy", processors)

    def test_the_verdict_names_what_leaked_and_what_is_missing(self):
        stored = {key.replace(".", "_"): f"kept-run-{key}" for key in check.KEPT}
        self.assertEqual(check.verdict("run", [{"stream": stored}]), [])
        leaked = dict(stored, bash_command="leak-run-record-bash_command")
        del leaked["skill_name"]
        self.assertEqual(check.verdict("run", [{"stream": leaked}]),
                         ["stored, must be deleted: record bash_command", "missing, must be kept: skill.name"])


class ScheduleTest(unittest.TestCase):
    def runner(self, listed: str = "", code: int = 0, error: str = ""):
        calls = []

        def run(command, **kwargs):
            calls.append((command, kwargs.get("input")))
            if command == ["crontab", "-l"]:
                return subprocess.CompletedProcess(command, code, listed, error)
            return subprocess.CompletedProcess(command, 0, "", "")

        return run, calls

    def test_the_crontab_keeps_other_lines_and_one_of_ours(self):
        other = "0 3 * * * backup\n"
        once = setup.crontab(other, True, "/usr/bin/python3", "/some folder/usage.py")
        self.assertEqual(setup.crontab(once, True, "/usr/bin/python3", "/some folder/usage.py"), once)
        self.assertIn("*/30 * * * * /usr/bin/python3 '/some folder/usage.py' --publish", once)
        self.assertEqual(setup.crontab(once, False, "/usr/bin/python3", "/some folder/usage.py"), other)

    def test_a_crontab_that_cannot_be_read_is_not_written_over(self):
        run, calls = self.runner(code=1, error="permission denied")
        self.assertEqual(setup.schedule(True, "Linux", "python3", run), "permission denied")
        self.assertEqual(len(calls), 1)
        run, calls = self.runner(code=1, error="no crontab for someone")
        self.assertEqual(setup.schedule(True, "Linux", "python3", run), "")
        self.assertIn("--publish", calls[1][1])

    def test_a_curly_quote_does_not_end_a_powershell_string(self):
        self.assertEqual(setup.literal("a'b\u2019c\u2018d\u201ae\u201bf"),
                         "'a''b\u2019\u2019c\u2018\u2018d\u201a\u201ae\u201b\u201bf'")

    def test_the_job_stays_while_another_config_folder_exports(self):
        with tempfile.TemporaryDirectory() as home:
            home = pathlib.Path(home)
            for name, on in ((".claude", "1"), (".claude-two", "1")):
                (home / name).mkdir()
                (home / name / "settings.json").write_text(
                    json.dumps({"env": {"CLAUDE_CODE_ENABLE_TELEMETRY": on}}), encoding="utf-8")
            self.assertTrue(setup.exports_elsewhere(str(home / ".claude"), home))
            (home / ".claude-two" / "settings.json").write_text("{}", encoding="utf-8")
            self.assertFalse(setup.exports_elsewhere(str(home / ".claude"), home))

    def test_windows_runs_on_battery_and_takes_a_path_as_it_is(self):
        script = setup.windows_task(True, "C:\\O'Neil\\pythonw.exe", "C:\\a $b\\usage.py")
        self.assertIn("-Execute 'C:\\O''Neil\\pythonw.exe'", script)
        self.assertIn("-Argument '\"C:\\a $b\\usage.py\" --publish'", script)
        self.assertIn("-AllowStartIfOnBatteries", script)
        self.assertIn("Unregister-ScheduledTask", setup.windows_task(False, "python", "usage.py"))


if __name__ == "__main__":
    unittest.main()
