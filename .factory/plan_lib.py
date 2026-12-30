# Generated from `tl-product-ideas` (.factory/plan_lib.py), do not edit here.
"""The backlog of a repository: reads and checks docs/plan/ (docs/v3/backlog-layout.md). No network.

A plan is {"schema", "wave", "shared", "finished_before", "steps": {id: step}, "milestones": {id: milestone}, "errors"}.
A plan with errors is never worked from: the caller shows them and starts nothing.

central() gives the plan of docs/v3/plan/ the same shape: a task (four-part number) takes the place of a step and its
phase (three-part) that of a milestone. plan_schema_lib.py reads and checks its files.
"""
import os
import re
import subprocess

import yaml

SCHEMA = 1  # this version and the one before it are read
TIERS = {"P0", "P1", "P2", "P3"}
MAX_STEPS = 8
STEP = re.compile(r"^\d+\.\d+\.\d+$")
MILESTONE = re.compile(r"^m[1-9]\d*$")
ID = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
DECISION = re.compile(r"^(ADR-\d{3}|D-\d+)$")  # D-nn until step 9 of the build plan has reached every repository
NEEDS = {"step": re.compile(r"^(?P<step>\d+\.\d+\.\d+)$"),
         "remote": re.compile(r"^(?P<repo>[\w.-]+)#(?P<step>\d+\.\d+\.\d+)$"),
         "version": re.compile(r"^(?P<repo>[\w.-]+?)(/(?P<component>[\w.-]+))?>=(?P<version>\d+(\.\d+){0,2})$"),
         "contract": re.compile(r"^contract:(?P<repo>[\w.-]+)/(?P<name>[a-z0-9-]+)$")}
# In the central plan three parts are a phase, not a step.
CENTRAL_NEEDS = {"task": re.compile(r"^(?P<task>\d+\.\d+\.\d+\.\d+)$"),
                 "phase": re.compile(r"^(?P<phase>\d+\.\d+\.\d+)$"),
                 "version": NEEDS["version"], "contract": NEEDS["contract"]}


def step_key(sid):
    """1.2.10 sorts after 1.2.9."""
    return [int(n) for n in sid.split(".")]


def milestone_key(mid):
    return int(mid[1:])


def need(text, forms=NEEDS):
    """("step" | "remote" | "version" | "contract", its parts), or (None, {})."""
    for kind, pattern in forms.items():
        m = pattern.match(text)
        if m:
            return kind, m.groupdict()
    return None, {}


def central_need(text):
    """("task" | "phase" | "version" | "contract", its parts) of a need in the central plan, or (None, {})."""
    return need(text, CENTRAL_NEEDS)


# ---------------------------------------------------------------- files
def read_folder(folder):
    """{path inside the folder: text} of the Markdown files on disk."""
    out = {}
    for base, _, names in os.walk(folder):
        for n in names:
            if n.endswith(".md"):
                p = os.path.join(base, n)
                with open(p, encoding="utf-8") as f:
                    out[os.path.relpath(p, folder).replace(os.sep, "/")] = f.read()
    return out


def read_ref(clone, ref, folder, ends=(".md",)):
    """The same from a commit, such as origin/main: only what has merged is approved. `ends` picks other files."""
    def git(*args, data=None):
        r = subprocess.run(["git", "-C", clone, *args], input=data, capture_output=True)
        if r.returncode:
            raise OSError(r.stderr.decode("utf-8", "replace").strip()[:200])
        return r.stdout
    names = [n for n in git("ls-tree", "-r", "-z", "--name-only", ref, "--", folder).decode("utf-8").split("\0")
             if n.endswith(tuple(ends))]
    raw, out, at = git("cat-file", "--batch", data="".join(f"{ref}:{n}\n" for n in names).encode()), {}, 0
    for n in names:
        end = raw.index(b"\n", at)
        size = int(raw[at:end].split()[-1])
        out[n[len(folder) + 1:]] = raw[end + 1:end + 1 + size].decode("utf-8").replace("\r\n", "\n")
        at = end + 1 + size + 1
    return out


def front_matter(text):
    """(fields, body), or (None, text) when there are none."""
    parts = text.split("---\n", 2)
    if len(parts) < 3 or parts[0].strip():
        return None, text
    try:
        fields = yaml.safe_load(parts[1])
    except yaml.YAMLError:
        return None, text
    return (fields, parts[2]) if isinstance(fields, dict) else (None, text)


def section(body, heading):
    """The text under a `## ` heading, or nothing."""
    m = re.search(rf"^## {re.escape(heading)}[ \t]*\n(.*?)(?=^## |\Z)", body, re.M | re.S)
    return m.group(1).strip() if m else ""


# ---------------------------------------------------------------- paths
def _cut(path):
    """(the path up to its first wildcard, lower case as Windows compares; whether it has one)."""
    p = path.strip("/").lower()
    m = re.search(r"[*?\[]", p)
    return (p[:m.start()], True) if m else (p, False)


def overlap(a, b):
    """Whether two paths can name the same file. It may say yes too often, never no when they can."""
    (p, wild_p), (q, wild_q) = _cut(a), _cut(b)
    if wild_p and wild_q:
        return p.startswith(q) or q.startswith(p)
    if wild_p or wild_q:
        pattern, plain = (p, q) if wild_p else (q, p)
        return plain.startswith(pattern) or pattern.startswith(plain + "/")
    return p == q or p.startswith(q + "/") or q.startswith(p + "/")


def covers(outer, inner):
    """Whether everything that inner names is surely inside outer."""
    (p, wild_p), (q, wild_q) = _cut(outer), _cut(inner)
    if outer.strip("/").lower() == inner.strip("/").lower():
        return True
    if wild_p:
        tail = outer.strip("/").lower()[len(p):]
        return tail == "**" and q.startswith(p)
    return q.startswith(p + "/")


def clashes(paths_a, paths_b, shared=()):
    """The pairs of paths that overlap, without the files that every step may change."""
    def own(paths):
        return [p for p in paths if not any(covers(s, p) for s in shared)]
    return [(a, b) for a in own(paths_a) for b in own(paths_b) if overlap(a, b)]


def _path_errors(where, paths):
    if not isinstance(paths, list) or not all(isinstance(p, str) and p.strip() for p in paths):
        return [f"{where}: paths is not a list of paths"]
    return [f"{where}: path {p} is not relative to the repository's root" for p in paths
            if p.startswith("/") or "\\" in p or ":" in p or ".." in p.split("/")]


# ---------------------------------------------------------------- the plan
def _texts(value):
    return [str(v) for v in value] if isinstance(value, list) else None


def _step(rel, fields, body, wave):
    """(the step, errors) of one step file."""
    sid, errs = str(fields.get("step")), []
    if not STEP.match(sid):
        return None, [f"{rel}: step {sid} is not wave.lane.step"]
    lane, name = rel.split("/")
    if not (lane.startswith(sid.rsplit(".", 1)[0] + "-") and name.startswith(sid + "-")):
        errs.append(f"{rel}: step {sid} belongs in {sid.rsplit('.', 1)[0]}-<name>/{sid}-<name>.md")
    if sid.split(".")[0] != wave:
        errs.append(f"{rel}: step {sid} is not of wave {wave}")
    if not fields.get("title"):
        errs.append(f"{rel}: no title")
    if fields.get("tier") not in TIERS:
        errs.append(f"{rel}: tier {fields.get('tier')}")
    if fields.get("done"):
        errs.append(f"{rel}: done is a state, and no file holds one")
    checks = re.findall(r"^- \[[ x]\] (.+?)\s*$", section(body, "Done when"), re.M)
    if not checks:
        errs.append(f"{rel}: no Done when checklist")
    needs, acceptance = _texts(fields.get("needs") or []), _texts(fields.get("acceptance") or [])
    if needs is None or acceptance is None:
        errs.append(f"{rel}: needs and acceptance are lists")
    errs += [f"{rel}: need {n} has none of the four forms" for n in needs or [] if not need(n)[0]]
    paths, items = fields.get("paths") or [], fields.get("items") or []
    errs += _path_errors(rel, paths)
    good, seen = [], set()
    for i in items if isinstance(items, list) else [None]:
        if not isinstance(i, dict) or not ID.match(str(i.get("id"))) or not i.get("goal"):
            errs.append(f"{rel}: an item needs an id in kebab-case and a goal")
            continue
        iid, own = str(i["id"]), i.get("paths") or []
        bad = _path_errors(f"{rel}: item {iid}", own)
        errs += bad
        if not bad:
            errs += [f"{rel}: item {iid}: path {p} is outside the step's paths" for p in own
                     if not any(covers(s, p) for s in paths if isinstance(s, str))]
        if iid in seen:
            errs.append(f"{rel}: item {iid} is there twice")
        seen.add(iid)
        good.append({"id": iid, "goal": str(i["goal"]), "paths": own})
    return {"id": sid, "title": str(fields.get("title") or ""), "tier": fields.get("tier"), "needs": needs or [],
            "condition": str(fields.get("condition") or ""), "paths": paths, "acceptance": acceptance or [],
            "items": good, "done_when": checks, "body": body, "file": rel}, errs


def _milestone(rel, fields, body):
    mid, errs = str(fields.get("milestone")), []
    if not MILESTONE.match(mid):
        return None, [f"{rel}: milestone {mid} is not m<number>"]
    if not rel.split("/")[1].startswith(mid + "-"):
        errs.append(f"{rel}: milestone {mid} belongs in milestones/{mid}-<name>.md")
    lists = {k: _texts(fields.get(k) or []) for k in ("steps", "fixes", "decisions")}
    errs += [f"{rel}: {k} is not a list" for k, v in lists.items() if v is None]
    lists = {k: v or [] for k, v in lists.items()}
    if not lists["steps"]:
        errs.append(f"{rel}: no steps")
    if len(lists["steps"]) > MAX_STEPS:
        errs.append(f"{rel}: {len(lists['steps'])} steps, at most {MAX_STEPS} can be reviewed in one sitting")
    errs += [f"{rel}: {d} is not a decision such as ADR-032" for d in lists["decisions"] if not DECISION.match(d)]
    if not fields.get("title"):
        errs.append(f"{rel}: no title")
    return {"id": mid, "title": str(fields.get("title") or ""), **lists, "body": body, "file": rel}, errs


def _circles(steps):
    errs, state = [], {}

    def visit(sid, path):
        if state.get(sid) == "done" or sid not in steps:
            return
        if sid in path:
            errs.append("the needs go in a circle: " + " > ".join([*path[path.index(sid):], sid]))
            return
        for n in steps[sid]["needs"]:
            if need(n)[0] == "step":
                visit(n, [*path, sid])
        state[sid] = "done"

    for sid in steps:
        visit(sid, [])
    return errs


def load(files):
    """The plan of {path: text}; every problem is in its "errors"."""
    top, _ = front_matter(files.get("README.md", ""))
    errs, steps, milestones = [], {}, {}
    if top is None:
        return {"errors": ["README.md: no front matter with schema and wave"], "steps": {}, "milestones": {},
                "shared": [], "finished_before": set(), "schema": None, "wave": None}
    schema, wave = top.get("schema"), str(top.get("wave"))
    if schema not in {SCHEMA, SCHEMA - 1} or schema == 0:
        errs.append(f"README.md: schema {schema} cannot be read by this version of the factory (schema {SCHEMA})")
    if not wave.isdigit():
        errs.append(f"README.md: wave {wave} is not a number")
    shared, before = top.get("shared") or [], _texts(top.get("finished_before") or [])
    errs += _path_errors("README.md: shared", shared)
    errs += [f"README.md: finished_before: {s} is not a step" for s in before or [] if not STEP.match(s)]
    for rel in sorted(files):
        folder, _, name = rel.rpartition("/")
        if not folder or "/" in folder or name == "README.md" or folder in ("contracts", "data-models"):
            continue
        fields, body = front_matter(files[rel])
        if fields is None:
            errs.append(f"{rel}: no front matter")
            continue
        one, bad = _milestone(rel, fields, body) if folder == "milestones" else _step(rel, fields, body, wave)
        errs += bad
        if one:
            into = milestones if folder == "milestones" else steps
            if one["id"] in into:
                errs.append(f"{rel}: {one['id']} is also in {into[one['id']]['file']}")
            into[one["id"]] = one
    steps = dict(sorted(steps.items(), key=lambda kv: step_key(kv[0])))
    milestones = dict(sorted(milestones.items(), key=lambda kv: milestone_key(kv[0])))
    known, where = set(steps) | set(before or []), {}
    for s in steps.values():
        errs += [f"{s['file']}: needs {n}, which is no step here" for n in s["needs"]
                 if need(n)[0] == "step" and n not in known]
    for m in milestones.values():
        for sid in m["steps"] + m["fixes"]:
            if sid not in steps:
                errs.append(f"{m['file']}: {sid} is no step here")
            elif sid in where:
                errs.append(f"{m['file']}: {sid} is already in {where[sid]}")
            where.setdefault(sid, m["id"])
    for s in steps.values():
        s["milestone"] = where.get(s["id"])
    return {"schema": schema, "wave": wave, "shared": shared if isinstance(shared, list) else [],
            "finished_before": set(before or []), "steps": steps, "milestones": milestones,
            "errors": errs + _circles(steps)}


# ---------------------------------------------------------------- the central plan
def central(entries):
    """The plan of the entries of a central plan without errors (plan_schema_lib.entries()). A task keeps its repository,
    the files of its wave that every task there may change, and `after`: the tasks that it waits for."""
    ordered = sorted(entries, key=step_key)
    phases = {n: {"id": n, "title": entries[n]["fields"]["title"], "needs": entries[n]["fields"]["needs"], "steps": [],
                  "fixes": [], "decisions": entries[n]["fields"].get("decisions", []), "body": entries[n]["body"],
                  "file": entries[n]["path"]}
              for n in ordered if entries[n]["level"] == "phase"}
    tasks = {}
    for number in (n for n in ordered if entries[n]["level"] == "task"):
        entry, fields = entries[number], entries[number]["fields"]
        wave, phase = entries[number.split(".")[0]]["fields"], number.rsplit(".", 1)[0]
        phases[phase]["steps"].append(number)
        tasks[number] = {"id": number, "title": fields["title"], "milestone": phase, "repo": fields["repo"],
                         "type": fields["type"], "priority": fields["priority"],
                         "shared": wave.get("shared", []) if fields["repo"] == wave["repo"] else [],
                         "needs": list(dict.fromkeys([*phases[phase]["needs"], *fields["needs"]])),
                         "condition": fields.get("condition", ""), "paths": fields["paths"],
                         "acceptance": fields["acceptance"], "items": [], "approved": fields.get("approved"),
                         "tested": fields.get("tested"), "body": entry["body"], "file": entry["path"],
                         "done_when": re.findall(r"^- \[[ xX]\] (.+?)\s*$", section(entry["body"], "Done when"), re.M)}
    for task in tasks.values():
        task["after"] = []
        for text in task["needs"]:
            kind, parts = central_need(text)
            if kind == "task":
                phase = tasks[parts["task"]]["milestone"]  # of another phase, it means that whole phase
                task["after"] += [text] if phase == task["milestone"] else phases[phase]["steps"]
            elif kind == "phase":
                task["after"] += phases[text]["steps"]
    return {"schema": 2, "wave": None, "shared": [], "finished_before": set(), "steps": tasks, "milestones": phases,
            "errors": []}
