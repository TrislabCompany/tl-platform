# Generated from `tl-product-ideas` (.factory/state_lib.py), do not edit here.
"""The state of every step, worked out from its plan and GitHub (docs/v3/backlog-layout.md, section 4). Writes nothing.

A unit is what one builder does: a step, or one item of a step. Only a unit can be started. In the central plan it is
a task (read_central): there the phases stand where a wave has milestones.
"""
import re

import github_lib as G
import plan_lib as P

DONE, REVIEW, WORK, READY, BLOCKED, UNKNOWN = "done", "in review", "in progress", "ready", "blocked", "unknown"
BUILT, TESTED, REJECTED, APPROVED = "built", "in UAT", "rejected", "approved"  # of a milestone
MERGED, ACCEPTED = "merged", "tested"  # of a phase of the central plan
ORDER = (REVIEW, WORK, READY, BLOCKED, UNKNOWN, DONE)
MILESTONE_LINE = re.compile(r"^Milestone: (m\d+)[ \t]*\r?$", re.M)
STOP_LINES = re.compile(r"^Step: (\d+\.\d+\.\d+(?:\.\d+)?)[ \t]*\r?$(?:\n^Item: ([\w-]+)[ \t]*\r?$)?", re.M)
REQUEST_LINE = re.compile(r"^For: (\S+) (\S+)[ \t]*\r?$", re.M)


def milestone_of(issue):
    """The milestone that an issue names, or None."""
    m = MILESTONE_LINE.search(issue["body"] or "")
    return m.group(1) if m else None


def asked_for(request):
    """(the repository, its step or milestone) that a `work-request` issue is for; (None, None) when it names none."""
    m = REQUEST_LINE.search(request["body"] or "")
    return m.groups() if m else (None, None)


def stops(issue, unit):
    """Whether a `blocked` issue is about this unit: one that names no item is about the whole step."""
    m = STOP_LINES.search(issue["body"] or "")
    return bool(m) and m.group(1) == unit["step"] and m.group(2) in (None, unit["item"])


def finished(pulls):
    """The steps whose final pull request has merged."""
    out = set()
    for p in pulls:
        sid, final, _ = G.step_of(p)
        if sid and final and p["merged"]:
            out.add(sid)
    return out


# ---------------------------------------------------------------- needs
def need_open(text, done, gh):
    """None when the need is met, else (its state, why). What cannot be read is unknown, never met."""
    kind, n = P.need(text)
    try:
        if kind == "step":
            return None if n["step"] in done else (BLOCKED, f"needs {text}")
        if kind == "remote":
            if n["step"] in finished(gh.pulls(n["repo"])):
                return None
            top, _ = P.front_matter(gh.file(n["repo"], "docs/plan/README.md") or "")
            before = {str(s) for s in (top or {}).get("finished_before") or []}
            return None if n["step"] in before else (BLOCKED, f"needs {text}")
        if kind == "version":
            have = gh.versions(n["repo"]).get(n["component"], [])
            want = tuple(map(int, n["version"].split(".")))
            if any(v >= want for v in have):
                return None
            return BLOCKED, f"needs {text}, released is {'.'.join(map(str, max(have))) if have else 'nothing'}"
        if kind == "contract":
            there = gh.file(n["repo"], f"docs/plan/contracts/{n['name']}.md") is not None
            return None if there else (BLOCKED, f"needs {text}, which is not on main")
    except G.GitHubError as e:
        return UNKNOWN, f"{text} cannot be read: {e}"
    return UNKNOWN, f"{text} has none of the four forms"


# ---------------------------------------------------------------- milestones
def uat_issues(uat, mid):
    """The `uat` issues of one milestone, one for each round, the oldest first."""
    return sorted((i for i in uat if milestone_of(i) == mid), key=lambda i: i["number"])


def spec_open(pulls, mid):
    """Whether a pull request that changes the steps of a milestone is open."""
    return any(not p["merged"] and p["branch"].startswith(f"spec-{mid}-") for p in pulls)


def milestone_states(plan, done, uat, pulls, gate=True):
    """{milestone: BUILT, TESTED, REJECTED, APPROVED, or None while it is being built}. Without `gate` (a repository where
    a person approves every pull request) there is no UAT: a built milestone is approved."""
    out = {}
    for mid, m in plan["milestones"].items():
        built, mine = all(s in done for s in m["steps"] + m["fixes"]), uat_issues(uat, mid)
        if not gate:
            out[mid] = APPROVED if built else None
        elif mine and mine[-1]["open"]:
            out[mid] = TESTED
        elif mine and "uat-approved" in mine[-1]["labels"]:
            out[mid] = APPROVED
        elif built and not spec_open(pulls, mid):
            out[mid] = BUILT
        else:
            out[mid] = REJECTED if mine else None
    return out


def milestone_holds(plan, states, questions, gate=True):
    """{milestone: [why it may not build]}; an empty list means that it may."""
    out, before = {}, None
    for mid in plan["milestones"]:
        why = []
        if before and states[before] != APPROVED:
            why.append(f"{mid} waits for the {'UAT' if gate else 'steps'} of {before}")
        why += [f"{mid} waits for the question #{q['number']}" for q in questions if q["open"] and milestone_of(q) == mid]
        out[mid], before = why, mid
    return out


# ---------------------------------------------------------------- units and steps
def _unit(step, item=None):
    return {"step": step["id"], "item": item["id"] if item else None, "title": item["goal"] if item else step["title"],
            "paths": item["paths"] if item else step["paths"], "state": None, "why": [], "pulls": [], "clash": [],
            "stopped": None}


def label(unit):
    return unit["step"] + (f" [{unit['item']}]" if unit["item"] else "")


def _holds(step, done, holds, asked, gh):
    """Everything that keeps a step from starting: [(state, why)]. `asked` are the requests that this repository has open
    elsewhere, as {its step or milestone: [request]}."""
    out = [(BLOCKED, f"waits for the request {r['repo']}#{r['number']}")
           for target in (step["id"], step["milestone"]) for r in asked.get(target, [])]
    if not step["milestone"]:
        out.append((BLOCKED, "is in no milestone yet"))
    else:
        out += [(BLOCKED, w) for w in holds[step["milestone"]]]
    if step["condition"]:
        out.append((BLOCKED, f"a person decides: {step['condition']}"))
    if not step["paths"]:
        out.append((BLOCKED, "has no paths"))
    return out + [o for o in (need_open(n, done, gh) for n in step["needs"]) if o]


def _settle(unit, pulls, holds):
    """Fills in the state of a unit that is not done: from its open pull requests, else from what holds it back."""
    unit["pulls"] = pulls
    still = [p for p in pulls if not p["merged"]]
    if still:
        unit["state"] = REVIEW if any(not p["draft"] for p in still) else WORK
    elif pulls:  # only for a step without items: merged, but not as its final pull request
        unit["state"] = WORK
        unit["why"] = [f"#{pulls[-1]['number']} merged without `Step: {unit['step']} final`"]
    elif holds:
        unit["state"] = UNKNOWN if any(s == UNKNOWN for s, _ in holds) else BLOCKED
        unit["why"] = [w for _, w in holds]
    else:
        unit["state"] = READY
    return unit


def _units(step, pulls, done, holds):
    if step["id"] in done:
        return [{**_unit(step), "state": DONE, "pulls": pulls}]
    if not step["items"]:
        return [_settle(_unit(step), pulls, holds)]
    out = []
    for n, item in enumerate(step["items"]):
        unit = _unit(step, item)
        mine = [p for p in pulls if p["branch"] == f"{step['id']}-{item['id']}"]
        if mine and all(p["merged"] for p in mine):
            unit.update(state=DONE, pulls=mine)
        else:
            own = list(holds)
            if not item["paths"]:
                own.append((BLOCKED, "has no paths"))
            waits = [u["item"] for u in out if u["state"] != DONE]
            if n == len(step["items"]) - 1 and waits:
                own.append((BLOCKED, f"is the last item and waits for {', '.join(waits)}"))
            _settle(unit, mine, own)
        out.append(unit)
    return out


def _of_step(units):
    """The state of a step from the states of its units."""
    states = [u["state"] for u in units]
    if states == [DONE]:
        return DONE
    for s in (REVIEW, WORK):
        if s in states:
            return s
    if DONE in states:
        return WORK
    return next(s for s in (READY, UNKNOWN, BLOCKED) if s in states)


def _mark_stops(units, blocked):
    """A unit with an open `blocked` issue is neither started nor continued: `stopped` is the issue's number."""
    for u in (u for u in units if u["state"] != DONE):
        mine = [i["number"] for i in blocked if i["open"] and stops(i, u)]
        if mine:
            u["stopped"] = min(mine)
            u["why"] = [*u["why"], f"stopped, waits for a person in #{u['stopped']}"]
            if u["state"] == READY:
                u["state"] = BLOCKED


def _clashes(a, b, shared):
    """The overlapping paths of two units. Tasks of the central plan overlap only in the same repository, and a file is
    free only when it is shared for both."""
    if a.get("repo") != b.get("repo"):
        return []
    if "shared" in a:
        shared = [s for s in a["shared"] if s in b["shared"]]
    return P.clashes(a["paths"], b["paths"], shared)


def mark_clashes(units, shared):
    """A ready unit that overlaps a running one, or a ready one before it, waits: `clash` says for which and where."""
    taken = [u for u in units if u["state"] in (WORK, REVIEW)]
    for u in (u for u in units if u["state"] == READY):
        u["clash"] = [(label(t), *pair) for t in taken for pair in _clashes(u, t, shared)[:1]]
        if not u["clash"]:
            taken.append(u)


def stages(plan, done):
    """{open step: stage}. Stage 1 needs no open step here; steps with the same number can run in parallel."""
    out = {}

    def visit(sid):
        if sid in done or sid not in plan["steps"]:
            return 0
        if sid not in out:
            step = plan["steps"][sid]
            after = step["after"] if "after" in step else [n for n in step["needs"] if P.need(n)[0] == "step"]
            before = [visit(n) for n in after]
            out[sid] = 1 + max(before, default=0)
        return out[sid]

    for sid in plan["steps"]:
        visit(sid)
    return out


def read(plan, repo, gh, hold=None, gate=True):
    """{"units", "steps": {id: state}, "milestones": {id: state}, "stages", "holds", "requests", "notes", "error"} of a
    plan without errors. `requests` is the work that other repositories ask of this one. `hold` is a reason that keeps the
    whole wave from starting; without `gate` there is no UAT."""
    steps = plan["steps"]
    try:
        pulls, requests = gh.pulls(repo), gh.requests()
        uat, questions, blocked = (gh.issues(repo, label) for label in ("uat", "question", "blocked"))
    except G.GitHubError as e:
        units = [{**_unit(s), "state": UNKNOWN} for s in steps.values()]
        return {"units": units, "steps": dict.fromkeys(steps, UNKNOWN), "milestones": {}, "stages": {},
                "holds": {}, "requests": [], "notes": [], "error": f"{repo} cannot be read: {e}"}
    done, mine, notes = plan["finished_before"] | finished(pulls), {}, []
    for p in pulls:
        sid, _, problem = G.step_of(p)
        if problem:
            notes.append(problem)
        elif sid:
            mine.setdefault(sid, []).append(p)
    milestones = milestone_states(plan, done, uat, pulls, gate)
    holds = milestone_holds(plan, milestones, questions, gate)
    by_step, asked = {}, {}
    for r in requests:
        who, target = asked_for(r)
        if who == repo:
            asked.setdefault(target, []).append(r)
    for sid, s in steps.items():
        why = [] if sid in done else ([(BLOCKED, hold)] if hold else []) + _holds(s, done, holds, asked, gh)
        by_step[sid] = _units(s, sorted(mine.get(sid, []), key=lambda p: p["number"]), done, why)
    units = [u for us in by_step.values() for u in us]
    _mark_stops(units, blocked)
    mark_clashes(units, plan["shared"])
    return {"units": units, "steps": {sid: _of_step(us) for sid, us in by_step.items()}, "milestones": milestones,
            "stages": stages(plan, done), "holds": holds, "requests": [r for r in requests if r["repo"] == repo],
            "notes": notes, "error": None}


def startable(state):
    return [u for u in state["units"] if u["state"] == READY and not u["clash"]]


# ---------------------------------------------------------------- the central plan
def _task_need_open(text, task, plan, merged, failed, gh):
    """need_open() for a need of the central plan: a task of the same phase is met when it is merged, a phase or a task
    of another one when all the tasks of that phase are tested."""
    kind, parts = P.central_need(text)
    if kind not in ("task", "phase"):
        return need_open(text, merged, gh)
    other = plan["steps"].get(parts.get("task"))
    if other and other["milestone"] == task["milestone"]:
        if text in merged:
            return None
        if other["repo"] in failed:
            return UNKNOWN, f"{text} cannot be read: {failed[other['repo']]}"
        return BLOCKED, f"needs {text}"
    phase = plan["milestones"].get(other["milestone"] if other else text)
    steps = _counted(plan, phase) if phase else []
    if steps and all(plan["steps"][s]["tested"] for s in steps) and (not other or other["tested"]):
        return None
    return BLOCKED, f"needs {text}" + (f": phase {phase['id']} has to be tested" if other else "")


def _counted(plan, phase):
    """The tasks that a phase is tested with: one that nobody approved, such as a wish from UAT, does not hold it."""
    return [s for s in phase["steps"] if plan["steps"][s]["approved"]]


def read_central(plan, gh, hold=None, back=None):
    """read() for the central plan: every task is read in its own repository. A task is done when it has a `tested` date,
    or a merged pull request and no open one, such as a fix. A branch of a task without a pull request is a claim: the task
    is in progress. A repository that cannot be read makes its tasks unknown, and no others. `back` are the tasks that UAT
    sent back to work (finish_lib.sent_back()): what has merged of them does not count."""
    tasks, mine, blocked, failed, notes, claims = plan["steps"], {}, {}, {}, [], {}
    for repo in sorted({t["repo"] for t in tasks.values()}):
        try:
            pulls, blocked[repo] = gh.pulls(repo), gh.issues(repo, "blocked")
            used = {p["branch"] for p in pulls}
            for name in gh.branches(repo):
                m = G.TASK_BRANCH.match(name)
                if m and name not in used and m.group(1) in tasks and tasks[m.group(1)]["repo"] == repo:
                    claims[m.group(1)] = name
        except G.GitHubError as e:
            failed[repo] = str(e)
            notes.append(f"{repo} cannot be read: {e}")
            continue
        for p in pulls:
            number, _, problem = G.step_of(p)
            if problem:
                notes.append(f"{repo}: {problem}")
                branch = G.TASK_BRANCH.match(p["branch"])  # an open one holds its task all the same: the branch is the claim
                number = branch.group(1) if branch and not p["merged"] else None
            if number in tasks and tasks[number]["repo"] == repo:
                mine.setdefault(number, []).append(p)
    merged = {n for n, t in tasks.items() if t["tested"] or any(p["merged"] for p in mine.get(n, []))}
    back = {n: b for n, b in (back or {}).items() if n in merged and not tasks[n]["tested"]}
    merged -= set(back)
    done = {n for n in merged if tasks[n]["tested"] or all(p["merged"] for p in mine[n])}
    units = []
    for number, task in tasks.items():
        why = []
        if number not in done:
            if hold:
                why.append((BLOCKED, hold))
            if task["repo"] in failed:
                why.append((UNKNOWN, f"{task['repo']} cannot be read"))
            if not task["approved"]:
                why.append((BLOCKED, "is not approved"))
            if task["condition"]:
                why.append((BLOCKED, f"a person decides: {task['condition']}"))
            if number in back and back[number]["wait"]:
                why.append(back[number]["wait"])
            why += [o for o in (_task_need_open(n, task, plan, merged, failed, gh) for n in task["needs"]) if o]
        pulls = sorted(mine.get(number, []), key=lambda p: p["number"])
        unit = _units(task, [p for p in pulls if not p["merged"]] if number in back else pulls, done, why)[0]
        unit.update(repo=task["repo"], shared=task["shared"], pulls=pulls, reason=back.get(number, {}).get("reason", ""))
        claim = claims.get(number)
        if claim and number not in done and all(p["merged"] for p in pulls) and task["repo"] not in failed:
            unit.update(state=WORK, claim=claim, why=[f"claimed: the branch {claim} has no pull request yet"])
        _mark_stops([unit], blocked.get(task["repo"], []))
        units.append(unit)
    mark_clashes(units, [])
    phases = {}
    for pid, phase in plan["milestones"].items():
        steps = _counted(plan, phase)
        phases[pid] = (ACCEPTED if steps and all(tasks[s]["tested"] for s in steps)
                       else MERGED if steps and all(s in done for s in steps) else None)
    return {"units": units, "steps": {u["step"]: u["state"] for u in units}, "milestones": phases,
            "stages": stages(plan, done), "holds": {}, "requests": [], "notes": notes, "error": None}


# ---------------------------------------------------------------- text
def _line(unit, width):
    pulls = " ".join(f"#{p['number']}" for p in unit["pulls"] if not p["merged"])
    why = "; ".join(unit["why"] + [f"waits for {t}: both change {a}" + (f" ({b})" if b != a else "")
                                   for t, a, b in unit["clash"]])
    return f"  {label(unit):<{width}}  {unit['title']}" + (f"  {pulls}" if pulls else "") + (f"  ({why})" if why else "")


def next_lines(name, state, held=None):
    """What can start now, and why the rest cannot. With `held`, why the whole wave starts nothing, only what runs."""
    if state["error"]:
        return [f"{name}: unknown, nothing starts: {state['error']}"]
    built = [f" {mid} is built: `uat start {mid}` hands it to a person" for mid, s in state["milestones"].items() if s == BUILT]
    ready, width = startable(state), max([len(label(u)) for u in state["units"]], default=0)
    if held:
        running = [u for u in state["units"] if u["state"] in (WORK, REVIEW)]
        return [f"{name}: nothing new starts: {held}", *([f" running: {len(running)}"] if running else []),
                *(_line(u, width) for u in running), *built]
    out = [f"{name}: {len(ready)} ready"] + [_line(u, width) for u in ready] + built
    for title, rows in (("ready, but another step changes the same files", [u for u in state["units"] if u["clash"]]),
                        ("running", [u for u in state["units"] if u["state"] in (WORK, REVIEW)]),
                        ("cannot be read", [u for u in state["units"] if u["state"] == UNKNOWN]),
                        ("blocked", [u for u in state["units"] if u["state"] == BLOCKED])):
        if rows:
            out += [f" {title}: {len(rows)}"] + [_line(u, width) for u in rows]
    if state["requests"]:
        out.append(f" asked by other repositories, for the next milestone's spec: {len(state['requests'])}")
        out += [f"  #{r['number']} {r['title']}  (for {' '.join(filter(None, asked_for(r))) or 'nobody: its text has no For: line'})"
                for r in state["requests"]]
    return out +[f" note: {n}" for n in state["notes"]]


def conflict_lines(name, plan, state):
    """Every pair of open units, in the milestones that may build, whose paths overlap."""
    if state["error"]:
        return [f"{name}: unknown: {state['error']}"], 0
    live = [u for u in state["units"] if u["state"] != DONE and plan["steps"][u["step"]]["milestone"]
            and not state["holds"].get(plan["steps"][u["step"]]["milestone"])]
    out = []
    for n, a in enumerate(live):
        for b in live[n + 1:]:
            pairs = _clashes(a, b, plan["shared"])
            if pairs:
                where = ", ".join(x if x == y else f"{x} and {y}" for x, y in pairs)
                out.append(f"  {label(a)} and {label(b)}: {where}")
    return [f"{name}: {len(out)} overlaps in the milestones that may build"] + out, len(out)


def board_lines(name, plan, state):
    """Every step by milestone, with its state and stage."""
    if state["error"]:
        return [f"{name}: unknown: {state['error']}"]
    counts = [(s, list(state["steps"].values()).count(s)) for s in ORDER]
    out = [f"{name}: " + (", ".join(f"{n} {s}" for s, n in counts if n) or "no steps")]
    groups = [(f"{m['id']} {m['title']}" + (f": {state['milestones'][m['id']]}" if state["milestones"][m["id"]] else ""),
               m["steps"] + m["fixes"], state["holds"].get(m["id"], [])) for m in plan["milestones"].values()]
    loose = [sid for sid, s in plan["steps"].items() if not s["milestone"]]
    for title, sids, holds in groups + ([("in no milestone", loose, [])] if loose else []):
        out.append(f" {title}" + (f" ({'; '.join(holds)})" if holds else ""))
        for sid in sorted(sids, key=P.step_key):
            stage, units = state["stages"].get(sid), [u for u in state["units"] if u["step"] == sid]
            pulls = " ".join(f"#{p['number']}" for u in units for p in u["pulls"] if not p["merged"])
            out.append(f"  {sid:<8} {state['steps'][sid]:<12} {'stage ' + str(stage) if stage else '':<8} "
                       f"{plan['steps'][sid]['title']}" + (f"  {pulls}" if pulls else ""))
    return out + [f" note: {n}" for n in state["notes"]]
