# Generated from `tl-product-ideas` (.factory/tick_lib.py), do not edit here.
"""`factory tick`: everything that is due in the central plan, run every few minutes by a timer
(docs/v3/software-factory/quality.md, "Self-healing").

It keeps no memory of its own: what is due is read from the merged plan and GitHub each time, so after a restart of the
computer it goes on where it was. It verifies, hands pull requests to the merge queue, writes records, releases, opens
release windows and stops what failed too often. It starts no builder: it lists what to start, resume or fix, and starts
an orchestrator for each wave that has such work and none running.
"""
import datetime
import hashlib
import os
import re
import shutil
import sys
import time

import finish_lib as F
import github_lib as G
import notify_lib as N
import plan_lib as P
import release_lib as R
import repair_lib
import resource_lib as Q
import run_lib
import state_lib as S
import waves_lib as W
from automerge_lib import RECORDS_BRANCH, VERIFIER_APP, red_checks

FIX_MAIN = "fix-main"
HEAL_MINUTES = 60  # a red main that is green again within this time needs no person
VERIFY_TRIES = 3


class Actions:
    """What a tick does that changes something. The command gives the real ones, a test gives its own."""

    def __init__(self, verify, merge, records, alive=None, orchestrate=None, repair=None):
        self.verify = verify    # (repo, number) -> [lines]; raises when the verification did not finish
        self.merge = merge      # (repo, number) -> line
        self.records = records  # () -> [lines]
        self.alive = alive      # (wave) -> whether its orchestrator runs
        self.orchestrate = orchestrate  # (wave) starts one, apart from this process
        self.repair = repair    # (repo, number) starts a conflict repair, apart from this process


# ---------------------------------------------------------------- is a builder alive
def boot_time(path="/proc/stat"):
    """When this computer started, or None where that cannot be read."""
    try:
        with open(path, encoding="ascii") as f:
            return next((float(line.split()[1]) for line in f if line.startswith("btime ")), None)
    except (OSError, ValueError, IndexError):
        return None


def last_sign(worker, git=W.git):
    """When a registered builder last showed that it is there: its start, its last commit, or a file it changed."""
    newest = Q.started_at(worker)
    folder = worker["folder"]
    try:
        newest = max(newest, float(git(folder, "log", "-1", "--format=%ct")))
        for line in git(folder, "status", "--porcelain", "--untracked-files=all").splitlines():
            path = os.path.join(folder, line[3:].split(" -> ")[-1].strip('"'))
            if os.path.exists(path):
                newest = max(newest, os.path.getmtime(path))
    except (OSError, ValueError):
        pass
    return newest


def at_it(worker, now, conf, boot, sign=last_sign):
    """Whether a registered builder is still at work: started after the computer did, and not quiet for too long."""
    if boot and Q.started_at(worker) < boot:
        return False
    return now - sign(worker) < conf.get("stuck_minutes", 60) * 60


# ---------------------------------------------------------------- one pull request
def _red(answers):
    return sorted(n for n, a in answers if a in G.RED)


def judge(pull, checks, statuses, ignore):
    """What a ready pull request waits for: ("fix", why), ("wait", why), ("verify", "") or ("merge", "")."""
    answers = [(n, a) for n, a in checks if n.split(" / ")[-1] not in ignore]
    mine = [s for c, s, who in statuses if c == "verifier" and who == VERIFIER_APP]
    if pull.get("mergeable") is False:
        return "fix", "it conflicts with main: merge origin/main and test again"
    if _red(answers):
        return "fix", "red: " + ", ".join(_red(answers)[:3])
    if mine and mine[0] == "failure":
        return "fix", "the verifier found a blocking problem"
    if any(a is None for _, a in answers):
        return "wait", "CI runs"
    if not answers or any(a not in G.GREEN for _, a in answers):  # nothing will change by itself
        odd = sorted(f"{n} is {a.lower()}" for n, a in answers if a not in G.GREEN)
        return "stuck", ", ".join(odd[:3]) or "no check has run"
    return ("merge", "") if mine and mine[0] == "success" else ("verify", "")


# ---------------------------------------------------------------- what a repository needs first
def main_alarm(gh, repo, conf, dry, now=None):
    """(lines, whether main is red). A red main gets one `fix-main` issue, which closes when main is green again. A person is
    told only when it did not heal: that issue is still open after HEAL_MINUTES (planning.md). When GitHub does not take the
    issue or the people, main is red all the same, and the next tick tries again."""
    red = red_checks(gh, repo, conf)
    open_ = [i for i in gh.issues(repo, FIX_MAIN) if i["open"]]
    if not red:
        for issue in open_:
            if not dry and _all_green(gh, repo, conf):
                gh.close_issue(repo, issue["number"], issue["body"], (FIX_MAIN,))
        return [], False
    line = f"{repo}: main is red ({', '.join(red[:3])}): repair first, nothing new starts there"
    try:
        if not open_ and not dry:
            line += ", " + gh.open_issue(repo, "main is red", "\n".join([
                f"Red: {', '.join(red[:10])}", "",
                f"Merges wait. A pull request with the label `{FIX_MAIN}` repairs it and merges first. This closes by "
                f"itself when main is green. After {HEAL_MINUTES} minutes a person is told.", ""]), (FIX_MAIN,))
        for issue in open_:
            if N.URGENT not in issue["labels"] and _age(issue, now) >= HEAL_MINUTES * 60:
                if not dry:
                    N.escalate(gh, conf, repo, issue["number"])
                line += f"; red for {HEAL_MINUTES} minutes, " + ("would tell a person" if dry else "a person is told")
    except Exception as e:  # noqa: BLE001 - whatever it is, nothing new may start on a red main
        line += f"; its issue could not be written, the next tick tries again: {e}"
    return [line], True


def _age(issue, now):
    return (now or time.time()) - datetime.datetime.fromisoformat(issue["createdAt"]).timestamp()


def _all_green(gh, repo, conf):
    return not [n for n, a in gh.checks(repo, gh.head(repo))
                if n.split(" / ")[-1] not in conf["breaker"]["ignore_checks"] and a not in G.GREEN]


# ---------------------------------------------------------------- the window
def need_windows(entries, plan, conf, gh, dry, only=None):
    """Opens the windows that are due: somebody waits for a version, or an urgent task has merged. `only` is one part."""
    out, open_ = [], R.windows(conf, gh)
    for repo, comp in [only] if only else R.parts(entries):
        if (repo, comp) in open_:
            continue
        # what release() counts too: a window for work that was taken out would open and close at every tick
        ready, blocked = R.state(entries, conf, gh, repo, comp)
        merged = [*ready, *blocked]
        if not merged:
            continue
        count = len({c for r, c in R.parts(entries) if r == repo})
        reasons = [f"task {n} is urgent (`release: alone`) and merged" for n in merged
                   if entries[n]["fields"].get("release") == "alone"]
        reasons += [f"task {number} waits for {need}" for number, task in plan["steps"].items()
                    if task["approved"] and not task["tested"] for need in task["needs"]
                    if _waits_for(need, repo, comp, count, gh)]
        refused = R.closed_by_hand(conf, gh, repo, comp)
        why = next((w for w in reasons if w not in refused), None)
        if why:
            out.append(f"{repo} {comp}: would open a release window: {why}" if dry
                       else R.open_window(conf, gh, repo, comp, why))
    return out


def _waits_for(need, repo, comp, count, gh):
    kind, parts = P.central_need(need)
    if kind != "version" or parts["repo"] != repo or not (parts["component"] == comp or not parts["component"] and count == 1):
        return False
    return S.need_open(need, set(), gh) is not None


def stuck_windows(entries, plan, state, conf, gh, dry, only=None):
    """A begun phase that cannot finish keeps a window open for ever: a person chooses, and is told once. `only` is one
    part."""
    out, units = [], {u["step"]: u for u in state["units"]}
    for (repo, comp), issue in R.windows(conf, gh).items():
        if only and only != (repo, comp):
            continue
        now = R.state(entries, conf, gh, repo, comp)
        begun, blocked = R.begun(entries, conf, gh, repo, comp, now), now[1]
        begun |= R.needed(entries, begun)
        for number in R.members(entries, repo, comp):
            unit, task = units.get(number), plan["steps"].get(number)
            again = blocked.get(number) if entries[number]["fields"].get("tested") else None
            if again and again.startswith(f"{R.WAITS}: accept it in #"):
                continue  # its UAT issue is open and asks the person already
            if not again and (number.rsplit(".", 1)[0] not in begun or not unit or unit["state"] == S.DONE):
                continue
            why = f"was tested, but {again}" if again else f"is stopped (#{unit['stopped']})" if unit["stopped"] else \
                f"waits for a condition: {task['condition']}" if task["condition"] else None
            if not why:
                continue
            title = f"Release window cannot close: {repo} {comp}, task {number}"
            out.append(f"{repo} {comp}: task {number} {why}; choose: "
                       + ("have it repaired and tested" if again else "wait, or take its phase out of main"))
            choices = ["- Wait: do nothing, or close the window issue to release later.",
                       "- Take the phase out of main: `python .factory/factory.py uat reject <task> \"<why>\" --revert` for "
                       "each merged task of it."]
            if again:  # `uat reject` refuses a tested task, so it cannot be taken out
                choices = [f"- Have it repaired and tested: a fix is a new pull request of task {number}, and nobody starts "
                           f"it by itself. Once it has merged, `uat start {F.unit_of(entries, number)}` begins a round in "
                           "which you accept it.", "- Close the window issue to release later."]
            if not dry and not any(i["title"] == title for i in gh.issues(conf["headquarters"], "needs-human")):
                N.tell(gh, conf, conf["headquarters"], title, "\n".join([
                    f"The release window #{issue['number']} waits for phase {number.rsplit('.', 1)[0]}, and task {number} "
                    f"{why}.", "", "Choose:", "", *choices, ""]))
    return out


# ---------------------------------------------------------------- the orchestrators
NUMBER = re.compile(r"(?<![\d.#])(\d+)\.\d+\.\d+(?!\d)")  # a phase or a task, not a version or a pull request
WORKER_LINE = re.compile(r"(start|resume|fix) (\d+(?:\.\d+){3})(?![\d.])")
STARTS = 5  # this often in a row for the same work, then a person looks
PAUSE = 30 * 60  # after the first start for the same work; it doubles with each


def without_room(ws, conf, plan, state, workers, todo):
    """{line of `todo`: why its worker gets no place now}, by the same rules as `session`."""
    seen, lately, out = Q.measure(ws, conf, workers), Q.at_work(ws), {}
    units = {u["step"]: u for u in state["units"]}
    for line in todo:
        found = WORKER_LINE.match(line)
        unit = units.get(found[2]) if found else None
        if unit:
            here = lately | {Q.wave_of(unit["step"]), unit.get("wave")}
            why = Q.no_room(ws, conf, plan, state, unit, workers, found[1] != "start", here, seen)
            if why:
                out[line] = why
    return out


def orchestrators(ws, conf, gh, do, todo, dry, full=None):
    """Lines of the orchestrators that start: one for each wave with something to do and none running. The same work
    starts one again only after a pause, and not for ever: each one costs money. A wave whose every line is in `full`,
    see without_room(), only waits: an orchestrator could do nothing for it."""
    waves, out = {}, []
    for line in todo:
        found = NUMBER.search(line)
        if found:
            waves.setdefault(int(found[1]), []).append(line)
    for wave, lines in sorted(waves.items()):
        if do.alive(wave):
            continue
        if full and all(line in full for line in lines):
            out.append(f"wave {wave}: no orchestrator, its work waits for room: {full[lines[0]]}")
            continue
        work = hashlib.sha1("\n".join(sorted(lines)).encode("utf-8")).hexdigest()
        last = Q.remembered(ws, "orchestrated", str(wave))
        starts = last["starts"] if last and last.get("work") == work else 0
        if starts >= STARTS:
            title = f"The orchestrator of wave {wave} does not get further"
            asked = any(i["open"] and i["title"] == title for i in gh.issues(conf["headquarters"], "needs-human"))
            if last.get("asked") and not asked:  # a person closed it, and wants it tried again
                starts = 0
        if starts >= STARTS:
            out.append(f"wave {wave}: no new orchestrator, {starts} did not change what is to do")
            if not dry and not asked:
                N.tell(gh, conf, conf["headquarters"], title, "\n".join([
                    f"{starts} orchestrators in a row left the same work:", "", *(f"- {x}" for x in lines), "",
                    "Its log is in `journalctl --user -u factory-orchestrator-" f"{wave}`. None starts again until the "
                    "work changes or you close this issue; to run one now, `python .factory/factory.py start "
                    f"{wave}`.", ""]), urgent=True)
            if not dry and not last.get("asked"):
                Q.remember(ws, "orchestrated", str(wave), {"work": work, "starts": starts, "asked": True})
            continue
        if starts and last["age"] < PAUSE * 2 ** (starts - 1):
            continue
        if dry:
            out.append(f"wave {wave}: would start its orchestrator")
            continue
        try:
            do.orchestrate(wave)
        except OSError as e:
            out.append(f"wave {wave}: its orchestrator does not start: {e}")
            continue
        Q.remember(ws, "orchestrated", str(wave), {"work": work, "starts": starts + 1})
        out.append(f"wave {wave}: its orchestrator starts")
    return out


# ---------------------------------------------------------------- the tick
ELSEWHERE = ("TokenError", "KeyStoreError")


NO_VERIFIER = "The verifier cannot start"


def _no_verifier(conf, gh, error):
    """Tells a person once that no pull request is verified: it is no task's fault, so nothing else says it."""
    hq = conf["headquarters"]
    if any(i["open"] and i["title"] == NO_VERIFIER for i in gh.issues(hq, "needs-human")):
        return
    N.tell(gh, conf, hq, NO_VERIFIER, "\n".join([
        f"On the computer that runs `factory tick`: {error}.", "",
        "Until it starts, no pull request is verified, so none merges. Check that `claude` is installed there. The timer "
        "keeps the PATH from when it was installed: after `claude` has moved, run `factory timer install` again.", "",
        "Close this issue when it works. If it fails again, a new one opens.", ""]), urgent=True)
    if hasattr(gh.issues, "cache_clear"):
        gh.issues.cache_clear()  # the next pull request of this tick sees it


def _verify(ws, conf, repo, unit, pull, gh, do, dry):
    """One verification. A verifier that does not finish three times on the same commit stops the task. A failure of
    GitHub, of the keys or of this computer before the verifier's session says nothing about the task and is not counted;
    after the session it counts, or a broken key would buy a session at every tick."""
    number = pull["number"]
    if dry:
        return f"{repo}#{number}: would verify"
    name = f"{repo}-{number}-{pull['head'][:12]}"
    tries = Q.count(ws, "verify", name)
    if tries >= VERIFY_TRIES:
        url = run_lib.trip(ws, conf, repo, unit, f"the verification of #{number} did not finish {tries} times", gh)
        Q.forget(ws, "verify", name)  # after a person closes the issue it is counted from zero
        return f"{repo}#{number}: stopped, the verification did not finish {tries} times: {url}"
    Q.count(ws, "verify", name, add=True)  # before it starts: a tick that is killed has counted it too
    try:
        lines = do.verify(repo, number)
    except Exception as e:  # noqa: BLE001 - one pull request that cannot be verified stops no other
        if not getattr(e, "after_session", False) and (
                getattr(e, "not_started", False) or isinstance(e, (G.GitHubError, OSError))
                or type(e).__name__ in ELSEWHERE):
            Q.count(ws, "verify", name, add=-1)
        if getattr(e, "not_started", False):
            _no_verifier(conf, gh, e)
        return f"{repo}#{number}: the verification did not finish: {e}"
    Q.forget(ws, "verify", name)
    return "\n".join(lines)


def _work(ws, conf, gh, do, entries, repo, unit, workers, now, boot, limited, dry, sign):
    """(lines of what was done, lines of what a builder has to do) for one task that runs."""
    number = unit["step"]
    pulls = [p for p in unit["pulls"] if not p["merged"]]
    worker = workers.get((repo, number))
    alive = worker is not None and at_it(worker, now, conf, boot, sign)
    again = f"python .factory/factory.py session {number} --resume"
    if not pulls:
        return [], [] if alive else [f"resume {number}: claimed, no pull request yet: {again}"]
    full = gh.verify_pull(repo, pulls[-1]["number"])
    if full["draft"]:
        return [], [] if alive else [f"resume {number}: no sign of its builder: {again}"]
    what, why = judge(full, gh.checks(repo, full["head"]), gh.statuses(repo, full["head"]),
                      conf["breaker"]["ignore_checks"])
    if what == "fix":
        return [], [] if alive else [f"fix {number} (#{full['number']}): {why}: {again}"]
    # a pull request that was handed over before the window opened merges as soon as CI is green: take it back first
    window = R.hold(entries, conf, gh, repo, number) if full["auto"] or what == "merge" else None
    if window:
        if full["auto"] and not dry:
            gh.auto_merge_off(full["id"])
        return [f"{repo}#{full['number']}: waits, {window}"], []
    if what == "wait":
        return [], []
    if what == "stuck":
        return [], [f"look at {number} (#{full['number']}): {why}"]
    if what == "verify":
        if limited:
            return [f"{repo}#{full['number']}: not verified, the subscription's window is used up"], []
        return [_verify(ws, conf, repo, unit, full, gh, do, dry)], []
    if full["auto"]:
        return [], []
    return [f"{repo}#{full['number']}: would be handed to the merge queue" if dry
            else do.merge(repo, full["number"])], []


def stale_records(gh, conf, dry):
    """Closes a records pull request that main has passed: it cannot merge, and the next records hold what it held."""
    out, hq = [], conf["headquarters"]
    for p in gh.pulls(hq):
        if p["branch"].startswith(RECORDS_BRANCH) and not p["merged"] and gh.behind(hq, p["head"]):
            if not dry:
                gh.close_pull(hq, p["number"])
            out.append(f"{hq}#{p['number']}: records that main has passed" + ("" if dry else ", closed"))
    return out


def tick(entries, plan, state, conf, ws, gh, do, held=None, wave=None, dry=False, now=None, boot=None, sign=last_sign,
         limited=False, released=lambda repo, lines: None):
    """The lines to show. `held` is why nothing new starts (the stop switch or the subscription's window): then no builder
    is listed and nothing is released, but what runs is checked and merged. `limited`: the subscription's window is used
    up, so no verifier is started."""
    if state["error"]:
        raise F.FinishError(state["error"])
    now = now or time.time()
    switch = (gh.variable(conf["headquarters"], "FACTORY_AUTO_MERGE") or "").strip().lower() == "on"
    units = [u for u in state["units"] if wave is None or Q.wave_of(u["step"]) == wave]
    repos = sorted({u["repo"] for u in units if u["state"] != S.DONE} |
                   {plan["steps"][u["step"]]["repo"] for u in units if not plan["steps"][u["step"]]["tested"]})
    ended = None if dry else lambda worker, why: run_lib.log_end(ws, conf, worker, why)
    workers = {(w["repo"], w["task"]): w for w in Q.running(ws, gh, conf["breaker"]["ignore_checks"], ended)}
    done, todo, problems, red = [], [], [], set()

    def safely(what, action):
        """One thing that fails is a line, and stops nothing else."""
        try:
            return action()
        except Exception as e:  # noqa: BLE001 - whatever it is, the rest of the tick goes on
            problems.append(f"{what}: {e}")
            return None

    for repo in repos:
        found = safely(f"{repo} main", lambda: main_alarm(gh, repo, conf, dry, now))
        if found:
            done += found[0]
            if found[1]:
                red.add(repo)
    for repo in repos:
        mine = [u for u in units if u["repo"] == repo]
        tripped = safely(f"{repo} breaker", lambda: run_lib.breaker(ws, conf, repo, {"units": mine}, gh, dry)) or []
        done += [f"{repo}:{line}" for line in tripped if "stop" in line]
        stopped = {line.split(":")[0].strip() for line in tripped if "stop" in line}
        for unit in mine:
            if unit["state"] not in (S.WORK, S.REVIEW) or unit["stopped"] or S.label(unit) in stopped:
                continue
            found = safely(f"task {unit['step']}", lambda: _work(
                ws, conf, gh, do, entries, repo, unit, workers, now, boot, limited, dry, sign))
            if found:
                done += [x for x in found[0] if x]
                todo += [] if held else found[1]
    done += safely("records", lambda: stale_records(gh, conf, dry)) or []
    done += safely("records", lambda: ["records: would write what is due"] if dry else do.records()) or []
    for windows in (lambda part: need_windows(entries, plan, conf, gh, dry, part),
                    lambda part: stuck_windows(entries, plan, state, conf, gh, dry, part)):
        for part in R.parts(entries):  # each by itself: a UAT that cannot be read stops no other part
            done += safely(f"{' '.join(part)} release window", lambda: windows(part)) or []
    if switch and not held:
        for repo, comp in R.parts(entries):
            found = safely(f"{repo} {comp}", lambda: R.release(entries, conf, gh, repo, comp, dry))
            if found and found[1]:
                released(repo, found[0])
            if found and (dry or found[1] or len(found[0]) > 1 or "nothing to release" not in found[0][0]):
                done += found[0]  # a refusal says why, or an open window holds new phases for no reason to be seen
    for pid, phase in state["milestones"].items():
        if phase == S.MERGED and (wave is None or Q.wave_of(pid + ".1") == wave):
            found = safely(f"phase {pid}", lambda: F.uat_issues_of(pid, conf, gh))
            if found is not None and not any(i["open"] for i in found):
                todo.append(f"phase {pid} is merged: review it, walk through it and run `uat start {pid}`")
    if do.repair and wave is None and not held and not limited:  # pull requests of no task are no wave's
        tasked = {(u["repo"], p["number"]) for u in state["units"] for p in u["pulls"] if not p["merged"]}
        for repo in sorted({*repos, conf["headquarters"]} - red):
            done += safely(f"{repo} conflicts", lambda: repair_lib.due(
                ws, conf, gh, [repo], tasked, do.repair, dry, now)) or []
    finished = {u["step"] for u in units if u["state"] == S.DONE}
    for unit in dict.fromkeys(F.unit_of(entries, n) for n in plan["steps"]):  # a phase, or a task with `release: alone`
        tasks = F.tasks_of(entries, unit)
        if finished.issuperset(tasks) and not all(plan["steps"][n]["tested"] for n in tasks):
            again = safely(f"UAT of {unit}", lambda: F.new_round(entries, unit, conf, gh))
            if again:
                todo.append(f"the UAT of {unit} needs a new round, {', '.join(again)} merged since: `uat run {unit} --new`, "
                            f"review it, walk through it and run `uat start {unit}`")
    if not held:
        todo += [f"start {u['step']} ({u['repo']}): python .factory/factory.py session {u['step']}"
                 for u in S.startable({"units": units}) if u["repo"] not in red]
        if do.orchestrate:
            done += safely("orchestrators", lambda: orchestrators(
                ws, conf, gh, do, todo, dry, without_room(ws, conf, plan, state, [*workers.values()], todo))) or []
    out = [*done, *([f"held: {held}"] if held else []), *([] if switch else ["FACTORY_AUTO_MERGE is not on: nothing "
                                                                           "is merged or released"])]
    out += ["", "To do:", *(f"  {x}" for x in todo)] if todo else ["", "To do: nothing"]
    out += ["", "Problems:", *(f"  {x}" for x in problems)] if problems else []
    return out


# ---------------------------------------------------------------- the timer
def _quoted(text, command=False):
    """One word of a systemd unit: a space splits it otherwise, `%` starts a specifier, and in a command `$` a variable."""
    text = text.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")
    return '"' + (text.replace("$", "$$") if command else text) + '"'


def units(clone, python, path, minutes, profile=None):
    """{file name: text} of the systemd user units. `Persistent` and `OnBootSec` make it go on after a restart."""
    script = os.path.join(clone, ".factory", "factory.py")
    service = "\n".join([
        "[Unit]", "Description=The software factory: everything that is due", "",
        "[Service]", "Type=oneshot", f"WorkingDirectory={clone.replace('%', '%%')}",  # a path to the end of the line
        f"Environment={_quoted(f'PATH={path}')}",
        *([f"Environment={_quoted(f'CLAUDE_CONFIG_DIR={profile}')}"] if profile else []),
        f"ExecStartPre=-/usr/bin/env git -C {_quoted(clone, True)} pull --ff-only --quiet",
        f"ExecStart={_quoted(python, True)} {_quoted(script, True)} tick",
        "TimeoutStartSec=2h", ""])
    timer = "\n".join([
        "[Unit]", "Description=Runs the software factory every few minutes", "",
        "[Timer]", "OnBootSec=2min", f"OnUnitInactiveSec={minutes}min", "Persistent=true", "",
        "[Install]", "WantedBy=timers.target", ""])
    return {"factory-tick.service": service, "factory-tick.timer": timer}


def timer(action, clone, run, minutes=5, folder=None, platform=sys.platform, say=print):
    """install, remove or status. `run(command)` returns (exit code, output)."""
    if not platform.startswith("linux"):
        raise ValueError("the timer is a systemd user unit, so it is for Linux; here run `tick` by a scheduled task")
    folder = folder or os.path.join(os.path.expanduser("~"), ".config", "systemd", "user")
    if action == "status":
        _, text = run(["systemctl", "--user", "list-timers", "factory-tick.timer", "--all", "--no-pager"])
        say(text.strip() or "no timer")
        return
    if action == "remove":
        run(["systemctl", "--user", "disable", "--now", "factory-tick.timer"])
        for name in ("factory-tick.timer", "factory-tick.service"):
            if os.path.exists(os.path.join(folder, name)):
                os.remove(os.path.join(folder, name))
        run(["systemctl", "--user", "daemon-reload"])
        say("the timer is removed")
        return
    os.makedirs(folder, exist_ok=True)
    python = shutil.which("python3") or sys.executable
    profile = os.environ.get("CLAUDE_CONFIG_DIR")
    if not profile:
        say("CLAUDE_CONFIG_DIR is not set, so this timer starts no orchestrator: set it and install again")
    for name, text in units(clone, python, os.environ.get("PATH", ""), minutes, profile).items():
        with open(os.path.join(folder, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    for command in (["systemctl", "--user", "daemon-reload"],
                    ["systemctl", "--user", "enable", "--now", "factory-tick.timer"]):
        code, text = run(command)
        if code:
            raise ValueError(f"{' '.join(command)}: {text.strip()[:200]}")
    say(f"the timer runs `tick` every {minutes} minutes from {clone}")
    say("it goes on while you are logged out only after: loginctl enable-linger")
