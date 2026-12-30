# Generated from `tl-product-ideas` (.factory/roles_lib.py), do not edit here.
"""What a session that the factory starts may do without asking. Nobody is there to answer, so anything else is refused.

An agent that such a session starts shares its list. What one role may not do inside it, the guard hook refuses: who it may
start, the commands of the roles that only coordinate, and the files of the planning roles.
"""
import json
import os
import sys

# The servers of .mcp.json, which a session would otherwise ask about (kits/*/kit.yaml)
MCP_SERVERS = ("playwright",)

ALLOW = (
    "Read", "Grep", "Glob", "Edit", "Write", "NotebookEdit", "Skill", "Agent", "SendMessage", "TaskStop",
    *(f"Bash({python} {what} *)" for python in ("python", "python3")
      for what in (".factory/factory.py", "-m unittest", "-m pytest")),
    *(f"Bash({python} {folder}/*)" for python in ("python", "python3")
      for folder in ("scripts", ".github/scripts", ".agents/skills")),
    "Bash(node scripts/*)", "Bash(pwsh scripts/*)",
    "Bash(dotnet *)", "Bash(npm *)", "Bash(npx *)", "Bash(pnpm *)", "Bash(docker compose *)",
    # what the infrastructure repositories check with. `tofu test` creates what a test does not mock: work_lib.environment()
    # keeps the cloud's credentials from it
    "Bash(tofu fmt *)",
    *(f"Bash(tofu {where}init -backend=false{rest})" for where in ("", "-chdir=* ")  # nothing after it turns it on again
      for rest in ("", " -input=false", " -no-color", " -input=false -no-color")),
    *(f"Bash(tofu {where}{check}{rest})" for where in ("", "-chdir=* ") for check in ("validate", "test")
      for rest in ("", " *")),
    "Bash(actionlint)", "Bash(actionlint *)", "Bash(shellcheck *)", "Bash(conftest verify *)", "Bash(ruff *)",
    "Bash(git *)", "Bash(gh pr view *)", "Bash(gh pr list *)", "Bash(gh pr checks *)", "Bash(gh pr diff *)",
    "Bash(gh issue view *)", "Bash(gh issue list *)", "Bash(gh run view *)", "Bash(gh run list *)", "Bash(gh run watch *)",
    "Bash(cd *)", "Bash(pwd)", "Bash(ls *)", "Bash(cat *)", "Bash(head *)", "Bash(tail *)", "Bash(wc *)", "Bash(grep *)",
    "Bash(echo *)", "Bash(mkdir *)",
    *(f"mcp__{server}" for server in MCP_SERVERS),
)


# A `*` in the middle of an allowed command also matches other subcommands. A refusal goes before what is allowed.
DENY = tuple(f"Bash(tofu {where}{what}{rest})" for where in ("", "-chdir=* ")
             for what in ("apply", "destroy", "import", "state", "taint", "untaint", "force-unlock", "refresh", "plan",
                          "workspace", "output", "show", "console", "login", "logout") for rest in ("", " *")) + (
    "mcp__playwright__browser_run_code_unsafe",)  # it runs code on this computer, and a page under test could ask for it

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "worker_hook.py")
# A lane agent waits in the foreground for its workers: a command that an agent leaves in the background
# is not waited for in an unattended session.
WAIT_MS = 4 * 60 * 60 * 1000


def settings():
    """The settings of every session that the factory starts: no repository needs them in its own files."""
    def hook(action, timeout):
        return [{"type": "command", "command": f'"{sys.executable}" "{HOOK}" {action}', "timeout": timeout}]
    end = [{"hooks": hook("end", 1900)}]
    return {"enabledMcpjsonServers": list(MCP_SERVERS), "env": {"BASH_MAX_TIMEOUT_MS": str(WAIT_MS)},
            "permissions": {"deny": list(DENY)},
            "hooks": {"PostToolUse": [{"matcher": "Edit|Write", "hooks": hook("format", 150)}],
                      "Stop": end, "SubagentStop": end}}


def session_args(role):
    """The arguments of `claude` for an unattended session with `role`. The list is one argument, so that a prompt after it
    is not read as part of it."""
    return ["--agent", role, "--permission-mode", "dontAsk", "--allowedTools", ",".join(ALLOW),
            "--settings", json.dumps(settings())]
