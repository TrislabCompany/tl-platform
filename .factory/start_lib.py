# Generated from `tl-product-ideas` (.factory/start_lib.py), do not edit here.
"""The start of the factory (docs/v3/running-the-factory.md, section 1): clean up, show what waits for a person, the ready
work and the capacity, and open a terminal with the lead of each chosen wave."""
import os
import shutil
import subprocess
import sys

import budget_lib as U
import github_lib as G
import inbox_lib as I
import resource_lib as Q
import run_lib as R
import state_lib as S
import waves_lib as W
import work_lib as K

ROLE = os.path.join(".claude", "agents", "wave-lead.md")

# Linux: the first that is installed, with what stands before the command it runs
TERMINALS = (("gnome-terminal", "--"), ("konsole", "-e"), ("x-terminal-emulator", "-e"))
# A window that closes at once would hide why the command in it failed
STAY = '"$@" || { echo "It ended with an error, exit code $?. Press Enter to close this window."; read -r _; }'


def cleanup_lines(lines):
    """The lines of v2's `worktrees` without what is simply kept, and without a repository that has nothing else."""
    out = []
    for line in (ln for ln in lines if " kept (" not in ln):
        head = line.startswith("  ") and not line.startswith("    ") and len(line.split()) == 1
        if out and out[-1][0] and (head or not line.startswith("    ")):
            out.pop()  # a repository without a line below it
        out.append((head, line))
    if out and out[-1][0]:
        out.pop()
    return [line for _, line in out] or ["  nothing to do"]


def why_not(ws, wave, state, held):
    """Why no lead is started for a wave, or None. Running work can go on when nothing new may start."""
    if state is None:
        return "it has no backlog in the v3 layout yet"
    if state["error"]:
        return state["error"]
    if not any(u["state"] in (S.WORK, S.REVIEW) and not u["stopped"] for u in state["units"]):
        if held:
            return held
        if not S.startable(state):
            return "nothing is ready and nothing runs"
    if not os.path.exists(os.path.join(ws, wave["repo"], ROLE)):
        return f"{wave['repo']} has no {ROLE.replace(os.sep, '/')} yet"
    return None


def capacity(conf, used, seen):
    """What this computer and the subscription can still take. `seen` is resource_lib.measure()."""
    left = f"used up until {used['limited']['until']:%Y-%m-%d %H:%M}" if used and used["limited"] else \
        "what is left of the 5-hour and weekly windows cannot be read here; `/usage` in Claude Code shows it"
    return [*Q.lines(seen, conf), f" today: {R.tokens(used)}", f" subscription: {left}"]


def terminal(command, cwd, env, which=None):
    """The command that runs `command` in a terminal window of its own on Linux. A terminal may be served by a process
    that is already there, with its own folder and environment, so `env` sets both inside the window."""
    if not (env.get("WAYLAND_DISPLAY") or env.get("DISPLAY")):
        raise OSError("a terminal needs a graphical session")
    which = which or shutil.which  # read here, so that a test can set it: a computer without a terminal runs them too
    found = next(((path, sep) for name, sep in TERMINALS if (path := which(name))), None)
    if not found:
        raise OSError(f"no terminal is installed: {', '.join(name for name, _ in TERMINALS)}")
    keep = [f"{name}={env[name]}" for name in ("PATH", "CLAUDE_CONFIG_DIR") if env.get(name)]
    return [*found, "env", "-C", cwd, "-u", "CLAUDECODE", *keep, "sh", "-c", STAY, "sh", *command]


def _claude():
    """claude, in the Claude profile of this terminal."""
    exe = shutil.which("claude")
    if not exe:
        raise OSError("claude is not installed")
    if not U.profile():
        raise OSError("CLAUDE_CONFIG_DIR is not set: set it to the Claude profile the factory works with")
    return exe


def open_lead(ws, wave):
    """Opens a terminal of its own with the wave's lead."""
    exe = _claude()
    _open([exe, "--agent", "wave-lead", f"run wave {wave['name']}"], os.path.join(ws, wave["repo"]))


def open_orchestrator(clone, wave):
    """Opens a terminal of its own with the orchestrator of a wave of the central plan (work_lib.orchestrate)."""
    _claude()
    _open([sys.executable, os.path.join(clone, ".factory", "factory.py"), "orchestrate", str(wave)], clone)


def _open(command, cwd):
    env = {k: v for k, v in os.environ.items() if k != "CLAUDECODE"}  # no part of the session that starts it
    if os.name == "nt":
        subprocess.Popen(command, cwd=cwd, env=env, creationflags=subprocess.CREATE_NEW_CONSOLE)
    else:
        subprocess.Popen(terminal(command, cwd, env), cwd=cwd, env=env, start_new_session=True)


def start(conf, ws, gh, named, clean, dry=False, opens=open_lead, say=print, clone=None,
          orchestrator=open_orchestrator, alive=K.alive):
    """Returns whether something failed. A dry run removes, changes and opens nothing. `clean` is the cleanup. A number is a
    wave of the central plan, whose orchestrator runs in `clone`."""
    numbers = [int(n) for n in dict.fromkeys(named) if n.isdigit()]
    central = W.CENTRAL in named or bool(numbers)
    named = [n for n in named if n != W.CENTRAL and not n.isdigit()]
    if central and not dry and R.go(conf, gh, W.CENTRAL):  # the central plan has one stop switch
        say(f"{W.CENTRAL}: its stop is taken away")
    chosen = [W.waves(conf, conf["headquarters"], n)[0] for n in dict.fromkeys(named)]
    say("\n".join(["cleanup" + (" (dry run: nothing is removed)" if dry else ""), *cleanup_lines(clean(not dry)), ""]))
    used, freed = U.today(), set()
    for wave in chosen:
        try:
            if R.stopped(conf, gh, wave["name"]):
                freed.add(wave["name"])
        except G.GitHubError:
            pass  # hold() says that the switch cannot be read
    if not dry:
        R.log_limits(ws, conf, used)
        for name in sorted(freed):
            R.go(conf, gh, name)
            say(f"{name}: its stop is taken away")
    lines, failed = I.inbox(conf, gh)
    say("\n".join([*lines, "", "work"]))
    cannot, empty = {}, []
    for wave in W.waves(conf, conf["headquarters"]):
        name, (_, state) = wave["name"], W.read(wave, ws, gh)
        held = R.hold(conf, gh, name, used, flag=name not in freed)
        cannot[name] = why_not(ws, wave, state, held)
        if state is None:
            empty.append(name)
            continue
        failed = failed or bool(state["error"]) or any(u["state"] == S.UNKNOWN for u in state["units"])
        say("\n".join(S.next_lines(name, state, held)))
    if empty:
        say(f"no backlog in the v3 layout yet: {', '.join(empty)}")
    seen = Q.measure(ws, conf, Q.running(ws, gh, on_end=None if dry else lambda w, why: R.log_end(ws, conf, w, why)))
    say("\n".join(["", "capacity", *capacity(conf, used, seen), ""]))
    for number in numbers:
        why = R.hold(conf, gh, W.CENTRAL, used, flag=False) or ("its orchestrator runs already" if alive(ws, number)
                                                               else None)
        if not why and not dry:
            try:
                orchestrator(clone, number)
            except OSError as e:
                why = str(e)
        failed = failed or bool(why)
        say(f"wave {number}: " + (f"not started: {why}" if why else
                                  "would start" if dry else "its orchestrator starts in a new terminal"))
    if not chosen and not numbers:
        free = max(conf["slots"] - seen["slots"], 1)
        can = [] if Q.over(seen, conf["limits"]) else [n for n, why in cannot.items() if not why][:free]
        say(f"proposal: start {' '.join(can)}" if can else "proposal: no wave can start now")
    for wave in chosen:
        why = cannot[wave["name"]]
        if not why and not dry:
            try:
                opens(ws, wave)
            except OSError as e:
                why = str(e)
        failed = failed or bool(why)
        say(f"{wave['name']}: " + (f"not started: {why}" if why else
                                   "would start" if dry else "its lead starts in a new terminal"))
    return failed
