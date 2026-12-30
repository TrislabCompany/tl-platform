# Generated from `tl-product-ideas` (.factory/planning_lib.py), do not edit here.
"""Where planning stands, and who is planning (docs/v3/software-factory/planning.md): `factory plan status|claim|release`.

The state is in git: planning.yaml of a wave or a lane, on the branch plan-<number> until the plan is merged. A claim is
a small file in <workspace>/.slots, so it holds on one computer only; claims on GitHub come with step 5.
"""
import datetime
import json
import os
import re

import github_lib as G
import plan_lib as P
import plan_schema_lib as S
import waves_lib as W

NUMBER = re.compile(rf"^{S.PART}(\.{S.PART}){{0,3}}$")
FRAMEWORK = f"{G.ORG}/tl-framework"


class PlanningError(ValueError):
    pass


# ---------------------------------------------------------------- claims
def alive(pid):
    if os.name == "nt":  # os.kill(pid, 0) would end the process on Windows
        import ctypes
        kernel = ctypes.windll.kernel32
        handle = kernel.OpenProcess(0x1000, False, pid)  # query only
        if not handle:
            return False
        code = ctypes.c_ulong()
        kernel.GetExitCodeProcess(handle, ctypes.byref(code))
        kernel.CloseHandle(handle)
        return code.value == 259  # still active
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def session():
    """(the id of this Claude session, its process), else of the shell that runs the command."""
    pid = int(os.environ.get("CLAUDE_PID") or os.getppid())
    return os.environ.get("CLAUDE_CODE_SESSION_ID") or f"pid-{pid}", pid


def _lock(ws, number):
    return os.path.join(ws, ".slots", f"plan-{number}.json")


def holder(ws, number, mine, is_alive=alive):
    """The claim of another session that still runs, or None."""
    try:
        with open(_lock(ws, number), encoding="utf-8") as f:
            found = json.load(f)
        if found["session"] == mine or found["pid"] == session()[1]:  # a new conversation in the same process
            return None
        return found if is_alive(found["pid"]) else None
    except FileNotFoundError:
        return None
    except (ValueError, KeyError, TypeError):  # being written now, or damaged: held
        return {"session": "?", "pid": 0, "since": "?"}


def claim(ws, number, mine, pid, is_alive=alive):
    number = key(number)
    os.makedirs(os.path.join(ws, ".slots"), exist_ok=True)
    for _ in range(2):
        try:
            with open(_lock(ws, number), "x", encoding="utf-8") as f:
                json.dump({"session": mine, "pid": pid,
                           "since": datetime.datetime.now(datetime.timezone.utc).isoformat()}, f)
            return f"{number} is yours to plan"
        except FileExistsError:
            found = holder(ws, number, mine, is_alive)
            if found:
                break
            try:
                os.remove(_lock(ws, number))  # this session's own, or of one that has ended
            except FileNotFoundError:
                pass
    raise PlanningError(f"another session is planning {number} on this computer since {str(found['since'])[:16]}: go on "
                        f"there, or, when the person says it is finished, factory plan release {number} --force")


def release(ws, number, mine, force=False):
    number = key(number)
    if not force and holder(ws, number, mine):
        raise PlanningError(f"another session holds {number}: only --force takes it away")
    try:
        os.remove(_lock(ws, number))
    except FileNotFoundError:
        return f"{number} was not claimed"
    return f"{number} released"


# ---------------------------------------------------------------- where planning stands
def key(number):
    """The wave or lane that has the planning.yaml: a phase or a task belongs to its lane."""
    if not NUMBER.match(number or ""):
        raise PlanningError(f"{number} is not the number of a wave, lane, phase or task")
    return ".".join(number.split(".")[:2])


def _plannings(files):
    """{number of the wave or lane: text} of the planning.yaml files among {path inside the plan: text}."""
    out = {}
    for path, text in files.items():
        level, numbers = S._level(path)
        if level == "planning":
            out[numbers[-1]] = text
    return out


def _read(text):
    """(fields, problem)."""
    try:
        fields = S.parse(text)
        bad = S.validate("planning", fields)
    except S.PlanError as e:
        return None, str(e)
    return (None, "; ".join(bad)) if bad else (fields, None)


def _updated(text):
    fields, _ = _read(text)
    return fields["updated"] if fields else ""


def _worktrees(top):
    """{branch: folder} of the worktrees on this computer."""
    out, folder = {}, None
    for line in W.git(top, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            folder = line[len("worktree "):]
        elif line.startswith("branch refs/heads/") and os.path.isdir(folder):
            out[line[len("branch refs/heads/"):]] = folder
    return out


def _contains(top, later, ref):
    try:
        W.git(top, "merge-base", "--is-ancestor", ref, later)
    except OSError:
        return False
    return True


def _read_ref(top, ref):
    return P.read_ref(top, ref, S.PLAN, (".md", ".yaml"))


def gather(top, merged_heads=()):
    """({number: {"text", "where", "folder", "on_main"}}, the files of main, warnings). The newest state of each
    planning: its worktree, its branch here or on GitHub when it is not merged yet, else main."""
    warnings = []
    try:
        W.git(top, "fetch", "-q", "--prune", "origin")
    except OSError as e:
        warnings.append(f"origin cannot be fetched, so this is what was fetched last: {e}")
    main = _read_ref(top, "origin/main")
    merged = _plannings(main)
    found = {n: {"text": t, "where": "main", "folder": None, "on_main": True} for n, t in merged.items()}
    trees = _worktrees(top)
    refs = {}
    for line in W.git(top, "for-each-ref", "--format=%(refname:short) %(objectname)",
                      "refs/heads/plan-*", "refs/remotes/origin/plan-*").splitlines():
        ref, sha = line.split()
        branch = ref.removeprefix("origin/")
        refs.setdefault(branch, []).append((ref, sha))
    for branch in sorted(set(refs) | {b for b in trees if b.startswith("plan-")}):
        number = branch.removeprefix("plan-")
        candidates = []  # (date, preference, text, where)
        committed = {ref: _plannings(_read_ref(top, ref)).get(number) for ref, _ in refs.get(branch, [])}
        live = {ref: committed[ref] for ref, sha in refs.get(branch, [])
                if sha not in merged_heads and not _contains(top, "origin/main", ref)}
        if branch in live and f"origin/{branch}" in live and _contains(top, f"origin/{branch}", branch):
            del live[branch]  # GitHub has that commit and goes on from it
        # a worktree whose commit is merged or behind counts only for what is not committed in it
        old = None if branch in live else committed.get(branch)
        if branch in trees:
            text = _plannings(S.read_files(os.path.join(trees[branch], S.PLAN))).get(number)
            if text is not None and text not in (merged.get(number), old):
                # a file that cannot be read is shown, so that it is repaired: "~" is after every date
                candidates.append((_updated(text) or "~", 2, text, trees[branch]))
        for ref, text in live.items():
            if text is not None and text != merged.get(number):
                candidates.append((_updated(text), 0 if ref.startswith("origin/") else 1, text, ref))
        if candidates:
            _, _, text, where = max(candidates, key=lambda c: c[:2])
            found[number] = {"text": text, "where": where, "folder": trees.get(branch), "on_main": False}
    return found, main, warnings


def _progress(main, number):
    tasks = []
    for path, text in main.items():
        level, numbers = S._level(path)
        if level == "task" and numbers[-1].startswith(number + "."):
            try:
                tasks.append(S.front_matter(text)[0])
            except S.PlanError:
                tasks.append({})
    if not tasks:
        return None
    counts = ", ".join(f"{sum(k in t for t in tasks)} {k}" for k in S.FACTORY_FIELDS)
    return f"{len(tasks)} tasks, {counts}"


def _changes(top, gh, since, ref=None):
    """What may make an answer out of date: framework releases and decisions from the day of the last save on, without
    the decisions that `ref`, the planning's branch, already has."""
    out = []
    try:
        out += [f"tl-framework {tag} ({day})" for tag, day in gh.releases(FRAMEWORK) if day >= since]
    except G.GitHubError as e:
        out.append(f"framework releases unknown, GitHub cannot be read: {e}")
    # by the day it was merged: a decision may have been committed on its branch long before
    names = set(W.git(top, "log", "origin/main", "--first-parent", "--diff-merges=first-parent",
                      f"--since={since}T00:00:00", "--name-only", "--format=", "--", S.DECISIONS).splitlines())
    if ref:
        names &= set(W.git(top, "diff", "--name-only", ref, "origin/main", "--", S.DECISIONS).splitlines())
    names = {n.rpartition("/")[2] for n in names}
    return out + [f"decision {n}" for n in sorted(names) if n.startswith("adr-")]


def _one(top, repo, ws, number, entry, main, pulls, gh, mine):
    """The lines of one planning."""
    out = []
    other = holder(ws, number, mine)
    if other:
        out.append(f"{number}: another session is planning it now (since {str(other['since'])[:16]}): do not start a "
                   "second one")
    progress = _progress(main, number)
    if not entry:
        if not progress:
            out.append(f"{number}: no planning yet: start at step goal")
        elif ", 0 approved" in progress:
            out.append(f"{number}: drafts only, {progress}: start at step goal and fill their gaps")
        else:
            out.append(f"{number}: approved, {progress}; offer the next phase or a change")
        return out
    fields, problem = _read(entry["text"])
    if problem:
        return [*out, f"{number}: planning.yaml in {entry['where']} is not valid: {problem}"]
    branch = f"plan-{number}"
    pull = next((p for p in pulls or [] if p["branch"] == branch and not p["merged"]), None)
    step, phase = fields["step"], fields.get("phase")
    approved = entry["on_main"] and step in ("gate-1", "approved")
    state = "approved" if approved else "a plan waiting for you" if pull and not pull["draft"] else "unfinished"
    out.append(f"{number}: {state}, step {step}" + (f", phase {phase}" if phase else "") + f", saved {fields['updated']}")
    out.append(f"  read from {entry['where']}" + (f"; go on in {entry['folder']}" if entry["folder"] else ""))
    if progress:
        out.append(f"  merged: {progress}")
    if pull:
        out.append(f"  {'draft pull request' if pull['draft'] else 'waits for you'}: {pull['url']}")
        try:
            out += [f"    {who}: {' '.join(text.split())}" for who, text in gh.pull_comments(repo, pull["number"])]
        except G.GitHubError as e:
            out.append(f"    comments unknown, GitHub cannot be read: {e}")
    if not approved:
        out += [f"  agreed, {a['topic']}: {a['answer']}" for a in fields["answered"]]
        out += [f"  open, {o['topic']}: {o['question']} (proposal: {o['proposal']})" for o in fields["open"]]
    out.append(f"  next: {fields['next']}")
    at = entry["where"]  # main, a ref, or the worktree of the branch
    changes = _changes(top, gh, fields["updated"], None if entry["on_main"] else branch if at == entry["folder"] else at)
    if changes:
        out.append("  changed since it was saved, check which answers it affects:")
        out += [f"    {c}" for c in changes[:20]]
        if len(changes) > 20:
            out.append(f"    and {len(changes) - 20} more: git log origin/main --first-parent --diff-merges=first-parent "
                       f"--name-only --since={fields['updated']} -- {S.DECISIONS}, and the releases of tl-framework")
    return out


def status(top, ws, number, gh, mine):
    """The lines of `factory plan status [number]`."""
    wanted = key(number) if number else None
    repo = W.here(top)[0]
    warnings, pulls = [], None
    try:
        pulls = gh.pulls(repo)
    except G.GitHubError as e:
        warnings.append(f"pull requests unknown, GitHub cannot be read: {e}")
    found, main, more = gather(top, {p["head"] for p in pulls or [] if p["merged"]})
    warnings += more
    if wanted:
        out = _one(top, repo, ws, wanted, found.get(wanted), main, pulls, gh, mine)
    else:
        open_ = {n: e for n, e in found.items()
                 if not (e["on_main"] and (_read(e["text"])[0] or {}).get("step") in ("gate-1", "approved"))}
        out = [line for n in sorted(open_, key=lambda n: [int(x) for x in n.split(".")])
               for line in _one(top, repo, ws, n, open_[n], main, pulls, gh, mine)] or ["nothing is being planned"]
    return warnings + out
