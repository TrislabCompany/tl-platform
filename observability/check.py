#!/usr/bin/env python3
"""Check that every part of the local telemetry stack answers. It only reads.

    python observability/check.py [--wait <seconds>]
    python observability/check.py --privacy
    python observability/check.py --compose

--privacy sends the collector two made-up events with a marker in every field it must delete, reads them
back from Loki and fails when a marker was stored or a name that must stay is missing. The second is an
MCP call: its server and tool names must stay, the rest of its tool_parameters must not. The events
stay in Loki under the service "privacy-canary", which no dashboard reads.

--compose parses docker-compose.yml with `docker compose config -q`, so a broken file (a duplicate key, an
undefined volume) fails here and not at the next `docker compose up`.

Standard library only. Exit code 1 when a part does not answer in time or the privacy check fails.
"""

import argparse
import json
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

PARTS = {
    "collector": "http://127.0.0.1:13133/",
    "prometheus": "http://127.0.0.1:19090/-/ready",
    "loki": "http://127.0.0.1:13100/ready",
    "tempo": "http://127.0.0.1:13200/ready",
    "grafana": "http://127.0.0.1:13000/api/health",
}

OTLP = "http://127.0.0.1:14318"
LOKI = "http://127.0.0.1:13100"
# What otel-collector.yaml deletes from a record, and from the resource it comes with.
DROPPED = (
    "user.email", "user.id", "user.account_uuid", "user.account_id", "organization.id",
    "prompt", "prompt_text", "response", "tool_input", "tool_parameters",
    "vcs.owner.name", "vcs.repository.url.full", "workspace.host_paths",
    "error", "bash_command", "full_command", "file_path", "diff", "git_commit_id", "git_branch",
    "vcs.ref.head.name", "vcs.ref.head.revision", "vcs.ref.head.type", "hook_definitions",
)
DROPPED_FROM_RESOURCE = (
    "user.email", "user.id", "user.account_uuid", "user.account_id", "organization.id",
    "vcs.owner.name", "vcs.repository.url.full", "workspace.host_paths",
    "vcs.ref.head.name", "vcs.ref.head.revision", "vcs.ref.head.type",
)
# What the collector copies out of an MCP call's tool_parameters before it deletes them.
KEPT_FROM_PARAMETERS = ("mcp_server_name", "mcp_tool_name")
KEPT = ("skill.name", "agent.name", "agent_type", "invocation_trigger", "error_type", "tool_name",
        *KEPT_FROM_PARAMETERS)


def attributes(values: dict) -> list:
    return [{"key": key, "value": {"stringValue": value}} for key, value in values.items()]


def canary(run: str, now: int) -> dict:
    """The OTLP log request of one privacy check."""
    resource = {"service.name": "privacy-canary"}
    resource.update({key: f"leak-{run}-resource-{key}" for key in DROPPED_FROM_RESOURCE})
    record = {key: f"leak-{run}-record-{key}" for key in DROPPED}
    record.update({key: f"kept-{run}-{key}" for key in KEPT if key not in KEPT_FROM_PARAMETERS})
    record["canary_run"] = run
    parameters = {key: f"kept-{run}-{key}" for key in KEPT_FROM_PARAMETERS}
    parameters.update({key: f"leak-{run}-inside-{key}" for key in ("full_command", "arguments")})
    mcp_call = {"tool_name": "mcp_tool", "tool_parameters": json.dumps(parameters), "canary_run": run}
    return {"resourceLogs": [{"resource": {"attributes": attributes(resource)}, "scopeLogs": [{"logRecords": [
        {"timeUnixNano": str(now + i), "body": {"stringValue": "privacy canary"}, "attributes": attributes(values)}
        for i, values in enumerate((record, mcp_call))]}]}]}


def verdict(run: str, streams: list) -> list:
    """What is wrong with the stored event, as lines to print; nothing when it is as it should be."""
    stored = json.dumps(streams)
    problems = [f"stored, must be deleted: {where} {key}"
                for where, keys in (("record", DROPPED), ("resource", DROPPED_FROM_RESOURCE))
                for key in keys if f"leak-{run}-{where}-{key}\"" in stored]
    if f"leak-{run}-inside-" in stored:
        problems.append("stored, must be deleted: the content of tool_parameters")
    return problems + [f"missing, must be kept: {key}" for key in KEPT if f"kept-{run}-{key}\"" not in stored]


def stored_event(run: str, start: int) -> list:
    query = urllib.parse.urlencode({"query": f'{{service_name="privacy-canary"}} | canary_run="{run}"',
                                    "start": start, "limit": 5})
    with urllib.request.urlopen(f"{LOKI}/loki/api/v1/query_range?{query}", timeout=10) as response:
        return json.load(response)["data"]["result"]


def privacy(wait: int = 30) -> int:
    run, now = uuid.uuid4().hex[:12], time.time_ns()
    request = urllib.request.Request(f"{OTLP}/v1/logs", json.dumps(canary(run, now)).encode(),
                                     {"Content-Type": "application/json"})
    deadline = time.monotonic() + wait
    try:
        urllib.request.urlopen(request, timeout=10).close()
        streams = stored_event(run, now - 60 * 10**9)
        while not streams and time.monotonic() < deadline:
            time.sleep(2)
            streams = stored_event(run, now - 60 * 10**9)
    except OSError as e:
        print(f"privacy: the stack did not answer: {e}")
        return 1
    if not streams:
        print(f"privacy: the test event did not reach Loki in {wait} seconds")
        return 1
    problems = verdict(run, streams)
    print("\n".join(problems) or f"privacy ok: {len(DROPPED)} fields deleted, {len(KEPT)} names kept")
    return 1 if problems else 0


def answers(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=3) as response:
            return response.status == 200
    except OSError:
        return False


def compose() -> int:
    """Parse docker-compose.yml the way `docker compose up` does."""
    folder = Path(__file__).resolve().parent
    try:
        run = subprocess.run(["docker", "compose", "config", "-q"], cwd=folder, capture_output=True, text=True)
    except OSError as error:
        print(f"  FAIL  compose file: docker did not start ({error})")
        return 1
    if run.returncode:
        print(f"  FAIL  compose file: {run.stderr.strip()}")
        return 1
    print("  ok    compose file parses")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Check the local telemetry stack.")
    parser.add_argument("--wait", type=int, default=0)
    parser.add_argument("--privacy", action="store_true")
    parser.add_argument("--compose", action="store_true")
    args = parser.parse_args()
    if args.compose:
        return compose()
    if args.privacy:
        return privacy()
    deadline = time.monotonic() + args.wait
    waiting = dict(PARTS)
    while True:
        waiting = {name: url for name, url in waiting.items() if not answers(url)}
        if not waiting or time.monotonic() >= deadline:
            break
        time.sleep(3)
    for name in PARTS:
        print(f"  {'DOWN' if name in waiting else 'ok  '}  {name}")
    return 1 if waiting else 0


if __name__ == "__main__":
    sys.exit(main())
