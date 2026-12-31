# Generated from `tl-product-ideas` (.factory/builder_lib.py), do not edit here.
"""Starts the work of one builder, or continues it: a locked worktree, TASK.md and a draft pull request
(docs/v3/backlog-layout.md, section 5).

A task of the central plan is claimed first, by creating its branch on GitHub (docs/v3/software-factory/process.md).

Nothing is ever deleted or written over. The one exception: a claim that this start has just made is given back when
another claim overlaps it. A start that fails half way leaves what it made, says so, and `resume` goes on from there:
every stage first looks at what is already done.
"""
import os
import random
import re
import subprocess
import time
import uuid

import github_lib as G
import plan_lib as P
import resource_lib as Q
import state_lib as S
import waves_lib as W

TYPES = ("feat", "fix", "docs", "refactor", "perf", "test", "build", "ci", "chore")
BEGIN, END = "<!-- task:begin -->", "<!-- task:end -->"
TOPIC = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
CLAIM_HELD_SECONDS = 900 # this long a claim without a pull request belongs to whoever made it
PROMPT = ("Read TASK.md, then this repository's AGENTS.md and the rules it names. Carry out the task within its allowed "
          "paths, push to this branch, mark its draft pull request as ready for review, and end with the one-line report "
          "TASK.md asks for.")


class SessionError(RuntimeError):
    pass


# ---------------------------------------------------------------- names and texts
def slug(text, limit=40):
    """The first words of a title as a branch topic."""
    words, out = re.findall(r"[a-z0-9]+", text.lower()), ""
    for w in words:
        if len(out) + len(w) + 1 > limit:
            break
        out += ("-" if out else "") + w
    return out or (words[0][:limit] if words else "work")


def is_final(step, item):
    """Whether this pull request is the one that closes the step."""
    return not step["items"] or step["items"][-1]["id"] == item


def title(step, unit, kind="feat", breaking=False):
    return f"{kind}({step['id']}){'!' if breaking else ''}: {unit['title']}"


DOCS = "docs/product/**"  # every task may, and has to, change the pages that say what it built


def _with_docs(paths):
    return paths if DOCS in paths else [*paths, DOCS]


def task_text(plan, step, unit, folder):
    """TASK.md, only from the plan: no path of this computer and nothing from another repository."""
    item, final = unit["item"], is_final(step, unit["item"])
    milestone = plan["milestones"].get(step["milestone"])
    paths = _with_docs([*unit["paths"], *(s for s in plan["shared"] if s not in unit["paths"])])
    checks = [f"  - {c}" for c in step["done_when"]]
    return "\n".join([
        f"# Task: {S.label(unit)} {unit['title']}", "",
        f"- **Step:** {step['id']} {step['title']}, in `{folder}/{step['file']}`: read it first",
        *([f"- **Item:** {item}" + ("; the last one of the step" if final else "")] if item else []),
        *([f"- **Milestone:** {milestone['id']} {milestone['title']}, in `{folder}/{milestone['file']}`"
           + (f"; it rests on {', '.join(milestone['decisions'])}" if milestone["decisions"] else "")] if milestone else []),
        f"- **Goal:** {unit['title']}",
        f"- **Allowed paths:** {', '.join(paths)}; a change outside them is a question to the lead who started you",
        "- **Never change:** the acceptance tests and the files in `docs/plan/`",
        *(["- **Must pass:**", *(f"  - {a}" for a in step["acceptance"])] if step["acceptance"] and final else
          ["- **Must pass:** the precheck script of this repository"]),
        *(["- **Done when:**", *checks] if final else
          [f"- **Done when:** the goal of this item is met. The whole step is done when: {'; '.join(step['done_when'])}"]),
        "- **Product docs:** when the change is visible to a user, its page in `docs/product/` changes with it",
        "- **Report:** one line: step, pull request, Done when yes or no. Never merge.", ""])


def body(step, unit, task):
    """The text of the pull request: the line that names the step, then the task as the record of what was asked."""
    final = " final" if is_final(step, unit["item"]) else ""
    return f"Step: {step['id']}{final}\n\n{BEGIN}\n{task}{END}\n"


def with_evidence(text, url):
    """The text of a pull request with this run as its evidence, above the task. An older evidence line goes."""
    before, marker, after = (text or "").replace("\r\n", "\n").partition(BEGIN)
    head = "\n".join(line for line in before.split("\n") if not line.startswith("Evidence:")).rstrip()
    head = f"{head}\n\nEvidence: {url}".lstrip()
    return f"{head}\n\n{marker}{after}" if marker else f"{head}\n"


def task_of(text):
    """The task kept in a pull request, or None."""
    text = (text or "").replace("\r\n", "\n")
    if BEGIN not in text or END not in text:
        return None
    return text.split(BEGIN, 1)[1].split(END, 1)[0].lstrip("\n")


# ---------------------------------------------------------------- git
def worktrees(clone):
    """{branch: folder} of every worktree of a clone."""
    out, folder = {}, None
    for line in W.git(clone, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            folder = os.path.normpath(line[9:])
        elif line.startswith("branch refs/heads/"):
            out[line[18:]] = folder
    return out


def branches(clone):
    """(local branches, branches on GitHub)."""
    local = W.git(clone, "for-each-ref", "--format=%(refname:short)", "refs/heads").split()
    remote = [ln.split("refs/heads/", 1)[1] for ln in W.git(clone, "ls-remote", "--heads", "origin").splitlines()]
    return set(local), set(remote)


def _write_task(folder, text):
    exclude = W.git(folder, "rev-parse", "--path-format=absolute", "--git-path", "info/exclude")
    os.makedirs(os.path.dirname(exclude), exist_ok=True)
    old = ""
    if os.path.exists(exclude):
        with open(exclude, encoding="utf-8") as f:
            old = f.read()
    if "TASK.md" not in old.split():
        with open(exclude, "a", encoding="utf-8", newline="\n") as f:
            f.write(("" if not old or old.endswith("\n") else "\n") + "TASK.md\n")
    with open(os.path.join(folder, "TASK.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


# ---------------------------------------------------------------- the unit to work on
def find(state, sid, item=None):
    units = [u for u in state["units"] if u["step"] == sid]
    if not units:
        raise SessionError(f"there is no step {sid} here")
    if units[0]["state"] == S.DONE and len(units) == 1 and not units[0]["item"]:
        raise SessionError(f"step {sid} is done")
    if item:
        units = [u for u in units if u["item"] == item]
        if not units:
            raise SessionError(f"step {sid} has no item {item}")
    if len(units) > 1:
        raise SessionError(f"step {sid} has several items, name one with --item: "
                           + ", ".join(f"{u['item']} ({u['state']})" for u in units))
    return units[0]


def refusal(unit):
    """Why a unit cannot start, or None."""
    if unit["state"] == S.READY:
        return "; ".join(f"{t} is first: both change {a}" + (f" ({b})" if a != b else "") for t, a, b in unit["clash"]) or None
    if unit["state"] in (S.WORK, S.REVIEW):
        running = ", ".join(f"#{p['number']}" for p in unit["pulls"] if not p["merged"])
        if unit.get("claim"):
            return f"it is {unit['state']}; {'; '.join(unit['why'])}: continue it with --resume"
        return f"it is {unit['state']}" + (f" ({running}); continue it with --resume" if running else "; " + "; ".join(unit["why"]))
    return f"it is {unit['state']}" + (": " + "; ".join(unit["why"]) if unit["why"] else "")


def _branch_of(unit, clone, topic):
    """The branch to continue: of the open pull request, else the one left by a start that failed half way."""
    still = [p["branch"] for p in unit["pulls"] if not p["merged"]]
    if still:
        return still[-1]
    local, remote = branches(clone)
    mine = f"{unit['step']}-"
    if unit["item"] or topic:
        found = [b for b in local | remote if b == mine + (unit["item"] or topic)]
    else:
        merged = {p["branch"] for p in unit["pulls"]}
        found = sorted(b for b in local | remote if b.startswith(mine) and b not in merged)
    if not found:
        raise SessionError(f"nothing of {S.label(unit)} has been started: run it without --resume")
    if len(found) > 1:
        raise SessionError(f"several branches of {S.label(unit)}, name one with --topic: {', '.join(found)}")
    return found[0]


# ---------------------------------------------------------------- start and resume
def run(plan, state, wave, workspace, gh, sid, item=None, topic=None, resume=False, kind="feat", breaking=False, say=print, identify=None):
    """Starts or continues one unit. Returns (worktree folder, pull request url). `identify(folder, task)` makes the
    worktree act as the factory app, before the first commit."""
    if state["error"]:
        raise SessionError(state["error"])
    if kind not in TYPES:
        raise SessionError(f"type {kind}: use one of {', '.join(TYPES)}")
    unit, step = find(state, sid, item), plan["steps"][sid]
    if topic and (unit["item"] or not TOPIC.match(topic)):
        raise SessionError("the branch of an item is named after its id" if unit["item"] else f"topic {topic} is not kebab-case")
    clone = os.path.join(workspace, wave["repo"])
    still = [p for p in unit["pulls"] if not p["merged"]]
    if unit["stopped"]:
        raise SessionError(f"{S.label(unit)} is stopped: it goes on when a person closes #{unit['stopped']}")
    if not (resume and still):  # a running one needs no permission to go on; everything else does
        why = refusal(unit)
        if why:
            raise SessionError(f"{S.label(unit)} cannot start: {why}")
    branch = _branch_of(unit, clone, topic) if resume else f"{sid}-{unit['item'] or topic or slug(step['title'])}"
    folder, made = os.path.join(workspace, f"{wave['repo']}-{branch}"), []
    try:
        folder = _worktree(clone, branch, folder, resume, made, say)
        task = (task_of(still[-1]["body"]) if still else None) or task_text(plan, step, unit, wave["folder"])
        if not (resume and os.path.exists(os.path.join(folder, "TASK.md"))):
            _write_task(folder, task)
            say("TASK.md written (git ignores it)")
        if identify:
            identify(folder, task)
        if still:
            url = still[-1]["url"]
        else:
            name = title(step, unit, kind, breaking)
            if W.git(folder, "rev-list", "--count", "origin/main..HEAD") == "0":
                W.git(folder, "commit", "-q", "--allow-empty", "-m", name)  # a pull request needs a commit
            W.git(folder, "push", "-q", "-u", "origin", branch)
            made.append(f"the branch {branch} on GitHub")
            url = gh.create_draft(wave["repo"], branch, name, body(step, unit, task))
            say(f"draft pull request: {url}")
    except (OSError, subprocess.TimeoutExpired, G.GitHubError) as e:
        raise SessionError(f"{e}\n" + (f"There is now: {'; '.join(made)}. Nothing is removed. Go on with: " if made else "Try: ")
                           + f"session {sid}{f' --item {item}' if item else ''}"
                           + (f" --topic {branch[len(sid) + 1:]}" if not item and made else "")
                           + (" --resume" if made or resume else "")) from e
    return folder, url


def _worktree(clone, branch, folder, resume, made, say):
    there = worktrees(clone).get(branch)
    if there and resume:
        if not os.path.isdir(there):
            raise OSError(f"git knows a worktree {there}, but the folder is gone: run `git worktree repair` or remove it")
        say(f"worktree: {there}")
        return there
    local, remote = branches(clone)
    if not resume:
        if branch in local | remote or os.path.exists(folder):
            raise SessionError(f"{branch} is there already: continue it with --resume, or take another name with --topic")
        new = ["-b", branch, folder, "origin/main"]
    else:
        new = [folder, branch] if branch in local else ["--track", "-b", branch, folder, f"origin/{branch}"]
        if branch not in local:
            W.git(clone, "fetch", "-q", "origin", f"{branch}:refs/remotes/origin/{branch}")
    if new[-1] == "origin/main":
        new = ["--no-track", *new]
    W.git(clone, "worktree", "add", "-q", "--lock", "--reason", f"{branch}: session working", *new)
    made.append(f"the worktree {folder}")
    say(f"worktree: {folder}")
    return folder


# ---------------------------------------------------------------- a task of the central plan
KINDS = {"docs": "docs", "upgrade": "build"}  # the Conventional Commits type of a task's type; else feat
REJECTED = """
## Why it was sent back

The task has merged before. A person rejected it in UAT, or it failed the factory's own review of the phase. First write a test that shows the defect, then fix it. This text is
private: it is not repeated in a commit, a pull request or a comment.

{}
"""


def task_names(task):
    """(wave, lane, phase) as the pull request title names them, from the folders of the task's file."""
    wave, lane, phase = task["file"].split("/")[:3]
    return wave.split("-", 1)[1], lane.split("-", 1)[1], phase.split("-", 1)[1]


def task_title(task, kind=None, breaking=False):
    words = task["title"]
    words = words[0].lower() + words[1:] if words[1:2].islower() else words  # "API keys" keeps its capitals
    return (f"{kind or KINDS.get(task['type'], 'feat')}({task['id']}){'!' if breaking else ''}: {words} "
            f"[{' / '.join(task_names(task))}]")


def central_task_text(plan, task, context):
    """TASK.md of a task: its own text from the plan, and what to read. Nothing of this computer."""
    paths = _with_docs([*task["paths"], *(s for s in task["shared"] if s not in task["paths"])])
    sections = []
    for heading in ("Why", "Done when", "What", "What to test", "Notes"):
        text = P.section(task["body"], heading)
        if text:
            sections += [f"## {heading}", "", text, ""]
    return "\n".join([
        f"# Task: {task['id']} {task['title']}", "",
        f"- **Task:** {task['id']}, of type {task['type']}, in the phase {plan['milestones'][task['milestone']]['title']}",
        f"- **Goal:** {task['title']}",
        f"- **Allowed paths:** {', '.join(paths)}; a change outside them is a question to whoever started you",
        "- **Never change:** the acceptance tests and the plan",
        "- **Must pass:**", *(f"  - {a}" for a in task["acceptance"]),
        *(["- **Read before you build:**", *context] if context else []),
        "- **Docs:** the pages that describe what you change are changed in the same pull request (skill `finish-step`)",
        "- **Report:** one line: task, pull request, Done when yes or no. Never merge.", "", *sections])


def heads(clone, pattern):
    """{branch: commit} of the branches on GitHub that match."""
    out = {}
    for line in W.git(clone, "ls-remote", "origin", f"refs/heads/{pattern}").splitlines():
        sha, ref = line.split()
        out[ref.removeprefix("refs/heads/")] = sha
    return out


def free_name(branch, taken):
    """The branch name, or with -2, -3 and so on the first one that is not taken."""
    name, n = branch, 1
    while name in taken:
        n, name = n + 1, f"{branch}-{n + 1}"
    return name


def _merged_names(state, number):
    """The branches of a task's merged pull requests. A fix takes another name, also when GitHub deleted the branch: a
    branch with a merged pull request is not seen as a claim."""
    return {p["branch"] for u in state["units"] if u["step"] == number for p in u["pulls"] if p["merged"]}


class Lost(SessionError):
    """Another claim was made at the same moment, and this one was given back."""


def _in_the_way(plan, state, task, clone, mine):
    """Why the branch `mine` may not hold the task. None when nothing is in the way. `mine` is None before the claim."""
    return next((why for _, why in _others(plan, state, task, clone, mine)), None)


def _others(plan, state, task, clone, mine):
    """(order, why) of every other claim that is in the way: of the same task, or of one that changes the same files.
    `order` says which of two claims that meet stays: the lower one."""
    number, repo = task["id"], task["repo"]
    merged = {p["branch"] for u in state["units"] if u["repo"] == repo for p in u["pulls"] if p["merged"]}
    done = {u["step"] for u in state["units"] if u["state"] == S.DONE}
    for name in sorted(heads(clone, "*")):
        m = G.TASK_BRANCH.match(name)
        if not m or name == mine or name in merged or m.group(1) in done:
            continue
        other = m.group(1)
        order = (P.step_key(other), name)
        if other == number:
            yield order, f"{number} is claimed already: the branch {name} is on GitHub"
        elif other in plan["steps"] and plan["steps"][other]["repo"] == repo:
            shared = [s for s in task["shared"] if s in plan["steps"][other]["shared"]]
            pairs = P.clashes(task["paths"], plan["steps"][other]["paths"], shared)
            if pairs:
                yield order, f"{number} waits: {other} is claimed ({name}), and both change {pairs[0][0]}"


def claim(plan, state, task, clone, branch, message, options=(), pause=lambda: None, note=lambda name, sha: None,
          sleep=time.sleep):
    """Creates the task's branch on GitHub, which only one can do, and returns its name. `options` are git's `-c` settings
    of the identity that claims, and `note(branch, commit)` records the claim before it is pushed. After the claim the
    branches are read again. Of two claims that meet, the one of the higher task number gives its own back at once; the
    lower one waits for that, and gives back only when the other stays, which then had not seen it. So one of them
    remains. `pause` is for the test of two claims at once."""
    number = task["id"]
    W.git(clone, "fetch", "-q", "origin", "main")
    why = _in_the_way(plan, state, task, clone, None)
    if why:
        raise SessionError(why)
    name = free_name(branch, {*heads(clone, f"{number}-*"), *_merged_names(state, number)})
    pause()
    # a text of its own makes the commit unique: two claims with the same commit would both succeed
    sha = W.git(clone, *options, "commit-tree", "origin/main^{tree}", "-p", "origin/main", "-m", message,
                "-m", f"Claim: {uuid.uuid4().hex}")
    note(name, sha)  # before the push, which can reach GitHub and still report that it failed
    try:
        W.git(clone, *options, "push", "-q", f"--force-with-lease=refs/heads/{name}:", "origin", f"{sha}:refs/heads/{name}")
    except OSError as e:
        try:
            there = heads(clone, name).get(name)
        except OSError:
            raise SessionError(f"{e}\nWhether the claim {name} reached GitHub is not known: run session {number}, and "
                               f"with --resume when that says it is claimed") from e
        if there is None:
            raise
        if there != sha:
            raise Lost(f"{number} is claimed already: another claim of {name} was first") from e
    try:
        mine = (P.step_key(number), name)
        others = list(_others(plan, state, task, clone, name))
        for wait in (2, 4, 8):
            if not others or any(order < mine for order, _ in others):
                break
            sleep(wait)
            others = list(_others(plan, state, task, clone, name))
        why = others[0][1] if others else None
        if why:
            W.git(clone, *options, "push", "-q", f"--force-with-lease=refs/heads/{name}:{sha}", "origin",
                  f":refs/heads/{name}")
    except OSError as e:
        raise SessionError(f"{e}\nThe claim {name} is on GitHub and not checked yet: session {number} --resume") from e
    if why:
        raise Lost(f"{why}; this claim is given back")
    return name


def _claim(*args, pause=lambda: None, sleep=time.sleep, tries=3, **more):
    """claim(), tried again after a moment when two claims met."""
    for attempt in range(tries):
        try:
            return claim(*args, pause=pause, sleep=sleep, **more)
        except Lost:
            if attempt == tries - 1:
                raise
            sleep(random.uniform(1, 2 + 3 * attempt))


def _take_over(plan, state, task, clone, branch, workspace):
    """Before a resume goes on with a claim that has no pull request: nobody else may be at it, and nothing in the way."""
    commit = heads(clone, branch).get(branch)
    if not commit:
        raise SessionError(f"the branch {branch} is no longer on GitHub: start {task['id']} without --resume")
    if not Q.claimed_here(workspace, task["repo"], branch, commit):
        W.git(clone, "fetch", "-q", "origin", branch)
        age = time.time() - int(W.git(clone, "show", "-s", "--format=%ct", commit))
        if age < CLAIM_HELD_SECONDS:
            raise SessionError(f"{task['id']} was claimed {age / 60:.0f} minutes ago somewhere else, which may still be at "
                               f"it: resume it after {CLAIM_HELD_SECONDS // 60} minutes without a pull request")
    why = _in_the_way(plan, state, task, clone, branch)
    if why:
        raise SessionError(why)


def run_central(plan, state, workspace, gh, number, resume=False, kind=None, breaking=False, say=print, identify=None,
                context=(), options=(), public=None, pause=lambda: None, sleep=time.sleep):
    """run() for a task of the central plan. `context` are the lines of TASK.md that say what to read, `options` the git
    settings of the identity that claims, and `public(text)` finds private data in a text that becomes public. A resume
    writes TASK.md and the task in the pull request again: a person's answer to a question is in the plan by then."""
    if state["error"]:
        raise SessionError(state["error"])
    if kind and kind not in TYPES:
        raise SessionError(f"type {kind}: use one of {', '.join(TYPES)}")
    if number not in plan["steps"]:
        raise SessionError(f"there is no task {number} in the central plan")
    task = plan["steps"][number]
    unit = next(u for u in state["units"] if u["step"] == number)
    repo = task["repo"]
    clone = os.path.join(workspace, repo)
    still = [p for p in unit["pulls"] if not p["merged"]]
    if unit["stopped"]:
        raise SessionError(f"{number} is stopped: it goes on when a person closes #{unit['stopped']}")
    if not resume:
        why = refusal(unit)
        if why:
            raise SessionError(f"{number} cannot start: {why}")
    name, task_md = task_title(task, kind, breaking), central_task_text(plan, task, context)
    branch = f"{number}-{slug(task['title'])}"
    if resume:
        if still:
            branch = still[-1]["branch"]
        elif unit.get("claim"):
            branch = unit["claim"]
        else:
            raise SessionError(f"nothing of {number} has been started: run it without --resume")
    if public:
        found = public("\n".join([branch, name, task_md]))
        if found:
            raise SessionError(f"{number} is not started, because {repo} is public and this is private: "
                               + "; ".join(f"{what}: {hit}" for what, hit in found))
    folder, made = os.path.join(workspace, f"{repo}-{branch}"), []
    try:
        if not resume:
            new = free_name(branch, _merged_names(state, number))
            if new in branches(clone)[0] or os.path.exists(os.path.join(workspace, f"{repo}-{new}")):
                raise SessionError(f"{new} is there already on this computer: remove it, or continue it with --resume")
            def note(claimed, sha):
                Q.remember_claim(workspace, repo, claimed, sha)

            branch = _claim(plan, state, task, clone, branch, name, options, pause=pause, sleep=sleep, note=note)
            folder = os.path.join(workspace, f"{repo}-{branch}")
            made.append(f"the claim {branch} on GitHub")
            say(f"claimed: {branch}")
        elif not still:
            _take_over(plan, state, task, clone, branch, workspace)
        folder = _worktree(clone, branch, folder, True, made, say)
        # the reason stays on this computer: the pull request, which holds the rest of TASK.md, can be public
        _write_task(folder, task_md + (REJECTED.format(unit["reason"]) if unit.get("reason") else ""))
        say("TASK.md written (git ignores it)")
        if identify:
            identify(folder, task_md)
        if still:
            url, old = still[-1]["url"], task_of(still[-1]["body"])
            if old is not None and old != task_md:
                before, after = still[-1]["body"].split(BEGIN, 1)[0], still[-1]["body"].split(END, 1)[1]
                gh.edit_pull(repo, still[-1]["number"], f"{before}{BEGIN}\n{task_md}{END}{after}")
                say("the pull request has the task as the plan says it now")
        else:
            if W.git(folder, "rev-list", "--count", "origin/main..HEAD") == "0":
                W.git(folder, "commit", "-q", "--allow-empty", "-m", name)
                W.git(folder, "push", "-q", "-u", "origin", branch)
            url = gh.create_draft(repo, branch, name, f"Task: {number}\n\n{BEGIN}\n{task_md}{END}\n")
            say(f"draft pull request: {url}")
    except (OSError, subprocess.TimeoutExpired, G.GitHubError) as e:
        raise SessionError(f"{e}\n" + (f"There is now: {'; '.join(made)}. Nothing is removed. Go on with: " if made else "Try: ")
                           + f"session {number}" + (" --resume" if made or resume else "")) from e
    return folder, url


def worker(kind):
    """The role that builds a task of the central plan of this `type`."""
    return "builder-frontend" if kind == "design" else f"builder-{kind}"


def commands(folder, role="builder"):
    """How to start the builder: as a session of its own, or as a teammate of the lead."""
    return [f"a session: cd \"{folder}\" && claude --agent {role} \"{PROMPT}\"",
            f"a teammate: agent type {role}, name {os.path.basename(folder)}, prompt: Work only in {folder}. {PROMPT}"]
