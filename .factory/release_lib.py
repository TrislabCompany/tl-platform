# Generated from `tl-product-ideas` (.factory/release_lib.py), do not edit here.
"""`factory release` and the release window (docs/v3/software-factory/process.md, "Releases and records").

A part is (repository, component): the component that a phase names with `release:`. It is tagged only when every merged
task of it is tested. While a window is open, a phase of that part that has merged nothing waits with its first merge.
Everything is worked out from the merged plan, GitHub and the UAT issues; the only thing kept is the window, which is an
open `release-window` issue in the headquarters, so it is the same after a restart and on another computer.
"""
import re

import finish_lib as F
import github_lib as G
import plan_lib as P
import tag_lib as T

WAITS = "waits to be accepted again"
LABEL = "release-window"
LINE = re.compile(r"^Release: (\S+) (\S+)[ \t]*\r?$", re.M)


class ReleaseError(RuntimeError):
    pass


def component(entries, number):
    """The component that the phase of a task releases, or None."""
    found = entries[number.rsplit(".", 1)[0]]["fields"].get("release", "none")
    return None if found == "none" else found


def _tasks(entries, repo):
    return [n for n, e in entries.items() if e["level"] == "task" and e["fields"]["repo"] == repo
            and e["fields"].get("approved")]


def parts(entries):
    """Every (repository, component) that the plan releases."""
    return sorted({(e["fields"]["repo"], component(entries, n)) for n, e in entries.items()
                   if e["level"] == "task" and component(entries, n)})


def members(entries, repo, comp):
    """The tasks whose work a tag of this part carries. In a repository with one part, also those of a phase that
    releases nothing: their code is in the tag all the same."""
    single = len({c for r, c in parts(entries) if r == repo}) <= 1
    return [n for n in _tasks(entries, repo) if component(entries, n) == comp or single and component(entries, n) is None]


def _merged(number, repo, gh):
    return [p for p in gh.pulls(repo) if p["merged"] and G.step_of(p)[0] == number]


def _please(gh, repo):
    """The components that release-please releases there; None stands for its plain `v*` tags."""
    return T.release_please_modules(gh.file(repo, "release-please-config.json"))


def versions(gh, repo, comp):
    """[(version, tag)] of a part, the lowest first; release candidates do not count. Where release-please makes plain
    `v*` tags, those are versions of the part too."""
    out, plain = [], None in _please(gh, repo)
    for name in gh.tag_names(repo):
        m = T.TAG.match(name)
        if m and m.group("module") == comp and not m.group("rc"):
            out.append((tuple(map(int, m.group("version").split("."))), name))
        elif plain and re.match(r"^v\d+\.\d+\.\d+$", name):
            out.append((tuple(map(int, name[1:].split("."))), name))
    return sorted(out)


def _held_by_tag(number, repo, tag, gh):
    head = gh.commit_of(repo, tag)
    return all(gh.contains(repo, gh.merged(repo, p["number"])["sha"], head) for p in _merged(number, repo, gh))


def unreleased(entries, gh, repo, comp):
    """The merged tasks of a part that no tag of it holds yet, also a released one that got another merge since."""
    have = versions(gh, repo, comp)
    out = []
    for n in members(entries, repo, comp):
        merged = _merged(n, repo, gh)
        # a released task with one merge is held by its tag: asking GitHub about each at every tick costs too much
        if not merged or entries[n]["fields"].get("released") and len(merged) == 1:
            continue
        if not (have and _held_by_tag(n, repo, have[-1][1], gh)):
            out.append(n)
    return out


def state(entries, conf, gh, repo, comp):
    """(tasks that are tested and wait for a tag, {task: why it keeps the release back}). A task that was taken out of
    `main` again counts as neither."""
    ready, blocked, read = [], {}, {}
    for number in unreleased(entries, gh, repo, comp):
        why = _untested(entries, conf, gh, number, read)
        if why:
            blocked[number] = why
        elif why is None:
            ready.append(number)
    return ready, blocked


def _untested(entries, conf, gh, number, read=None):
    """Why the merged work of a task is not tested, None when it is, and "" when it was taken out of main and nothing of
    it has merged since. What the UAT says now goes before the `tested` of the plan. `read` keeps the answers of each
    phase, which are asked of GitHub every time, for the tasks that come after."""
    entry, unit, read = entries[number], F.unit_of(entries, number), {} if read is None else read
    if unit not in read:
        read[unit] = F.answers(entries, unit, conf, gh)
    found, issue = read[unit]
    answer, again = found.get(number), f"run `uat start {unit}` and accept it"
    if answer and F._open_since(answer):
        if F._open_revert(answer, gh):
            return "the pull request that takes it out of main is open"
        if F._fixes(entries, number, answer, gh):
            return f"has a fix that is not tested: {again}"
        # a fix that is older than the rejection, as it was corrected, has put the task back into main
        out = F.taken_out(answer, gh) and not F._since(entry, number, F._out_since(answer, gh), gh)
        return "" if out else "is rejected"
    if not entry["fields"].get("tested"):
        return "is merged and not tested"
    if entry["fields"].get("uat") == "auto" or not issue:  # its merge is its test
        return None
    if not answer or not answer["accepted"]:  # a new round or a void has taken the acceptance back
        round_ = next((i["number"] for i in F.uat_issues_of(unit, conf, gh) if i["open"]), None)
        return f"{WAITS}: " + (f"accept it in #{round_}" if round_ else again)
    later = F.merged_after(entry, number, answer["accepted"][2], gh)
    if later:
        return f"has {', '.join('#' + str(p['number']) for p in later)} merged after it was tested: {again}"
    return None


def _phase(number):
    return number.rsplit(".", 1)[0]


def begun(entries, conf, gh, repo, comp, now=None):
    """The phases that have begun to merge into a part. An urgent task, which goes alone, and a task that was taken out of
    main begin nothing. `now` is state(), when the caller has it."""
    ready, blocked = now or state(entries, conf, gh, repo, comp)
    return {_phase(n) for n in [*ready, *blocked] if entries[n]["fields"].get("release") != "alone"}


def needed(entries, phases):
    """The other phases that these cannot finish without, also through others: a window must not hold them."""
    plan = P.central(entries)
    found, todo = set(), list(phases)
    while todo:
        phase = todo.pop()
        for number in plan["milestones"][phase]["steps"]:
            for need in plan["steps"][number]["needs"]:
                kind, parts = P.central_need(need)
                if kind not in ("task", "phase"):
                    continue
                other = plan["steps"][parts["task"]]["milestone"] if kind == "task" else need
                if other != phase and other in plan["milestones"] and other not in found:
                    found.add(other)
                    todo.append(other)
    return found


def next_version(have, titles):
    """The version after the released ones, from the pull request titles of what goes out."""
    if not have:
        return "0.1.0"
    major, minor, patch = have[-1][0]
    if major and any(re.match(r"^\w+(\([^)]*\))?!:", t) for t in titles):
        return f"{major + 1}.0.0"
    if any(re.match(r"^feat\b|^\w+(\([^)]*\))?!:", t) for t in titles):
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


# ---------------------------------------------------------------- the window
def windows(conf, gh):
    """{(repository, component): the issue} of the open windows."""
    out = {}
    for issue in gh.issues(conf["headquarters"], LABEL):
        m = LINE.search(issue["body"] or "")
        if issue["open"] and m:
            out[m.groups()] = issue
    return out


def open_window(conf, gh, repo, comp, why):
    """Opens the window of a part, once."""
    found = windows(conf, gh).get((repo, comp))
    if found:
        return f"{repo} {comp}: the release window is open already, #{found['number']}"
    url = gh.open_issue(conf["headquarters"], f"Release window: {repo} {comp}", "\n".join([
        f"Release: {repo} {comp}", "", f"**Open because:** {why}", "",
        "Phases that have begun merging finish and are tested. Phases that have not begun wait with their first merge.",
        "The window closes by itself when the release is out; closing this issue closes it now.", ""]), (LABEL,))
    if hasattr(gh.issues, "cache_clear"):
        gh.issues.cache_clear()  # the same command sees the window that it has just opened
    return f"{repo} {comp}: release window opened, {url}"


BY_FACTORY = "Closed by the factory: released."
WHY = re.compile(r"^\*\*Open because:\*\* (.*?)[ \t]*\r?$", re.M)


def close_window(conf, gh, issue):
    gh.close_issue(conf["headquarters"], issue["number"], f"{issue['body']}\n{BY_FACTORY}\n", (LABEL,))


def closed_by_hand(conf, gh, repo, comp):
    """The reasons for which a person has closed a window of a part: for those it stays closed."""
    out = set()
    for issue in gh.issues(conf["headquarters"], LABEL):
        body = issue["body"] or ""
        m, why = LINE.search(body), WHY.search(body)
        if not issue["open"] and m and why and m.groups() == (repo, comp) and BY_FACTORY not in body:
            out.add(why.group(1))
    return out


def hold(entries, conf, gh, repo, number):
    """Why the pull request of a task may not merge now, or None: the task is tested already, or a release window holds
    its phase. An urgent task (`release: alone`) never waits for a window."""
    if number not in entries or entries[number]["level"] != "task":
        return None
    answer = F.answers(entries, F.unit_of(entries, number), conf, gh)[0].get(number) \
        if entries[number]["fields"].get("tested") else None
    if entries[number]["fields"].get("tested") and not (answer and F._open_since(answer)):  # a rejected one takes its fix
        return f"task {number} is tested already: another change is a new task, or it would be released untested"
    if entries[number]["fields"].get("release") == "alone":
        return None
    for (target, comp), issue in windows(conf, gh).items():
        if target != repo or number not in members(entries, repo, comp):
            continue
        phase, open_ = _phase(number), begun(entries, conf, gh, repo, comp)
        if phase not in open_ and phase not in needed(entries, open_):
            return f"the release window of {comp} is open (#{issue['number']}), and phase {phase} has not begun to merge"
    return None


# ---------------------------------------------------------------- the release
def release(entries, conf, gh, repo, comp, dry=False):
    """(lines, released). Tags main's head when every merged task of the part is tested."""
    sha = gh.head(repo)
    for cached in (gh.pulls, gh.issues):  # read again after the head: a long tick has read them hours ago
        if hasattr(cached, "cache_clear"):
            cached.cache_clear()
    ready, blocked = state(entries, conf, gh, repo, comp)
    if blocked:
        return [f"{repo} {comp}: not released, " + "; ".join(f"{n} {why}" for n, why in sorted(blocked.items()))], False
    if not ready:
        out = [f"{repo} {comp}: nothing to release"]
        window = windows(conf, gh).get((repo, comp))
        if window and not dry:  # released by release-please or by an earlier run that could not close it
            close_window(conf, gh, window)
            out.append(f"{repo} {comp}: release window closed")
        return out, False
    please = _please(gh, repo)
    if comp in please or None in please:
        waiting = [p["url"] for p in gh.pulls(repo) if not p["merged"] and p["branch"].startswith("release-please--")]
        return [f"{repo} {comp}: all is tested; release-please releases it: a person merges "
                + (waiting[0] if waiting else "its release pull request, which is not open yet")], False
    red = F._main_problems(repo, sha, conf["breaker"]["ignore_checks"], gh)
    if red:
        return [f"{repo} {comp}: not released, {'; '.join(red)}"], False
    titles = [p["title"] for n in ready for p in _merged(n, repo, gh)]
    name = f"{comp}/v{next_version(versions(gh, repo, comp), titles)}"
    try:
        lines = T.make(repo, name, gh, sha, dry)
    except T.TagError as e:
        return [f"{repo} {comp}: not released, {e}"], False
    window = windows(conf, gh).get((repo, comp))
    if window and not dry:
        close_window(conf, gh, window)
        lines.append(f"{repo} {comp}: release window closed")
    return [*lines, f"{repo} {comp}: holds {', '.join(sorted(ready))}"], not dry


def recorded(entries, gh):
    """{task: (tag, date)} of the tested tasks that a tag holds and the plan does not say so yet: the lowest such tag."""
    out = {}
    for repo, comp in parts(entries):
        have = versions(gh, repo, comp)
        for number in members(entries, repo, comp):
            fields = entries[number]["fields"]
            if component(entries, number) != comp or fields.get("released") or not fields.get("tested") \
                    or not _merged(number, repo, gh):
                continue
            tag = next((t for _, t in have if _held_by_tag(number, repo, t, gh)), None)
            if tag:
                out[number] = (tag, gh.commit_date(repo, tag)[:10])
    return out
