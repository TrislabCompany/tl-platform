# Generated from `tl-product-ideas` (.factory/slot_lib.py), do not edit here.
"""The slots for heavy runs (integration tests, browser suites, image builds) on one computer.

A slot is a small file in <workspace>/.slots. v2's `product.py slot` uses the same files, so both share the slots.
`slot run` also holds an operating system lock under its name while the command runs, so a slot that a killed run left
behind is free at once.
"""
import contextlib
import datetime
import json
import os
import shutil
import signal
import subprocess
import threading
import time

STALE_HOURS = 4


def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def _path(ws, n):
    return os.path.join(ws, ".slots", f"slot-{n}.json")


def try_lock(fd):
    """Whether this process now holds the file. The system releases it when the process ends, so it is never stale."""
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def _run_lock(ws, name):
    os.makedirs(os.path.join(ws, ".slots"), exist_ok=True)
    safe = name.replace("/", "_").replace("\\", "_")
    return os.open(os.path.join(ws, ".slots", f"run-{safe}.lock"), os.O_CREAT | os.O_RDWR)


def _going(ws, name):
    """Whether a `slot run` under this name is running now."""
    fd = _run_lock(ws, name)
    try:
        return not try_lock(fd)
    finally:
        os.close(fd)


@contextlib.contextmanager
def _changing(ws):
    """One process at a time takes or releases a slot, so two cannot both remove a stale one and take it."""
    os.makedirs(os.path.join(ws, ".slots"), exist_ok=True)
    fd = os.open(os.path.join(ws, ".slots", "slots.lock"), os.O_CREAT | os.O_RDWR)
    try:
        deadline = time.monotonic() + 10
        while not try_lock(fd):
            if time.monotonic() > deadline:
                raise OSError("the slots have been locked for 10 seconds")
            time.sleep(0.02)
        yield
    finally:
        os.close(fd)


def held(ws, count):
    """{number: {"name", "since", "stale", "run"}}. `run` is a slot that `slot run` took: it is stale when that run has
    ended, however it ended. A slot taken with `slot take` is stale after STALE_HOURS, unless a run is going in it."""
    out = {}
    for n in range(1, count + 1):
        try:
            with open(_path(ws, n), encoding="utf-8") as f:
                d = json.load(f)
            age = (_now() - datetime.datetime.fromisoformat(d["since"])).total_seconds() / 3600
            stale = (bool(d.get("run")) or age > STALE_HOURS) and not _going(ws, d["name"])
            out[n] = {"name": d["name"], "since": d["since"], "stale": stale, "run": bool(d.get("run"))}
        except FileNotFoundError:
            continue
        except (ValueError, KeyError):  # being written now, or damaged: held, so nobody starts a third run
            out[n] = {"name": "(unreadable)", "since": "", "stale": False, "run": False}
    return out


def status(ws, count):
    slots = held(ws, count)
    return [f"slot {n}: {d['name']} since {d['since'][:16]}" + (" (stale)" if d["stale"] else "") for n, d in slots.items()] \
        + [f"{count - len(slots)} of {count} free"]


def take(ws, count, name, run=False):
    """(line, whether the name holds a slot now). The file is created only if it is not there, so two cannot win it."""
    if not run and _going(ws, name):  # its slot goes when that run ends
        return f"a `slot run` of {name} is going on: wait for it to end", False
    with _changing(ws):
        return _take(ws, count, name, run)


def _take(ws, count, name, run):
    slots = held(ws, count)
    if any(d["name"] == name for d in slots.values()):
        return f"{name} already holds a slot", True
    for n in range(1, count + 1):
        if n in slots:
            if not slots[n]["stale"]:
                continue
            with contextlib.suppress(FileNotFoundError):
                os.remove(_path(ws, n))
        try:
            with open(_path(ws, n), "x", encoding="utf-8") as f:
                json.dump({"name": name, "since": _now().isoformat(), **({"run": True} if run else {})}, f)
            return f"slot {n} taken by {name}", True
        except FileExistsError:
            continue
    return f"no free slot: {', '.join(d['name'] for d in held(ws, count).values())} are running heavy; wait", False


def _stop(signum, _frame):
    raise SystemExit(128 + signum)


def _started_by(pid):
    """Every process that `pid` started, also through others. Read from /proc: empty where there is none."""
    children = {}
    for entry in os.listdir("/proc") if os.path.isdir("/proc") else []:
        with contextlib.suppress(OSError, ValueError, IndexError):
            with open(f"/proc/{entry}/stat", encoding="utf-8", errors="replace") as f:
                children.setdefault(int(f.read().rsplit(")", 1)[1].split()[1]), []).append(int(entry))
    out, left = [], [pid]
    while left:
        found = children.get(left.pop(), [])
        out += found
        left += found
    return out


def _start(command, **how):
    """subprocess.run() that leaves nothing running when it is stopped: a test run starts processes of its own. They stay
    in this process group, so whoever kills the group still reaches them."""
    with subprocess.Popen(command, **how) as process:
        try:
            return subprocess.CompletedProcess(command, process.wait())
        except BaseException:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
            else:
                for pid in [*_started_by(process.pid), process.pid]:
                    with contextlib.suppress(OSError):
                        os.kill(pid, signal.SIGKILL)
            raise


def run(ws, count, name, command, say=print, start=_start):
    """Takes a slot, runs the command with a lower system priority, and releases the slot. Returns the exit code."""
    fd = _run_lock(ws, name)
    try:
        deadline = time.monotonic() + 2  # held() looks at the lock for a moment
        while not try_lock(fd):
            if time.monotonic() > deadline:
                say(f"a run of {name} is going on already: wait for it to end")
                return 1
            time.sleep(0.05)
        mine = [d for d in held(ws, count).values() if d["name"] == name]
        taken = any(not d["run"] for d in mine)  # with `slot take`: it stays taken after the run
        if mine and not taken:
            release(ws, count, name)  # left by a run that was killed
        line, ok = take(ws, count, name, run=True)
        say(line)
        if not ok:
            return 1
        low = {"creationflags": subprocess.BELOW_NORMAL_PRIORITY_CLASS} if os.name == "nt" else \
            {"preexec_fn": lambda: os.nice(10)}
        if os.name == "nt":  # npm and npx are .cmd files, which are not found by their name alone
            command = [shutil.which(command[0]) or command[0], *command[1:]]
        main = threading.current_thread() is threading.main_thread()
        before = signal.signal(signal.SIGTERM, _stop) if main else None
        try:
            return start(command, **low).returncode
        finally:
            if main:
                signal.signal(signal.SIGTERM, before)
            if not taken:
                say(release(ws, count, name))
    finally:
        os.close(fd)


def release(ws, count, name):
    with _changing(ws):
        for n, d in held(ws, count).items():
            if d["name"] == name:
                os.remove(_path(ws, n))
                return f"slot {n} released"
    return f"{name} holds no slot"
