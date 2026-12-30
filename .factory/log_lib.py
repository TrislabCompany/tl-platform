# Generated from `tl-product-ideas` (.factory/log_lib.py), do not edit here.
"""The factory log: a local file in the headquarters clone, which git never sees (docs/v3/running-the-factory.md,
section 3). Every repository on this computer uses the same one.

Each line is also sent to the local telemetry stack, when `telemetry` in factory.yaml names its collector, so that the
Grafana board shows it. The file is the record: a stack that is down loses nothing but the picture.

Without a headquarters clone there is no event to read, and writing one is an error.
"""
import datetime as dt
import http.client
import json
import os
import re
import socket
import threading
import urllib.request

EVENTS = ("start", "end", "failure", "refused", "verdict", "release", "stop", "uat-rejected", "breaker", "escape",
          "rate-limit")
FIELDS = ("repository", "step", "event", "cause", "tokens")
MORE = ("wave", "lane", "computer", "profile")  # a line that was written before them has none
SEND_SECONDS = 1


def now():
    return dt.datetime.now(dt.timezone.utc)


def computer():
    """This computer's name: FACTORY_COMPUTER, else the host name. Not in factory.yaml, which every computer shares."""
    return os.environ.get("FACTORY_COMPUTER") or socket.gethostname()


def profile():
    """The name of the Claude profile in use, never its folder: a path holds a person's name."""
    return os.path.basename(os.path.normpath(os.environ.get("CLAUDE_CONFIG_DIR") or "default")).lstrip(".")


def place(step):
    """(wave, lane) of a task of the central plan, such as ("3", "3.3"); (None, None) for anything else."""
    found = re.fullmatch(r"(\d+)\.(\d+)\.\d+\.\d+(-.+)?", step or "")
    return (found[1], f"{found[1]}.{found[2]}") if found else (None, None)


def folder(ws, conf, make=False):
    """<headquarters>/.factory/log. It ignores itself, so it never shows up as a change of the clone."""
    clone = os.path.join(ws, conf["headquarters"])
    path = os.path.join(clone, ".factory", "log")
    if make:
        if not os.path.isdir(clone):
            raise OSError(f"there is no clone {clone}, where the factory log is kept")
        if not os.path.exists(os.path.join(path, ".gitignore")):
            os.makedirs(path, exist_ok=True)
            with open(os.path.join(path, ".gitignore"), "w", encoding="utf-8", newline="\n") as f:
                f.write("*\n")
    return path


def write(ws, conf, event, repository, step=None, cause=None, tokens=None, time=None):
    if event not in EVENTS:
        raise ValueError(f"event {event}: use one of {', '.join(EVENTS)}")
    wave, lane = place(step)
    line = {"time": (time or now()).isoformat(timespec="seconds"), "repository": repository, "step": step,
            "event": event, "cause": cause, "tokens": tokens, "wave": wave, "lane": lane,
            "computer": computer(), "profile": profile()}
    with open(os.path.join(folder(ws, conf, make=True), "events.jsonl"), "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")
    if conf.get("telemetry"):
        send(conf["telemetry"], line)


def once(ws, conf, event, repository, step=None, cause=None):
    """Writes the line unless the log has it already. Returns whether it wrote."""
    row = (event, repository, step, cause)
    if any((e["event"], e["repository"], e["step"], e["cause"]) == row for e in read(ws, conf)):
        return False
    write(ws, conf, event, repository, step, cause)
    return True


def otlp(line):
    """One line of the log as the OpenTelemetry collector takes it."""
    attributes = [{"key": k, "value": {"stringValue": str(line[k])}}
                  for k in (*FIELDS, *MORE) if line.get(k) is not None]
    nanos = int(dt.datetime.fromisoformat(line["time"]).timestamp()) * 10 ** 9
    return {"resourceLogs": [{
        "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "factory"}}]},
        "scopeLogs": [{"logRecords": [{"timeUnixNano": str(nanos), "attributes": attributes,
                                       "body": {"stringValue": line["event"]}}]}]}]}


def send(endpoint, line):
    """Best effort, for SEND_SECONDS in all: the file holds the line already. In a thread, because the timeout of a request
    counts each answer by itself, and a collector that answers slowly would hold the command."""
    def post():
        try:
            request = urllib.request.Request(f"{endpoint.rstrip('/')}/v1/logs", json.dumps(otlp(line)).encode("utf-8"),
                                             {"Content-Type": "application/json"})
            with urllib.request.urlopen(request, timeout=SEND_SECONDS):
                pass
        except (OSError, ValueError, http.client.HTTPException):
            pass
    sender = threading.Thread(target=post, daemon=True)
    sender.start()
    sender.join(SEND_SECONDS)


def exists(ws, conf):
    """Whether this computer has a log: no log says nothing, an empty one says that nothing happened."""
    return os.path.exists(os.path.join(folder(ws, conf), "events.jsonl"))


def read(ws, conf):
    """Every event, the oldest first. A damaged line is left out: a half-written one must not stop the factory."""
    out = []
    try:
        with open(os.path.join(folder(ws, conf), "events.jsonl"), encoding="utf-8") as f:
            for line in f:
                try:
                    e = json.loads(line)
                    out.append({**{k: e[k] for k in FIELDS}, **{k: e.get(k) for k in MORE},
                                "time": dt.datetime.fromisoformat(e["time"])})
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
    except FileNotFoundError:
        pass
    return out


def ran_on(events, step):
    """{computer, profile} of the last start of a task that the log knows, else {}."""
    for e in reversed(events):
        if e["event"] == "start" and e["step"] == step and e.get("computer"):
            return {"computer": e["computer"], "profile": e["profile"] or "default"}
    return {}


def lines(events):
    return [f"{e['time'].astimezone():%Y-%m-%d %H:%M}  {e['event']:<12}  {e['repository']}"
            + (f" {e['step']}" if e["step"] else "") + (f": {e['cause']}" if e["cause"] else "") for e in events]
