#!/usr/bin/env python3
"""Summarise Claude Code's local session logs per day, repository and branch, and compare them with
the local telemetry stack.

    python observability/claude-code/usage.py [--days <n>] [--config <dir>]... [--db <file>]
                                              [--no-gh] [--no-stack]
    python observability/claude-code/usage.py --shares [--days <n>] [--config <dir>]...
    python observability/claude-code/usage.py --publish

--shares prints only the percentage tables of the dashboard's row "MCP, plugins and skills", read from the
logs: tool calls by kind, MCP servers, MCP tools, skills and plugins. It reads and writes no database.

--publish prints no summary: it sends the stack's Prometheus the requests, tokens and reported cost per
day, repository worked in and branch, where they differ from what it holds, and writes how it went to
publish.log beside the SQLite file. setup.py schedules it. One account publishes to a stack, from all
its logs, so --publish takes neither --db nor --config.

The totals are added to a SQLite file outside the repository (~/.claude-usage/usage.db), so they stay
after Claude Code deletes the logs. It holds ids, times, counts, reported costs, tool, repository, branch
and config folder names, and the first word of commands: never a prompt, an answer, a full command or a path.

Standard library only. Uses git (repository names) and gh (merged pull requests) when installed.
Exit code 1 when no session log folder is found, or --publish could not send to the stack.
"""

import argparse
import datetime as dt
import functools
import json
import math
import os
import pathlib
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.parse
import urllib.request

LOKI = "http://127.0.0.1:13100/loki/api/v1/query_range"
LOKI_DAYS = 30  # observability/loki.yaml keeps events this long
PROMETHEUS = "http://127.0.0.1:19090/api/v1/otlp/v1/metrics"
HELD = "http://127.0.0.1:19090/api/v1/query"
PUBLISH_DAYS = 364  # inside Prometheus's retention and out-of-order window
RETRY_DAYS = 3  # a request the stack had no cost for is looked up again this long
METRICS = ("claude_usage_requests", "claude_usage_tokens", "claude_usage_cost_usd",
           "claude_usage_requests_without_cost")
KINDS = ("input", "output", "cache_read", "cache_write")
USAGE = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
EVENT = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_creation_tokens")
GITHUB = re.compile(r"(?:(?:https?|ssh|git)://)?(?:[^/@\\]+@)?github\.com(?::\d+)?[:/]([^/\\]+)/([^/\\]+)")
PR_LIMIT = 1000  # the most GitHub's search returns
NONE = "(none)"
# A later scan moves a row to another repository the agent has worked in since. It never replaces the
# branch stored for the same repository, and one that finds no checkout changes nothing.
PLACE = (f"repo = case when excluded.repo = '{NONE}' then repo else excluded.repo end, "
         f"branch = case when excluded.repo = '{NONE}' or (excluded.repo = repo and branch <> '') "
         "then branch else excluded.branch end")

SCHEMA = """
create table if not exists request (key text primary key, request_id text, ts text, day text, session text,
    agent text, repo text, branch text, input int, output int, cache_read int, cache_write int);
create table if not exists tool (id text primary key, day text, session text, repo text, branch text,
    name text, command text, bytes int);
create table if not exists session (id text primary key, started text, entrypoint text, config_name text);
create table if not exists repo (name text primary key, slug text);
create table if not exists pr (repo text, number int, day text, branch text, primary key (repo, number));
create table if not exists meta (key text primary key, value text);
create table if not exists cost (request_id text primary key, usd real);
"""


# Commands ---------------------------------------------------------------------------------------

PLAIN = re.compile(r"[a-z][a-z0-9_-]{0,23}(\.(exe|cmd|bat|ps1|sh|py))?")
CMDLET = re.compile(r"[A-Z][a-z]+-[A-Z][A-Za-z]{1,30}")
ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=[^\s\"'`$()\\;|&]*")
CHANGE_FOLDER = re.compile(r"(?:cd|pushd|Set-Location)[ \t]+(\"[^\"\n]*\"|'[^'\n]*'|[^\s\"';&|]+)[ \t]*(?:&&|;|\n)\s*")


def first_word(command: str) -> str:
    """The program a command runs, or a fixed placeholder when the word could be anything else.

    A leading `cd <folder> &&` and unquoted `NAME=value` settings are passed over. A word that does not
    look like a program name is not kept, so a value or a token never is."""
    text = "\n".join(line for line in command.splitlines() if not line.lstrip().startswith("#")).strip()
    while match := CHANGE_FOLDER.match(text):
        text = text[match.end():]
    words = text.split()
    while words and ASSIGNMENT.fullmatch(words[0]):
        words = words[1:]
    if not words:
        return "(other)"
    word = words[0]
    if "/" in word:
        word = word.rsplit("/", 1)[1]
    if (PLAIN.fullmatch(word) or CMDLET.fullmatch(word)) and sum(c.isdigit() for c in word) < 4:
        return word
    return "(other)"


# Repositories -----------------------------------------------------------------------------------

def native(path: str) -> str:
    """A Git Bash path (/c/tl/x) as Windows takes it."""
    if os.name == "nt" and (match := re.match(r"/([A-Za-z])(/.*|$)", path)):
        return f"{match[1]}:{match[2] or '/'}"
    return path


def git(folder: str, *args: str) -> str:
    try:
        r = subprocess.run(["git", "-C", folder, *args], capture_output=True, text=True, encoding="utf-8",
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))  # the scheduled run
    except OSError:
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


def repository(url: str) -> tuple[str, str]:
    """(name, owner/name on GitHub or "") of an origin remote: a URL, or a folder on this computer,
    of which only the last part is kept."""
    url = url.rstrip("/\\").removesuffix(".git").rstrip("/\\")
    if match := GITHUB.fullmatch(url):
        return match[2], f"{match[1]}/{match[2]}"
    return re.split(r"[/\\:]", url)[-1], ""


@functools.lru_cache(maxsize=None)
def checkout(path: str) -> tuple[str, str, str] | None:
    """(repository, owner/repository or "", branch or "") of the checkout that holds a path.

    A removed worktree is found by its name: <repository folder>-<topic>, on the branch <topic> (ADR-033)."""
    target = pathlib.Path(native(path))
    if not target.is_absolute():
        return None
    gone = None
    for folder in (target, *target.parents):
        if not folder.exists():
            gone = folder
            continue
        if gone and folder == gone.parent:
            for sibling in sorted(folder.iterdir(), key=lambda p: -len(p.name)):
                if gone.name.startswith(sibling.name + "-") and (sibling / ".git").exists():
                    name, slug, _ = checkout(str(sibling))
                    return name, slug, gone.name[len(sibling.name) + 1:]
        if (folder / ".git").exists():
            name, slug = repository(git(str(folder), "remote", "get-url", "origin"))
            if not name and folder == pathlib.Path.home():  # its name is the account's name
                return None
            # Lower case, as Claude Code's own telemetry writes it.
            return (name or folder.name).lower(), slug, git(str(folder), "branch", "--show-current")
    return None


def worked_in(blocks: list[dict]) -> tuple[str, str, str] | None:
    """The checkout an agent changed or ran commands in, from its tool calls; None when it names none."""
    weight: dict[tuple, int] = {}
    for block in blocks:
        given = block.get("input") or {}
        paths = []
        if block.get("name") in ("Edit", "Write", "NotebookEdit"):
            paths = [(given.get("file_path") or given.get("notebook_path"), 3)]
        elif block.get("name") in ("Bash", "PowerShell"):
            found = re.findall(r"(?:\bcd|\bgit -C|\bSet-Location)[ \t]+(\"[^\"\n]+\"|'[^'\n]+'|[^\s\"';&|]+)",
                               str(given.get("command", "")))
            paths = [(p.strip("\"'"), 1) for p in found]
        for path, value in paths:
            if path and (place := checkout(path)):
                weight[place] = weight.get(place, 0) + value
    return max(weight, key=weight.get) if weight else None


# Logs -------------------------------------------------------------------------------------------

def local_day(timestamp: str) -> str:
    return dt.datetime.fromisoformat(timestamp.replace("Z", "+00:00")).astimezone().date().isoformat()


def records(path: pathlib.Path):
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                record = json.loads(line)
            except ValueError:  # a line still being written
                continue
            if isinstance(record, dict) and record.get("type") in ("assistant", "user"):
                yield record


def result_bytes(content) -> int:
    """The text a tool gave back to the model; images are not text."""
    if isinstance(content, str):
        return len(content.encode("utf-8", "replace"))
    return sum(result_bytes(b.get("text", "")) for b in content or [] if isinstance(b, dict))


def ingest_file(db: sqlite3.Connection, path: pathlib.Path, config_name: str) -> None:
    """Add one log file: a main session, or one subagent. Running it again changes nothing."""
    lines = list(records(path))
    calls = [b for r in lines if r["type"] == "assistant"
             for b in r.get("message", {}).get("content", []) if isinstance(b, dict) and b.get("type") == "tool_use"]
    subagent = "subagents" in path.parts
    work = worked_in(calls) if subagent else None
    for record in lines:
        message = record.get("message") or {}
        session, ts = record.get("sessionId"), record.get("timestamp")
        if not session or not ts:
            continue
        place = checkout(record.get("cwd") or "")
        if work and work != place:
            repo, slug, branch = work
        else:  # in its own folder the log says which branch it was on then, whatever is checked out now
            repo, slug = place[:2] if place else (NONE, "")
            branch = record.get("gitBranch") or ""
            branch = "" if branch == "HEAD" or not place else branch
        if slug:
            db.execute("insert or replace into repo values (?, ?)", (repo, slug))
        if not subagent:
            db.execute("insert into session values (?, ?, ?, ?) on conflict(id) do update set "
                       "started = min(started, excluded.started)",
                       (session, ts, record.get("entrypoint") or "", config_name))
        content = message.get("content")
        usage = message.get("usage")
        if record["type"] == "assistant" and usage and message.get("model") != "<synthetic>":
            # One response is written on several lines, each with the whole usage: count it once.
            key = f"{message.get('id')}/{record.get('requestId')}"
            db.execute(
                "insert into request values (?,?,?,?,?,?,?,?,?,?,?,?) on conflict(key) do update set "
                + ", ".join(f"{k} = max({k}, excluded.{k})" for k in KINDS) + ", " + PLACE,
                (key, record.get("requestId"), ts, local_day(ts), session, record.get("agentId") or "",
                 repo, branch, *(usage.get(k) or 0 for k in USAGE)))
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use":
                name = block.get("name", "")
                command = first_word(str((block.get("input") or {}).get("command", ""))) \
                    if name in ("Bash", "PowerShell") else None
                db.execute("insert into tool values (?,?,?,?,?,?,?,0) on conflict(id) do update set " + PLACE,
                           (block.get("id"), local_day(ts), session, repo, branch, name, command))
            elif block.get("type") == "tool_result":
                db.execute("update tool set bytes = ? where id = ?",
                           (result_bytes(block.get("content")), block.get("tool_use_id")))


def config_folders() -> list[pathlib.Path]:
    """Every Claude Code config folder with session logs: CLAUDE_CONFIG_DIR, ~/.claude and ~/.claude-*."""
    home = pathlib.Path.home()
    folders = [pathlib.Path(os.environ["CLAUDE_CONFIG_DIR"])] if os.environ.get("CLAUDE_CONFIG_DIR") else []
    folders += [home / ".claude", *sorted(home.glob(".claude-*"))]
    unique = {os.path.normcase(os.path.abspath(f)): f for f in folders if (f / "projects").is_dir()}
    return list(unique.values())


def export_on(config: pathlib.Path) -> bool:
    try:
        with open(config / "settings.json", encoding="utf-8-sig") as f:
            return json.load(f).get("env", {}).get("CLAUDE_CODE_ENABLE_TELEMETRY") == "1"
    except (OSError, ValueError, AttributeError):
        return False


def ingest(db: sqlite3.Connection, folders: list[pathlib.Path]) -> tuple[int, int]:
    read = failed = 0
    for folder in folders:
        # Main sessions first: a subagent's lines then find their session.
        for path in sorted((folder / "projects").rglob("*.jsonl"), key=lambda p: ("subagents" in p.parts, str(p))):
            try:
                ingest_file(db, path, folder.name)
                read += 1
            except (OSError, ValueError, TypeError, AttributeError, KeyError):
                failed += 1
    db.commit()
    return read, failed


# Merged pull requests ---------------------------------------------------------------------------

def merged_pull_requests(db: sqlite3.Connection, since: str) -> str:
    """Add the pull requests merged since a day in the repositories the sessions worked in."""
    if not shutil.which("gh"):
        return "gh is not installed"
    failed = []
    cut = []
    for name, slug in db.execute("select name, slug from repo").fetchall():
        r = subprocess.run(
            ["gh", "pr", "list", "-R", slug, "--state", "merged", "--limit", str(PR_LIMIT), "--search",
             f"merged:>={since}", "--json", "number,headRefName,mergedAt"],
            capture_output=True, text=True, encoding="utf-8")
        if r.returncode:
            failed.append(name)
            continue
        pulls = json.loads(r.stdout or "[]")
        if len(pulls) >= PR_LIMIT:
            cut.append(name)
        for pr in pulls:
            db.execute("insert or replace into pr values (?,?,?,?)",
                       (name, pr["number"], local_day(pr["mergedAt"]), pr["headRefName"]))
    db.commit()
    notes = [f"gh could not list: {', '.join(failed)}"] if failed else []
    if cut:
        notes.append(f"cut at {PR_LIMIT} in {', '.join(cut)}: show fewer days")
    return "; ".join(notes)


# The stack --------------------------------------------------------------------------------------

def day_bounds(day: str, zone: dt.tzinfo | None = None) -> tuple[int, int]:
    """The nanoseconds from this day's local midnight to the next day's: 23 or 25 hours when the clocks change."""
    midnight = dt.datetime.fromisoformat(day)
    return tuple(int(m.replace(tzinfo=zone).timestamp()) * 10**9 for m in (midnight, midnight + dt.timedelta(days=1)))


def stack_pages(days: list[str]):
    """The model requests the stack received on these local days, a page at a time. Raises OSError when it
    does not answer."""
    for day in days:
        start, end = day_bounds(day)
        while start < end:
            query = urllib.parse.urlencode({
                "query": '{service_name="claude-code"} | event_name="api_request"',
                "start": start, "end": end, "limit": 5000, "direction": "forward"})
            with urllib.request.urlopen(f"{LOKI}?{query}", timeout=30) as response:
                streams = json.load(response)["data"]["result"]
            page = [(int(ts), s["stream"]) for s in streams for ts, _ in s["values"]]
            yield [{**stream, "day": day, "ns": ns} for ns, stream in page]
            if len(page) < 5000:
                break
            start = max(ns for ns, _ in page) + 1


def stack_events(days: list[str]) -> list[dict]:
    return [event for page in stack_pages(days) for event in page]


def in_logs(query_source: str) -> bool:
    """Whether a request of this source is also in the session logs. Claude Code's own side requests
    (session titles, prompt suggestions, web fetch summaries, compaction) are not."""
    return query_source.startswith(("sdk", "repl_main_thread", "agent:"))


def compare(db: sqlite3.Connection, events: list[dict], days: list[str], folders: list[pathlib.Path]) -> list[str]:
    out = ["", "Logs against the stack (tokens; the dashboard panel 'Main session against subagents'):",
           f"  {'day':10}  {'logs':>9}  {'stack':>9}  {'diff':>6}  {'received':>13}  {'stack only':>10}"]
    received = {e.get("request_id") for e in events}
    for day in days:
        logged = db.execute("select coalesce(sum(input+output+cache_read+cache_write),0), count(*) "
                            "from request where day = ?", (day,)).fetchone()
        ids = [r[0] for r in db.execute("select request_id from request where day = ?", (day,))]
        stack = side = 0
        for event in (e for e in events if e["day"] == day):
            tokens = sum(int(event.get(k) or 0) for k in EVENT)
            if in_logs(event.get("query_source", "")):
                stack += tokens
            else:
                side += tokens
        if not logged[1] and not stack + side:
            continue
        diff = f"{(stack - logged[0]) / logged[0]:+.0%}" if logged[0] else "-"
        got = f"{sum(i in received for i in ids)}/{logged[1]}"
        out.append(f"  {day}  {short(logged[0]):>9}  {short(stack):>9}  {diff:>6}  {got:>13}  {short(side):>10}")
    out.append("  'stack only': side requests Claude Code does not write to the logs (titles, suggestions,")
    out.append("  web fetch summaries). The dashboard's 'Tokens' total includes them.")
    return out + not_received(db, received, events, days, folders)


def not_received(db: sqlite3.Connection, received: set, events: list[dict], days: list[str],
                 folders: list[pathlib.Path]) -> list[str]:
    """Sessions that are in the logs but, in part or whole, never reached the stack, with the likely reason."""
    first = db.execute("select value from meta where key = 'stack_first'").fetchone()
    seen = [e["ns"] for e in events]
    if seen:
        oldest = dt.datetime.fromtimestamp(min(seen) / 1e9, dt.timezone.utc).isoformat()
        first = (min(first[0], oldest) if first else oldest,)
        db.execute("insert or replace into meta values ('stack_first', ?)", first)
        db.commit()
    recent = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M:%S")
    rows = db.execute(
        "select r.session, r.request_id, r.input+r.output+r.cache_read+r.cache_write, "
        "s.started, s.entrypoint, s.config_name from request r left join session s on s.id = r.session "
        f"where r.day in ({','.join('?' * len(days))}) and r.ts < ?", (*days, recent)).fetchall()
    sessions: dict[str, list] = {}
    for session, request_id, tokens, started, entrypoint, config in rows:
        s = sessions.setdefault(session, [0, 0, 0, started or "", entrypoint or "?", config or ""])
        s[1] += 1
        if request_id not in received:
            s[0] += 1
            s[2] += tokens
    missing = sorted(((s, v) for s, v in sessions.items() if v[0]), key=lambda x: -x[1][2])
    if not missing:
        return ["", f"The stack received every request of the {len(sessions)} sessions in these days."]
    out = ["", f"Sessions the stack did not receive: {len(missing)} of {len(sessions)}"]
    for session, (lost, total, tokens, started, entrypoint, config) in missing[:10]:
        folder = next((f for f in folders if f.name == config), None)
        if folder and not export_on(folder):
            reason = "export is off in this config folder: run setup.py with its CLAUDE_CONFIG_DIR"
        elif first and started.replace("Z", "+00:00") < first[0]:
            reason = "started before the export or the stack was on: restart it"
        elif lost == total:
            reason = "stack down, or its program read the settings before the export was on: restart it"
        else:
            reason = "in part: the stack was down for a time"
        out.append(f"  {session[:8]}  {entrypoint:13}  {config or '?':16}  "
                   f"{lost}/{total} requests, {short(tokens)}  {reason}")
    if len(missing) > 10:
        out.append(f"  and {len(missing) - 10} more")
    return out


# Publishing -------------------------------------------------------------------------------------

def match_costs(db: sqlite3.Connection, since: str, today: str) -> None:
    """Keep the cost the stack reports for each request in the logs. A request is looked up once; one
    without a cost, kept as null, is looked up again for RETRY_DAYS."""
    retry = (dt.date.fromisoformat(today) - dt.timedelta(days=RETRY_DAYS)).isoformat()
    wanted = dict(db.execute(
        "select r.request_id, r.day from request r left join cost c on c.request_id = r.request_id "
        "where r.day >= ? and r.request_id is not null and c.usd is null "
        "and (c.request_id is null or r.day >= ?)", (since, retry)))
    # The stack's time of a request and the log's can fall on two sides of midnight.
    days = {(dt.date.fromisoformat(day) + dt.timedelta(days=n)).isoformat()
            for day in set(wanted.values()) for n in (-1, 0, 1)}
    found = {}
    for page in stack_pages(sorted(d for d in days if d <= today)):
        found.update((e["request_id"], float(e["cost_usd"])) for e in page
                     if e.get("request_id") in wanted and e.get("cost_usd"))
    db.executemany("insert or replace into cost values (?, ?)", [(i, found.get(i)) for i in wanted])


def totals(db: sqlite3.Connection, since: str) -> dict[tuple, tuple]:
    """(day, repository, branch): (requests, tokens, reported cost, requests without a cost)."""
    return {tuple(r[:3]): tuple(r[3:]) for r in db.execute(
        "select r.day, r.repo, r.branch, count(*), sum(r.input+r.output+r.cache_read+r.cache_write), "
        "total(c.usd), sum(c.usd is null) from request r left join cost c on c.request_id = r.request_id "
        "where r.day >= ? group by r.day, r.repo, r.branch order by r.day, r.repo, r.branch", (since,))}


def held(now: dt.datetime) -> dict[tuple, dict]:
    """What Prometheus holds: (day, repository, branch): {metric: (milliseconds, value)}, the newest sample
    of each. Raises OSError when it does not answer."""
    query = urllib.parse.urlencode({"query": f'{{__name__=~"{"|".join(METRICS)}"}}[{PUBLISH_DAYS + 3}d]',
                                    "time": int(now.timestamp()) + 2 * 86400})
    with urllib.request.urlopen(f"{HELD}?{query}", timeout=60) as response:
        series = json.load(response)["data"]["result"]
    out: dict[tuple, dict] = {}
    for one in series:
        labels = one["metric"]
        key = (labels.get("day", ""), labels.get("vcs_repository_name", NONE), labels.get("branch", ""))
        when, value = one["values"][-1]
        out.setdefault(key, {})[labels["__name__"]] = (round(when * 1000), float(value))
    return out


def changes(rows: dict[tuple, tuple], stored: dict[tuple, dict]) -> list[tuple]:
    """(day, repository, branch, milliseconds, requests, tokens, cost, without cost) of what to send.

    A row goes when a number differs from the stored one, and a stored row the logs no longer have,
    because its requests moved, goes with zeros. Nothing goes for a day with fewer requests here than
    stored: Claude Code has deleted a part of its logs, and what is stored is all that is left of it.

    A sample is stored a second or more after its day's local midnight, so that the dashboard's time
    range chooses days (Grafana rounds the range to whole seconds), and after the row's newest one, so
    that it is the one returned whatever the time zone was."""
    here: dict[str, float] = {}
    there: dict[str, float] = {}
    for key, values in rows.items():
        here[key[0]] = here.get(key[0], 0) + values[0]
    for key, old in stored.items():
        there[key[0]] = there.get(key[0], 0) + old.get(METRICS[0], (0, 0))[1]
    gone = {key: (0, 0, 0.0, 0) for key in stored if key not in rows}
    out = []
    for key, values in sorted({**rows, **gone}.items()):
        if here.get(key[0], 0) < there.get(key[0], 0):
            continue
        old = stored.get(key, {})
        earliest = day_bounds(key[0])[0] // 10**6 + 1000
        newest = max((when for when, _ in old.values()), default=0)
        same = all(m in old and math.isclose(old[m][1], v, abs_tol=1e-9) for m, v in zip(METRICS, values))
        if not same or newest < earliest:  # or the time zone moved west
            out.append((*key, max(earliest, newest + 1), *values))
    return out


def payload(rows: list[tuple]) -> dict:
    """The rows as OTLP metrics. Nothing but the day, repository, branch and four numbers."""
    points: dict[str, list] = {name: [] for name in METRICS}
    for day, repo, branch, milliseconds, *values in rows:
        labels = {"day": day, "vcs.repository.name": "" if repo == NONE else repo, "branch": branch}
        attributes = [{"key": k, "value": {"stringValue": v}} for k, v in labels.items() if v]
        for name, value in zip(METRICS, values):
            points[name].append({"attributes": attributes, "timeUnixNano": str(milliseconds * 10**6),
                                 "asDouble": value})
    return {"resourceMetrics": [{
        "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "claude-usage"}}]},
        "scopeMetrics": [{"metrics": [{"name": name, "gauge": {"dataPoints": p}} for name, p in points.items()]}]}]}


def publish(db: sqlite3.Connection, now: dt.datetime) -> int:
    """Send Prometheus the totals it does not hold yet and return the number of rows. Raises OSError when
    the stack does not answer."""
    today = now.astimezone().date()
    since = (today - dt.timedelta(days=PUBLISH_DAYS)).isoformat()
    match_costs(db, since, today.isoformat())
    db.commit()
    stored = {key: values for key, values in held(now).items() if key[0] >= since}
    rows = changes(totals(db, since), stored)
    if rows:
        request = urllib.request.Request(PROMETHEUS, json.dumps(payload(rows)).encode(),
                                         {"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=60):
            pass
    return len(rows)


def scheduled(args: argparse.Namespace, folders: list[pathlib.Path]) -> int:
    """--publish. The scheduled run has no window, so its last result is kept in publish.log."""
    try:
        if not folders:
            raise FileNotFoundError("no config folder with session logs")
        db = open_db(args.db)
        read, failed = ingest(db, folders)
        sent = publish(db, dt.datetime.now(dt.timezone.utc))
        code, result = 0, f"Published {sent} changed rows from {read} log files; {failed} could not be read"
    except Exception as e:  # whatever it is, the log must say it
        code, result = 1, f"Not published: {type(e).__name__} {e}"[:500]
    print(result, file=sys.stderr if code else sys.stdout)
    log = pathlib.Path(args.db).with_name("publish.log")
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(f"{dt.datetime.now().isoformat(timespec='seconds')} {result}\n", encoding="utf-8")
    return code


# Report -----------------------------------------------------------------------------------------

CORRECTION = re.compile(r"\s*(no\b|nope|stop\b|wrong|don'?t|do not|not what|that'?s not|that is not|instead|actually|"
                        r"undo|revert|why did you|you (should|shouldn'?t|forgot|didn'?t|missed))", re.I)


def readable(path: pathlib.Path):
    """The records of a log one at a time; a file that cannot be read gives none."""
    try:
        yield from records(path)
    except OSError:
        return


def one_line(text, limit: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[:limit - 3] + "..."


def result_text(content) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in content or [] if isinstance(b, dict) and isinstance(b.get("text"), str))


def insights(folders: list[pathlib.Path], days: list[str], corrections: int = 0) -> list[str]:
    """Read the logs again for what the stored totals must not hold: file names, commands and error
    lines. Everything is printed and dropped; nothing is written anywhere."""
    reads: dict[tuple, int] = {}  # (session, file) -> times read
    fails: dict[tuple, int] = {}  # (command, error line) -> times
    outputs: list[tuple] = []  # (bytes, name, command)
    corrected: dict[str, list] = {}  # session -> [corrections, log file]
    for folder in folders:
        for path in sorted((folder / "projects").rglob("*.jsonl")):
            sent: dict[str, tuple] = {}  # tool id -> (name, what it did)
            for r in readable(path):
                session, ts = r.get("sessionId"), r.get("timestamp")
                if not session or not ts or local_day(ts) not in days:
                    continue
                message = r.get("message") or {}
                content = message.get("content")
                if r["type"] == "user" and corrections and "subagents" not in path.parts and isinstance(content, str) \
                        and CORRECTION.match(content):
                    entry = corrected.setdefault(session, [0, str(path)])
                    entry[0] += 1
                for b in content if isinstance(content, list) else []:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_use":
                        given = b.get("input") or {}
                        name = b.get("name", "")
                        if name == "Read" and given.get("file_path"):
                            key = (session, str(given["file_path"]))
                            reads[key] = reads.get(key, 0) + 1
                        sent[b.get("id")] = (name, str(given.get("command", "")) if name in ("Bash", "PowerShell") else "")
                    elif b.get("type") == "tool_result" and b.get("tool_use_id") in sent:
                        name, command = sent[b["tool_use_id"]]
                        if command:
                            outputs.append((result_bytes(b.get("content")), name, command))
                            if b.get("is_error"):
                                error = next((l for l in result_text(b.get("content")).splitlines() if l.strip()), "")
                                key = (one_line(command, 80), one_line(error, 100))
                                fails[key] = fails.get(key, 0) + 1
    out = ["", "Looked up in the logs for this run only, never stored:"]
    extra: dict[str, int] = {}
    for (_, f), n in reads.items():
        if n > 1:
            extra[f] = extra.get(f, 0) + n - 1
    if extra:
        out.append("  Files read again within a session (reads beyond the first):")
        out += [f"    {n:>4}x  {one_line(f, 100)}" for f, n in sorted(extra.items(), key=lambda i: -i[1])[:10]]
    repeated = sorted(((n, k) for k, n in fails.items() if n > 1), reverse=True)[:10]
    if repeated:
        out.append("  Commands that failed more than once, with their error:")
        out += [f"    {n:>4}x  {c}  ->  {e}" for n, (c, e) in repeated]
    if outputs:
        out.append("  Longest outputs by command:")
        out += [f"    {short(size):>7}B  {name}: {one_line(c, 90)}" for size, name, c in sorted(outputs, reverse=True)[:10]]
    if len(out) == 2:
        out.append("  nothing repeated")
    if corrections:
        worst = sorted(corrected.items(), key=lambda i: -i[1][0])[:corrections]
        out += ["", "Sessions with the most corrections (a message that starts like one: no, stop, wrong, "
                    "don't, instead, actually...):"]
        if not worst:
            out.append("  none")
        for session, (n, path) in worst:
            out.append(f"  {n:>3}  {session}  {path}")
        if worst:
            out += ["", "Nothing was sent to a model. To have one read them, paste this into Claude Code:",
                    "  Read the session log(s) listed above. For each, find the user's corrections, say what went "
                    "wrong each time, and suggest one rule for AGENTS.md or one skill that would have prevented "
                    "it. Quote nothing longer than a line."]
    return out


# Shares of MCP servers and tools, skills and plugins -------------------------------------------------

TYPED = re.compile(r"<command-name>/?([^<\s]+)</command-name>")
SKILL_TEXT = "Base directory for this skill:"  # how the text a skill loads starts


def uses(folders: list[pathlib.Path], days: list[str]) -> tuple[dict, dict]:
    """The tool calls ({id: (name, skill)}) and the skills typed as a command ({id: skill}) of the days.
    Keyed by id, because a resumed session repeats earlier lines in another file."""
    calls: dict[str, tuple] = {}
    typed: dict[str, str] = {}
    for folder in folders:
        for path in sorted((folder / "projects").rglob("*.jsonl")):
            commands: dict[str, str] = {}  # line id -> the command it typed, a skill or not
            for r in readable(path):
                ts = r.get("timestamp")
                if not ts or local_day(ts) not in days:
                    continue
                content = (r.get("message") or {}).get("content")
                if r["type"] == "user" and isinstance(content, str):
                    found = TYPED.search(content)
                    if found:
                        commands[r.get("uuid")] = found.group(1)
                    continue
                for b in content if isinstance(content, list) else []:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_use":
                        calls[b.get("id")] = (b.get("name", ""), str((b.get("input") or {}).get("skill", "")))
                    elif b.get("type") == "text" and r.get("parentUuid") in commands \
                            and str(b.get("text", "")).startswith(SKILL_TEXT):
                        typed[r["parentUuid"]] = commands[r["parentUuid"]]
    return calls, typed


def table(title: str, names: list[str]) -> list[str]:
    """Each name's share of the list."""
    if not names:
        return ["", f"{title}: none"]
    counts: dict[str, int] = {}
    for name in names:
        counts[name] = counts.get(name, 0) + 1
    return ["", f"{title} ({len(names)}):"] + [
        f"  {n / len(names):>6.1%} {n:>6}  {name}" for name, n in sorted(counts.items(), key=lambda i: (-i[1], i[0]))]


def shares(folders: list[pathlib.Path], days: list[str]) -> list[str]:
    calls, typed = uses(folders, days)
    kinds, servers, tools, plugins = [], [], [], []
    skills = list(typed.values())
    for name, skill in calls.values():
        if name.startswith("mcp__"):
            kinds.append("MCP")
            _, server, tool = (name.split("__", 2) + [""])[:3]
            servers.append(server)
            tools.append(f"{server} / {tool}")
        elif name == "Skill":
            kinds.append("Skill")
            if skill:
                skills.append(skill.lstrip("/"))
        else:
            kinds.append("built-in")
    for skill in skills:
        plugins.append(skill.split(":", 1)[0] if ":" in skill else "(no plugin)")
    for server in servers:
        found = re.match(r"plugin_([^_]+)_", server)
        plugins.append(found.group(1) if found else "(no plugin)")
    return (table("Tool calls by kind", kinds) + table("MCP servers", servers) + table("MCP tools", tools)
            + table("Skills", skills) + table("Plugins, of all skill loads and MCP calls", plugins))


def short(n: float) -> str:
    for limit, unit in ((1e9, "G"), (1e6, "M"), (1e3, "k")):
        if n >= limit:
            return f"{n / limit:.1f}{unit}"
    return str(int(n))


def report(db: sqlite3.Connection, days: list[str]) -> list[str]:
    where = f"day in ({','.join('?' * len(days))})"
    rows = db.execute(
        "select day, repo, branch, count(distinct session), count(distinct nullif(agent, '')), count(*), "
        "sum(input), sum(output), sum(cache_read), sum(cache_write), "
        "sum(case when agent <> '' then input+output+cache_read+cache_write else 0 end), "
        "avg(input+cache_read+cache_write), max(input+cache_read+cache_write) "
        f"from request where {where} group by day, repo, branch order by day, repo, branch", days).fetchall()
    merged: dict[tuple, int] = {}
    for key in db.execute(f"select day, repo, branch from pr where {where}", days):
        merged[key] = merged.get(key, 0) + 1
    head = (f"  {'repository @ branch':44} {'sess':>4} {'sub':>4} {'req':>5} {'input':>7} {'output':>7} "
            f"{'c.read':>7} {'c.write':>7} {'total':>7} {'subag%':>6} {'ctx avg':>7} {'ctx max':>7} {'PRs':>3}")
    out = []
    for day in days:
        of_day = [r for r in rows if r[0] == day]
        pulls = sum(n for k, n in merged.items() if k[0] == day)
        if not of_day:
            if pulls:
                out += ["", f"{day}: no tokens in the logs, {pulls} merged pull requests"]
                merged = {k: n for k, n in merged.items() if k[0] != day}
            continue
        total = sum(sum(r[6:10]) for r in of_day)
        out += ["", f"{day}: {short(total)} tokens, {sum(r[5] for r in of_day)} requests, "
                    f"{pulls} merged pull requests", head]
        for _, repo, branch, sessions, agents, requests, *tokens, sub, average, largest in of_day:
            all_tokens = sum(tokens)
            name = f"{repo} @ {branch or '-'}"
            out.append(f"  {name[:44]:44} {sessions:>4} {agents:>4} {requests:>5} "
                       + " ".join(f"{short(t):>7}" for t in (*tokens, all_tokens))
                       + f" {sub / all_tokens if all_tokens else 0:>6.0%} {short(average):>7} {short(largest):>7} "
                         f"{merged.pop((day, repo, branch), 0):>3}")
        rest = sorted((repo, branch, n) for (d, repo, branch), n in merged.items() if d == day)
        if rest:
            out.append("  merged, no tokens that day: " + ", ".join(f"{r} @ {b}" for r, b, _ in rest[:8])
                       + (f" and {len(rest) - 8} more" if len(rest) > 8 else ""))
    tools = db.execute(f"select name, count(*), sum(bytes), max(bytes) from tool where {where} "
                       "group by name order by 3 desc limit 10", days).fetchall()
    if tools:
        out += ["", "Text returned by each tool (all days shown):"]
        out += [f"  {name[:44]:44} {calls:>5} calls {short(size or 0):>7}B  largest {short(largest or 0):>6}B"
                for name, calls, size, largest in tools]
    commands = db.execute(f"select command, count(*), sum(bytes) from tool where {where} and command is not null "
                          "group by command order by 3 desc limit 12", days).fetchall()
    if commands:
        out += ["", "Commands by first word (after a leading cd), most text first:"]
        out += [f"  {word:24} {calls:>5} calls {short(size or 0):>7}B" for word, calls, size in commands]
    return out


def open_db(path: str) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    db = sqlite3.connect(path, timeout=120)  # a scheduled run and one by hand can meet
    db.executescript(SCHEMA)
    return db


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Summarise Claude Code's local session logs.")
    parser.add_argument("--days", type=int, default=7, help="days to show, today included (default 7)")
    parser.add_argument("--config", action="append", help="a Claude Code config folder (default: all found)")
    parser.add_argument("--db", default=os.path.join(os.path.expanduser("~"), ".claude-usage", "usage.db"))
    parser.add_argument("--no-gh", action="store_true", help="do not ask GitHub for merged pull requests")
    parser.add_argument("--no-stack", action="store_true", help="do not compare with the local stack")
    parser.add_argument("--publish", action="store_true", help="send the daily totals to the local stack")
    parser.add_argument("--corrections", type=int, nargs="?", const=5, default=0, metavar="N",
                        help="also list the N (default 5) sessions with the most corrections and a ready prompt; "
                             "nothing is sent to a model")
    parser.add_argument("--no-insights", action="store_true", help="skip repeated reads, failures and long outputs")
    parser.add_argument("--shares", action="store_true",
                        help="print only the shares of MCP servers and tools, skills and plugins; no database")
    args = parser.parse_args(argv)
    if args.shares and args.publish:
        parser.error("--shares and --publish do not go together")
    if hasattr(sys.stdout, "reconfigure"):  # a Windows console cannot print every file name
        sys.stdout.reconfigure(errors="replace")
    if args.publish and (args.config or args.db != parser.get_default("db")):
        parser.error("--publish takes neither --db nor --config: it publishes this account's logs and totals")

    folders = [pathlib.Path(f) for f in args.config] if args.config else config_folders()
    folders = [f for f in folders if (f / "projects").is_dir()]
    if not folders and not args.publish:
        print("usage: no config folder with session logs (projects/); name one with --config", file=sys.stderr)
        return 1
    if args.publish:
        return scheduled(args, folders)
    today = dt.date.today()
    days = [(today - dt.timedelta(days=n)).isoformat() for n in range(max(args.days, 1) - 1, -1, -1)]
    if args.shares:
        print("\n".join([f"Shares from the logs of {len(folders)} config folders, {days[0]} to {days[-1]}"]
                        + shares(folders, days)))
        return 0
    db = open_db(args.db)
    started = time.monotonic()
    read, failed = ingest(db, folders)
    note = "" if args.no_gh else merged_pull_requests(db, days[0])
    out = [f"Read {read} log files in {len(folders)} config folders ({time.monotonic() - started:.0f} s); "
           f"totals in {args.db}"]
    if failed:
        out.append(f"  {failed} log files could not be read: their numbers are missing")
    if note:
        out.append(f"  merged pull requests are incomplete: {note}")
    out += report(db, days)
    if not args.no_insights or args.corrections:
        out += insights(folders, days, args.corrections)
    if not args.no_stack:
        recent = days[-LOKI_DAYS:]
        try:
            out += compare(db, stack_events(recent), recent, folders)
        except (OSError, ValueError, KeyError) as e:
            out += ["", f"The stack was not compared, it did not answer: {type(e).__name__}"]
    db.close()
    print("\n".join(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
