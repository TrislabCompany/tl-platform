#!/usr/bin/env python3
"""Switch Claude Code's telemetry export to the local stack on or off.

Writes the `env` block of the user's settings.json (in CLAUDE_CONFIG_DIR, or ~/.claude); every other
setting is kept. Prompts, answers and tool details stay off. Sessions started afterwards send; a
running session does not change.

    python observability/claude-code/setup.py [--lane <name>] [--stage <n>]
    python observability/claude-code/setup.py --off

Standard library only. Exit code 1 when the settings file cannot be read as JSON.
"""

import argparse
import json
import os
import platform
import re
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
    "OTEL_LOG_TOOL_DETAILS": "0",
}
LABELS = "OTEL_RESOURCE_ATTRIBUTES"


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
    return 0


if __name__ == "__main__":
    sys.exit(main())
