"""Run: python -m unittest discover -s .github/scripts -p 'test_*.py'

The logs here are made up; no line comes from a real session.
"""

import importlib.util
import json
import pathlib
import subprocess
import tempfile
import unittest

PATH = pathlib.Path(__file__).resolve().parents[2] / "observability" / "claude-code" / "usage.py"
SPEC = importlib.util.spec_from_file_location("claude_usage", PATH)
usage = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(usage)

DAY = "2026-01-15"
TS = DAY + "T12:00:00.000Z"


def response(request: str, content: list, cwd: str, session: str = "session-1", **extra) -> dict:
    return {"type": "assistant", "sessionId": session, "timestamp": TS, "cwd": cwd, "gitBranch": "main",
            "requestId": request, **extra,
            "message": {"id": "msg-" + request, "model": "model-x", "content": content,
                        "usage": {"input_tokens": 1, "output_tokens": 2, "cache_read_input_tokens": 30,
                                  "cache_creation_input_tokens": 4}}}


def call(tool_id: str, name: str, **given) -> dict:
    return {"type": "tool_use", "id": tool_id, "name": name, "input": given}


def write(path: pathlib.Path, records: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in records) + "{half a li", encoding="utf-8")


class FirstWordTest(unittest.TestCase):
    def test_keeps_only_the_program(self):
        for command, word in {
            "git status --short": "git",
            "cd /tmp/x && git log": "git",
            'cd "C:/some folder"\npython a.py': "python",
            "# a comment\nls -la": "ls",
            "Get-ChildItem -Force": "Get-ChildItem",
            "/usr/bin/env python3": "env",
            "A=1 B=two dotnet test": "dotnet",
        }.items():
            self.assertEqual(usage.first_word(command), word, command)

    def test_never_keeps_a_value(self):
        for command in ('TOKEN="abc def" curl x', "TOKEN=$(cat file) curl x", "$env:KEY = 'abc'",
                        "ghp_A1b2C3d4E5f6G7h8", "'quoted' arg", "Passw0rd!", "x1234y", "", "PASSWORD=secretvalue"):
            self.assertEqual(usage.first_word(command), "(other)", command)


class IngestTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.folder.cleanup)
        self.root = pathlib.Path(self.folder.name).resolve()
        self.repo = self.root / "code" / "tl-sample"
        self.repo.mkdir(parents=True)
        for args in (["init", "-q", "-b", "main"], ["remote", "add", "origin", "https://github.com/Example/tl-sample.git"]):
            subprocess.run(["git", "-C", str(self.repo), *args], check=True)
        usage.checkout.cache_clear()
        self.logs = self.root / "config" / "projects" / "p"
        self.db = usage.open_db(str(self.root / "totals" / "usage.db"))
        self.addCleanup(self.db.close)

    def ingest(self):
        return usage.ingest(self.db, [self.root / "config"])

    def rows(self, sql: str) -> list:
        return self.db.execute(sql).fetchall()

    def test_one_response_on_several_lines_counts_once_and_totals_outlive_the_logs(self):
        cwd = str(self.repo)
        log = self.logs / "session-1.jsonl"
        write(log, [
            response("r1", [{"type": "text", "text": "SECRET answer"}], cwd),
            response("r1", [call("t1", "Bash", command="git log --grep SECRET")], cwd),
            {"type": "user", "sessionId": "session-1", "timestamp": TS, "cwd": cwd, "message": {"content": [
                {"type": "tool_result", "tool_use_id": "t1", "content": [{"type": "text", "text": "SECRET" * 10}]}]}},
        ])
        self.assertEqual(self.ingest(), (1, 0))
        self.ingest()
        log.unlink()
        self.ingest()
        self.assertEqual(self.rows("select repo, branch, input, output, cache_read, cache_write from request"),
                         [("tl-sample", "main", 1, 2, 30, 4)])
        self.assertEqual(self.rows("select name, command, bytes from tool"), [("Bash", "git", 60)])
        self.assertNotIn("SECRET", "\n".join(self.db.iterdump()))

    def test_a_subagent_counts_in_the_worktree_it_worked_in_also_when_removed(self):
        worktree = self.root / "code" / "tl-sample-12-topic"
        write(self.logs / "session-1" / "subagents" / "agent-a.jsonl", [
            response("r2", [call("t2", "Write", file_path=str(worktree / "src" / "a.py"), content="x")],
                     str(self.root), agentId="a", isSidechain=True)])
        self.ingest()
        self.assertEqual(self.rows("select agent, repo, branch from request"), [("a", "tl-sample", "12-topic")])
        text = "\n".join(usage.report(self.db, [usage.local_day(TS)]))
        self.assertIn("tl-sample @ 12-topic", text)

    def test_a_subagent_moves_once_it_names_its_worktree(self):
        log = self.logs / "session-1" / "subagents" / "agent-a.jsonl"
        first = response("r6", [], str(self.root), agentId="a")
        write(log, [first])
        self.ingest()
        write(log, [first, response("r7", [call("t7", "Bash", command=f'cd "{self.repo.as_posix()}" && ls')],
                                    str(self.root), agentId="a")])
        self.ingest()
        self.assertEqual(self.rows("select distinct repo, branch from request"), [("tl-sample", "main")])

    def test_a_folder_outside_a_repository_has_none(self):
        write(self.logs / "session-1.jsonl", [response("r3", [], str(self.root))])
        self.ingest()
        self.assertEqual(self.rows("select repo, branch from request"), [(usage.NONE, "")])

    def test_names_the_sessions_the_stack_did_not_receive(self):
        write(self.logs / "session-1.jsonl", [response("r4", [], str(self.repo))])
        write(self.logs / "session-2.jsonl", [response("r5", [], str(self.repo), session="session-2")])
        self.ingest()
        day = usage.local_day(TS)
        events = [{"request_id": "r4", "day": day, "ns": 1_700_000_000 * 10**9, "query_source": "sdk",
                   "input_tokens": "1", "output_tokens": "2", "cache_read_tokens": "30",
                   "cache_creation_tokens": "4"},
                  {"request_id": "side", "day": day, "ns": 1_700_000_001 * 10**9,
                   "query_source": "prompt_suggestion", "input_tokens": "5"}]
        text = "\n".join(usage.compare(self.db, events, [day]))
        self.assertIn("1/2", text)
        self.assertIn("-50%", text)
        self.assertIn("1 of 2", text)
        self.assertIn("export is off", text)


if __name__ == "__main__":
    unittest.main()
