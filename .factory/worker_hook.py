# Generated from `tl-product-ideas` (.factory/worker_hook.py), do not edit here.
"""The two hooks of a worker (docs/v3/software-factory/quality.md, "Hooks and CI checks"), for every session that the
factory starts (roles_lib.session_args): format a file after an edit, and hold a worker's end until the precheck passed
and a ready pull request links its evidence.

A worker is a session of its own, in its worktree, or an agent of a lane agent, whose first message names its worktree.
Neither hook ever breaks a session: what cannot be found or run is let pass, because CI checks it again.
"""
import json
import os
import re
import shutil
import subprocess
import sys

WORKTREE = re.compile(r"Work only in (.+?)\.(?=\s|$)")
# the first that a repository has is its precheck, as its AGENTS.md names it
PRECHECKS = (("scripts/precheck.ps1", ("pwsh", "scripts/precheck.ps1")),
             ("scripts/precheck.mjs", ("node", "scripts/precheck.mjs")),
             (".github/scripts/precheck.py", (sys.executable, ".github/scripts/precheck.py")),
             ("scripts/product.py", (sys.executable, "scripts/product.py", "precheck")))
# a link to a run, not only the word: a pull request template can bring an empty `Evidence:` line
EVIDENCE = re.compile(r"^Evidence:[ \t]*https://\S+/actions/runs/\d+", re.M)
PRETTIER = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".astro", ".css", ".scss", ".json", ".html")
PRETTIER_CONFIG = (".prettierrc", ".prettierrc.json", ".prettierrc.yaml", ".prettierrc.yml", ".prettierrc.js",
                   ".prettierrc.mjs", ".prettierrc.cjs", "prettier.config.js", "prettier.config.mjs",
                   "prettier.config.cjs")


def _run(command, folder, timeout):
    return subprocess.run(command, cwd=folder, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, stdin=subprocess.DEVNULL)


def worktree_of(path):
    """The worktree with a TASK.md that holds `path`, or None."""
    folder = os.path.abspath(path)
    while True:
        if os.path.isfile(os.path.join(folder, "TASK.md")):
            return folder
        if os.path.exists(os.path.join(folder, ".git")) or os.path.dirname(folder) == folder:
            return None
        folder = os.path.dirname(folder)


def _first_message(transcript):
    try:
        with open(transcript, encoding="utf-8") as f:
            for line in f:
                entry = json.loads(line)
                if entry.get("type") == "user":
                    content = entry["message"]["content"]
                    return content if isinstance(content, str) else " ".join(c.get("text", "") for c in content)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return ""


def folder_of(event):
    """The worktree of the worker that is ending, or None."""
    if event.get("hook_event_name") == "SubagentStop":
        named = WORKTREE.search(_first_message(event.get("agent_transcript_path") or ""))
        return worktree_of(named[1]) if named else None
    return worktree_of(event.get("cwd") or os.getcwd())


def ending(event, run=_run):
    """Why this worker may not end yet, or None. It is held once: a worker that cannot finish still has to report."""
    if event.get("stop_hook_active") or not str(event.get("agent_type") or "").startswith("builder"):
        return None
    folder = folder_of(event)
    if not folder:
        return None
    command = next((c for name, c in PRECHECKS if os.path.isfile(os.path.join(folder, name))), None)
    try:
        if command:
            done = run(list(command), folder, 1800)
            if done.returncode:
                tail = "\n".join((done.stdout + done.stderr).strip().splitlines()[-40:])
                return (f"The precheck fails in {folder}. Fix what it names, or end again and report that you cannot.\n"
                        + tail)
        view = run(["gh", "pr", "view", "--json", "isDraft,body"], folder, 60)
        pull = json.loads(view.stdout) if not view.returncode else None
        if pull and not pull["isDraft"] and not EVIDENCE.search(pull["body"]):
            return "Your pull request is ready and has no `Evidence: <link to the CI run>` line: add it with `python .factory/factory.py evidence <pr> <link>`."
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError):
        return None
    return None


def formatter(path, top):
    """The command that formats `path` with what the repository is set up for, or None."""
    name = os.path.relpath(path, top).replace("\\", "/")
    ext = os.path.splitext(path)[1].lower()
    if ext == ".cs" and os.path.isfile(os.path.join(top, ".editorconfig")) and shutil.which("dotnet"):
        return ["dotnet", "format", "whitespace", ".", "--folder", "--include", name]
    if ext == ".py" and shutil.which("ruff") and _has(top, "pyproject.toml", "[tool.ruff"):
        return ["ruff", "format", name]
    if ext in PRETTIER:  # the nearest install and configuration from the file up to the worktree
        folder, tool, set_up = os.path.dirname(os.path.abspath(path)), None, False
        while True:
            here = os.path.join(folder, "node_modules", ".bin", "prettier" + (".cmd" if os.name == "nt" else ""))
            tool = tool or (here if os.path.isfile(here) else None)
            set_up = set_up or any(os.path.isfile(os.path.join(folder, n)) for n in PRETTIER_CONFIG) \
                or _has(folder, "package.json", '"prettier":')
            if os.path.samefile(folder, top) or os.path.dirname(folder) == folder:
                return [tool, "--write", os.path.abspath(path)] if tool and set_up else None
            folder = os.path.dirname(folder)
    return None


def _has(folder, name, text):
    try:
        with open(os.path.join(folder, name), encoding="utf-8") as f:
            return text in f.read()
    except (OSError, ValueError):
        return False


def formats(event, run=_run):
    path = (event.get("tool_input") or {}).get("file_path")
    if not path or not os.path.isfile(path):
        return
    top = worktree_of(os.path.dirname(path))
    command = formatter(path, top) if top else None
    if command:
        try:
            run(command, top, 120)
        except (OSError, subprocess.TimeoutExpired):
            pass


def main(argv=None):
    action = (argv or sys.argv[1:] or [""])[0]
    try:
        event = json.load(sys.stdin)
        if action == "format":
            formats(event)
        elif action == "end":
            why = ending(event)
            if why:
                print(why, file=sys.stderr)
                return 2  # Claude Code gives the text to the worker, which goes on
    except Exception as e:  # noqa: BLE001 - a hook that fails must not stop or end anybody's work
        print(f"worker hook: {e}", file=sys.stderr)
        return 1  # shown, and blocks nothing
    return 0


if __name__ == "__main__":
    sys.exit(main())
