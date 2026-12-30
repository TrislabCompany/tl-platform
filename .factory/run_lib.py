# Generated from `tl-product-ideas` (.factory/run_lib.py), do not edit here.
"""What holds a wave or one item back while the factory runs: the stop switch, a used-up subscription window and the
circuit breaker (docs/v3/running-the-factory.md, section 3). The limits of the computer are in resource_lib.

The stop switch is an open `factory-stop` issue in the headquarters, one for each wave, so that it stops every computer
and a person can close it from a phone.
"""
import contextlib
import os
import re

import budget_lib as U
import github_lib as G
import log_lib as L
import notify_lib as N
import resource_lib as Q
import state_lib as S

STOP = "factory-stop"


def key(unit):
    """A unit as the log names it, which is also how the branch of an item is named."""
    return unit["step"] + (f"-{unit['item']}" if unit["item"] else "")


def _millions(n):
    return f"{n / 1e6:.1f}M"


# ---------------------------------------------------------------- the stop switch
def _title(wave):
    return f"Stopped by a person: {wave}"


def _stops(conf, gh, wave):
    return [i for i in gh.open_now(conf["headquarters"], STOP) if i["title"] == _title(wave)]


def stopped(conf, gh, wave):
    return bool(_stops(conf, gh, wave))


def stop(conf, gh, wave):
    """Returns the address of the new issue, or None when the wave is stopped already."""
    if stopped(conf, gh, wave):
        return None
    return gh.open_issue(conf["headquarters"], _title(wave), "\n".join([
        f"Nothing new starts in the wave {wave}, on any computer; what runs finishes.", "",
        f"To go on: close this issue, or run `python .factory/factory.py start {wave}`.", ""]), (STOP,))


def go(conf, gh, wave):
    """Takes the stop away. Returns whether there was one."""
    found = _stops(conf, gh, wave)
    for issue in found:
        gh.close_issue(conf["headquarters"], issue["number"], issue["body"], (STOP,))
    return bool(found)


# ---------------------------------------------------------------- what keeps new work from starting
def tokens(used):
    """One line about the tokens of today, which stop nothing. `used` is budget_lib.today()."""
    if used is not None:
        return f"{_millions(used['tokens'])} tokens used today"
    why = "the transcripts cannot be read" if U.profile() else "CLAUDE_CONFIG_DIR is not set"
    return f"tokens are not counted: {why}"


def hold(conf, gh, wave, used, flag=True):
    """Why this wave may not start anything new now, or None. What runs always goes on. Without `flag` the stop switch does
    not count: a start takes it away. A switch that cannot be read holds: a stop must not get lost with the network."""
    if flag:
        try:
            if stopped(conf, gh, wave):
                return f"a person stopped it; `start {wave}` goes on"
        except G.GitHubError as e:
            return f"the stop switch cannot be read: {e}"
    if used and used["limited"]:
        return f"the subscription's window is used up until {used['limited']['until']:%Y-%m-%d %H:%M}"
    return None


# ---------------------------------------------------------------- what the log hears of
def log_start(ws, conf, repo, step, item=None):
    """One line for every step or item that a builder starts; continuing it is not a new start."""
    name = step + (f"-{item}" if item else "")
    if not any((e["event"], e["repository"], e["step"]) == ("start", repo, name) for e in L.read(ws, conf)):
        L.write(ws, conf, "start", repo, name)


ENDS = {"waits": "its pull request is ready, or its task is stopped", "gone": "its pull request is merged or closed",
        "stale": "no sign for too long", "no worktree": "its worktree is gone"}


def log_end(ws, conf, worker, why):
    """A builder has ended. `why` is what resource_lib saw, a key of ENDS. Its `task` holds the item, as in log_start."""
    try:
        L.write(ws, conf, "end", worker["repo"], worker["task"], ENDS.get(why, why))
    except (OSError, KeyError):
        pass  # the place is free either way; only the log is not written


def log_refused(ws, conf, repo, step, why):
    """A start that this computer or a priority refused, once a day for each kind of reason: a lead asks again and again,
    and the load in the reason is another each time."""
    kind = lambda text: re.sub(r"\d+(?:\.\d+)*", "#", text or "")
    today = L.now().astimezone().date()
    try:
        if not any((e["event"], e["repository"], e["step"], kind(e["cause"])) == ("refused", repo, step, kind(why))
                   and e["time"].astimezone().date() == today for e in L.read(ws, conf)):
            L.write(ws, conf, "refused", repo, step, why)
    except OSError:
        pass


def log_limits(ws, conf, used):
    """One line in the log for every pause of today that is not there yet."""
    if not used or not used["hits"]:
        return
    seen = {(e["repository"], e["step"], e["cause"], e["time"].astimezone().date()) for e in L.read(ws, conf)
            if e["event"] == "rate-limit"}
    repos = sorted({w["repo"] for w in conf["waves"]}, key=len, reverse=True)
    base = os.path.normcase(os.path.normpath(ws)) + os.sep
    for h in used["hits"]:
        cwd = os.path.normpath(h["cwd"])
        if not os.path.normcase(cwd).startswith(base):
            continue
        name = cwd[len(base):].split(os.sep)[0]
        repo = next((r for r in repos if name == r or name.startswith(r + "-")), None)
        if not repo:
            continue  # not work of the factory
        step = re.match(r"-(\d+\.\d+\.\d+)(?=-|$)", name[len(repo):])
        cause = f"until {h['until']:%Y-%m-%d %H:%M}" if h["until"] else "until an unknown time"
        row = (repo, step[1] if step else None, cause, h["time"].astimezone().date())
        if row not in seen:
            seen.add(row)
            L.write(ws, conf, "rate-limit", repo, row[1], cause, time=h["time"])


# ---------------------------------------------------------------- the circuit breaker
def failures(unit, issues, repo, gh, ignore):
    """Every failure of the unit's open pull requests since a person last closed a `blocked` issue of it."""
    since = max((i["closedAt"] for i in issues if not i["open"] and S.stops(i, unit)), default="")
    found = [f for p in unit["pulls"] if not p["merged"] for f in gh.failures(repo, p["number"], tuple(ignore))]
    return [f for f in found if f["time"] > since]


def trip(ws, conf, repo, unit, cause, gh):
    """Stops one unit: a `blocked` issue, which holds it until a person closes it, and a line in the log."""
    body = "\n".join([f"Step: {unit['step']}", *([f"Item: {unit['item']}"] if unit["item"] else []), "",
                      f"**Stopped because:** {cause}", "",
                      "Nothing continues this item while this issue is open. Close it to let the item go on; its failures "
                      "are then counted from zero.",
                      *[f"\nPull request: {p['url']}" for p in unit["pulls"] if not p["merged"]], ""])
    url = N.tell(gh, conf, repo, f"Stopped: {S.label(unit)} {unit['title']}", body, "blocked", urgent=True)
    with contextlib.suppress(OSError):  # it is stopped, whatever this computer still remembers
        Q.forget(ws, "turns", key(unit))
        Q.forget_remembered(ws, "told", key(unit))  # what comes next is in the person's answer
    try:
        L.write(ws, conf, "breaker", repo, key(unit), cause)
    except OSError as e:  # the item is stopped; only the log is not written
        return f"{url} (not in the factory log: {e})"
    return url


def breaker(ws, conf, repo, state, gh, dry=False):
    """Trips every running unit that has failed too often. Returns the lines to print."""
    out, rule, issues = [], conf["breaker"], gh.issues(repo, "blocked")
    for unit in (u for u in state["units"] if u["state"] in (S.WORK, S.REVIEW)):
        if unit["stopped"]:
            out.append(f"  {S.label(unit)}: stopped already, #{unit['stopped']}")
            continue
        found = failures(unit, issues, repo, gh, rule["ignore_checks"])
        if not dry:
            for f in found:
                try:
                    L.once(ws, conf, "failure", repo, key(unit), f["what"])
                except OSError:
                    break  # the breaker goes on without a log
        line = f"  {S.label(unit)}: {len(found)} of {rule['failures']} failures"
        if len(found) >= rule["failures"]:
            cause = f"{len(found)} failures, the last: " + "; ".join(f["what"] for f in found[-rule["failures"]:])
            line += ", would stop" if dry else f", stopped: {trip(ws, conf, repo, unit, cause, gh)}"
        out.append(line)
    return out or ["  nothing runs"]


# ---------------------------------------------------------------- the same for the central plan
def _wave(number):
    return int(number.split(".")[0])


def breaker_of_wave(ws, conf, state, wave, gh, dry=False):
    """breaker() for one wave of the central plan, or for all of them (None), in each repository that has work of it."""
    units, out = [u for u in state["units"] if wave is None or _wave(u["step"]) == wave], []
    for repo in sorted({u["repo"] for u in units if u["state"] in (S.WORK, S.REVIEW)}):
        out += [repo, *breaker(ws, conf, repo, {"units": [u for u in units if u["repo"] == repo]}, gh, dry)]
    return out or ["nothing runs"]


def stop_task(ws, conf, state, wave, number, cause, gh, private=lambda repo, text: [], dry=False):
    """Stops one task of the central plan: its worker cannot finish, or has a question that only a person can answer. The
    issue is in the task's repository, which can be public, so `private(repo, text)` finds what may not be there."""
    unit = next((u for u in state["units"] if u["step"] == number), None)
    if not unit or wave not in (None, _wave(number)):
        raise ValueError(f"there is no task {number} in " + (f"wave {wave}" if wave is not None else "the central plan"))
    if unit["state"] == S.DONE:
        raise ValueError(f"{number} is done")
    if unit["stopped"]:
        return [f"{number}: stopped already, #{unit['stopped']}"]
    found = private(unit["repo"], cause)
    if found:
        raise ValueError(f"{number} is not stopped, because its issue would hold private data, say it without: "
                         + "; ".join(f"{what}: {hit}" for what, hit in found))
    return [f"{number}: " + ("would stop" if dry else f"stopped: {trip(ws, conf, unit['repo'], unit, cause, gh)}")]
