# Generated from `tl-product-ideas` (.factory/finish_lib.py), do not edit here.
"""The end of a step and of a milestone (docs/v3/backlog-layout.md, section 4): whether a step is really done, and the UAT
of a milestone, which a person approves or rejects. At the end of the file, the same for a phase of the central plan
(docs/v3/software-factory/process.md, gate 2), which a person answers task by task.

No file holds a state. A UAT round is one `uat` issue and one tag; the fix steps of a rejection are a draft pull request.
The answers of a phase are comments on its issue, in the private repository.
"""
import collections
import json
import os
import re
import subprocess
import tempfile

import yaml

import builder_lib as B
import github_lib as G
import log_lib as L
import notify_lib as N
import plan_lib as P
import resource_lib as Q
import state_lib as S
import waves_lib as W

HOW = {
    "product": "Open the tag in a folder of its own, `git fetch --tags && git worktree add ../{repo}-{tag} {tag}`, and start "
               "the product there as its README says, on the ports in `docs/local-ports.md`.",
    "framework": "Run the acceptance tests of a sample product on the release candidate, and read the changelog.",
    "platform": "Run the changed workflows in the scratch repository: they are green, and red where they should be.",
    "starter": "Make a fresh copy at the tag and run `init-repo-setup` in it: the copy builds and its tests pass.",
    "factory": "Run the changed commands at the tag, first with `--dry-run` where they have it.",
}


class FinishError(RuntimeError):
    pass


# ---------------------------------------------------------------- a step
def _missing_proof(repo, pull, check, gh):
    """Why the acceptance tests of a pull request prove nothing, or None."""
    answers = [a for name, a in gh.checks(repo, pull["head"]) if name.split(" / ")[-1] == check]
    if not answers:
        return f"no check `{check}` ran on #{pull['number']}"
    if None in answers:
        return f"the check `{check}` still runs on #{pull['number']}"
    return None if set(answers) == {"SUCCESS"} else f"the check `{check}` is not green on #{pull['number']}"


def step_open(plan, state, repo, sid, check, gh):
    """Everything that keeps a step from being done; an empty list means that it is."""
    if state["error"]:
        raise FinishError(state["error"])
    if sid in plan["finished_before"]:
        return []
    if sid not in plan["steps"]:
        raise FinishError(f"there is no step {sid} here")
    finals = [p for p in gh.pulls(repo) if G.step_of(p)[:2] == (sid, True)]
    final = max(finals, key=lambda p: (p["merged"], p["number"]), default=None)
    out = []
    if not final:
        out.append(f"no pull request says `Step: {sid} final`")
        out += [G.step_of(p)[2] for p in gh.pulls(repo) if G.step_of(p)[2] and f"Step: {sid} final" in (p["body"] or "")]
        out += [f"{S.label(u)} is {u['state']}" + (f": {'; '.join(u['why'])}" if u["why"] else "")
                for u in state["units"] if u["step"] == sid]
    elif not final["merged"]:
        out.append(f"#{final['number']} is {'a draft' if final['draft'] else 'open'}, not merged")
    if final and plan["steps"][sid]["acceptance"]:
        out.append(_missing_proof(repo, final, check, gh))
    return [o for o in out if o]


# ---------------------------------------------------------------- the rounds of a milestone
def tag_name(mid, number):
    """A rejected round keeps its tag, so that the next one can be compared with it."""
    return f"{mid}-uat" + (f"-{number}" if number > 1 else "")


def _milestone(plan, state, mid):
    if state["error"]:
        raise FinishError(state["error"])
    if mid not in plan["milestones"]:
        raise FinishError(f"there is no milestone {mid} here")
    return plan["milestones"][mid]


def _current(plan, state, repo, mid, gh):
    """(the milestone, its open `uat` issue, the number of the round)."""
    m, rounds = _milestone(plan, state, mid), S.uat_issues(gh.issues(repo, "uat"), mid)
    if state["milestones"][mid] != S.TESTED or not rounds:
        raise FinishError(f"{mid} is not in UAT: it is {state['milestones'][mid] or 'being built'}")
    return m, rounds[-1], len(rounds)


# ---------------------------------------------------------------- uat start
def _not_ready(plan, state, wave, m, check, gh):
    """Why a milestone cannot go to a person, as lines."""
    mid, now = m["id"], state["milestones"][m["id"]]
    if wave.get("uat") == "none":
        return [f"{wave['repo']} has no UAT: a person approves each of its pull requests"]
    if now in (S.TESTED, S.APPROVED):
        return [f"it is {now}"]
    out = list(state["holds"][mid])
    if S.spec_open(gh.pulls(wave["repo"]), mid):
        out.append("a pull request that changes its steps is not merged")
    for sid in m["steps"] + m["fixes"]:
        out += [f"step {sid}: {why}" for why in step_open(plan, state, wave["repo"], sid, check, gh)]
    if not re.search(r"^- \[[ x]\] \S", P.section(m["body"], "What to test at UAT"), re.M):
        out.append(f"{m['file']} does not say what to test at UAT")
    return out


def _main_problems(repo, sha, ignore, gh):
    """The checks of a commit of main that are red or still run."""
    return [f"main ({sha[:7]}): the check {name} " + ("still runs" if answer is None else "is not green")
            for name, answer in gh.checks(repo, sha) if name.split(" / ")[-1] not in ignore and answer not in G.GREEN]


def pack(plan, wave, m, tag, sha, reviews, gh):
    """The text of the `uat` issue: everything a person needs to test the milestone."""
    base, built = f"https://github.com/{G.ORG}/{wave['repo']}", []
    for sid in m["steps"] + m["fixes"]:
        pulls = ", ".join(f"#{p['number']}" for p in gh.pulls(wave["repo"]) if p["merged"] and G.step_of(p)[0] == sid)
        built.append(f"- {sid} {plan['steps'][sid]['title']}" + (f" ({pulls})" if pulls else ""))
    return "\n".join([
        f"Milestone: {m['id']}", "",
        f"**{m['title']}** is built and waits for your test: tag [`{tag}`]({base}/tree/{tag}), commit {sha[:7]}, "
        f"[the milestone]({base}/blob/{tag}/{wave['folder']}/{m['file']}).", "",
        "## What to test", "", P.section(m["body"], "What to test at UAT"), "",
        "## How to test it", "", HOW[wave.get("uat", "product")].format(repo=wave["repo"], tag=tag), "",
        "## What was built", "", *built, "",
        "## Review results", "", reviews.strip(), "",
        "## Your answer", "", "In a terminal, in this repository:", "",
        f"- `python .factory/factory.py uat approve {m['id']}` unlocks the next milestone.",
        f"- `python .factory/factory.py uat reject {m['id']} --fix <step> \"<what is wrong>\"` drafts one fix step for each "
        "`--fix`.", ""])


def start(plan, state, wave, mid, reviews, conf, gh, dry=False):
    """Tags main and opens the `uat` issue. Returns the lines to print."""
    m, repo = _milestone(plan, state, mid), wave["repo"]
    why = _not_ready(plan, state, wave, m, conf["acceptance_check"], gh)
    if why:
        raise FinishError(f"{mid} cannot go to UAT:\n  " + "\n  ".join(why))
    if not (reviews or "").strip():
        raise FinishError("--reviews names a file with the results of the milestone's reviews; it is empty or not given")
    before = len(S.uat_issues(gh.issues(repo, "uat"), mid))
    tag = tag_name(mid, before + 1)
    there = gh.tag(repo, tag)  # left by a start that could not open its issue
    sha = there or gh.head(repo)
    if before and gh.tag(repo, tag_name(mid, before)) == sha:
        raise FinishError(f"{mid} cannot go to UAT: nothing has merged since {tag_name(mid, before)} was rejected")
    why = _main_problems(repo, sha, conf["breaker"]["ignore_checks"], gh)
    if why:
        raise FinishError(f"{mid} cannot go to UAT:\n  " + "\n  ".join(why))
    text = pack(plan, wave, m, tag, sha, reviews, gh)
    if dry:
        return [f"would tag {sha[:7]} as {tag} and open this issue:", "", text]
    if not there:
        gh.create_tag(repo, tag, sha)
    try:
        url = N.tell(gh, conf, repo, f"{mid.upper()} ready for UAT: {m['title']}", text, "uat")
    except G.GitHubError as e:
        raise FinishError(f"{e}\nThe tag {tag} is there, the issue is not: run the same command again") from e
    return [f"{mid} is in UAT: {url}"]


# ---------------------------------------------------------------- uat approve
def approve(plan, state, wave, mid, gh):
    _, issue, _ = _current(plan, state, wave["repo"], mid, gh)
    gh.close_issue(wave["repo"], issue["number"], issue["body"], ("uat", "uat-approved"))
    return [f"{mid} is approved (#{issue['number']}); the next milestone may build"]


# ---------------------------------------------------------------- uat reject
def _short(text, limit=80):
    return text if len(text) <= limit else text[:limit - 1].rsplit(" ", 1)[0] + "…"


def fix_files(plan, m, fixes, tag, files):
    """{path: text} of the new steps and the changed milestone. `fixes` is [(the step that built it, what is wrong)]."""
    out, ids = {}, []
    for origin, text in fixes:
        step, lane = plan["steps"][origin], origin.rsplit(".", 1)[0]
        used = [s for s in (*plan["steps"], *plan["finished_before"], *ids) if s.rsplit(".", 1)[0] == lane]
        sid, title = f"{lane}.{max(P.step_key(s)[2] for s in used) + 1}", _short(f"Fix: {text}")
        ids.append(sid)
        out[f"{step['file'].split('/')[0]}/{sid}-{B.slug(title)}.md"] = "\n".join([
            "---", f"step: {sid}", f"title: {json.dumps(title, ensure_ascii=False)}", f"tier: {step['tier']}", "needs: []",
            "condition: null", f"paths: {json.dumps(step['paths'], ensure_ascii=False)}", "acceptance: []", "---", "",
            f"# {sid} {title}", "", f"**Why:** found at the UAT of [{m['id']}](../{m['file']}), tag `{tag}`, in what step "
            f"{origin} built.", "", "## Done when", "", f"- [ ] This is fixed: {text}", "", "## What", "", "TBD", "",
            "## Notes", "", "TBD", ""])
    _, top, body = files[m["file"]].split("---\n", 2)
    line = f"fixes: [{', '.join([*m['fixes'], *ids])}]\n"
    new, found = re.subn(r"^fixes:[^\n]*\n(?:[ \t]*- [^\n]*\n)*", lambda _: line, top, count=1, flags=re.M)
    out[m["file"]] = f"---\n{new if found else top + line}---\n{body}"
    errors = P.load({**files, **out})["errors"]
    if errors:
        raise FinishError("the drafted fix steps are not a good backlog:\n  " + "\n  ".join(errors))
    return out


def push(clone, branch, files, message, options=()):
    """One commit on top of origin/main as a new branch on GitHub, without touching any folder of the clone. `options`
    are git's `-c` settings by which the commit and the push are the factory app's."""
    def git(*args, data=None, env=None):
        r = subprocess.run(["git", "-C", clone, *options, *args], input=data, capture_output=True, env=env, timeout=120)
        if r.returncode:
            raise OSError(r.stderr.decode("utf-8", "replace").strip()[-200:])
        return r.stdout.decode("utf-8").strip()
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "GIT_INDEX_FILE": os.path.join(tmp, "index")}
        git("read-tree", "origin/main", env=env)
        for path, text in files.items():
            blob = git("hash-object", "-w", "--stdin", data=text.encode("utf-8"))
            git("update-index", "--add", "--cacheinfo", f"100644,{blob},{path}", env=env)
        tree = git("write-tree", env=env)
    commit = git("commit-tree", tree, "-p", "origin/main", "-m", message)
    git("push", "-q", "origin", f"{commit}:refs/heads/{branch}")


def _draft_fixes(plan, wave, clone, m, fixes, number, gh):
    """The address of the draft pull request with the fix steps, also one left by a rejection that failed half way."""
    repo, tag = wave["repo"], tag_name(m["id"], number)
    branch, title = f"spec-{tag}-fixes", f"docs({m['id']}): fix steps after the UAT"
    there = [p["url"] for p in gh.pulls(repo) if p["branch"] == branch and not p["merged"]]
    if there:
        return there[0]
    if branch not in B.branches(clone)[1]:
        new = fix_files(plan, m, fixes, tag, P.read_ref(clone, "origin/main", wave["folder"]))
        push(clone, branch, {f"{wave['folder']}/{p}": t for p, t in new.items()}, title,
             getattr(gh, "git_options", ()))
    return gh.create_draft(repo, branch, title, "\n".join([
        f"The fix steps of {m['id']} after its UAT was rejected:", "", *(f"- {text} (built in {sid})" for sid, text in fixes),
        "", "Before it is ready for review, the wave lead gives each step its acceptance test, its exact paths and its "
        "What. A person approves it; the steps can start when it has merged.", ""]))


def reject(plan, state, wave, workspace, mid, fixes, conf, gh, dry=False):
    """Drafts one fix step for each defect, closes the round as rejected, and logs which pull requests let it through."""
    repo, clone = wave["repo"], os.path.join(workspace, wave["repo"])
    m, issue, number = _current(plan, state, repo, mid, gh)
    fixes = [(sid, " ".join(text.split())) for sid, text in fixes]
    if not fixes or not all(text for _, text in fixes):
        raise FinishError("a rejection needs at least one --fix <step> \"<what is wrong>\"")
    for sid, _ in fixes:
        if sid not in m["steps"] + m["fixes"]:
            raise FinishError(f"{sid} is no step of {mid}: name the step that built what is wrong")
    if dry:
        new = fix_files(plan, m, fixes, tag_name(mid, number), P.read_ref(clone, "origin/main", wave["folder"]))
        return [line for path, text in new.items() for line in (f"would write {wave['folder']}/{path}:", "", text)]
    try:
        url = _draft_fixes(plan, wave, clone, m, fixes, number, gh)
    except (OSError, subprocess.TimeoutExpired, G.GitHubError) as e:
        raise FinishError(f"{e}\n{mid} is still in UAT: run the same command again") from e
    answer = "\n".join([(issue["body"] or "").rstrip(), "", "## Rejected", "",
                        *(f"- {text} (built in {sid})" for sid, text in fixes), "", f"Fix steps: {url}", ""])
    try:
        gh.close_issue(repo, issue["number"], answer, ("uat", "uat-rejected"))
    except G.GitHubError as e:
        raise FinishError(f"{e}\nThe fix steps are drafted in {url}. If #{issue['number']} is still open, run the same "
                          "command again") from e
    out = [f"{mid} is rejected (#{issue['number']}); its fix steps: {url}",
           "The wave lead completes them and marks the pull request as ready; a person approves it"]
    try:
        L.write(workspace, conf, "uat-rejected", repo, cause=f"{tag_name(mid, number)}: " + "; ".join(t for _, t in fixes))
        for sid, text in fixes:
            passed = ", ".join(f"#{p['number']}" for p in gh.pulls(repo) if p["merged"] and G.step_of(p)[0] == sid)
            if passed:  # a step from before the adoption had no verifier
                L.write(workspace, conf, "escape", repo, sid, f"{passed} passed the verifier: {text}")
    except OSError as e:
        out.append(f"not in the factory log: {e}")
    return out


# ================================================================ the UAT of a phase of the central plan
# `entries` are plan_schema_lib's. The issue is in conf["headquarters"]; its comments are the answers:
#   uat-accept: <task> ...      a person        uat-reject: <task>, a blank line, the reason     a person
#   uat-reverted: <task>        a person        uat-round: <n> with fixed:, retest:, commit:    the factory
#   uat-void:                   a person: what others changed or deleted until now is left out, and no acceptance stands
# An acceptance also names the commit that was tested. A UAT is of a phase, or of one task with `release: alone`.
FACTORY_LOGIN = "trislab-factory[bot]"
REJECTIONS_UNTIL_STOP = 3
ANSWER = re.compile(r"^uat-(accept|reject|reverted|round|void):[ \t]*(.*)$")
# A rejection has one form only. What comes near it is never guessed at: it holds the phase until its author corrects it
REJECT = re.compile(r"uat-reject:[ \t]*(\d+(?:\.\d+){3})[ \t]*$")
MENTION = r"uat[\W_]{0,5}reject[a-z]*"
MENTIONED = re.compile(MENTION, re.I)
COMMAND = r"(?:(?:python3?\s+)?[\w./~-]{0,100}factory(?:\.py)?\s+)?"
# a line that starts so, also in a list, a checkbox or bold, and as the command itself; not in a quote (`>`)
STARTS = re.compile(rf"(?:\[x\]|[^\w>]|_|<\w[^<>]*>|(?:\d+|[a-z])[.)])*{COMMAND}{MENTION}", re.I)
ANOTHER = re.compile(rf"{MENTION}[\W_]*(?:(?:the|tasks?)[\W_]+)*(\d+(?:\.\d+){{3}})", re.I)
COMMIT = re.compile(r"^commit: (\S+) ([0-9a-f]{40})$", re.M)
REVERT_PULL = re.compile(r"^([\w.-]+): \S+/(\d+)$", re.M)


def is_person(login, kind, conf):
    return kind == "User" and login in conf["owners"]


def _alone(entry):
    return entry["fields"].get("release") == "alone"


def tasks_of(entries, unit):
    """The tasks of one UAT: a task with `release: alone` by itself, else those of a phase without such tasks. A task that
    is not approved is a new wish, and holds no phase."""
    if entries[unit]["level"] == "task":
        return [unit]
    return [n for n in _in_phase(entries, unit) if entries[n]["fields"].get("approved")]


def new_round(entries, unit, conf, gh):
    """The tasks of an open UAT with merged work that its person was not given yet: a fix of what was rejected, or anything
    else that the commits under test do not hold. start_phase() begins a round for them, and then there are none."""
    issue = next((i for i in reversed(uat_issues_of(unit, conf, gh)) if i["open"]), None)
    if not issue or _needs_nobody(entries, unit):
        return []
    now, commits, out = answers(entries, unit, conf, gh)[0], commits_of(issue, conf, gh), []
    for n in tasks_of(entries, unit):
        answer = now[n]
        if _fixes(entries, n, answer, gh) if _open_since(answer) else commits and merged_after(entries[n], n, commits, gh):
            out.append(n)
    return out


def _needs_nobody(entries, unit):
    """Whether every task of a UAT is `uat: auto`: `uat start` refuses it, so no new round ends a rejection there."""
    return not any(entries[n]["fields"]["uat"] == "person" for n in tasks_of(entries, unit))


def _in_phase(entries, phase):
    return sorted((n for n, e in entries.items() if e["level"] == "task" and n.rsplit(".", 1)[0] == phase
                   and not _alone(e)), key=P.step_key)


def unit_of(entries, number):
    """The phase or task whose UAT a phase's or a task's number belongs to."""
    entry = entries.get(number)
    if not entry or entry["level"] not in ("phase", "task"):
        raise FinishError(f"there is no phase or task {number} in the merged plan")
    return number if entry["level"] == "phase" or _alone(entry) else number.rsplit(".", 1)[0]


class Tampered(FinishError):
    """Somebody changed or deleted what a person or the factory wrote on a UAT issue."""


def _tampering(c, conf):
    """Who changed or deleted a comment that counts and was not theirs, or None. Also one owner is somebody else to
    another."""
    person = is_person(c["login"], c["type"], conf)
    if "deleted" in c:
        theirs = person and c["deleted"] == c["login"]
        if not theirs and c["deleted"] in (*conf["owners"], FACTORY_LOGIN, FACTORY_LOGIN.removesuffix("[bot]")):
            return f"{c['login']} deleted a comment of {c['deleted']}"
    elif c.get("editor") and (person or c["login"] == FACTORY_LOGIN) and (c["editor"] != c["login"] or not person):
        return f"{c['editor']} changed a comment of {c['login']}"
    return None


def _lines(c):
    return (c["body"] or "").replace("\r\n", "\n").strip().split("\n")


def _names_another(number, lines):
    """Whether the text below a rejection holds one more rejection."""
    return any(STARTS.match(line) or any(n != number for n in ANOTHER.findall(line)) for line in lines)


def _rejection(c):
    """(the task, the reason) when a person's comment is a rejection, else None. The task is None when the comment is not
    in the form of one, but a line starts like one. A comment that its author changed may have been one, so there any
    mention counts, also in a quote."""
    lines, edited = _lines(c), c.get("editor")
    m = REJECT.match(lines[0])
    if edited:
        below = [line.lstrip("> \t") for line in lines[1:]]
    else:
        below = [line for line in lines[1:] if not line.lstrip().startswith(">")]
    if m and not _names_another(m.group(1), below):
        return m.group(1), " ".join(" ".join(lines[1:]).split())
    if edited:
        wrong = MENTIONED.search(c["body"] or "")
    else:  # a round goes on with the text of the walk and the reviews
        wrong = any(STARTS.match(line) for line in (_head(lines) if lines[0].startswith("uat-round:") else lines))
    return (None, "") if m or wrong else None


def _touched(comments, conf):
    """[(when, who did what, the comment)] of what somebody else changed or deleted."""
    found = [(c["created"] if "deleted" in c else c["edited"], _tampering(c, conf), c) for c in comments]
    return [(when, why, c) for when, why, c in found if why]


def _is_void(c, conf):
    return (is_person(c["login"], c["type"], conf) and not c.get("editor") and "deleted" not in c
            and _lines(c)[0].startswith("uat-void:"))


def _voided(comments, conf):
    """{UAT (see _comments_of()): when a person last voided what had been touched there until then}."""
    out = collections.defaultdict(str)
    for c in comments:
        if _is_void(c, conf):
            out[c.get("own")] = max(out[c.get("own")], c["created"])
    return out


def readable(comments, conf):
    """The comments that count: of a person or the factory, and never changed. A rejection that its own author changed
    still rejects: only an acceptance lapses by that. When somebody else changed or deleted a comment, no answer can be
    trusted, until a person has looked and voided it."""
    voided = _voided(comments, conf)
    for when, why, c in _touched(comments, conf):
        if when >= voided[c.get("own")]:
            raise Tampered(f"{why} on UAT issue #{c.get('issue', '?')}, so its answers cannot be trusted: a person looks at "
                           f"the issue, then runs `uat void {c.get('unit', '<phase>')}` and answers again")

    def counts(c):
        if "deleted" in c or _tampering(c, conf):
            return False
        if is_person(c["login"], c["type"], conf):
            return not c.get("editor") or _rejection(c) is not None
        return c["login"] == FACTORY_LOGIN
    return [c for c in comments if counts(c)]


def _said_at(c):
    """When what a comment says now was said, to sort by. In the same second a changed comment comes last."""
    return (c["edited"], 1) if c.get("editor") else (c["created"], 0)


def replay(comments, conf):
    """{task: its answer} from the comments of UAT issues, in the order in which they were said: a rejection that its
    author changed counts from the change, so nothing older fixes or answers it. Only a person of conf["owners"] accepts or
    rejects; an app's comment counts only for a new round, which accepts nothing. A rejection that cannot be read is an
    error: nobody would see that it does nothing. `where` is the latest rejection in words, `own` whose issue it is on."""
    out = collections.defaultdict(lambda: {"accepted": None, "rejected": None, "rejections": [], "reverted": None,
                                           "where": "", "own": None})
    for c in sorted(readable(comments, conf), key=_said_at):
        lines, person = _lines(c), is_person(c["login"], c["type"], conf)
        rejection = _rejection(c) if person else None
        if rejection:
            where = f"the comment by {c['login']} of {c['created']} on UAT issue #{c.get('issue', '?')}"
            n, reason = rejection
            if not n:
                raise FinishError(f"{where} speaks of a rejection (`uat-reject`), but is not in the form of one. Its author "
                                  "makes the first line exactly `uat-reject: <task>`, with the reason below it and one task "
                                  "in each comment, or takes every mention out when it is no rejection")
            when, _ = _said_at(c)
            out[n].update(accepted=None, rejected=when, where=where, own=c.get("own"))
            out[n]["rejections"].append((when, reason))
            continue
        m = ANSWER.match(lines[0])
        if not m:
            continue
        what, rest = m.group(1), m.group(2).split()
        if what == "round":
            for line in _head(lines):  # below it is the text of the walk and the reviews
                key, _, numbers = line.partition(":")
                for n in numbers.split():
                    if key == "fixed":
                        out[n].update(rejected=None, reverted=None)
                    elif key == "retest":
                        out[n]["accepted"] = None
        elif not person:
            continue
        elif what == "void":
            for answer in out.values():
                answer["accepted"] = None
        elif what == "accept":
            commits = dict(COMMIT.findall("\n".join(lines[1:])))
            for n in rest:  # accepted in a UAT of its own, a task was not looked at together with the phase
                if not out[n]["rejected"] and not c.get("own"):
                    out[n]["accepted"] = (c["login"], c["created"], commits)
        elif what == "reverted":
            pull = REVERT_PULL.search("\n".join(lines[1:]))
            for n in rest:
                if pull:
                    out[n]["reverted"] = (pull.group(1), int(pull.group(2)), c["created"])
    return out


def _outside(entries, number, where):
    """What a person does about an open rejection of a task that is not in the UAT where it stands."""
    entry = entries.get(number)
    out = (f"{where} rejects {number}, which is not in this UAT. When the number is wrong, its author corrects the first "
           "line to `uat-reject: <task>`. ")
    if not entry or entry["level"] != "task" or not entry["fields"].get("approved"):
        return out + f"{number} is not an approved task of the plan; when nothing else is meant, they delete the comment"
    if entry["fields"].get("tested"):
        return out + (f"{number} is already tested. When it still does not work, they first plan a task that repairs it. "
                      "Only then they delete the comment")
    unit = unit_of(entries, number)
    if not _needs_nobody(entries, unit):
        return out + (f"When it is right, {number} belongs to the UAT of {unit}: they first reject it there, once that is "
                      f"open, with `uat reject {number} \"<what is wrong>\"`, and only then delete the comment")
    return out + (f"When it is right: {number} is now tested without a person, so it cannot be rejected. They first plan a "
                  "task that repairs it, and only then delete the comment, if it is still in the way")


def _of_unit(issues, unit):
    """The UAT issues of a phase, or of a task with one of its own, the oldest first."""
    return sorted((i for i in issues if re.match(rf"Phase: {re.escape(unit)}[ \t]*\r?$", i["body"] or "", re.M)),
                  key=lambda i: i["number"])


def uat_issues_of(phase, conf, gh):
    return _of_unit(gh.issues(conf["headquarters"], "uat"), phase)


def _comments_of(entries, phase, conf, gh):
    """The comments on the UAT issues of a phase, and on those that its tasks had of their own while they were
    `release: alone`: what was rejected there stays rejected. `own` is that task, or None for an issue of the phase."""
    every = gh.issues(conf["headquarters"], "uat")
    owns = [None, *(n for n in tasks_of(entries, phase) if n != phase)]
    return [c for own in owns for i in _of_unit(every, own or phase) for c in _said_on(i, phase, conf, gh, own)]


def _said_on(issue, unit, conf, gh, own=None):
    """The comments on one UAT issue. `unit` is what a person voids when one of them was touched."""
    return [{**c, "issue": issue["number"], "unit": unit, "own": own}
            for c in gh.comments(conf["headquarters"], issue["number"])]


def _is_named(number, issue, comments):
    """Whether a UAT issue speaks of a task, in its text or in a comment. A deleted comment has no text, so a task that joins
    the UAT later is named by the new round, or by reject_task(), as well as by its rejection."""
    named = re.compile(rf"(?<![\d.]){re.escape(number)}(?!\.?\d)")
    return any(named.search(text or "") for text in (issue["body"], *(c["body"] for c in comments)))


def _from_its_phase(entries, number, answer, conf, gh):
    """Adds to the answer of a task with `release: alone` what was said of it in the UAT of its phase: a rejection or a
    revert there still counts until a fix has merged. An issue that never named the task holds no urgent fix, whatever
    was changed on it; only what a person voided there counts, because a void is said on the latest issue."""
    phase, said = number.rsplit(".", 1)[0], []
    for issue in uat_issues_of(phase, conf, gh):
        comments = _said_on(issue, phase, conf, gh)
        names_it = _is_named(number, issue, comments)
        said += [c for c in comments if names_it or _is_void(c, conf)]
    before = replay(said, conf)[number]
    answer["rejections"] = sorted([*before["rejections"], *answer["rejections"]])
    if _open_since(before) and not _fixes(entries, number, before, gh):
        answer["accepted"] = None
        if (before["rejected"] or "") > (answer["rejected"] or ""):
            answer.update(rejected=before["rejected"], where=before["where"])
        answer["reverted"] = max(filter(None, (answer["reverted"], before["reverted"])), key=lambda r: r[2], default=None)


def _is_kept(entries, number, phase, answer, gh):
    """Whether an open rejection on an issue of `phase`, of a task that is not in its UAT, needs nobody's hand: the task has
    `release: alone` now and reads it itself, see _from_its_phase(). A tested task is no work any more, so there only a
    rejection that was fixed is over."""
    entry = entries.get(number)
    return (bool(entry) and entry["level"] == "task" and _alone(entry) and bool(entry["fields"].get("approved"))
            and number.rsplit(".", 1)[0] == phase and answer["own"] is None
            and (not entry["fields"].get("tested") or bool(_fixes(entries, number, answer, gh))))


def answers(entries, phase, conf, gh):
    """(replay() of every UAT issue of a phase, the number of the latest one or None). An open rejection of a task that is
    not in this UAT is an error, as one that cannot be read. Where no task needs a person, a merged fix ends a rejection."""
    issues, tasks = uat_issues_of(phase, conf, gh), tasks_of(entries, phase)
    out = replay(_comments_of(entries, phase, conf, gh), conf)
    if _alone(entries[phase]):
        _from_its_phase(entries, phase, out[phase], conf, gh)
    for n, answer in out.items():
        if n not in tasks:
            if answer["rejected"] and not answer["reverted"] and not _is_kept(entries, n, phase, answer, gh):
                raise FinishError(_outside(entries, n, answer["where"]))
        elif _open_since(answer) and _needs_nobody(entries, phase) and _fixes(entries, n, answer, gh):
            answer.update(rejected=None, reverted=None)
    return out, issues[-1]["number"] if issues else None


def _open_since(answer):
    """When a task was last rejected or taken out of main, or None: only what merged after it is the fix."""
    return max([when for when in (answer["rejected"], (answer["reverted"] or (None,))[-1]) if when], default=None)


def _head(lines):
    """The lines after the first one of an answer, up to the first empty one."""
    return lines[1:lines.index("")] if "" in lines else lines[1:]


def commits_of(issue, conf, gh):
    """{repository: commit} under test: the latest that the issue (above its first heading) or a new round names."""
    texts = [(issue["body"] or "").replace("\r\n", "\n").split("\n## ")[0]]
    unit = re.search(r"^Phase: ([\d.]+)", issue["body"] or "", re.M)
    for c in readable(_said_on(issue, unit.group(1) if unit else "<phase>", conf, gh), conf):
        lines = _lines(c)
        if lines[0].startswith("uat-round:"):
            texts.append("\n".join(_head(lines)))
    return dict(found for text in texts for found in COMMIT.findall(text))


def under_test(entries, number, conf, gh):
    """The commits that an acceptance of this number would be about, one line each."""
    issue = _open_issue(unit_of(entries, number), conf, gh)
    return [f"under test: {repo} {sha}" for repo, sha in commits_of(issue, conf, gh).items()] + \
        [f"read from issue #{issue['number']}; `uat run` puts exactly these commits in folders"]


def merged_after(entry, number, commits, gh):
    """The merged pull requests of a task that the commit under test does not hold."""
    repo = entry["fields"]["repo"]
    return [p for p in _pulls_of(entry, number, gh) if p["merged"]
            and (repo not in commits or not gh.contains(repo, gh.merged(repo, p["number"])["sha"], commits[repo]))]


def taken_out(answer, gh):
    """None when a task was not reverted, else whether the revert has merged."""
    if not answer["reverted"]:
        return None
    repo, number, _ = answer["reverted"]
    return any(p["number"] == number and p["merged"] for p in gh.pulls(repo))


def _open_issue(phase, conf, gh):
    found = [i for i in uat_issues_of(phase, conf, gh) if i["open"]]
    if not found:
        raise FinishError(f"{phase} is not in UAT: no open `uat` issue names it")
    return found[-1]


def _pulls_of(entry, number, gh):
    return [p for p in gh.pulls(entry["fields"]["repo"]) if G.step_of(p)[0] == number]


def _since(entry, number, when, gh):
    """The pull requests of a task that merged after a moment."""
    repo = entry["fields"]["repo"]
    return [p for p in _pulls_of(entry, number, gh) if p["merged"] and gh.merged(repo, p["number"])["at"] > when]


def _open_revert(answer, gh):
    """The number of the pull request that is to take a task out of main, while it is open, or None."""
    if not answer["reverted"]:
        return None
    repo, pull, _ = answer["reverted"]
    return pull if any(p["number"] == pull and not p["merged"] for p in gh.pulls(repo)) else None


def _out_since(answer, gh):
    """When a reverted task was taken out of main: when that was said, or when the pull request merged after it."""
    repo, pull, said = answer["reverted"]
    return max([said, *(gh.merged(repo, pull)["at"] for p in gh.pulls(repo) if p["number"] == pull and p["merged"])])


def _fixes(entries, number, answer, gh):
    """The pull requests that end the open rejection or revert of a task: what merged after it. A revert takes out also a fix
    that merged before it, so there is none while it is open. A closed one is not listed, and takes nothing out."""
    if _open_revert(answer, gh):
        return []
    when = max(_open_since(answer), _out_since(answer, gh) if answer["reverted"] else "")
    return _since(entries[number], number, when, gh)


def _revert_says(number, answer, gh):
    """What has become of the revert of a task."""
    pull = answer["reverted"][1]
    if _open_revert(answer, gh):
        return f"#{pull}, which takes {number} out of main, is still open"
    if taken_out(answer, gh):
        return f"{number} is taken out of `main`"
    return f"{number} is rejected (#{pull}, which was to take it out of main, was closed)"


def _close_or_merge(number, pull):
    return f"#{pull}, which takes {number} out of main, is still open: close it, or merge it and then a newer fix"


RETURNED = "returned"  # the label of an issue that sends a merged task back before a person is asked
RETURNED_LINE = re.compile(r"\ATask: (\d+(?:\.\d+){3})[ \t]*\r?$", re.M)


def _returns(number, conf, gh):
    """The issues, open or closed, that sent a task back, the oldest first."""
    return sorted((i for i in gh.issues(conf["headquarters"], RETURNED)
                   if (m := RETURNED_LINE.match(i["body"] or "")) and m.group(1) == number), key=lambda i: i["number"])


def returned(entries, conf, gh):
    """{task: the reason} of the merged tasks that failed the factory's own review or walk of their phase, and no fix has
    merged since. A person who closes the issue takes that back."""
    out = {}
    for issue in sorted(gh.issues(conf["headquarters"], RETURNED), key=lambda i: i["number"]):
        m = RETURNED_LINE.match(issue["body"] or "")
        entry = entries.get(m.group(1)) if m and issue["open"] else None
        if entry and entry["level"] == "task" and entry["fields"].get("approved") and not entry["fields"].get("tested") \
                and not _since(entry, m.group(1), issue["createdAt"], gh):
            out[m.group(1)] = " ".join(issue["body"][m.end():].split())
    return out


def _stop_returned(entry, number, conf, gh):
    """[line] after stopping a task that was sent back too often, or [] when it was not, or is stopped for that already."""
    times, repo = len(_returns(number, conf, gh)), entry["fields"]["repo"]
    title = f"{number} stopped: sent back {times} times before UAT"
    if times < REJECTIONS_UNTIL_STOP or any(i["title"] == title for i in gh.issues(repo, "blocked")):
        return []
    try:
        url = N.tell(gh, conf, repo, title, f"Step: {number}\n\nSent back {times} times by the review or the walk of its "
                     "phase. A person and an agent look at it together. Close this issue to start it again.", "blocked",
                     urgent=True)
    except G.GitHubError as e:
        raise FinishError(f"{number} is sent back, but the issue that stops it could not be opened: {e}\nRun the same "
                          "command again") from e
    return [f"{number} stops: {url}"]


def return_task(entries, number, reason, conf, gh, dry=False):
    """Sends a merged task back to a worker, because the review or the walk of its phase found a defect. An agent may do
    this: it answers no UAT and accepts nothing. The reason stays in the private headquarters. At the third time the task
    stops, as with a person's rejections."""
    phase, hq = unit_of(entries, number), conf["headquarters"]
    entry, reason = entries[number], " ".join((reason or "").split())
    if entry["level"] != "task":
        raise FinishError("return names one task: the one that has to be repaired")
    if number not in tasks_of(entries, phase):
        raise FinishError(f"{number} is not approved, so nothing of it is built")
    if entry["fields"].get("tested"):
        raise FinishError(f"{number} is already tested, so nobody would fix it: a person plans a task that repairs it")
    if number in returned(entries, conf, gh):
        return [f"{number} was sent back before", *([] if dry else _stop_returned(entry, number, conf, gh))]
    pulls = _pulls_of(entry, number, gh)
    if not any(p["merged"] for p in pulls) or any(not p["merged"] for p in pulls):
        raise FinishError(f"{number} is not merged, so it is still work: its lane goes on with it")
    if not reason:
        raise FinishError("a return needs its reason: what was done, what was seen and what should have been seen")
    if dry:
        return [f"{number}: would be sent back"]
    for old in (i for i in _returns(number, conf, gh) if i["open"]):  # its fix has merged
        gh.close_issue(hq, old["number"], old["body"], (RETURNED,))
    url = gh.open_issue(hq, f"{number} sent back: {entry['fields']['title']}", f"Task: {number}\n\n{reason}\n", (RETURNED,))
    if hasattr(gh.issues, "cache_clear"):
        gh.issues.cache_clear()  # the count below holds this one
    return [f"{number} is sent back ({url}): its fix is a new pull request of the same task",
            *_stop_returned(entry, number, conf, gh)]


def sent_back(entries, conf, gh):
    """{task: {"wait", "reason"}} of the merged tasks that are work again: rejected, taken out of main or returned by the
    factory itself, and no fix has merged since. `wait` is (state, why) of what comes before the fix, or None. When the
    answers of a phase cannot be read, its tasks are unknown."""
    out = {}
    open_ = [n for n, e in entries.items() if e["level"] == "task" and e["fields"].get("approved")
             and not e["fields"].get("tested")]
    for unit in dict.fromkeys(unit_of(entries, n) for n in open_):
        tasks, found = [n for n in tasks_of(entries, unit) if n in open_], {}
        try:
            now = answers(entries, unit, conf, gh)[0]
            for n in (n for n in tasks if n in now):
                answer, wait = now[n], None
                pull = _open_revert(answer, gh)
                if pull:
                    wait = S.BLOCKED, f"the pull request that takes it out of main, #{pull}, is open"
                if answer["rejected"] and _stop_missing(entries[n], n, answer, gh):
                    wait = S.BLOCKED, (f"it was rejected {len(answer['rejections'])} times and its `blocked` issue is "
                                       "missing: run `uat reject` for it again")
                if _open_since(answer) and not _fixes(entries, n, answer, gh):
                    found[n] = {"wait": wait, "reason": answer["rejections"][-1][1] if answer["rejections"] else ""}
            for n, reason in returned(entries, conf, gh).items():
                if n in tasks and n not in found:
                    found[n] = {"wait": None, "reason": reason}
        except (FinishError, G.GitHubError) as e:
            found = {n: {"wait": (S.UNKNOWN, f"its UAT cannot be read: {e}"), "reason": ""} for n in tasks}
        out.update(found)
    return out


def _phase_problems(entries, tasks, conf, gh, walked=None):
    """(what keeps a phase from a person, {repository: the commit to test}). `walked` are the commits that were reviewed
    and walked through; without them it is main as it is now."""
    out, heads, back = [], {}, returned(entries, conf, gh)
    for n in tasks:
        fields, pulls = entries[n]["fields"], _pulls_of(entries[n], n, gh)
        if not fields.get("approved"):
            out.append(f"task {n} is not approved")
        elif not any(p["merged"] for p in pulls) or any(not p["merged"] for p in pulls):
            out.append(f"task {n} is not merged")
        elif n in back:
            out.append(f"task {n} was sent back, and its fix has not merged")
        elif walked is not None and merged_after(entries[n], n, walked, gh):
            out.append(f"task {n} has merged work that was not walked through: `uat run` it, review and walk again")
    if not out:
        for repo in sorted({entries[n]["fields"]["repo"] for n in tasks}):
            heads[repo] = gh.head(repo) if walked is None else walked[repo]
            out += [f"{repo}: {why}" for why in _main_problems(repo, heads[repo], conf["breaker"]["ignore_checks"], gh)]
    return out, heads


def _walked(walk):
    return (walk or "").strip().split("\n")[0].strip() == "Walk: passed"


def _issue_text(entries, phase, tasks, heads, reviews, walk):
    fields, body = entries[phase]["fields"], entries[phase]["body"]
    together = P.section(body, "What to test together") if entries[phase]["level"] == "phase" else "Nothing: one task."
    out = [f"Phase: {phase}", "", f"**{fields['title']}** is merged and waits for your test.", "",
           *(f"commit: {repo} {sha}" for repo, sha in heads.items()), "", "## What to test", ""]
    for n in tasks:
        task = entries[n]
        if task["fields"]["uat"] == "person":
            steps = P.section(task["body"], "What to test").replace("\n", "\n      ")
            out += [f"- [ ] {n} {task['fields']['title']}", f"      {steps}"]
        else:
            out.append(f"- {n} {task['fields']['title']}: needs nobody (`uat: auto`)")
    out += ["", "## What to test together", "", together, "",
            "## The walk before you", "", walk.strip(), "", "## Review results", "", reviews.strip(), "",
            "## Your answer", "", "In a terminal, in this repository:", "",
            f"- `python .factory/factory.py uat run {phase}` puts this commit in a folder of its own.",
            f"- `python .factory/factory.py uat accept <task>`, or `accept {phase}` for all that are left.",
            "- `python .factory/factory.py uat reject <task> \"<what is wrong>\"`, with `--revert` to take it out of "
            "`main`.", ""]
    return "\n".join(out)


def start_phase(entries, phase, texts, conf, gh, dry=False):
    """Opens the UAT issue of a phase (or of a task with `release: alone`), or a new round of it once every rejected task
    is fixed. `texts` has `reviews`, the results of the reviews of the whole phase, and `walk`, the result of the walk
    through "What to test together", whose first line is `Walk: passed`. Its `commits` are the ones that both are about
    (walked_commits()): the person tests exactly those, also when main has moved since."""
    if unit_of(entries, phase) != phase:
        raise FinishError(f"{phase} is a task; UAT starts for its phase")
    tasks, hq = tasks_of(entries, phase), conf["headquarters"]
    left_out = [n for n in _in_phase(entries, phase) if n not in tasks] if entries[phase]["level"] == "phase" else []
    if not tasks:
        raise FinishError(f"{phase} has no approved task")
    if _needs_nobody(entries, phase):
        now = answers(entries, phase, conf, gh)[0]
        back = [n for n in tasks if _open_since(now[n])]
        text = f"no task of {phase} needs a person: `factory records` marks it tested"
        text += f", once the fix of {', '.join(back)} has merged" if back else ""
        for n in back:
            pull = _open_revert(now[n], gh)
            if pull:
                text += f". {_close_or_merge(n, pull)}"
            elif not now[n]["reverted"]:  # without the comment a revert would still stand
                text += f". When {n} works now, the person who rejected it deletes that comment: {now[n]['where']}"
        raise FinishError(text)
    why, heads = _phase_problems(entries, tasks, conf, gh, texts.get("commits"))
    reviews, walk = (texts.get("reviews") or "").strip(), (texts.get("walk") or "").strip()
    if why:
        raise FinishError(f"{phase} cannot go to UAT:\n  " + "\n  ".join(why))
    if not reviews:
        raise FinishError("--reviews names a file with the results of the phase's reviews; it is empty or not given")
    if not _walked(walk):
        raise FinishError("--walk names a file with the walk through \"What to test together\" in a browser, on the demo "
                          "data. A person is asked only when its first line is `Walk: passed`")
    issues = uat_issues_of(phase, conf, gh)
    now, _ = answers(entries, phase, conf, gh)
    open_ = issues[-1] if issues and issues[-1]["open"] else None
    under_test = commits_of(open_, conf, gh) if open_ else None

    fixed, changed_by, gone = [], {}, []  # the tasks whose rejection or revert is over; {task: its new pull requests}
    for n in tasks:
        answer = now[n]
        if answer["reverted"] or answer["rejected"]:
            new = _fixes(entries, n, answer, gh)
            if answer["reverted"] and not _since(entries[n], n, _out_since(answer, gh), gh):
                gone.append(n)
            elif _open_revert(answer, gh):
                raise FinishError(f"{phase} cannot have a new round: the fix of {n} has merged, but "
                                  + _close_or_merge(n, _open_revert(answer, gh)))
            elif not new:  # a fix older than the rejection put a reverted task back into main
                raise FinishError(f"{phase} cannot have a new round: the fix of {n} has not merged since it was rejected, or "
                                  f"since that rejection was last changed ({answer['rejected']}). When {n} works now, the "
                                  f"person who rejected it deletes that comment: {answer['where']}")
        else:
            known = under_test or (answer["accepted"][2] if answer["accepted"] else None)
            new = merged_after(entries[n], n, known, gh) if known else []
        if new:
            changed_by[n] = new
            if answer["rejected"] or answer["reverted"]:
                fixed.append(n)
    # what is fixed gets its round also when it needs nobody: only that ends its rejection
    if not fixed and not any(entries[n]["fields"]["uat"] == "person" and n not in gone for n in tasks):
        raise FinishError(f"{phase} has nothing to test: " + "; ".join(
            f"{_revert_says(n, now[n], gh)}, and its fix has not merged" for n in gone))
    if open_ and not changed_by:
        raise FinishError(f"{phase} is already in UAT (#{open_['number']}) and nothing is rejected or newly merged")
    changed = [(entries[n]["fields"]["repo"], f) for n, pulls in changed_by.items() for p in pulls
               for f in gh.pull_files(entries[n]["fields"]["repo"], p["number"])]
    retest = [n for n in tasks if now[n]["accepted"] and (n in changed_by or any(
        repo == entries[n]["fields"]["repo"] and P.clashes(entries[n]["fields"]["paths"], [path])
        for repo, path in changed))]
    title, body = f"{phase} ready for UAT: {entries[phase]['fields']['title']}", _issue_text(
        entries, phase, tasks, heads, reviews, walk)
    rounds = 2 + sum((c["body"] or "").startswith("uat-round:")
                     for i in issues for c in gh.comments(hq, i["number"]))
    text = "\n".join([f"uat-round: {rounds}", f"fixed: {' '.join(fixed)}", f"retest: {' '.join(retest)}",
                      *(f"commit: {repo} {sha}" for repo, sha in heads.items()), "",
                      f"Fixed: {', '.join(fixed) or 'none'}. Accepted before and changed since: "
                      f"{', '.join(retest) or 'none'}. All tasks of this UAT: {', '.join(tasks)}.", "",
                      "## The walk before you", "", walk, "",
                      "## Review results", "", reviews])
    if dry:
        return ["would add this comment:", "", text] if open_ else ["would open this issue:", "", body]
    out = [f"not in this UAT, because not approved: {', '.join(left_out)}"] if left_out else []
    if open_:
        number = open_["number"]
        out.append(f"{phase} is in UAT again (#{number}): test {', '.join(dict.fromkeys([*fixed, *retest, *changed_by]))}")
    else:
        url = N.tell(gh, conf, hq, title, body, "uat")
        number = int(url.rsplit("/", 1)[1])
        out.append(f"{phase} is in UAT: {url}")
    if open_ or fixed or retest:
        gh.comment(hq, number, text)
    for issue in (i for n in tasks for i in _returns(n, conf, gh) if i["open"]):  # their fixes are in this round
        try:
            gh.close_issue(hq, issue["number"], issue["body"], (RETURNED,))
        except G.GitHubError as e:
            out.append(f"#{issue['number']} could not be closed, which holds nothing: {e}")
    return out


def _a_person(conf, gh):
    try:
        login, kind = gh.whoami()
    except G.GitHubError as e:
        raise FinishError(f"only a person answers a UAT, and GitHub does not say that this is one: {e}") from None
    if not is_person(login, kind, conf):
        raise FinishError(f"only a person of factory-owners answers a UAT; this is {login}")
    return login


def _after_revert(phase):
    return (f"taken out of main. When its fix has merged, `uat start {phase}` begins a new round, or says what is still "
            "missing")


def accept(entries, number, conf, gh):
    """A person's acceptance of a task, or of all the tasks of a phase that are left."""
    _a_person(conf, gh)
    phase, hq = unit_of(entries, number), conf["headquarters"]
    issue = _open_issue(phase, conf, gh)
    now, _ = answers(entries, phase, conf, gh)
    tasks = tasks_of(entries, phase)
    person = [n for n in tasks if entries[n]["fields"]["uat"] == "person" and not now[n]["reverted"]]
    if entries[number]["level"] == "task" and now[number]["reverted"]:
        raise FinishError(f"task {number} takes no acceptance: it was {_after_revert(phase)}")
    if number != phase and number not in person:
        raise FinishError(f"task {number} takes no acceptance: it is `uat: auto` or not approved")
    wanted = [number] if number != phase else [n for n in person if not now[n]["accepted"]]
    rejected = [n for n in wanted if now[n]["rejected"]]
    if rejected:
        raise FinishError(f"{', '.join(rejected)} is rejected and has had no new round: `uat start {phase}` begins it "
                          "when the fix has merged")
    commits = commits_of(issue, conf, gh)
    newer = [n for n in wanted if merged_after(entries[n], n, commits, gh)]
    if newer:
        raise FinishError(f"{', '.join(newer)} has merged work that is not in the commit under test: `uat start {phase}` "
                          "begins a new round")
    under = [f"commit: {repo} {sha}" for repo, sha in commits.items()]
    if wanted:
        gh.comment(hq, issue["number"], "\n".join([f"uat-accept: {' '.join(wanted)}", *under]))
        now, _ = answers(entries, phase, conf, gh)
    accepted = f"accepted {', '.join(wanted) or 'nothing new'} at {', '.join(s[8:] for s in under)}"
    left = [n for n in person if not now[n]["accepted"]]
    open_ = [n for n in tasks if now[n]["rejected"] and not now[n]["reverted"]]
    if left or open_:
        return [accepted + "; left: " + ", ".join(dict.fromkeys([*left, *open_]))]
    gh.close_issue(hq, issue["number"], issue["body"], ("uat", "uat-approved"))
    return [accepted, f"{phase} is accepted (#{issue['number']}): `factory records` marks its tasks tested"]


def _reject_again(entries, number, issue, conf, gh):
    """How a person repeats a rejection that was voided on an issue, without a command that reject_task() refuses. Where no
    task needs a person no UAT can be opened; a comment on the same issue still counts there."""
    if number not in entries or entries[number]["level"] != "task":
        return "reject the task that it was about again: `uat reject <task> \"<what is wrong>\"`"
    fields, unit = entries[number]["fields"], unit_of(entries, number)
    if not fields.get("approved"):
        return f"change the plan: {number} is a draft, so there is nothing to reject"
    if fields.get("tested"):
        return f"plan a task that repairs it: {number} is already tested"
    try:
        now = answers(entries, unit, conf, gh)[0][number]
    except FinishError:  # something else on the issue holds it, and says so by itself
        now = {"reverted": None, "rejected": None}
    nobody = _needs_nobody(entries, unit)
    if now["rejected"] and _stop_missing(entries[number], number, now, gh):
        return f"run `uat reject {number} \"<what is wrong>\"`: it opens the issue that stops the task, which is missing"
    if now["reverted"]:
        unread = "Its worker does not see the reason any more"
        end = "its fix has merged" if nobody else "a new round with its fix"
        pull = _open_revert(now, gh)
        if pull:
            return (f"you need not reject it again: {_close_or_merge(number, pull)}. After that the task is held until {end}. "
                    f"{unread}")
        if _fixes(entries, number, now, gh):
            return (f"you need not reject it again: the fix of {number} has merged. The task is held until a new round "
                    f"(`uat start {unit}`). {unread}")
        return f"you need not reject it again: {_revert_says(number, now, gh)}. The task is held until {end}. {unread}"
    if now["rejected"]:
        later = (f"once its fix has merged, with a new comment on #{issue} whose first line is `uat-reject: {number}`"
                 if nobody else "when the next round has begun")
        return (f"you need not reject it again now: another rejection of {number} still stands. The reason that was voided no "
                f"longer counts: if it was about another problem, reject the task for it {later}")
    is_open = any(i["open"] for i in uat_issues_of(unit, conf, gh))
    if _needs_nobody(entries, unit) and not is_open:
        return (f"write a new comment on #{issue}, with the first line `uat-reject: {number}` and what is wrong below it: "
                "no UAT can be opened for it, because it needs no person")
    first = "" if is_open else f", once `uat start {unit}` has opened its UAT"
    return f"reject it again{first}: `uat reject {number} \"<what is wrong>\"`"


def void(entries, number, conf, gh):
    """A person has looked at a UAT issue where somebody changed or deleted a comment. What was touched is left out, the
    untouched rejections stand, and nothing stays accepted."""
    _a_person(conf, gh)
    phase = unit_of(entries, number)
    comments = _comments_of(entries, phase, conf, gh)
    before = _voided(comments, conf)
    held = dict.fromkeys(c["own"] for when, _, c in _touched(comments, conf) if when >= before[c["own"]])
    if not held:
        raise FinishError(f"nobody touched the answers of {phase}: there is nothing to void")
    for own in held:  # a void counts only for the issues of the UAT on which it is said
        gh.comment(conf["headquarters"], uat_issues_of(own or phase, conf, gh)[-1]["number"], "uat-void:")
    issue = (uat_issues_of(phase, conf, gh) or [{"open": False}])[-1]
    out = [f"what was changed or deleted no longer counts, and no task of {phase} is accepted any more: "
           + (f"answer again in #{issue['number']}" if issue["open"] else f"`uat start {phase}` opens a new issue")]
    # read again: also what came just before the void
    for when, why, c in _touched(_comments_of(entries, phase, conf, gh), conf):
        if when < before[c["own"]]:
            continue
        first = "" if "deleted" in c else _lines(c)[0]
        m = ANSWER.match(first)
        out.append(f"- {when}: {why}" + (f", which now begins `{_short(first)}`" if first else ""))
        if m and m.group(1) == "reject":
            out.append("  This rejection no longer counts. If it was right, "
                       + _reject_again(entries, m.group(2).strip(), c["issue"], conf, gh))
        elif "deleted" in c or is_person(c["login"], c["type"], conf):
            out.append("  If it was a rejection, it no longer counts: reject it again before you accept")
    return out


def _stop_title(number, answer):
    return f"{number} stopped: rejected {len(answer['rejections'])} times in UAT"


def _stop_missing(entry, number, answer, gh):
    """Whether a task was rejected too often and no issue, open or closed, has stopped it for that."""
    return len(answer["rejections"]) >= REJECTIONS_UNTIL_STOP and not any(
        i["title"] == _stop_title(number, answer) for i in gh.issues(entry["fields"]["repo"], "blocked"))


def _stop(entry, number, answer, conf, gh):
    """Opens the issue that stops a task. The product's repository is public, so the reason stays in the private one."""
    try:
        url = N.tell(gh, conf, entry["fields"]["repo"], _stop_title(number, answer),
                     f"Step: {number}\n\nRejected {len(answer['rejections'])} times in UAT. A person and an agent "
                     "look at it together. Close this issue to start it again.", "blocked", urgent=True)
    except G.GitHubError as e:
        raise FinishError(f"{number} is rejected, but the issue that stops it could not be opened: {e}\nRun the same "
                          "command again") from e
    return f"{number} stops: {url}"


def reject_task(entries, number, reason, conf, gh, factory_gh=None, again=False, log=lambda event, cause: None):
    """A person's rejection of one task, with the reason. At the third one the task stops. With `again` a task that is
    rejected already is no error: `--revert` comes after it. `log(event, cause)` hears of a new rejection."""
    _a_person(conf, gh)
    phase, hq = unit_of(entries, number), conf["headquarters"]
    reason = " ".join((reason or "").split())
    if entries[number]["level"] != "task":
        raise FinishError("reject names one task; accept the others")
    if number not in tasks_of(entries, phase):
        raise FinishError(f"{number} is not approved, so it is not in this UAT")
    if entries[number]["fields"].get("tested"):
        raise FinishError(f"{number} is already tested, so nobody would fix it: plan a task that repairs it. When this UAT "
                          "asks for it once more, accept it after that")
    before = answers(entries, phase, conf, gh)[0][number]
    # an earlier try could not open it; it needs no open UAT, because `release: alone` may have changed since
    if before["rejected"] and _stop_missing(entries[number], number, before, gh):
        return [f"{number} was rejected before", _stop(entries[number], number, before, conf, factory_gh or gh)]
    issue = _open_issue(phase, conf, gh)
    if before["reverted"]:
        raise FinishError(f"{number} was already {_after_revert(phase)}")
    if before["rejected"] and again:
        return [f"{number} was rejected before"]
    if before["rejected"]:
        raise FinishError(f"{number} is already rejected")
    if not reason:
        raise FinishError("a rejection needs its reason")
    if _names_another(number, [reason]):
        raise FinishError("the reason reads as one more rejection: reject one task at a time")
    if not _is_named(number, issue, gh.comments(hq, issue["number"])):
        gh.comment(hq, issue["number"], f"Also in this UAT: {number}")
    gh.comment(hq, issue["number"], f"uat-reject: {number}\n\n{reason}")
    log("uat-rejected", f"UAT of {phase}: {reason}")
    passed = ", ".join(f"#{p['number']}" for p in _pulls_of(entries[number], number, gh) if p["merged"])
    if passed:
        log("escape", f"{passed} passed the checks and the verifier: {reason}")
    out = [f"{number} is rejected (#{issue['number']}): its fix is a new pull request of the same task"]
    now = {"rejections": [*before["rejections"], None]}
    if len(now["rejections"]) >= REJECTIONS_UNTIL_STOP:
        out.append(_stop(entries[number], number, now, conf, factory_gh or gh))
    return out


def revert(entries, number, conf, gh, factory_gh, workspace, options=()):
    """Takes a rejected task out of main by a draft pull request, so the rest of its phase can be released. `options`
    are git's `-c` settings of the factory app."""
    _a_person(conf, gh)
    phase, hq = unit_of(entries, number), conf["headquarters"]
    issue = _open_issue(phase, conf, gh)
    now = answers(entries, phase, conf, gh)[0][number]
    if entries[number]["level"] != "task" or not now["rejected"] or now["reverted"]:
        raise FinishError(f"--revert takes out one rejected task; {number} is not one")
    repo, title = entries[number]["fields"]["repo"], entries[number]["fields"]["title"]
    merged = sorted((gh.merged(repo, p["number"]) for p in _pulls_of(entries[number], number, gh) if p["merged"]),
                    key=lambda m: m["at"], reverse=True)
    clone, name = os.path.join(workspace, repo), f"revert-{number}"

    def recorded(url):
        gh.comment(hq, issue["number"], f"uat-reverted: {number}\n\n{repo}: {url}")
        return [f"{number} is taken out by {url}"]
    for p in gh.pulls(repo):  # of an earlier try that could not record it
        if not p["merged"] and re.fullmatch(re.escape(name) + r"(-\d+)?", p["branch"]):
            return recorded(p["url"])

    def git(folder, *args):
        r = subprocess.run(["git", "-C", folder, *options, *args], capture_output=True, text=True, encoding="utf-8",
                           timeout=300)
        if r.returncode:
            raise FinishError(f"git {args[0]} failed: {(r.stderr or r.stdout).strip()[-200:]}")
        return r.stdout
    git(clone, "fetch", "-q", "origin", "main")
    branch = B.free_name(name, B.heads(clone, f"{name}*"))
    with tempfile.TemporaryDirectory() as tmp:
        folder = os.path.join(tmp, "revert")
        git(clone, "worktree", "add", "-q", "--detach", folder, "origin/main")
        try:
            for m in merged:  # a merge commit is taken back to its first parent, a squashed one as it is
                parents = git(folder, "rev-list", "--parents", "-n", "1", m["sha"]).split()[1:]
                git(folder, "revert", "--no-commit", *(("-m", "1") if len(parents) > 1 else ()), m["sha"])
            git(folder, "commit", "-q", "-m", f"revert: {number} {title}")
            git(folder, "push", "-q", "origin", f"HEAD:refs/heads/{branch}")
        finally:
            git(clone, "worktree", "remove", "--force", folder)
    url = factory_gh.create_pull(repo, branch, f"revert: {number} {title}",
                                 f"Takes task {number} out of `main` after its UAT.", draft=True)
    return recorded(url)


def walked_commits(entries, phase, workspace):
    """{repository: commit} that `uat run` put on this computer for the walk before `uat start`."""
    if unit_of(entries, phase) != phase or _needs_nobody(entries, phase):
        return {}  # start_phase() refuses it and says why
    commits = (Q.remembered(workspace, "walk", phase) or {}).get("commits") or {}
    if {entries[n]["fields"]["repo"] for n in tasks_of(entries, phase)} - set(commits):
        raise FinishError(f"nothing says which commits were walked through on this computer: run `uat run {phase}` first "
                          "(with --new when its UAT issue is open), then review and walk that")
    return commits


def run_phase(entries, phase, conf, gh, workspace, new=False):
    """Puts exactly the commits under test in folders of their own and says how to start the product there. Starting it
    is left to the person: no command starts every product. Before there is an issue, and with `new` before another round
    of it, that is main as it is now, which is remembered for `uat start`. The walk has folders of its own: a person may
    be testing in theirs."""
    phase = unit_of(entries, phase)
    out, walk = [], None
    if not new and any(i["open"] for i in uat_issues_of(phase, conf, gh)):
        issue = _open_issue(phase, conf, gh)
        commits = commits_of(issue, conf, gh)
        if not commits:
            raise FinishError(f"#{issue['number']} names no commit to test")
    else:  # the walk before the issue: what `uat start` would take as the commits under test
        commits = {repo: gh.head(repo) for repo in
                   sorted({entries[n]["fields"]["repo"] for n in tasks_of(entries, phase)})}
        if not commits:
            raise FinishError(f"{phase} has no approved task")
        out.append(f"this is main as it is now: `uat start {phase}` hands over exactly these commits")
        walk = commits
    for repo, sha in commits.items():
        clone = os.path.join(workspace, repo)
        folder = os.path.join(workspace, f"{repo}-{'walk' if walk else 'uat'}-{phase}")
        try:
            W.git(clone, "fetch", "-q", "origin", "main")
            if os.path.isdir(folder):
                W.git(folder, "checkout", "-q", "--detach", sha, timeout=300)
            else:
                W.git(clone, "worktree", "add", "-q", "--detach", folder, sha, timeout=300)
            own = walk and _walk_env(folder, repo, phase)
        except OSError as e:
            raise FinishError(f"{repo}: {e}") from None
        out.append(f"{repo} at {sha[:7]} is in {folder}: start it as its README says, on the ports in "
                   "`docs/local-ports.md`" + (". Its `.env` is there already" if own else ""))
    if walk:  # only now: every folder holds its commit
        Q.remember(workspace, "walk", phase, {"commits": walk})
    return out


def _shared_names(path):
    """What a compose file gives a name that stays the same in every compose project: a volume, a network, a container."""
    try:
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        out = [f"{kind} {key}" for kind in ("volumes", "networks") for key, v in (data.get(kind) or {}).items()
               if v and (v.get("external") or "COMPOSE_PROJECT_NAME" not in str(v.get("name", "COMPOSE_PROJECT_NAME")))]
        return out + [f"container_name of {key}" for key, v in (data.get("services") or {}).items()
                      if "COMPOSE_PROJECT_NAME" not in str((v or {}).get("container_name", "COMPOSE_PROJECT_NAME"))]
    except (yaml.YAMLError, AttributeError, ValueError):
        raise OSError(f"{os.path.basename(path)} cannot be read, so it is not known what the walk would share") from None


def _walk_env(folder, repo, phase):
    """Writes the `.env` of a walk's folder and returns whether it needs one: the repository's `.env.example`, and for
    Docker a project of its own. A compose file names one project for every checkout, so without this the walk would
    replace the containers that a person is testing."""
    names = os.listdir(folder) if os.path.isdir(folder) else []
    lines = []
    if ".env.example" in names:
        with open(os.path.join(folder, ".env.example"), encoding="utf-8") as f:
            lines = [ln for ln in f.read().splitlines() if not ln.startswith("COMPOSE_PROJECT_NAME=")]
    composed = [n for n in names if re.fullmatch(r"(?:docker-)?compose[\w.-]*\.ya?ml", n)]
    shared = [f"{n}: {what}" for n in composed for what in _shared_names(os.path.join(folder, n))]
    if shared:
        if ".env" in names:  # of the round before: without it the guard hook lets nothing start here
            os.remove(os.path.join(folder, ".env"))
        raise OSError("the walk would share this with a person's product, because its name is fixed: " + "; ".join(shared))
    if composed:
        lines.append("COMPOSE_PROJECT_NAME=" + re.sub(r"[^a-z0-9_-]", "-", f"{repo}-walk-{phase}".lower()))
    if not lines:
        return False
    try:
        W.git(folder, "check-ignore", "-q", ".env")
    except OSError:
        raise OSError("git does not ignore `.env` there, so the walk cannot have one of its own") from None
    with open(os.path.join(folder, ".env"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return True


RUN_FOLDER = re.compile(r"(.+)-(walk|uat)-(\d+(?:\.\d+)+)")
WALK_LASTS = 24 * 3600  # seconds in which a new walk may be under way, also when the UAT before it is closed


def clear_folders(conf, gh, workspace, remove):
    """Removes the folders that run_phase() made for a UAT that is over, and returns lines like those of `worktrees`. One
    with changes or commits of its own stays, and is named."""
    out, issues = [], None
    for name in sorted(os.listdir(workspace)):
        m, folder = RUN_FOLDER.fullmatch(name), os.path.join(workspace, name)
        if not m or os.path.islink(folder) or not all(os.path.isdir(os.path.join(workspace, d)) for d in (name, m[1])):
            continue
        issues = gh.issues(conf["headquarters"], "uat") if issues is None else issues
        mine = _of_unit(issues, m[3])
        if not mine or any(i["open"] for i in mine):
            continue
        walked = Q.remembered(workspace, "walk", m[3])
        if m[2] == "walk" and walked and walked["age"] < WALK_LASTS:
            continue
        clone = os.path.join(workspace, m[1])
        try:
            if W.git(folder, "branch", "--show-current"):
                continue  # somebody's own worktree
            if W.git(folder, "status", "--porcelain") or W.git(folder, "rev-list", "HEAD", "--not", "origin/main"):
                said = f"{name}: its UAT is over, but it holds changes of its own: ask the user"
            else:
                if remove:
                    W.git(clone, "worktree", "remove", folder, timeout=300)
                said = f"{'done' if remove else 'to do'}: remove {name}, its UAT is over"
        except OSError as e:
            said = f"{name}: its UAT is over, but it could not be removed: {e}"
        out += [f"  {m[1]}", f"    {said}"]
    return out
