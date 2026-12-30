# Generated from `tl-product-ideas` (.factory/rollback_lib.py), do not edit here.
"""`factory rollback <repository>`: the way back of docs/v3/cutover.md (G41).

An adoption adds rulesets whose names start with `factory-` (the required `verify-gate` and `merge-gate`, code-owner review,
the merge queue). This removes them, and turns off the auto-merge of the open pull requests, so that a pull request
there merges without the v3 checks. It leaves every other ruleset alone, also the ones of `tl-cloud-infrastructure`:
a product repository's merge rules are switched off there (C3.12). A person runs it; the guard hook refuses an agent.
"""
import github_lib as G

PREFIX = "factory-"


def rollback(repo, conf, gh, dry_run):
    """(lines, failed)."""
    if repo in conf["person_merges"]:
        return [f"{repo}: a person merges here and its rules are in tl-cloud-infrastructure; nothing to remove"], False
    out, failed = [], False
    try:
        mine = [(i, n) for i, n in gh.rulesets(repo) if n.startswith(PREFIX)]
    except G.GitHubError as e:
        return [f"{repo}: the rulesets cannot be read: {e}"], True
    if not mine:
        out.append(f"{repo}: no ruleset of the factory (named {PREFIX}...)")
    for i, name in mine:
        if dry_run:
            out.append(f"{repo}: would remove the ruleset {name}")
            continue
        try:
            gh.delete_ruleset(repo, i)
            out.append(f"{repo}: removed the ruleset {name}")
        except G.GitHubError as e:
            failed = True
            out.append(f"{repo}: FAILED to remove {name}: {e}")
    try:
        for p in gh.open_pulls(repo):
            if p["auto"] and not dry_run:
                gh.auto_merge_off(p["id"])
                out.append(f"{repo}#{p['number']}: auto-merge is off")
            elif p["auto"]:
                out.append(f"{repo}#{p['number']}: would turn off auto-merge")
    except G.GitHubError as e:
        failed = True
        out.append(f"{repo}: the pull requests cannot be changed: {e}")
    return out, failed
