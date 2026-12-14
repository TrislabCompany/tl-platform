#!/usr/bin/env python3
"""Switch Claude Code's telemetry export to the local stack on or off.

Writes the `env` block of the user's settings.json (in CLAUDE_CONFIG_DIR, or ~/.claude); every other
setting is kept. Prompts and answers stay off. Tool details are on, for the names of skills and agents;
the local collector deletes the commands, inputs, paths and error text that come with them, so start it
with this checkout's configuration first. Sessions started afterwards send; a running session does not
change.

Also schedules `usage.py --publish` of this checkout every half hour for the current user (a Windows
scheduled task, or a crontab line), which gives the dashboard its numbers by repository worked in;
--off removes it, unless the export is still on in another ~/.claude or ~/.claude-* folder.

    python observability/claude-code/setup.py [--lane <name>] [--stage <n>]
    python observability/claude-code/setup.py --off

Standard library only. Exit code 1 when the settings file cannot be read as JSON, or the job cannot be
scheduled or removed.
"""

import argparse
import json
import os
import pathlib
import platform
import re
import shlex
import subprocess
import sys

EXPORT = {
    "CLAUDE_CODE_ENABLE_TELEMETRY": "1",
    "OTEL_METRICS_EXPORTER": "otlp",
    "OTEL_LOGS_EXPORTER": "otlp",
    "OTEL_EXPORTER_OTLP_PROTOCOL": "grpc",
    "OTEL_EXPORTER_OTLP_ENDPOINT": "http://127.0.0.1:14317",
    # Prometheus takes running totals, not differences.
    "OTEL_EXPORTER_OTLP_METRICS_TEMPORALITY_PREFERENCE": "cumulative",
    "OTEL_METRICS_INCLUDE_ACCOUNT_UUID": "false",
    # The repository of the session's folder, from its origin remote, on metrics and events: a
    # worktree counts under its repository. The branch is not sent; usage.py reads it from the logs.
    "OTEL_METRICS_INCLUDE_REPOSITORY": "true",
    "OTEL_LOG_USER_PROMPTS": "0",
    "OTEL_LOG_ASSISTANT_RESPONSES": "0",
    # Real skill, agent and MCP tool names; the collector drops the rest (otel-collector.yaml).
    "OTEL_LOG_TOOL_DETAILS": "1",
}
LABELS = "OTEL_RESOURCE_ATTRIBUTES"
TASK = "tl-observability usage"  # the scheduled task's name, and the mark of the crontab line
USAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "usage.py")
MINUTES = 30


def label(value: str) -> str:
    """A value that OTEL_RESOURCE_ATTRIBUTES accepts: no spaces, commas or equals signs."""
    if not re.fullmatch(r"[A-Za-z0-9._-]+", value):
        raise argparse.ArgumentTypeError(f"'{value}': use letters, digits, '.', '_' and '-' only")
    return value


def apply(settings: dict, lane: str | None, stage: str = "0", host: str = "local") -> dict:
    """The settings with the export on (a lane given) or off (lane None)."""
    env = {k: v for k, v in settings.get("env", {}).items() if k not in EXPORT and k != LABELS}
    if lane is not None:
        env.update(EXPORT)
        env[LABELS] = f"host={host},lane={lane},stage={stage}"
    result = {k: v for k, v in settings.items() if k != "env"}
    if env:
        result["env"] = env
    return result


def exports_elsewhere(folder: str, home: pathlib.Path) -> bool:
    """Whether another config folder in the home folder still has the export on."""
    for other in (home / ".claude", *home.glob(".claude-*")):
        if os.path.normcase(os.path.abspath(other)) == os.path.normcase(os.path.abspath(folder)):
            continue
        try:
            with open(other / "settings.json", encoding="utf-8-sig") as f:
                if json.load(f).get("env", {}).get("CLAUDE_CODE_ENABLE_TELEMETRY") == "1":
                    return True
        except (OSError, ValueError, AttributeError):
            pass
    return False


def literal(value: str) -> str:
    """A PowerShell string that takes every character as it is. PowerShell ends one at a curly single
    quote too, and takes each of them doubled."""
    return "'" + re.sub("(['\u2018\u2019\u201a\u201b])", r"\1\1", value) + "'"


def windows_task(on: bool, python: str, script: str) -> str:
    """The PowerShell that adds or removes the scheduled task of the current user."""
    if not on:
        return (f"if (Get-ScheduledTask -TaskName {literal(TASK)} -ErrorAction SilentlyContinue) "
                f"{{ Unregister-ScheduledTask -TaskName {literal(TASK)} -Confirm:$false }}")
    argument = f'"{script}" --publish'
    return "; ".join((
        "$ErrorActionPreference = 'Stop'",
        f"$action = New-ScheduledTaskAction -Execute {literal(python)} -Argument {literal(argument)}",
        "$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) "
        f"-RepetitionInterval (New-TimeSpan -Minutes {MINUTES})",
        # The defaults would stop it on a laptop that runs on its battery.
        "$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries "
        "-StartWhenAvailable",
        f"Register-ScheduledTask -TaskName {literal(TASK)} -Action $action -Trigger $trigger "
        "-Settings $settings -Force | Out-Null"))


def crontab(current: str, on: bool, python: str, script: str) -> str:
    """The user's crontab with our line added or removed; every other line is kept."""
    lines = [line for line in current.splitlines() if not line.endswith(f"# {TASK}")]
    if on:
        command = f"{shlex.quote(python)} {shlex.quote(script)} --publish".replace("%", "\\%")
        lines.append(f"*/{MINUTES} * * * * {command} >/dev/null 2>&1 # {TASK}")
    return "".join(line + "\n" for line in lines)


def schedule(on: bool, system: str, python: str = sys.executable, run=subprocess.run) -> str:
    """Add or remove the job. Returns what went wrong, or "" when it is done."""
    try:
        if system == "Windows":
            windowless = os.path.join(os.path.dirname(python), "pythonw.exe")  # no window every half hour
            python = windowless if os.path.exists(windowless) else python
            r = run(["powershell", "-NoProfile", "-NonInteractive", "-Command", windows_task(on, python, USAGE)],
                    capture_output=True, text=True, errors="replace")
        else:
            r = run(["crontab", "-l"], capture_output=True, text=True, errors="replace")
            # Writing over a crontab that could not be read would lose it.
            if r.returncode and "no crontab" not in r.stderr:
                return r.stderr.strip() or "crontab -l failed"
            current = "" if r.returncode else r.stdout
            changed = crontab(current, on, python, USAGE)
            if changed == current:
                return ""
            r = run(["crontab", "-"], input=changed, capture_output=True, text=True, errors="replace")
    except OSError as e:
        return str(e)
    return "" if r.returncode == 0 else r.stderr.strip() or f"exit code {r.returncode}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Switch Claude Code telemetry on or off.")
    parser.add_argument("--off", action="store_true")
    parser.add_argument("--lane", type=label, default="main")
    parser.add_argument("--stage", type=label, default="0")
    args = parser.parse_args()

    folder = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    path = os.path.join(folder, "settings.json")
    settings = {}
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8-sig") as f:
                settings = json.load(f)
        except ValueError as e:
            print(f"setup: {path} is not valid JSON, nothing changed: {e}", file=sys.stderr)
            return 1
    host = label(platform.system().lower() or "local")
    result = apply(settings, None if args.off else args.lane, args.stage, host)
    os.makedirs(folder, exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as f:
        json.dump(result, f, indent=2)
        f.write("\n")
    os.replace(path + ".tmp", path)
    state = "off" if args.off else f"on (lane {args.lane}, stage {args.stage})"
    print(f"Claude Code telemetry {state}: {path}. Start a new session for it to apply.")
    if args.off and exports_elsewhere(folder, pathlib.Path.home()):
        print(f"Job '{TASK}' stays: the export is still on in another config folder.")
        return 0
    problem = schedule(not args.off, platform.system())
    if problem:
        print(f"setup: the job that publishes usage by repository was not changed: {problem}", file=sys.stderr)
        return 1
    print(f"Job '{TASK}' {'removed' if args.off else f'runs {USAGE} --publish every {MINUTES} minutes'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
