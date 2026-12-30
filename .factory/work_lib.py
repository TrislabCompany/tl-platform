# Generated from `tl-product-ideas` (.factory/work_lib.py), do not edit here.
"""The sessions that the factory starts by itself: a worker for a task, and the orchestrator of a
wave of the central plan (docs/v3/software-factory/roles.md).

A worker runs as a session in its worktree: its repository's rules and hooks load, and its commands need no `cd`, which
an unattended session is refused. An
orchestrator holds a lock of its wave for as long as it runs, so there is never a second one, whoever started the first.
"""
import concurrent.futures
import contextlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

import builder_lib as B
import resource_lib as Q
import slot_lib
from roles_lib import WAIT_MS, session_args
from verify_lib import SECRET_ENV

TURNS = "300"  # a session that reaches it ends, and the next tick goes on from git and GitHub
# Shorter than the lane agent's own wait, which begins earlier, with the claims: else nobody reads what the workers report
WORKER_SECONDS = WAIT_MS // 1000 - 30 * 60
STOP_SECONDS = 10  # what a session gets to end what it started, before it is killed
TOLD = ("\n\nWhoever runs your lane tells you this, a failure to repair (skill fix-ci) or the answer to your "
        "question:\n{}")


def claude():
    exe = shutil.which("claude")
    if not exe:
        raise OSError("claude is not installed")
    return exe


# Sign-ins, and variables that could name a real environment, or the containers of the person
CLOUD_ENV = ("ARM_", "AZURE_", "CLOUDFLARE_", "TF_", "COMPOSE_")


def environment():
    """Without the person's tokens and cloud sign-ins, and as no part of the session that starts it. The sign-in of `az`,
    which tofu's Azure provider uses, is in its configuration folder: a file in its place is an error, not a new sign-in."""
    kept = {k: v for k, v in os.environ.items() if k not in SECRET_ENV and k != "CLAUDECODE" and not k.startswith(CLOUD_ENV)}
    return {**kept, "AZURE_CONFIG_DIR": os.devnull}


# ---------------------------------------------------------------- the worker
def prompt(folder, told=None):
    """The first words name the worktree: a worker's hooks read it there (worker_hook.folder_of)."""
    return f"Work only in {folder}. {B.PROMPT}" + (TOLD.format(told) if told else "")


def _last(text, limit=600):
    text = " ".join((text or "").split())
    return text if len(text) <= limit else "..." + text[-limit:]


_running = set()
_stopping = threading.Event()
STOPS = [getattr(signal, name) for name in ("SIGTERM", "SIGINT", "SIGHUP") if hasattr(signal, name)]


def _left(p):
    """Whether anything of a session still runs: the session itself, or what it started in its process group."""
    ended = p.poll() is not None  # it also takes an ended session away, which else counts as one of its group
    if os.name == "nt":
        return not ended
    try:
        os.killpg(p.pid, 0)
    except OSError:
        return False
    return True


def _end(processes):
    """Ends sessions with all that they started, also when a session itself is over already: one left alive would work
    beside the one that resumes its task."""
    def send(p, how):
        with contextlib.suppress(OSError):
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
            else:
                os.killpg(p.pid, how)
    left = [p for p in processes if _left(p)]
    for p in left:
        send(p, signal.SIGTERM)
    until = time.monotonic() + STOP_SECONDS
    while (left := [p for p in left if _left(p)]) and time.monotonic() < until:
        time.sleep(0.05)
    for p in left:
        send(p, getattr(signal, "SIGKILL", signal.SIGTERM))
        with contextlib.suppress(subprocess.TimeoutExpired):
            p.wait(STOP_SECONDS)


def run_session(command, timeout, **kwargs):
    """subprocess.run() for a session in a process group of its own, which ends as a whole. What it says goes to files: a
    pipe stays open for as long as anything that the session left behind holds it."""
    group = {} if os.name == "nt" else {"start_new_session": True}
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        p = subprocess.Popen(command, stdout=out, stderr=err, **group, **kwargs)
        _running.add(p)
        try:
            if not _stopping.is_set():  # else it started while _stopped() was ending the others
                p.wait(timeout)
        finally:
            _end([p])
            _running.discard(p)
        said = []
        for f in (out, err):
            f.seek(0)
            said.append(f.read().decode("utf-8", "replace"))
    return subprocess.CompletedProcess(command, p.returncode, *said)


def _stopped(*_):
    for how in STOPS:
        signal.signal(how, signal.SIG_IGN)  # a second Ctrl-C would leave what is not ended yet
    _stopping.set()
    _end(list(_running))
    sys.exit("work: stopped, and its workers with it")


class OutOfTurns(OSError):
    """A worker used all its turns. That is no fault, and a resume goes on with it, but not for ever."""


def work(folder, role, told=None, run=run_session, exe=None):
    """Runs one worker to its end and returns what it reported."""
    if not os.path.isfile(os.path.join(folder, ".claude", "agents", f"{role}.md")):
        raise OSError(f"this repository has no role {role}: bring it up to date with `factory update-from-template`")
    command = [exe or claude(), "-p", prompt(folder, told),*session_args(role), "--output-format", "json",
               "--max-turns", TURNS]
    try:
        r = run(command, cwd=folder, env=environment(), timeout=WORKER_SECONDS, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise OSError(f"it did not finish in {WORKER_SECONDS / 3600:g} hours and was ended") from None
    try:
        result = json.loads(r.stdout)
        report, how = result.get("result"), result.get("subtype")
        failed = r.returncode or result.get("is_error")
    except (ValueError, AttributeError):
        raise OSError(_last(r.stderr or r.stdout, 200) or f"exit code {r.returncode}, and it said nothing") from None
    if how == "error_max_turns":
        raise OutOfTurns(f"it used all its {TURNS} turns")
    if failed:  # an error of the API or a used-up window is no report of the worker
        raise OSError(_last(report or r.stderr, 200) or f"{how}, exit code {r.returncode}")
    return _last(report) or f"no report: {how}"


TURN_ENDS = 3  # a task whose workers used up all their turns this often stops


def out_of_turns(ws, task, stop):
    """What the line of a task says when its worker used all its turns. `stop(cause)` stops the task and returns what it
    did. A stopped task is counted from zero again, as after every stop (run_lib.trip())."""
    try:
        times = Q.count(ws, "turns", task, add=1)
    except OSError as e:
        return f"the worker failed: it used all its {TURNS} turns, and how often cannot be written down: {e}"
    if times < TURN_ENDS:
        return f"no report: it used all its {TURNS} turns, {times} of {TURN_ENDS} times; resume it"
    try:
        said = stop(f"{times} times its worker used all its {TURNS} turns and did not finish: the task may be too big, or "
                    "its text unclear")
    except (Exception, SystemExit) as e:  # noqa: BLE001 - whatever it is, the other workers' reports still have to come
        return f"the worker failed: {times} times it used all its {TURNS} turns, and the task could not be stopped: {e}"
    with contextlib.suppress(OSError):  # it is stopped, and that has to be said
        Q.forget(ws, "turns", task)  # also when it was stopped already
    return said


def told(ws, task, text=None):
    """What a worker is told: `text`, or what the one before it was told and did not finish. Without this a resume would
    not know what it has to repair."""
    if text:
        with contextlib.suppress(OSError):  # this worker still gets it
            Q.remember(ws, "told", task, {"text": text})
        return text
    return (Q.remembered(ws, "told", task) or {}).get("text")


def forget_told(ws, task):
    with contextlib.suppress(OSError):
        Q.forget_remembered(ws, "told", task)


def work_all(jobs, one=work, spent=None, ended=lambda task: None):
    """[(task, folder, role, told)] side by side: yields the line of each as soon as its worker ends. Whoever stops this
    command stops the workers too. `spent(task)` says what happens to a task whose worker used all its turns, and
    `ended(task)` hears of one that came to its own end."""
    def line(job):
        task, folder, role, told = job
        try:
            report = one(folder, role, told)
            ended(task)
            return f"{task}: {report}"
        except OutOfTurns as e:
            return f"{task}: {spent(task) if spent else e}"
        except OSError as e:
            return f"{task}: the worker failed: {e}"
    if not jobs:
        return
    if threading.current_thread() is threading.main_thread():
        for how in STOPS:  # a worker has a session of its own, so the terminal does not reach it
            if signal.getsignal(how) != signal.SIG_IGN:  # such as under `nohup`
                signal.signal(how, _stopped)
    with concurrent.futures.ThreadPoolExecutor(len(jobs)) as pool:
        for done in concurrent.futures.as_completed([pool.submit(line, job) for job in jobs]):
            yield done.result()


# ---------------------------------------------------------------- the orchestrator
def unit(wave):
    return f"factory-orchestrator-{wave}"


@contextlib.contextmanager
def held(ws, wave):
    """True when this process now is the only orchestrator of the wave, False when another one runs."""
    os.makedirs(os.path.join(ws, ".slots"), exist_ok=True)
    fd = os.open(os.path.join(ws, ".slots", f"orchestrator-{wave}.lock"), os.O_CREAT | os.O_RDWR)
    try:
        yield slot_lib.try_lock(fd)
    finally:
        os.close(fd)


def alive(ws, wave):
    with held(ws, wave) as free:
        return not free


def _end_file(ws, wave):
    return os.path.join(ws, ".slots", f"orchestrator-{wave}.end")


def end(ws, wave):
    """Says that the orchestrator of the wave has nothing left to do (`factory end`)."""
    os.makedirs(os.path.join(ws, ".slots"), exist_ok=True)
    with open(_end_file(ws, wave), "w", encoding="utf-8"):
        pass


def until_ended(command, ws, wave, start=subprocess.Popen, every=2, last_words=10, **kwargs):
    """Runs a session in a terminal, which would wait for more words after its last answer, until it says `end`. Returns
    its exit code: 0 when it was ended so."""
    flag = _end_file(ws, wave)
    with contextlib.suppress(FileNotFoundError):  # of an earlier orchestrator
        os.remove(flag)
    session = start(command, **kwargs)
    while not os.path.exists(flag):
        with contextlib.suppress(subprocess.TimeoutExpired):
            return session.wait(every)
    os.remove(flag)
    with contextlib.suppress(subprocess.TimeoutExpired):
        session.wait(last_words)  # its answer after the command
        return 0
    session.terminate()
    try:
        session.wait(30)
    except subprocess.TimeoutExpired:
        session.kill()
        session.wait()
    return 0


def orchestrate(ws, clone, wave, headless=False, run=subprocess.run, exe=None, start=subprocess.Popen):
    """Runs the orchestrator of a wave until it ends. Returns its exit code, or None when one runs already."""
    with held(ws, wave) as free:
        if not free:
            return None
        command = [exe or claude()]
        if headless:
            command += ["-p", f"run wave {wave}", *session_args("orchestrator"), "--max-turns", TURNS]
            return run(command, cwd=clone, env=environment(), stdin=subprocess.DEVNULL).returncode
        command += [*session_args("orchestrator"), f"run wave {wave}"]
        return until_ended(command, ws, wave, start, cwd=clone, env=environment())


def unit_command(clone, name, args, env, python=sys.executable):
    """Starts a factory command apart from whoever asks: what a timer's service starts inside itself ends with it."""
    keep = [f"--setenv={k}={env[k]}" for k in ("PATH", "CLAUDE_CONFIG_DIR") if env.get(k)]
    return ["systemd-run", "--user", "--collect", "--quiet", f"--unit={name}", f"--working-directory={clone}",
            *keep, python, os.path.join(clone, ".factory", "factory.py"), *args]


def apart(clone, name, args, by_hand, run=subprocess.run, env=None, platform=sys.platform):
    env = os.environ if env is None else env
    if not platform.startswith("linux"):
        raise OSError(f"only Linux starts one by itself: {by_hand}")
    if not env.get("CLAUDE_CONFIG_DIR"):
        raise OSError("CLAUDE_CONFIG_DIR is not set: set it to the Claude profile the factory works with, and run "
                      "`factory timer install` again")
    r = run(unit_command(clone, name, args, env), capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise OSError(f"systemd-run: {_last(r.stderr, 200)}")


def start_apart(clone, wave, run=subprocess.run, env=None, platform=sys.platform):
    apart(clone, unit(wave), ["orchestrate", str(wave), "--headless"], f"`factory start {wave}` opens it in a terminal",
          run, env, platform)
