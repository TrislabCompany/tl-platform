# Generated from `tl-product-ideas` (.factory/check_lib.py), do not edit here.
"""`factory check`: what a script can judge without a reviewer (docs/v3/quality-gates.md, sections 4 and 5).

It reads the files of this working tree: the backlog, the acceptance workflows, and in the headquarters the decisions
and the catalog fields that only a person changes. With a pull request it also judges its `Step:` line and its branch.
The comparison with the private list is in public_lib.py. Every function returns its problems as lines.
"""
import fnmatch
import glob
import os
import re

import yaml

import builder_lib as B
import gates_lib
import github_lib as G
import plan_lib as P
from waves_lib import PLAN, git

SPEC_BRANCH = re.compile(r"^spec-(m[1-9]\d*)-[a-z0-9][a-z0-9-]*$")
STEP_BRANCH = re.compile(r"^(\d+\.\d+\.\d+)-(.+)$")
REVERT_BRANCH = re.compile(r"^revert-(\d+\.\d+\.\d+\.\d+)(-\d+)?$")
TASK_NAMES = re.compile(r" \[[^\[\]]+ / [^\[\]]+ / [^\[\]]+\]$")  # the names at the end of a task's title, for people
SECRET = re.compile(r"\bsecrets\b\s*(?:\.\s*(?P<dot>[\w-]+)|\[\s*'(?P<key>[\w-]+)'\s*\])?", re.I)
EXPRESSION = re.compile(r"\$\{\{(.*?)\}\}", re.S)
STATUS = re.compile(r"^\| \*\*Status\*\* \| `(\w+)", re.M)
SUMMARY = re.compile(r"^\| \*\*Public summary\*\* \|[ \t]*(.*?)[ \t]*\|[ \t]*$", re.M)
SUMMARY_LENGTH = 400  # one or two sentences
CATALOGS = {"product-saas/catalog.yaml": "products", "product-website/catalog.yaml": "websites",
            "product-webapp/catalog.yaml": "webapps"}
PERSON_FIELDS = ("go_decided", "score", "priority")
DECISIONS = "docs/v3/decisions"
OLD_NUMBER = re.compile(r"(?<![\w-])D-\d{2}(?!\w)|\bdecisions/d-\d{2}-|(?<![\w/-])d-\d{2}(?![\w-])")
MAPPED = re.compile(r"^\| D-(\d{2}) \| (?:\[[^\]]+\]\(([^)#]+)[^)]*\)|–) \|", re.M)
# What keeps the old decision numbers (D-nn): archives, records of a day, the map itself, and v2's generators.
ARCHIVE = re.compile(r"^(docs/(v1|v2|decisions)/|docs/v3/history/|docs/v3/decisions/map\.md$"
                     r"|docs/v3/software-factory/build-plan\.md$|docs/v3/(cutover|baseline-v2)\.md$"
                     r"|product-[a-z]+/.+/tasks/|product-saas/roadmap/\d{4}-|scripts/(roadmap|factory)_lib\.py$)")


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


# ---------------------------------------------------------------- the backlog
def folders(top, conf, repo):
    """The folders that hold a backlog of this repository, the plans of products without a repository included."""
    out = [w.get("folder", PLAN) for w in conf["waves"] if w["repo"] == repo] + [PLAN]
    if repo == conf["headquarters"]:
        out += [os.path.relpath(os.path.dirname(p), top).replace(os.sep, "/")
                for p in sorted(glob.glob(os.path.join(top, "product-*", "**", "plan", "README.md"), recursive=True))]
    return [f for f in dict.fromkeys(out) if P.read_folder(os.path.join(top, f))]


def backlogs(top, conf, repo):
    """({folder: plan}, problems)."""
    plans = {f: P.load(P.read_folder(os.path.join(top, f))) for f in folders(top, conf, repo)}
    return plans, [f"{f}/{e}" if ".md" in e.split(":")[0] else f"{f}: {e}" for f, p in plans.items() for e in p["errors"]]


# ---------------------------------------------------------------- the acceptance workflows
def _strings(value):
    """Every text in a parsed YAML value, the keys included."""
    if isinstance(value, dict):
        return [s for k, v in value.items() for s in [str(k), *_strings(v)]]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return [value] if isinstance(value, str) else []


def _secrets(value):
    """The secrets that a part of a workflow reads. GitHub's own token of the run is no secret of an integration."""
    out = []
    for text in _strings(value):
        for expression in EXPRESSION.findall(text):
            for m in SECRET.finditer(expression):
                name = m.group("dot") or m.group("key") or "all secrets"
                if name.upper() != "GITHUB_TOKEN":
                    out.append(name)
    return out


def _passed(job):
    """The secrets that a job hands to the workflow it calls."""
    given = job.get("secrets")
    if given == "inherit":
        return ["all secrets"]
    return list(given) if isinstance(given, dict) else []


def acceptance_workflows(top, check):
    """(how many workflows run acceptance tests, problems). A job runs them when it has the name of the acceptance check or
    uses tests/acceptance; in a file named acceptance*, and in a workflow that such a job calls here, every job does."""
    folder, files, out = os.path.join(top, ".github", "workflows"), {}, []
    for path in sorted(glob.glob(os.path.join(folder, "*.yml")) + glob.glob(os.path.join(folder, "*.yaml"))):
        name = os.path.basename(path)
        try:
            files[name] = yaml.safe_load(_read(path))
            if not isinstance(files[name], dict) or not isinstance(files[name].get("jobs"), dict):
                raise ValueError
        except (yaml.YAMLError, ValueError):
            files[name] = None
            out.append(f".github/workflows/{name}: cannot be read as a workflow, so it may hide a secret")
    todo, whole, found = [], {n for n in files if n.startswith("acceptance")}, {}
    todo += whole
    for name, flow in files.items():
        for jid, job in (flow or {"jobs": {}})["jobs"].items():
            if isinstance(job, dict) and (check in (jid, job.get("name")) or any("tests/acceptance" in s for s in _strings(job))):
                found.setdefault(name, set()).add(jid)
    todo += [n for n in found if n not in whole]
    for name in todo:  # grows while it runs: a called workflow is added
        flow = files.get(name)
        if not flow:
            continue
        # YAML reads the key `on` as true; `env` and `on` of the file apply to every job
        names = [s for k, v in flow.items() if k != "jobs" for s in _secrets(v)]
        for jid, job in flow["jobs"].items():
            if not isinstance(job, dict) or name not in whole and jid not in found.get(name, ()):
                continue
            names += _secrets(job) + _passed(job)
            called = str(job.get("uses") or "")
            if called.startswith("./.github/workflows/") and os.path.basename(called) not in whole:
                whole.add(os.path.basename(called))
                todo.append(os.path.basename(called))
        out += [f".github/workflows/{name}: the acceptance tests get a secret ({s}): use the contract fake"
                for s in dict.fromkeys(names)]
    return len({n for n in todo if files.get(n)}), list(dict.fromkeys(out))


# ---------------------------------------------------------------- a pull request
def _of_task(pull, number, repo, tasks):
    """Why a pull request on the branch of a task of the central plan is wrong. `tasks` is {number: its repository} where
    the central plan is here, else None."""
    out = []
    if G.STEP_LINE.search(pull["body"] or ""):
        out.append("a pull request of a task has no Step: line")
    title = pull.get("title") or ""
    found = G.TASK_TITLE.match(title)
    if not found or found.group(1) != number or not TASK_NAMES.search(title):
        out.append(f"its title is not `<type>({number}): <what> [<wave> / <lane> / <phase>]`")
    if tasks is not None and number not in tasks:
        out.append(f"task {number} is not in the plan")
    elif tasks is not None and tasks[number] != repo:
        out.append(f"task {number} changes {tasks[number]}, not {repo}")
    return out


def pull_request(pull, plans, conf, repo, tasks=None):
    """Why the `Step:` line and the branch of a pull request are wrong, or for a task of the central plan (`tasks`, see
    _of_task) its branch and title. `pull` is an answer of GitHub.pull()."""
    branch, body = pull["branch"], pull["body"] or ""
    task = G.TASK_BRANCH.match(branch)
    if task:
        return _of_task(pull, task.group(1), repo, tasks)
    taken_out = REVERT_BRANCH.match(branch)
    if taken_out:  # `uat reject --revert` of a task, which is no work of that task
        number = taken_out.group(1)
        return [] if (pull["title"] or "").startswith(f"revert: {number} ") else \
            [f"the branch {branch} takes task {number} out of main, so its title starts with `revert: {number} `"]
    lines, named, spec = list(G.STEP_LINE.finditer(body)), STEP_BRANCH.match(branch), SPEC_BRANCH.match(branch)
    if branch.startswith("spec-"):
        if lines:
            return ["a spec pull request has no Step: line"]
        if not spec:
            return [f"the branch {branch} is not spec-<milestone>-<topic>, such as spec-m1-quotes"]
        known = any(spec.group(1) in p["milestones"] for p in plans.values())
        return [] if known else [f"the branch {branch} names {spec.group(1)}, which is no milestone here"]
    if not lines and not named:
        if any(fnmatch.fnmatchcase(branch, pattern) for pattern in conf["branches_without_step"]):
            return []
        if repo == conf["headquarters"] or repo in conf["person_merges"]:
            return []  # business records and the onboarding of products belong to no step
        return ["it has no line `Step: <step>`, and its branch is not <step>-<topic>"]
    if not lines:
        return [f"its branch is of step {named.group(1)}, but its text has no line `Step: {named.group(1)}`"
                " (with ` final` when it is the last one of the step)"]
    if len(lines) > 1:
        return ["it has more than one Step: line"]
    sid, final = lines[0].group(1), bool(lines[0].group(2))
    if not named or named.group(1) != sid:
        return [f"it says Step: {sid}, but its branch is {branch}"]
    step = next((p["steps"][sid] for p in plans.values() if sid in p["steps"]), None)
    if not step:
        return [f"step {sid} is not in the backlog"]
    item = named.group(2) if step["items"] else None
    if item and item not in {i["id"] for i in step["items"]}:
        return [f"step {sid} has items, and {item} is none of them: the branch is <step>-<item>"]
    if item and final != B.is_final(step, item):
        last = step["items"][-1]["id"]
        return [f"only the last item of a step is final, and that is {last}" if final else
                f"{item} is the last item of step {sid}: its line is `Step: {sid} final`"]
    return []


# ---------------------------------------------------------------- the headquarters
def decisions(top, denied=None):
    """(how many decisions, problems): every decision has a public summary, free of private data.
    `denied` finds private data in a text, as public_lib.find does."""
    paths, out = sorted(glob.glob(os.path.join(top, DECISIONS, "adr-*.md"))), []
    for path in paths:
        rel, text = f"{DECISIONS}/{os.path.basename(path)}", _read(path)
        status, summary = STATUS.search(text), SUMMARY.search(text)
        if not status:
            out.append(f"{rel}: no status")
        elif status.group(1) == "open":
            continue
        words = summary.group(1) if summary else ""
        if not words or words.startswith("<") or words == "TBD":
            out.append(f"{rel}: no public summary")
            continue
        if len(words) > SUMMARY_LENGTH:
            out.append(f"{rel}: the public summary has {len(words)} characters, at most {SUMMARY_LENGTH}")
        out += [f"{rel}: the public summary holds {what}: {hit}" for what, hit in (denied(words) if denied else [])]
    return len(paths), out


def archived(rel):
    """Whether a file keeps the old decision numbers."""
    return bool(ARCHIVE.match(rel))


def old_numbers(top):
    """The live files with an old decision number, whose text is out of date."""
    out = []
    for rel in filter(None, git(top, "ls-files", "-z").split("\0")):
        path = os.path.join(top, rel)
        if archived(rel) or os.path.islink(path) or not os.path.isfile(path):
            continue
        with open(path, "rb") as f:
            raw = f.read()
        if b"\0" in raw:  # a picture or another file that is no text
            continue
        lines = [i for i, line in enumerate(raw.decode("utf-8", "ignore").split("\n"), 1) if OLD_NUMBER.search(line)]
        if lines:
            out.append(f"{rel}:{lines[0]}: an old decision number ({len(lines)} lines): `product.py renumber --write`, or say it in words")
    return out


def decision_map(top):
    """Every old decision is in the map once, and what the map names exists."""
    folder = os.path.join(top, DECISIONS)
    old = [os.path.basename(p)[2:4] for p in sorted(glob.glob(os.path.join(top, "docs", "decisions", "d-*.md")))]
    if not os.path.exists(os.path.join(folder, "map.md")):
        return [f"{DECISIONS}/map.md is missing"] if old else []
    rows = MAPPED.findall(_read(os.path.join(folder, "map.md")))
    numbers = [n for n, _ in rows]
    out = [f"D-{n} is not in the map" for n in old if n not in numbers]
    out += [f"D-{n} is in the map {numbers.count(n)} times" for n in dict.fromkeys(numbers) if numbers.count(n) > 1]
    out += [f"D-{n}: there is no {path}" for n, path in rows if path and not os.path.exists(os.path.join(folder, path))]
    return [f"{DECISIONS}/map.md: {e}" for e in out]


def _entries(text, key, where):
    """{id: entry} of a catalog."""
    try:
        entries = (yaml.safe_load(text) or {})[key] or []
        out = {e["id"]: e for e in entries}
    except (yaml.YAMLError, KeyError, TypeError) as e:
        raise ValueError(f"{where} cannot be read as a catalog") from e
    if len(out) < len(entries):
        raise ValueError(f"{where} has an id twice")
    return out


def person_fields(top, base):
    """The changes since the commit `base` that only a person may merge: the go decision, score or priority of an entry."""
    out = []
    for rel, key in CATALOGS.items():
        path = os.path.join(top, rel)
        there = git(top, "ls-tree", "--name-only", base, "--", rel)
        old = _entries(git(top, "show", f"{base}:{rel}"), key, f"{rel} on main") if there else {}
        new = _entries(_read(path), key, rel) if os.path.exists(path) else {}
        for eid in dict.fromkeys([*old, *new]):
            for field in PERSON_FIELDS:
                a, b = old.get(eid, {}).get(field), new.get(eid, {}).get(field)
                if a != b:
                    out.append(f"{rel}: {eid}: {field} {'none' if a is None else a} -> {'none' if b is None else b}")
    return out


def base_of(top):
    """The commit where this branch left main."""
    try:
        return git(top, "merge-base", "origin/main", "HEAD")
    except OSError as e:
        raise ValueError(f"the branch cannot be compared with origin/main (fetch it with its history): {e}") from None


# ---------------------------------------------------------------- the command
def gates(top, gates_file):
    """(lines, problems): gates.yaml against .github/CODEOWNERS, which is generated from it."""
    try:
        team, entries = gates_lib.load(_read(gates_file))
        owners = os.path.join(top, ".github", "CODEOWNERS")
        if not os.path.exists(owners):
            return [], ["the repository has a gates.yaml but no .github/CODEOWNERS: `factory gates --write`"]
        bad = gates_lib.compare(team, entries, _read(owners), G.ORG)
    except (ValueError, OSError) as e:
        return [], [str(e)]
    return [f"{len(entries)} owned paths"], bad + (["run `factory gates --write`"] if bad else [])


def central_plan(top, conf):
    """(lines, problems) of docs/v3/plan/, which only the headquarters has."""
    import plan_schema_lib as S  # needs jsonschema, which no other repository has to have
    folder = os.path.join(top, S.PLAN)
    if not os.path.exists(os.path.join(folder, "README.md")):
        return [], []
    files = S.read_files(folder)
    try:
        bad = S.check(files, S.read_files(os.path.join(top, S.EVIDENCE), (".yaml",)), S.known(top, conf))
        bad = [f"{S.PLAN}/{e}" if not e.startswith(S.EVIDENCE) else e for e in bad]
        bad += S.stale_templates(top)
    except S.PlanError as e:
        return [], [str(e)]
    return [f"{S.PLAN}: {len(files)} files"], bad


def central_tasks(top):
    """{task of the central plan here: its repository}."""
    import plan_schema_lib as S
    found = S.entries(S.read_files(os.path.join(top, S.PLAN)))[0]
    return {n: e["fields"]["repo"] for n, e in found.items() if e["level"] == "task"}


def run(top, conf, repo, pull=None, denied=None, gates_file=None):
    """(what was read, problems, what only a person may merge)."""
    plans, bad = backlogs(top, conf, repo)
    flows, more = acceptance_workflows(top, conf["acceptance_check"])
    seen = [f"{f}: {len(p['steps'])} steps, {len(p['milestones'])} milestones" for f, p in plans.items()]
    seen, bad, person = (seen or ["no backlog in the v3 layout yet"]) + [f"{flows} acceptance workflows"], bad + more, []
    if gates_file and os.path.exists(gates_file):
        more, problems = gates(top, gates_file)
        seen, bad = seen + more, bad + problems
    if pull:
        seen.append(f"pull request #{pull['number']}")
        here = central_tasks(top) if repo == conf["headquarters"] and G.TASK_BRANCH.match(pull["branch"]) else None
        bad += [f"#{pull['number']}: {p}" for p in pull_request(pull, plans, conf, repo, here)]
    if repo == conf["headquarters"]:
        count, more = decisions(top, denied)
        seen.append(f"{count} decisions")
        bad += more + decision_map(top) + old_numbers(top)
        more, problems = central_plan(top, conf)
        seen, bad = seen + more, bad + problems
        try:
            person = person_fields(top, base_of(top))
        except (ValueError, OSError) as e:
            bad.append(str(e))
    return seen, bad, person
