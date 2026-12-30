# Generated from `tl-product-ideas` (.factory/context_lib.py), do not edit here.
"""What the agents of a task read before they work (docs/v3/software-factory/context.md): the rules, decisions and pages
of its repository for its paths, as they are on origin/main. Worker, reviewer and verifier then judge by the same rules.
"""
import yaml

import plan_lib as P
from waves_lib import git

PAGES = (("AGENTS.md", "the role, boundaries and commands"), ("docs/architecture.md", "the architecture"),
         ("docs/constraints.md", "security, privacy, cost, budgets and supported versions"),
         ("docs/decisions-digest.md", "the decisions that bind"), ("docs/product/README.md", "what the product does"))
RULES = ".claude/rules"


def _rule_paths(text):
    """The `paths:` of a rule file; an empty list means that it holds everywhere."""
    if not text.startswith("---"):
        return []
    try:
        found = yaml.safe_load(text.split("\n---", 1)[0][3:]) or {}
    except yaml.YAMLError:
        return []  # read it rather than leave a rule out
    paths = found.get("paths") or []
    return [paths] if isinstance(paths, str) else [str(p) for p in paths]


def pack(clone, ref, paths):
    """(files to read, parts of the pack that the repository does not have)."""
    there = set(git(clone, "ls-tree", "-r", "--name-only", ref).splitlines())
    files = [(path, why) for path, why in PAGES if path in there]
    missing = [path for path, _ in PAGES if path not in there]
    for path in sorted(p for p in there if p.startswith(RULES + "/") and p.endswith(".md")):
        mine = _rule_paths(git(clone, "show", f"{ref}:{path}"))
        if not mine or any(P.overlap(a, b) for a in mine for b in paths):
            files.append((path, "a rule for " + (", ".join(paths) if mine else "every file")))
    return files, missing


def lines(clone, ref, task, decisions):
    """The list that TASK.md holds, and the parts that are missing."""
    files, missing = pack(clone, ref, task["paths"])
    out = [f"  - `{path}`: {why}" for path, why in files]
    if decisions:
        out.append(f"  - the task rests on {', '.join(decisions)}: their rules are in the decisions digest")
    return out, missing
