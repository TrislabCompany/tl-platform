# Generated from `tl-product-ideas` (.factory/budget_lib.py), do not edit here.
"""What Claude Code used today, from its local session transcripts (docs/v3/running-the-factory.md, section 3).

Only the profile in CLAUDE_CONFIG_DIR is read. Without that variable nothing is: another profile on this computer can
belong to another account, so it is never guessed. Only times, counts and folders are used, and the message of a limit;
never the text of a conversation.
"""
import datetime as dt
import glob
import json
import os
import re

TOKENS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
DAYS = 7  # the limit of the week can have been hit this long ago
RESETS = re.compile(r"resets (?:at )?(?:(?P<month>[A-Z][a-z]{2}) (?P<day>\d{1,2}),? (?:at )?)?"
                    r"(?P<hour>\d{1,2})(?::(?P<minute>\d\d))? ?(?P<half>am|pm)", re.I)
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


def profile():
    return os.environ.get("CLAUDE_CONFIG_DIR") or None


def reset_time(text, hit):
    """When the window opens again, from the message of the limit, in this computer's time; None when it does not say."""
    m = RESETS.search(text)
    if not m or not 1 <= int(m["hour"]) <= 12:
        return None
    hit = hit.astimezone()
    hour = int(m["hour"]) % 12 + (12 if m["half"].lower() == "pm" else 0)
    try:
        at = hit.replace(hour=hour, minute=int(m["minute"] or 0), second=0, microsecond=0)
        if not m["month"]:
            return at if at > hit else at + dt.timedelta(days=1)
        at = at.replace(month=MONTHS.index(m["month"].lower()) + 1, day=int(m["day"]))
        return at if at > hit - dt.timedelta(days=1) else at.replace(year=at.year + 1)
    except ValueError:
        return None


def _text(message):
    content = message.get("content")
    if isinstance(content, str):
        return content
    return " ".join(c.get("text") or "" for c in content or [] if isinstance(c, dict))


def _answers(projects, since):
    """(time, the line as a dict) of every answer in the transcripts changed since then."""
    for path in glob.glob(os.path.join(glob.escape(projects), "**", "*.jsonl"), recursive=True):
        try:
            if os.path.getmtime(path) < since.timestamp():
                continue
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    if '"assistant"' not in line:
                        continue
                    try:
                        d = json.loads(line)
                        if d["type"] == "assistant":
                            yield dt.datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00")), d
                    except (ValueError, KeyError, TypeError, AttributeError):
                        continue
        except OSError:
            continue


def today(folder=None, now=None):
    """{"tokens", "hits": [{"time", "until", "cwd"}], "limited": the hit that still holds, or None}; None when the
    transcripts cannot be read. Today is the day of this computer. Tokens are of every kind, as in `metrics`."""
    folder, now = folder or profile(), (now or dt.datetime.now(dt.timezone.utc)).astimezone()
    projects = os.path.join(folder, "projects") if folder else None
    if not projects or not os.path.isdir(projects):
        return None
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    used, hits, last, unread = {}, [], None, 0
    for time, d in _answers(projects, midnight - dt.timedelta(days=DAYS)):
        try:
            message = d["message"]
            if d.get("isApiErrorMessage"):  # written by Claude Code itself, not an answer
                if d.get("error") == "rate_limit":
                    hits.append({"time": time, "until": reset_time(_text(message), time), "cwd": d.get("cwd") or ""})
                continue
            count = sum(message["usage"].get(k) or 0 for k in TOKENS)
            last = max(last or time, time)
            if time >= midnight:  # one answer is on several lines; the last one has the whole count
                used[message["id"]] = count
        except (KeyError, TypeError, AttributeError):
            unread += time >= midnight
    if unread and not used:
        return None  # there were answers today, and no count in them: the format has changed
    # an answer after the limit shows that the window is open again
    holds = [h for h in hits if h["until"] and h["until"] > now and not (last and last > h["time"])]
    return {"tokens": sum(used.values()),
            "hits": sorted((h for h in hits if h["time"] >= midnight), key=lambda h: h["time"]),
            "limited": max(holds, key=lambda h: h["until"]) if holds else None}
