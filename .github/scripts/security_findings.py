#!/usr/bin/env python3
"""Fails on a serious finding in CodeQL's results that nobody accepted (security-scan.yml).

  security_findings.py <folder with *.sarif>

Serious is a security severity of 7.0 or higher, which GitHub calls high and critical. Every finding goes to the job
summary. A finding is accepted in .security-accepted at the root of the calling repository: the rule, a space and the
file, with a line above it as in .audit-accepted:

  # reason: <why it is safe>; expires: YYYY-MM-DD
  cs/sql-injection src/Reports/Export.cs

An entry without a reason or a date, or past its date, fails too. The file is a gate file: a person approves it."""
import datetime as dt
import json
import os
import pathlib
import re
import sys

SERIOUS = 7.0
REASON = re.compile(r"^#\s*reason:\s*(\S.*?);\s*expires:\s*(\d{4}-\d{2}-\d{2})\s*$")


def findings(sarif):
    """[(severity, rule, file, line, message)] of one SARIF document."""
    out = []
    for run in sarif.get("runs", []):
        tool = run["tool"]
        rules = {r["id"]: r for part in [tool["driver"], *tool.get("extensions", [])] for r in part.get("rules", [])}
        for r in run.get("results", []):
            rule = r.get("ruleId") or r.get("rule", {}).get("id", "unknown")
            where = (r.get("locations") or [{}])[0].get("physicalLocation", {})
            out.append((float(rules.get(rule, {}).get("properties", {}).get("security-severity", 0)), rule,
                        where.get("artifactLocation", {}).get("uri", ""), where.get("region", {}).get("startLine", 0),
                        " ".join(r["message"].get("text", "").split())[:200]))
    return sorted(out, reverse=True)


def accepted(text, today):
    """({(rule, file)}, problems)."""
    out, problems, reason = set(), [], None
    for n, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            reason = None
        elif line.startswith("#"):
            reason = REASON.match(line)
        else:
            rule, _, file = line.partition(" ")
            try:
                expires = dt.date.fromisoformat(reason.group(2)) if reason else None
            except ValueError:
                expires = None
            if not file.strip() or not expires:
                problems.append(f".security-accepted:{n}: write '<rule> <file>' under '# reason: <text>; expires: YYYY-MM-DD'")
            elif expires < today:
                problems.append(f".security-accepted:{n}: {line} expired on {expires}")
            else:
                out.add((rule, file.strip()))
            reason = None
    return out, problems


def main(folder):
    path = pathlib.Path(".security-accepted")
    ok, problems = accepted(path.read_text(encoding="utf-8") if path.is_file() else "", dt.date.today())
    files = sorted(pathlib.Path(folder).rglob("*.sarif"))
    if not files:
        problems.append(f"no CodeQL result in {folder}, so nothing was analysed")
    rows = []
    for f in files:
        for severity, rule, file, line, message in findings(json.loads(f.read_text(encoding="utf-8"))):
            serious, fine = severity >= SERIOUS, (rule, file) in ok
            rows.append(f"| {severity or '-'} | `{rule}` | {file}:{line} | {'accepted' if fine else 'fails' if serious else 'noted'} |")
            if serious and not fine:
                problems.append(f"{file}:{line}: {rule} ({severity}): {message}")
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
        f.write("### Static analysis\n\n" + ("| Severity | Rule | Where | |\n| --- | --- | --- | --- |\n" + "\n".join(rows)
                                             if rows else "No findings.") + "\n")
    for p in problems:
        print(f"::error::{p}")
    print(f"{len(files)} analyses, {len(rows)} findings, {len(problems)} problems")
    return int(bool(problems))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
