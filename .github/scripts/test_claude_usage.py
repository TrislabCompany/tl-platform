"""Run: python -m unittest discover -s .github/scripts -p 'test_*.py'

The logs here are made up; no line comes from a real session.
"""

import datetime as dt
import importlib.util
import json
import pathlib
import subprocess
import tempfile
import unittest
from unittest import mock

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


class Clocks(dt.tzinfo):
    """Summer time until 2026-10-25 03:00, as in Ljubljana; made here, so that no time zone data is needed."""

    def utcoffset(self, moment):
        return dt.timedelta(hours=2 if moment.replace(tzinfo=None) < dt.datetime(2026, 10, 25, 3) else 1)

    def dst(self, moment):
        return self.utcoffset(moment) - dt.timedelta(hours=1)


class DayTest(unittest.TestCase):
    def test_a_day_ends_at_the_next_local_midnight(self):
        hours = {day: (end - start) / 3600 / 10**9
                 for day in ("2026-10-24", "2026-10-25")
                 for start, end in [usage.day_bounds(day, Clocks())]}
        self.assertEqual(hours, {"2026-10-24": 24, "2026-10-25": 25})


class RepositoryTest(unittest.TestCase):
    def test_keeps_a_name_and_never_a_path(self):
        for url, expected in {
            "https://github.com/Example/tl-sample.git": ("tl-sample", "Example/tl-sample"),
            "git@github.com:Example/tl-sample": ("tl-sample", "Example/tl-sample"),
            "C:\\Users\\someone\\code\\tl-sample.git": ("tl-sample", ""),
            "C:\\Users\\someone\\github.com\\tl-sample\\": ("tl-sample", ""),
            "/home/someone/tl-sample/.git": ("tl-sample", ""),
            "": ("", ""),
        }.items():
            self.assertEqual(usage.repository(url), expected, url)


class MergedPullRequestTest(unittest.TestCase):
    def test_says_when_the_list_is_cut(self):
        db = usage.sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.executescript(usage.SCHEMA)
        db.execute("insert into repo values ('tl-sample', 'Example/tl-sample')")
        pulls = [{"number": n, "headRefName": "topic", "mergedAt": TS} for n in range(3)]
        done = subprocess.CompletedProcess([], 0, stdout=json.dumps(pulls))
        with mock.patch.object(usage.shutil, "which", return_value="gh"), \
                mock.patch.object(usage.subprocess, "run", return_value=done):
            self.assertEqual(usage.merged_pull_requests(db, DAY), "")
            with mock.patch.object(usage, "PR_LIMIT", 3):
                self.assertIn("cut at 3 in tl-sample", usage.merged_pull_requests(db, DAY))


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

    def test_a_subagent_keeps_the_branch_its_log_names_and_the_one_already_stored(self):
        def on(branch):
            subprocess.run(["git", "-C", str(self.repo), "symbolic-ref", "HEAD", "refs/heads/" + branch], check=True)
            usage.checkout.cache_clear()
            self.ingest()

        edit = call("t8", "Edit", file_path=str(self.repo / "a.py"))
        write(self.logs / "session-1" / "subagents" / "agent-a.jsonl",
              [response("r8", [edit], str(self.repo), agentId="a", gitBranch="then")])
        write(self.logs / "session-1" / "subagents" / "agent-b.jsonl",
              [response("r9", [call("t9", "Edit", file_path=str(self.repo / "a.py"))], str(self.root), agentId="b")])
        on("first")
        on("later")
        self.assertEqual(self.rows("select agent, branch from request order by agent"), [("a", "then"), ("b", "first")])
        self.assertEqual(self.rows("select id, branch from tool order by id"), [("t8", "then"), ("t9", "first")])

    def test_the_totals_hold_no_path(self):
        subprocess.run(["git", "-C", str(self.repo), "remote", "set-url", "origin", str(self.repo)], check=True)
        write(self.logs / "session-1.jsonl", [
            response("r10", [call("t10", "Bash", command=f"{self.repo.as_posix()}/run.sh")], str(self.repo))])
        self.ingest()
        self.assertEqual(self.rows("select config_name from session"), [("config",)])
        self.assertEqual(self.rows("select repo from request"), [("tl-sample",)])
        self.assertNotIn(self.root.name, "\n".join(self.db.iterdump()))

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
        text = "\n".join(usage.compare(self.db, events, [day], [self.root / "config"]))
        self.assertIn("1/2", text)
        self.assertIn("-50%", text)
        self.assertIn("1 of 2", text)
        self.assertIn("export is off", text)


class PublishTest(unittest.TestCase):
    NOW = dt.datetime(2026, 1, 16, 9, 30, tzinfo=dt.timezone.utc)

    def setUp(self):
        self.db = usage.open_db(":memory:")
        self.addCleanup(self.db.close)
        for key, request_id, repo, branch in (("a", "req-a", "tl-one", "main"), ("b", "req-b", "tl-two", "topic"),
                                              ("c", "req-c", "tl-two", "topic"), ("d", None, usage.NONE, "")):
            self.db.execute("insert into request values (?,?,?,?,?,?,?,?,?,?,?,?)",
                            (key, request_id, TS, DAY, "session-1", "", repo, branch, 1, 2, 30, 4))

    def publish(self, events):
        sent = []

        def urlopen(request, timeout):
            sent.append(json.loads(request.data))
            return mock.MagicMock()

        with mock.patch.object(usage, "stack_events", return_value=events), \
                mock.patch.object(usage.urllib.request, "urlopen", urlopen):
            usage.publish(self.db, self.NOW)
        return sent[0]["resourceMetrics"][0]["scopeMetrics"][0]["metrics"]

    def test_cost_is_the_reported_one_by_request_id_and_the_rest_is_counted(self):
        events = [{"request_id": "req-a", "cost_usd": "0.5"}, {"request_id": "req-b", "cost_usd": "0.25"},
                  {"request_id": "side-request", "cost_usd": "9"}]
        self.publish(events)
        rows = [(DAY, usage.NONE, "", 1, 37, 0.0, 1), (DAY, "tl-one", "main", 1, 37, 0.5, 0),
                (DAY, "tl-two", "topic", 2, 74, 0.25, 1)]
        self.assertEqual(usage.totals(self.db, DAY), rows)
        self.publish(events)  # again: the same totals
        self.assertEqual(usage.totals(self.db, DAY), rows)
        self.publish([])  # a cost once matched is kept
        self.assertEqual(usage.totals(self.db, DAY), rows)

    def test_a_row_whose_requests_moved_is_sent_with_zeros(self):
        self.publish([])
        self.db.execute("update request set repo = 'tl-two', branch = 'topic' where key = 'a'")
        self.publish([])
        self.assertIn((DAY, "tl-one", "main", 0, 0, 0.0, 0), usage.totals(self.db, DAY))
        self.assertEqual(sum(r[3] for r in usage.totals(self.db, DAY)), 4)

    def test_sends_only_day_repository_branch_and_numbers(self):
        metrics = self.publish([])
        self.assertEqual([m["name"] for m in metrics], list(usage.METRICS))
        points = [p for m in metrics for p in m["gauge"]["dataPoints"]]
        self.assertEqual({a["key"] for p in points for a in p["attributes"]},
                         {"day", "vcs.repository.name", "branch"})
        self.assertNotIn("session-1", json.dumps(metrics))
        # No repository: the label is left out, as in Claude Code's own metrics.
        self.assertEqual(points[0]["attributes"], [{"key": "day", "value": {"stringValue": DAY}}])

    def test_a_sample_is_stored_at_its_day_and_a_later_one_wins(self):
        midnight = usage.day_bounds(DAY)[0]
        first = usage.day_stamp(DAY, self.NOW)
        later = usage.day_stamp(DAY, self.NOW + dt.timedelta(minutes=30))
        self.assertTrue(midnight < first < later < midnight + 3600 * 10**9)


if __name__ == "__main__":
    unittest.main()
