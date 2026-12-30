# Generated from `tl-product-ideas` (.factory/metrics_lib.py), do not edit here.
"""Delivery metrics of the factory, from GitHub's history, the factory log and the local Claude Code usage records. Only
reads.

`fetch_*` ask GitHub; everything else is plain functions on their results, so the tests need no network.
Every number comes with its definition (DEFINITIONS) and its sample size. What cannot be matched is "not measured":
nothing is estimated. A step comes from a v2 hand-off plan, or in the v3 layout from the `Step:` lines of its pull requests.
"""
import datetime as dt
import fnmatch
import json
import math
import re
import sqlite3
import statistics
import subprocess

import github_lib as G

ORG = G.ORG
# Old names in pull request links; GitHub redirects them.
RENAMED = {"tl-template-saas": "tl-framework", "tl-template-webapp": "tl-product-webapp",
           "tl-template-website": "tl-product-website"}
PULL = re.compile(r"github\.com/[\w.-]+/([\w.-]+)/pull/(\d+)")
BEGIN, END = "<!-- metrics:begin (factory metrics --write) -->", "<!-- metrics:end -->"
NOT_MEASURED = "not measured"
RUNS_LIMIT = 1000  # the most GitHub returns for one filtered list of runs

DEFINITIONS = [
    ("Lead time per step", "From the moment the step's first pull request was open for review (a draft counts from "
     "\"ready for review\") to the merge of its last one. Only finished steps whose pull requests all merged in the "
     "period. The building before the pull request is not in it"),
    ("Review time per pull request", "From open for review to merged"),
    ("CI first pass", "Share of pull requests whose first commit with CI passed every workflow at the first attempt. A "
     "failed workflow or a rerun is not a pass. A pull request whose first runs were cancelled is left out. The empty "
     "commit with which a session opens its draft does not count, and neither do the gates that are red for a reason "
     "outside the change (`gate_workflows` in `factory.yaml`)"),
    ("Rework", "Share of pull requests with at least one commit made after they were open for review. Merge commits do "
     "not count. A rebase gives commits a new date, so it counts"),
    ("Merged per day", "Merged pull requests divided by the calendar days of the period"),
    ("Tokens per step", "Tokens of every kind (input, output, cache read, cache write) that Claude Code used on the "
     "branches of the step's pull requests. Only steps with usage records for every one of their branches. Work of a "
     "lead on `main` belongs to no step and is not in it"),
    ("UAT rejections", "Milestones that a person sent back in the period, one for each round, from the factory log"),
    ("Verifier escapes", "Defects found in the UAT, in a step whose pull request had passed the verifier, from the factory "
     "log. They count on the day of the rejection, so the pull request may have merged before the period"),
]

QUERY = """query($owner:String!,$repo:String!,$after:String){repository(owner:$owner,name:$repo){
pullRequests(states:MERGED,first:50,after:$after,orderBy:{field:UPDATED_AT,direction:DESC}){
pageInfo{hasNextPage endCursor} nodes{number title body headRefName createdAt mergedAt updatedAt author{__typename login}
timelineItems(itemTypes:[READY_FOR_REVIEW_EVENT],first:1){nodes{... on ReadyForReviewEvent{createdAt}}}
start:commits(first:1){nodes{commit{oid changedFilesIfAvailable}}}
commits(first:100){totalCount nodes{commit{committedDate parents{totalCount}}}}}}}}"""


def when(text):
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00"))


def in_period(moment, since, until):
    """since and until are dates (UTC), both included."""
    return since <= moment.date() <= until


# ---------------------------------------------------------------- GitHub
def _gh(args):
    r = subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise RuntimeError(f"gh {' '.join(args[:2])}: {r.stderr.strip()[:300]}")
    return json.loads(r.stdout)


def fetch_pulls(repo, since, until, conf, gh=_gh):
    """The pull requests of a repository merged in the period."""
    out, after = [], None
    while True:
        args = ["api", "graphql", "-f", f"query={QUERY}", "-f", f"owner={ORG}", "-f", f"repo={repo}"]
        page = gh(args + (["-f", f"after={after}"] if after else []))["data"]["repository"]["pullRequests"]
        out += [pull(repo, n, conf) for n in page["nodes"]]
        # Newest update first, and a merge is an update: nothing older can have merged in the period.
        if not page["pageInfo"]["hasNextPage"] or when(page["nodes"][-1]["updatedAt"]).date() < since:
            return [p for p in out if in_period(p["merged"], since, until)]
        after = page["pageInfo"]["endCursor"]


def by_bot(author, branch, conf):
    """Builders open their pull requests as the factory's app, which is a bot to GitHub: only its releases and sweeps are."""
    return (author or {}).get("__typename") == "Bot" and (
        author["login"] not in conf["auto_merge_authors"]
        or any(fnmatch.fnmatchcase(branch, pattern) for pattern in conf["branches_without_step"]))


def pull(repo, node, conf):
    """`empty` is the commit that a session opened its draft with, or None."""
    ready, branch = node["timelineItems"]["nodes"], node["headRefName"]
    step, final, _ = G.step_of({"number": node["number"], "title": node.get("title"), "body": node["body"], "branch": branch})
    first = [n["commit"] for n in node["start"]["nodes"]]
    return {"repo": repo, "number": node["number"], "branch": branch, "bot": by_bot(node["author"], branch, conf),
            "step": step, "final": final,
            "empty": first[0]["oid"] if first and first[0]["changedFilesIfAvailable"] == 0 else None,
            "opened": when(ready[0]["createdAt"] if ready else node["createdAt"]), "created": when(node["createdAt"]),
            "merged": when(node["mergedAt"]),
            "commits": [when(c["commit"]["committedDate"]) for c in node["commits"]["nodes"]
                        if c["commit"]["parents"]["totalCount"] < 2]}


def file_of(run):
    """The name of a run's workflow file without its ending."""
    return re.split(r"[/@]", (run.get("path") or "").removeprefix(".github/workflows/"))[0].rsplit(".", 1)[0]


def fetch_runs(repo, since, until, conf, gh=_gh):
    """The workflow runs of pull requests without the gates, from two weeks before the period: a pull request can open
    before it."""
    out, seen, start, page = [], 0, since - dt.timedelta(days=14), 1
    while True:
        got = gh(["api", f"repos/{ORG}/{repo}/actions/runs?event=pull_request&per_page=100&page={page}"
                         f"&created={start}..{until}"])
        if got["total_count"] > RUNS_LIMIT:
            raise RuntimeError(f"{repo}: {got['total_count']} runs, GitHub lists {RUNS_LIMIT}: use a shorter period")
        out += [{"workflow": r["name"], "branch": r["head_branch"], "sha": r["head_sha"], "attempt": r["run_attempt"],
                 "conclusion": r["conclusion"], "created": when(r["created_at"])} for r in got["workflow_runs"]
                if file_of(r) not in conf["gate_workflows"]]
        seen += len(got["workflow_runs"])
        if seen >= got["total_count"] or not got["workflow_runs"]:
            return out
        page += 1


# ---------------------------------------------------------------- one pull request
def first_ci(p, runs):
    """("pass" | "fail" | "unknown" | None, the workflows that failed) for the first commit that CI ran on."""
    mine = sorted((r for r in runs if r["branch"] == p["branch"]
                   and p["created"] - dt.timedelta(minutes=1) <= r["created"] < p["merged"]), key=lambda r: r["created"])
    mine = [r for r in mine if r["conclusion"] not in ("skipped", "neutral") and r["sha"] != p["empty"]]
    if not mine:
        return None, []
    first = [r for r in mine if r["sha"] == mine[0]["sha"]]
    bad = sorted({r["workflow"] for r in first if r["attempt"] > 1
                  or r["conclusion"] in ("failure", "timed_out", "startup_failure")})
    if bad:
        return "fail", bad
    return ("pass" if all(r["conclusion"] == "success" for r in first) else "unknown"), []


def reworked(p):
    return any(c > p["opened"] for c in p["commits"])


# ---------------------------------------------------------------- steps
def item_pulls(item):
    return [(RENAMED.get(r, r), int(n)) for r, n in PULL.findall(str(item.get("pr") or ""))]


def step_pulls(items, done):
    """{step: {(repo, number)}} of the finished steps: marked done, and no item still open."""
    out, still_open = {}, set()
    for i in items:
        sid = str(i.get("step"))
        if i.get("state") == "merged":
            out.setdefault(sid, set()).update(item_pulls(i))
        elif i.get("state") != "dropped":
            still_open.add(sid)
    return {s: p for s, p in out.items() if p and s in done and s not in still_open}


def v3_step_pulls(pulls, every):
    """{(repo, step): {(repo, number)}} of the steps whose final pull request is in `pulls`. `every` gives all pull requests
    of a repository, because the first ones of a step can have merged before the period."""
    out = {}
    for repo, sid in {(p["repo"], p["step"]) for p in pulls if p["final"]}:
        out[repo, sid] = {(repo, q["number"]) for q in every(repo) if q["merged"] and G.step_of(q)[0] == sid}
    return out


def step_rows(steps, pulls, usage, usage_from=None):
    """One row per finished step whose pull requests all merged in the period. A pull request opened on or before the
    first day of the usage records may have work from before them, so its step's tokens are not measured."""
    by_key, rows = {(p["repo"], p["number"]): p for p in pulls}, []
    for sid, keys in steps.items():
        mine = [by_key[k] for k in sorted(keys) if k in by_key]
        if len(mine) < len(keys):
            continue
        used = [usage.get((p["repo"], p["branch"])) if str(p["created"].date()) > (usage_from or "") else None
                for p in mine]
        rows.append({"step": sid, "pulls": len(mine),
                     "hours": hours(min(p["opened"] for p in mine), max(p["merged"] for p in mine)),
                     "tokens": sum(used) if all(used) else None})
    return rows


def read_usage(path, until):
    """{(repo, branch): tokens} from the database that tl-platform's observability/claude-code/usage.py writes."""
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        rows = db.execute("select repo, branch, sum(input + output + cache_read + cache_write) from request "
                          "where day <= ? group by repo, branch", (str(until),)).fetchall()
        first = db.execute("select min(day) from request").fetchone()[0]
    finally:
        db.close()
    return {(r, b): t for r, b, t in rows if b and b != "main"}, first


# ---------------------------------------------------------------- the report
def hours(a, b):
    return (b - a).total_seconds() / 3600


def p90(values):
    """The smallest value that at least 90% of the values do not exceed."""
    return sorted(values)[math.ceil(0.9 * len(values)) - 1]


def duration(h):
    if h < 1:
        return f"{h * 60:.0f} min"
    return f"{h:.1f} h" if h < 48 else f"{h / 24:.1f} days"


def spread(values, show):
    if not values:
        return NOT_MEASURED
    return f"median {show(statistics.median(values))}, 90% within {show(p90(values))} (n = {len(values)})"


def share(part, whole):
    return f"{100 * part / whole:.0f}% ({part} of {whole})" if whole else NOT_MEASURED


def millions(n):
    return f"{n / 1e6:.1f}M"


def summary(pulls, runs, days):
    """The numbers of a group of pull requests; bots are counted apart."""
    people = [p for p in pulls if not p["bot"]]
    ci = [first_ci(p, runs[p["repo"]]) for p in people]
    verdicts = [v for v, _ in ci]
    failed = {}
    for _, names in ci:
        for n in names:
            failed[n] = failed.get(n, 0) + 1
    passed, missed = verdicts.count("pass"), verdicts.count("fail")
    return {"merged": len(people), "bots": len(pulls) - len(people), "per_day": len(people) / days,
            "review": [hours(p["opened"], p["merged"]) for p in people], "ci": share(passed, passed + missed),
            "unknown": verdicts.count("unknown"), "rework": share(sum(map(reworked, people)), len(people)),
            "failed": failed}


def cost(rows):
    """The tokens of a group of steps."""
    tokens = [r["tokens"] for r in rows if r["tokens"]]
    rest = f"; {NOT_MEASURED} for the other {len(rows) - len(tokens)}" if tokens else ""
    return spread(tokens, millions) + rest


def step_order(sid):
    return [int(n) if n.isdigit() else n for n in re.findall(r"\d+|[a-z]+", sid)]


def code(text):
    """Any text as one piece of inline code, so that nothing in it is Markdown."""
    return "`" + " ".join(str(text).replace("`", "'").split()) + "`"


LOG_COLUMNS = (("Started", "start"), ("UAT rejections", "uat-rejected"), ("Verifier escapes", "escape"),
               ("Circuit breaker", "breaker"), ("Stops", "stop"), ("Rate-limit pauses", "rate-limit"))


def log_part(events, since, until):
    """(UAT rejections, verifier escapes, the section) from the factory log; `events` is None when there is no log."""
    if events is None:
        return NOT_MEASURED, NOT_MEASURED, ["There is no factory log on this computer."]
    mine = [e for e in events if in_period(e["time"].astimezone(dt.timezone.utc), since, until)]
    found = {name: [e for e in mine if e["event"] == name] for _, name in LOG_COLUMNS}
    first = min((e["time"].astimezone(dt.timezone.utc).date() for e in events), default=None)
    out = [f"The log is local to this computer. Its first line is from {first}." if first else "The log is empty.", "",
           f"| Repository | {' | '.join(title for title, _ in LOG_COLUMNS)} |", "| --- |" + " --- |" * len(LOG_COLUMNS)]
    for repo in sorted({e["repository"] for e in mine}):
        counts = [sum(e["repository"] == repo for e in found[name]) for _, name in LOG_COLUMNS]
        out.append(f"| `{repo}` | {' | '.join(map(str, counts))} |")
    if not mine:
        out.append("| – |" + " 0 |" * len(LOG_COLUMNS))
    told = [e for e in mine if e["event"] in ("uat-rejected", "escape")]
    if told:
        out += ["", "The UAT rejections and the verifier escapes:", ""]
        out += [f"- {e['time'].astimezone(dt.timezone.utc):%Y-%m-%d}, `{e['repository']}`"
                + (f" {e['step']}" if e["step"] else "") + f", {e['event']}: {code(e['cause'] or 'no cause given')}" for e in told]
    steps = len({(e["repository"], e["step"]) for e in found["escape"]})
    escapes = f"{len(found['escape'])}" + (f", in {steps} step{'s' if steps > 1 else ''}" if steps else "")
    return str(len(found["uat-rejected"])), escapes, out


def render(pulls, runs, steps, v3_steps, events, usage_from, since, until):
    """`steps` are the rows of v2's steps, `v3_steps` those of the v3 layout, named (repository, step)."""
    days = (until - since).days + 1
    total, rows = summary(pulls, runs, days), sorted(steps, key=lambda r: step_order(r["step"]))
    v3_rows = sorted(v3_steps, key=lambda r: (r["step"][0], step_order(r["step"][1])))
    every = rows + v3_rows
    rejected, escapes, log = log_part(events, since, until)
    out = [f"Period: {since} to {until} (UTC), {days} days. Pull requests opened by bots are not in the numbers "
           f"({total['bots']} merged).", "", "| Metric | Value |", "| --- | --- |",
           f"| Lead time per step | {spread([r['hours'] for r in every], duration)} |",
           f"| Review time per pull request | {spread(total['review'], duration)} |",
           f"| CI first pass | {total['ci']}; {total['unknown']} left out |", f"| Rework | {total['rework']} |",
           f"| Merged per day | {total['per_day']:.1f} (n = {total['merged']}) |", f"| Tokens per step | {cost(every)} |",
           f"| UAT rejections | {rejected} |", f"| Verifier escapes | {escapes} |", "",
           f"Usage records start on {usage_from}." if usage_from else "No usage records were given.", "",
           "### Definitions", ""]
    out += [f"- **{name}:** {text}." for name, text in DEFINITIONS]
    out += ["", "### By repository", "", "| Repository | Merged | By bots | CI first pass | Rework | Review time |",
            "| --- | --- | --- | --- | --- | --- |"]
    for repo in sorted(runs):
        s = summary([p for p in pulls if p["repo"] == repo], runs, days)
        out.append(f"| `{repo}` | {s['merged']} | {s['bots']} | {s['ci']} | {s['rework']} | {spread(s['review'], duration)} |")
    out += ["", "### What failed CI first", "", "| Workflow | Pull requests |", "| --- | --- |"]
    out += [f"| `{n}` | {c} |" for n, c in sorted(total["failed"].items(), key=lambda kv: (-kv[1], kv[0]))] or ["| – | 0 |"]
    out += ["", "### From the factory log", "", *log]
    if v3_rows:
        out += ["", "### Steps in the v3 layout, by repository", "", "| Repository | Lead time per step | Tokens per step |",
                "| --- | --- | --- |"]
        for repo in sorted({r["step"][0] for r in v3_rows}):
            mine = [r for r in v3_rows if r["step"][0] == repo]
            out.append(f"| `{repo}` | {spread([r['hours'] for r in mine], duration)} | {cost(mine)} |")
    out += ["", "### By step", "", "| Step | Pull requests | Lead time | Tokens |", "| --- | --- | --- | --- |"]
    out += [f"| {r['step'] if isinstance(r['step'], str) else '`{}` {}'.format(*r['step'])} | {r['pulls']} | "
            f"{duration(r['hours'])} | {millions(r['tokens']) if r['tokens'] else NOT_MEASURED} |" for r in every]
    return "\n".join(out)


def put(page, text):
    """The page with the part between the markers replaced."""
    if page.count(BEGIN) != 1 or page.count(END) != 1:
        raise ValueError(f"the page needs one line {BEGIN} and one line {END}")
    return page[:page.index(BEGIN) + len(BEGIN)] + "\n\n" + text + "\n\n" + page[page.index(END):]


def measure(repos, items, done, events, conf, every, since, until, usage_db=None, gh=_gh):
    """`repos` are always reported; the ones of v2's hand-off items are added. `every` is github_lib's `pulls`."""
    steps = step_pulls(items, done)
    repos = sorted(set(repos) | {r for keys in steps.values() for r, _ in keys})
    pulls = [p for r in repos for p in fetch_pulls(r, since, until, conf, gh)]
    runs = {r: fetch_runs(r, since, until, conf, gh) for r in repos}
    usage, usage_from = read_usage(usage_db, until) if usage_db else ({}, None)
    rows, v3_rows = (step_rows(s, pulls, usage, usage_from) for s in (steps, v3_step_pulls(pulls, every)))
    return render(pulls, runs, rows, v3_rows, events, usage_from, since, until)
