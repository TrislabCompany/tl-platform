"""PreToolUse hook for builder sessions (D-49, docs/v2/factory-lanes.md section 4.5). Copy the entry from
docs/v2/hooks-template.md into a repository's .claude/settings.json. Reads the tool call as JSON on stdin; exit 2
with a message on stderr refuses it.

Refuses: `gh pr merge` (a person merges); an edit inside a main clone (work happens in a worktree); an edit outside
the Allowed paths of the TASK.md in the worktree; an edit in a worktree whose TASK.md names another teammate than the
call's agent_type; a Bash command that writes a file (sed -i, >, >>, tee) where an edit would be refused; a heavy run
(dotnet test, playwright, docker build, docker compose up --build) while the session holds no slot, see
`product.py slot`. The slot rule applies only in a workspace that has the tl-product-ideas clone next to the
repository; a clone elsewhere runs heavy freely.
A teammate's calls carry the lead's cwd, so a Bash command's folder comes from its leading `cd <folder> &&` (a heavy
run also from `-C <folder>`), else from cwd. A write outside any worktree with a TASK.md (/dev/null, temp folders) is
allowed.
"""

import json
import os
import re
import subprocess
import sys

HEAVY = re.compile(
    r"\b(dotnet\s+test|playwright\s+test|docker\s+build|docker\s+compose\s+up\b.*--build|npx\s+playwright)"
)
MERGE = re.compile(r"\bgh\s+pr\s+merge\b")
ARG = r"(\"[^\"]+\"|'[^']+'|[^\s;&|<>]+)"
CD = re.compile(r"^\s*cd\s+" + ARG + r"\s*&&")
DASH_C = re.compile(r"\s-C\s+" + ARG)
REDIRECT = re.compile(r"(?<![=>-])\d?>{1,2}(?!&)\s*" + ARG)
TEE = re.compile(r"\btee\s+(?:-\w+\s+)*" + ARG)
SED = re.compile(r"\bsed\b([^;&|]*)")
QUOTED = re.compile(r"\"[^\"]*\"|'[^']*'")


def _abs(folder, base):
    """folder (quotes stripped, git-bash /c/x turned into C:/x on Windows) as an absolute path, relative to base."""
    f = folder.strip("\"'")
    if os.name == "nt" and re.match(r"^/[a-zA-Z]/", f):
        f = f[1] + ":" + f[2:]
    return os.path.abspath(os.path.join(base, f))


def _base(cmd, cwd):
    """The folder a command runs in: its leading `cd <folder> &&`, else cwd."""
    m = CD.match(cmd)
    return _abs(m.group(1), cwd) if m else cwd


def write_targets(cmd, cwd):
    """The absolute paths a Bash command writes with sed -i, >, >> or tee. The common forms, not every shell trick.
    Quoted text is blanked first, so a `>` or a sed script inside quotes is no target (a quoted target is missed)."""
    base, plain = _base(cmd, cwd), QUOTED.sub('""', cmd)
    out = [m.group(1) for m in REDIRECT.finditer(plain)] + [m.group(1) for m in TEE.finditer(plain)]
    for m in SED.finditer(plain):
        args = m.group(1).split()
        if not any(a == "--in-place" or re.match(r"-[a-zA-Z]*i", a) for a in args if a.startswith("-")):
            continue
        scripted = any(a in ("-e", "-f") for a in args)
        pos, skip = [], False
        for a in args:
            if skip:
                skip = False
            elif a in ("-e", "-f"):
                skip = True
            elif not a.startswith("-"):
                pos.append(a)
        out += pos if scripted else pos[1:]
    return [_abs(p, base) for p in out if p != '""' and not p.startswith("/dev/")]


def _top(path):
    d = path
    while d and not os.path.isdir(d) and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    r = subprocess.run(["git", "-C", d, "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def allowed_paths(task_file):
    """The paths listed after `Allowed paths:` in TASK.md, or None when the line names none."""
    if not os.path.isfile(task_file):
        return None
    for ln in open(task_file, encoding="utf-8"):
        m = re.match(r"- \*\*Allowed paths:\*\* (.*?)(?:;|$)", ln)
        if m:
            parts = [p.strip() for p in m.group(1).split(",")]
            return None if parts[0].startswith("the folders of this item") else parts
    return None


def teammate(task_file):
    """The teammate named in TASK.md, or None (a solo builder, or no TASK.md)."""
    if not os.path.isfile(task_file):
        return None
    for ln in open(task_file, encoding="utf-8"):
        m = re.match(r"- \*\*Teammate:\*\* (\S+)", ln)
        if m:
            return m.group(1)
    return None


def task_refusal(path, agent):
    """A refusal when path lies in a worktree with a TASK.md that it breaks (another teammate's, or outside the
    Allowed paths), else None."""
    top = _top(path)
    if not top:
        return None
    if os.path.isdir(os.path.join(top, ".git")):
        return f"{top} is a main clone: work in your own worktree."
    task = os.path.join(top, "TASK.md")
    mate = teammate(task)
    if mate and agent and mate != agent:
        return f"{top} belongs to teammate {mate}, not {agent}: work only in your own worktree."
    allowed = allowed_paths(task)
    if allowed and not any(os.path.relpath(path, top).replace("\\", "/").startswith(a.strip("/")) for a in allowed):
        return f"{path} is outside the Allowed paths of TASK.md ({', '.join(allowed)}): ask the person who started you."
    return None


def decide(call, slots_held=None):
    """Returns a refusal message, or None to allow. slots_held: names holding a slot, None when unknown."""
    tool, inp, cwd = call.get("tool_name"), call.get("tool_input") or {}, call.get("cwd") or os.getcwd()
    if tool == "Bash":
        cmd = inp.get("command", "")
        if MERGE.search(cmd):
            return "A person merges; an agent never runs gh pr merge."
        m = CD.match(cmd) or DASH_C.search(cmd)
        where = _abs(m.group(1), cwd) if m else cwd
        folder = os.path.basename(_top(where)) or "<worktree folder>"
        if HEAVY.search(cmd) and slots_held is not None and folder not in slots_held:
            return (
                f"Heavy run: at most two run at once. Take a slot first: in the tl-product-ideas clone next to this "
                f"repository, run `python scripts/product.py slot take {folder}`, and `slot release {folder}` when "
                f"the run is done."
            )
        for path in write_targets(cmd, cwd):
            msg = task_refusal(path, call.get("agent_type"))
            if msg:
                return msg + " Report it; never write the file another way."
        return None
    if tool in ("Edit", "Write", "NotebookEdit"):
        path = os.path.abspath(inp.get("file_path") or inp.get("notebook_path") or "")
        return task_refusal(path, call.get("agent_type"))
    return None


def slots_held(ws):
    """Names holding a slot in the workspace ws, or None when ws has no tl-product-ideas clone (no slots there)."""
    if not os.path.isfile(os.path.join(ws, "tl-product-ideas", "scripts", "product.py")):
        return None
    d = os.path.join(ws, ".slots")
    if not os.path.isdir(d):
        return []
    out = []
    for f in os.listdir(d):
        try:
            out.append(json.load(open(os.path.join(d, f), encoding="utf-8"))["name"])
        except (OSError, ValueError, KeyError):
            pass
    return out


def main():
    call = json.load(sys.stdin)
    top = _top(call.get("cwd") or os.getcwd())
    msg = decide(call, slots_held(os.path.dirname(top)) if top else None)
    if msg:
        print(msg, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
