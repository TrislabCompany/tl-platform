# Generated from `tl-product-ideas` (.factory/gates_lib.py), do not edit here.
"""The paths that a person owns (docs/v3/quality-gates.md section 4, ADR-034).

`gates.yaml` is the one list. `CODEOWNERS` is generated from it, `factory check` fails when they differ, and
`factory gates` says which of a pull request's files are on the list: those wait for a person.
"""
import re

import yaml

KINDS = ("spec", "gate", "business")
LINE = re.compile(r"^(\S+)\s+(@\S+)$")


def load(text):
    """(team, entries) of a gates.yaml. Raises ValueError on a file that cannot be trusted."""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise ValueError(f"gates.yaml is not valid YAML: {e}") from None
    if not isinstance(data, dict) or not isinstance(data.get("team"), str) or not isinstance(data.get("owned"), list):
        raise ValueError("gates.yaml needs `team:` and a list `owned:`")
    seen, entries = set(), []
    for e in data["owned"]:
        path = e.get("path") if isinstance(e, dict) else None
        if not isinstance(path, str) or not path or path.startswith(("/", "!", "#")) or " " in path or ".." in path:
            raise ValueError(f"gates.yaml: a path must be relative, without spaces or '..': {path!r}")
        if e.get("kind") not in KINDS:
            raise ValueError(f"gates.yaml: {path} has kind {e.get('kind')!r}, not one of {', '.join(KINDS)}")
        if not e.get("why"):
            raise ValueError(f"gates.yaml: {path} says no why")
        if path in seen:
            raise ValueError(f"gates.yaml: {path} is listed twice")
        seen.add(path)
        entries.append({"path": path, "kind": e["kind"], "why": e["why"]})
    return data["team"], entries


def pattern(path):
    """The regular expression of a path: a folder (ending in /) holds everything below it, `*` stays within one folder,
    `**` goes across folders, also none."""
    out, i = "", 0
    while i < len(path):
        if path.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif path.startswith("**", i):
            out, i = out + ".*", i + 2
        elif path[i] == "*":
            out, i = out + "[^/]*", i + 1
        else:
            out, i = out + re.escape(path[i]), i + 1
    return re.compile(out + (".*" if path.endswith("/") else "") + r"\Z")


def owned(entries, files):
    """[(file, entry)] for every changed file on the list."""
    patterns = [(pattern(e["path"]), e) for e in entries]
    return [(f, e) for f in files for p, e in patterns if p.match(f.replace("\\", "/"))]


def codeowners(team, entries, org):
    """The text of .github/CODEOWNERS. One line per path, in the order of gates.yaml."""
    head = ("# Generated from .factory/gates.yaml by `factory gates --write`. Never edited by hand: `factory check` fails\n"
            "# when this file and the list differ. A pull request that touches one of these paths waits for the team.\n")
    return head + "".join(f"/{e['path']} @{org}/{team}\n" for e in entries)


def compare(team, entries, text, org):
    """Problems between a CODEOWNERS file and gates.yaml, as lines."""
    owner, want, got, bad = f"@{org}/{team}", {f"/{e['path']}" for e in entries}, {}, []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = LINE.match(line)
        if not m:
            bad.append(f"CODEOWNERS line {n} has more than one owner or none: {line}")
        elif m.group(1) in got:
            bad.append(f"CODEOWNERS line {n}: {m.group(1)} is there twice")
        else:
            got[m.group(1)] = m.group(2)
            if m.group(2) != owner:
                bad.append(f"CODEOWNERS line {n}: {m.group(1)} is owned by {m.group(2)}, not {owner}")
    bad += [f"CODEOWNERS lacks {p}, which gates.yaml owns" for p in sorted(want - got.keys())]
    bad += [f"CODEOWNERS has {p}, which gates.yaml does not list" for p in sorted(got.keys() - want)]
    return bad


def report(entries, files):
    """The lines that say what in a change waits for a person."""
    hits = owned(entries, files)
    return [f"{f}: owned ({e['kind']}): {e['why']}" for f, e in hits]
