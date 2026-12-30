# Generated from `tl-product-ideas` (.factory/resource_lib.py), do not edit here.
"""Which task goes first, and what this computer can still carry (docs/v3/software-factory/resources.md).

The order of the waves is priorities.yaml of the central plan. Every running worker is a small file in <workspace>/.slots,
next to the slots for heavy runs, so every wave on this computer counts the same workers. Tokens are counted and shown,
and stop nothing.
"""
import contextlib
import datetime
import json
import os
import shutil
import time

import github_lib as G
import plan_lib as P
import slot_lib
import state_lib as S

PRIORITIES = "priorities.yaml"
LEVELS = {"high": 0, "normal": 1, "low": 2}
STALE_HOURS = 8  # no registration counts longer: a builder that is still at it is resumed, which registers it again
FAILED_SECONDS = 3600
SEEN_SECONDS = 3600  # this long a wave keeps places for its ready tasks after somebody last ran it here


# ---------------------------------------------------------------- the order
def read_priorities(text, plan):
    """priorities.yaml as {"order", "reserved"}; `text` is None when the plan has none."""
    import plan_schema_lib as PS  # needs jsonschema, which only the headquarters has to have
    if text is None:
        return default_order(plan)
    data = PS.parse(text)
    return {"order": data["order"], "reserved": {int(w): n for w, n in (data.get("reserved") or {}).items()}}


def order_text(priorities):
    lines = ["# The order of the waves (docs/v3/software-factory/resources.md). `factory priority <wave> first` changes it.",
             f"order: [{', '.join(map(str, priorities['order']))}]   # most important first; a wave not listed does not run"]
    if priorities["reserved"]:
        pairs = ", ".join(f"{w}: {n}" for w, n in sorted(priorities["reserved"].items()))
        lines.append(f"reserved: {{{pairs}}}       # places always kept for a wave")
    return "\n".join(lines) + "\n"


def put_first(priorities, wave):
    return {"order": [wave, *(w for w in priorities["order"] if w != wave)], "reserved": priorities["reserved"]}


def wave_of(number):
    """The wave of a task number; None for a step of the old layout, which has no place in the order."""
    return int(number.split(".")[0]) if number.count(".") == 3 else None


def default_order(plan):
    """Without priorities.yaml every wave runs, by its number, and nothing is reserved."""
    return {"order": sorted({wave_of(n) for n in plan["steps"]}), "reserved": {}}


def _waiting(plan, done):
    """{task: every approved, open task that waits for it, also through others}."""
    out = {n: set() for n in plan["steps"]}
    for number, task in plan["steps"].items():
        if not task["approved"] or number in done:
            continue
        seen, left = set(), list(task["after"])
        while left:
            before = left.pop()
            if before not in seen and before in plan["steps"]:
                seen.add(before)
                out[before].add(number)
                left += plan["steps"][before]["after"]
    return out


def rank(plan, state, priorities):
    """Puts the units of the central plan in the order in which they are started, and finds the overlaps again in that
    order. A task inherits the wave of what waits for it. A task whose wave is not in the order does not run."""
    order = priorities["order"]
    done = {u["step"] for u in state["units"] if u["state"] == S.DONE}
    waiting = _waiting(plan, done)

    def key(unit):
        number = unit["step"]
        waves = [wave_of(n) for n in (number, *waiting[number])]
        best = min((order.index(w) for w in waves if w in order), default=len(order))
        unit["listed"] = best < len(order)
        unit["wave"] = order[best] if unit["listed"] else wave_of(number)  # the wave whose places it takes
        return best, LEVELS[plan["steps"][number]["priority"]], -len(waiting[number]), P.step_key(number)

    state["units"] = sorted(state["units"], key=key)
    for unit in state["units"]:
        unit["clash"] = []
        if unit["state"] == S.READY and not unit["listed"]:
            unit["state"] = S.BLOCKED
            unit["why"] = [*unit["why"], f"wave {wave_of(unit['step'])} is not in {PRIORITIES}"]
    S.mark_clashes(state["units"], [])
    return state


# ---------------------------------------------------------------- places
def places(limit, running, reserved, wave):
    """The free places that a task of this wave may take: what other waves have reserved and do not use is not free."""
    held = sum(max(0, n - running.get(int(w), 0)) for w, n in reserved.items() if int(w) != wave)
    return limit - sum(running.values()) - held


def _wave(unit):
    """The wave whose places a unit takes: rank() gives a shared task the wave that waits for it."""
    return unit.get("wave", wave_of(unit["step"]))


def place(limit, running, reserved, unit):
    """The wave whose place the unit can take now, or None. A shared task takes one of the wave that waits for it, and
    else one of its own wave: inheriting a wave never leaves it with fewer places than it had."""
    for wave in (_wave(unit), wave_of(unit["step"])):
        if places(limit, running, reserved, wave) > 0:
            return wave
    return None


def admit(limit, running, reserved, startable, number, skip=(), at_work=None):
    """None when the task may take a place, else why not. The tasks before it in `startable` take theirs first, so that a
    higher wave takes every place it can use, whoever asks first. `skip` are the tasks that take none: they run already,
    or they failed to start a moment ago. `at_work` are the waves that somebody runs here now (None: all): the tasks of
    another wave keep no place, as nobody would start them."""
    running, ahead = dict(running), []
    mine = next((u for u in startable if u["step"] == number), {"step": number})
    for unit in startable:
        if unit["step"] == number:
            break
        if unit["step"] in skip or at_work is not None and not {wave_of(unit["step"]), _wave(unit)} & at_work:
            continue
        other = place(limit, running, reserved, unit)
        if other is not None:
            running[other] = running.get(other, 0) + 1
            ahead.append(unit["step"])
    if place(limit, running, reserved, mine) is not None:
        return None
    wave = _wave(mine)
    if ahead:
        return f"the free places go first to {', '.join(ahead)}"
    return f"no place is free for wave {wave}: {sum(running.values())} of {limit} workers run, the rest are reserved"


# ---------------------------------------------------------------- the workers of this computer
def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def _file(ws, *name):
    return os.path.join(ws, ".slots", "-".join(name).replace("/", "_") + ".json")


def _patient(action, *args):
    """Windows refuses to replace or remove a file while another process, such as the guard hook, reads it."""
    for _ in range(20):
        try:
            return action(*args)
        except PermissionError:
            time.sleep(0.05)
    return action(*args)


def _write(path, data, since=None):
    """Written by rename, so a reader never sees half a file."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".new", "w", encoding="utf-8") as f:
        json.dump({**data, "since": since or _now().isoformat()}, f)
    _patient(os.replace, path + ".new", path)


def _read(path):
    """The data with its age in seconds, or None. A damaged file is as old as its last change."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        age = (_now() - datetime.datetime.fromisoformat(data["since"])).total_seconds()
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError):
        try:
            data, age = {}, time.time() - os.path.getmtime(path)
        except OSError:
            return None
    return {**data, "age": age}


def _remove(path):
    with contextlib.suppress(FileNotFoundError):
        _patient(os.remove, path)


def register(ws, repo, step, folder, branch, wave, item=None, fix=None):
    """`fix` is the head commit of the pull request when a worker goes on with one that was already ready; `wave` is the
    one whose place it takes."""
    name = step + (f"-{item}" if item else "")
    _write(_file(ws, "worker", repo, name), {"repo": repo, "task": name, "step": step, "item": item, "folder": folder,
                                             "branch": branch, "wave": wave, "fix": fix})
    at_work(ws, [wave_of(step), wave])


def _registrations(ws):
    folder = os.path.join(ws, ".slots")
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if name.startswith("worker-") and name.endswith(".json"):
            path = os.path.join(folder, name)
            data = _read(path)
            if data is not None:
                yield path, data


def _fixed(gh, repo, start, head, ignore):
    """Whether a fix has ended: a commit newer than the one it started on, with every check green."""
    if head == start:
        return False
    answers = [a for name, a in gh.checks(repo, head) if name.split(" / ")[-1] not in ignore]
    return bool(answers) and all(a in G.GREEN for a in answers)


def _ended(w, gh, ignore):
    """"gone" when the registration can never count again, "waits" when no worker is at it now, None when it holds a place.
    Read from the branch's own pull request, in its own repository; what cannot be read holds the place."""
    try:
        mine = [p for p in gh.pulls(w["repo"]) if p["branch"] == w["branch"]]
        still = [p for p in mine if not p["merged"]]
        if mine and not still or not mine and gh.closed(w["repo"], w["branch"]):
            return "gone"
        if still and not any(p["draft"] for p in still):
            if not w["fix"] or _fixed(gh, w["repo"], w["fix"], still[-1]["head"], ignore):
                return "waits"  # ready: the builder has ended
        unit = {"step": w["step"], "item": w["item"]}
        if any(i["open"] and S.stops(i, unit) for i in gh.issues(w["repo"], "blocked")):
            return "waits"
    except G.GitHubError:
        return None
    return None


def running(ws, gh=None, ignore=(), on_end=None):
    """The workers that hold a place, of every wave. A worker ends when its pull request is merged or closed, or ready (a
    fix: ready with a newer commit whose checks, but for `ignore`, are green); when its task is stopped; when its
    worktree is gone; and after STALE_HOURS at the latest. Without `gh` only the last two are known.
    `on_end(worker, why)` hears of each end once: "waits", "gone", "stale" or "no worktree". Only then is an end recorded,
    and a registration that can never count again removed: without it, as in a dry run, nothing changes."""
    out = []
    for path, w in _registrations(ws):
        damaged = "task" not in w
        stale = w["age"] >= STALE_HOURS * 3600
        if stale or not damaged and not os.path.isdir(w["folder"]):
            if on_end:
                if not damaged and not w.get("ended"):
                    on_end(w, "stale" if stale else "no worktree")
                _remove(path)
            continue
        ended = _ended(w, gh, ignore) if gh and not damaged else None
        if ended and on_end and not w.get("ended"):  # its wave is the one that takes this place again
            on_end(w, ended)
            at_work(ws, [wave_of(w["step"]), w["wave"]])
            if ended == "waits":
                kept = {k: v for k, v in w.items() if k not in ("age", "since")}
                _write(path, {**kept, "ended": True}, w["since"])
        if ended == "gone" and on_end:
            _remove(path)
        if not ended:
            out.append({"repo": "?", "task": "?", "wave": None, "since": _now().isoformat(), **w})
    return out


def by_wave(workers):
    out = {}
    for w in workers:
        out[w["wave"]] = out.get(w["wave"], 0) + 1
    return out


# ---------------------------------------------------------------- what this computer remembers of a start
def remember_claim(ws, repo, branch, commit):
    _write(_file(ws, "claim", repo, branch), {"commit": commit})


def claimed_here(ws, repo, branch, commit):
    """Whether the claim on GitHub is the one that this computer made."""
    return (_read(_file(ws, "claim", repo, branch)) or {}).get("commit") == commit


def start_failed(ws, number):
    _write(_file(ws, "failed", number), {"task": number})


def start_worked(ws, number):
    _remove(_file(ws, "failed", number))


def failed_lately(ws):
    """The tasks whose start failed here in the last hour: they keep no other task waiting."""
    folder = os.path.join(ws, ".slots")
    found = [_read(os.path.join(folder, n)) for n in (os.listdir(folder) if os.path.isdir(folder) else [])
             if n.startswith("failed-") and n.endswith(".json")]
    return {d["task"] for d in found if d and "task" in d and d["age"] < FAILED_SECONDS}


def started_at(worker):
    """When a registered worker was started, in seconds since 1970."""
    return datetime.datetime.fromisoformat(worker["since"]).timestamp()


def count(ws, kind, name, add=0):
    """How often something has failed on this computer, after `add` is added to it."""
    path = _file(ws, "count", kind, name)
    found = (_read(path) or {}).get("count", 0) + add
    if add:
        _write(path, {"count": found})
    return found


def forget(ws, kind, name):
    _remove(_file(ws, "count", kind, name))


def remember(ws, kind, name, data):
    _write(_file(ws, kind, name), data)


def remembered(ws, kind, name):
    """What `remember` wrote, with its age in seconds, or None."""
    return _read(_file(ws, kind, name))


def forget_remembered(ws, kind, name):
    _remove(_file(ws, kind, name))


# ---------------------------------------------------------------- the waves that somebody runs here
def at_work(ws, waves=()):
    """Records that somebody runs these waves now, and returns the waves of the last hour: a `session` was asked for one of
    their tasks, or one of their builders was started or seen to have ended then."""
    for wave in waves:
        if wave is not None:
            _write(_file(ws, "seen", str(wave)), {"wave": wave})
    folder = os.path.join(ws, ".slots")
    found = [_read(os.path.join(folder, n)) for n in (os.listdir(folder) if os.path.isdir(folder) else [])
             if n.startswith("seen-") and n.endswith(".json")]
    return {d["wave"] for d in found if d and "wave" in d and d["age"] < SEEN_SECONDS}


# ---------------------------------------------------------------- the lock
@contextlib.contextmanager
def lock(ws, wait=180, sleep=time.sleep):
    """One session at a time checks the limits, claims and registers on this computer."""
    path = os.path.join(ws, ".slots", "session.lock")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_CREAT | os.O_RDWR)
    try:
        deadline = time.monotonic() + wait
        while not slot_lib.try_lock(fd):
            if time.monotonic() > deadline:
                raise OSError(f"another session has been starting for {wait} seconds: {path}")
            sleep(1)
        yield
    finally:
        os.close(fd)


# ---------------------------------------------------------------- the computer
def _load_per_thread():
    try:
        return os.getloadavg()[0] / (os.cpu_count() or 1)
    except (AttributeError, OSError):  # Windows has no load average
        return None


def _free_memory_gb():
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) / 1024 ** 2
    except OSError:
        pass
    if os.name == "nt":
        import ctypes

        class Status(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong),
                        *((n, ctypes.c_ulonglong) for n in ("total", "free", "tp", "ap", "tv", "av", "ae"))]
        status = Status(length=ctypes.sizeof(Status))
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return status.free / 1024 ** 3
    return None


def measure(ws, conf, workers=None):
    """What the computer does now. What cannot be read is None."""
    return {"load": _load_per_thread(), "memory": _free_memory_gb(), "disk": shutil.disk_usage(ws).free / 1024 ** 3,
            "slots": len(slot_lib.held(ws, conf["slots"])),
            "workers": len(running(ws) if workers is None else workers)}


def over(seen, limits):
    """The limits of factory.yaml that are passed. A measure that cannot be read stops nothing."""
    out = []
    if seen["workers"] >= limits["workers"]:
        out.append(f"{seen['workers']} of {limits['workers']} workers run")
    if seen["load"] is not None and seen["load"] > limits["load_per_thread"]:
        out.append(f"the load is {seen['load']:.2f} for each thread, above {limits['load_per_thread']}")
    if seen["memory"] is not None and seen["memory"] < limits["free_memory_gb"]:
        out.append(f"{seen['memory']:.0f} GB of memory is free, below {limits['free_memory_gb']}")
    if seen["disk"] < limits["free_disk_gb"]:
        out.append(f"{seen['disk']:.0f} GB of disk is free, below {limits['free_disk_gb']}")
    return out


def no_room(ws, conf, plan, state, unit, workers, resume, at_work, seen):
    """Why the worker of a task of the central plan gets no place on this computer now, or None. `seen` is measure()."""
    number = unit["step"]
    if any((w["repo"], w["task"]) == (unit["repo"], number) for w in workers):
        return None  # it holds one
    why = over(seen, conf["limits"])
    if why:
        return f"nothing new starts on this computer: {'; '.join(why)}"
    if not resume and (unit["state"] != S.READY or unit["clash"]):
        return None  # a task that cannot start says why by itself, in builder_lib.run_central()
    queue = S.startable(state)
    if resume:  # the highest wave resumes first: only higher waves are ahead of a resume
        order = plan["priorities"]["order"]

        def rank_of(u):
            return order.index(_wave(u)) if _wave(u) in order else len(order)
        queue = [*(u for u in queue if rank_of(u) < rank_of(unit)), unit]
    skip = failed_lately(ws) | {w["task"] for w in workers}
    why = admit(conf["limits"]["workers"], by_wave(workers), plan["priorities"]["reserved"], queue, number, skip, at_work)
    return f"{number} waits: {why}" if why else None


def lines(seen, conf):
    limits = conf["limits"]

    def num(value, text):
        return "cannot be read here" if value is None else text.format(value)

    return [f" workers: {seen['workers']} of {limits['workers']}",
            f" load for each thread: {num(seen['load'], '{:.2f}')} (limit {limits['load_per_thread']})",
            f" free memory: {num(seen['memory'], '{:.0f} GB')} (at least {limits['free_memory_gb']} GB)",
            f" free disk: {seen['disk']:.0f} GB (at least {limits['free_disk_gb']} GB)",
            f" heavy runs: {conf['slots'] - seen['slots']} of {conf['slots']} slots free"]
