# Generated from `tl-product-ideas` (.factory/inbox_lib.py), do not edit here.
"""What waits for a person, and the kill switch (docs/v3/running-the-factory.md, sections 3 and 4)."""
import gates_lib
import github_lib as G

KINDS = ("spec-approval", "uat", "blocked", "question", "infra-approval", "gate-approval")


def repos(conf):
    return list(dict.fromkeys(w["repo"] for w in conf["waves"]))


def waits(repo, pull, conf, touched=()):
    """Why a pull request waits for a person, as (kind, reason), or None. `touched`: its files that a person owns, which
    only the headquarters lists, because GitHub requires no review in a private repository."""
    if pull["draft"]:
        return None  # a builder still works on it
    if repo in conf["person_merges"]:
        return "infra-approval", "a person merges and applies every change here"
    if pull["owner_review"]:  # reviewDecision stays empty when only a code owner must approve (C3.4)
        return "gate-approval", "GitHub requires a person's approval"
    if touched:
        return "gate-approval", f"it touches {touched[0]}" + (f" and {len(touched) - 1} more" if len(touched) > 1 else "")
    if not pull["bot"] or pull["author"] not in conf["auto_merge_authors"]:
        return "other", f"opened by {pull['author']}, not by the factory"
    return None


def owned_paths(conf, gh):
    """The entries of the headquarters' gates.yaml, read from main; [] where it has none yet."""
    text = gh.file(conf["headquarters"], ".factory/gates.yaml")
    return gates_lib.load(text)[1] if text else []


def inbox(conf, gh):
    """(lines, failed): everything that waits for a person, by what it waits for, the oldest first."""
    rows, errors = [], []
    try:
        for i in gh.needs_human():
            kind = "urgent" if "urgent" in i["labels"] else next((k for k in KINDS if k in i["labels"]), "other")
            rows.append((kind, i["created"], f"{i['repo']}#{i['number']}", i["title"], i["url"], ""))
    except G.GitHubError as e:
        errors.append(f"the needs-human issues cannot be read: {e}")
    for repo in repos(conf):
        try:
            entries = owned_paths(conf, gh) if repo == conf["headquarters"] else []
            for p in gh.open_pulls(repo):
                files = gh.pull_files(repo, p["number"]) if entries and not p["draft"] else []
                why = waits(repo, p, conf, [f for f, _ in gates_lib.owned(entries, files)])
                if why:
                    rows.append((why[0], p["created"], f"{repo}#{p['number']}", p["title"], p["url"], f"  ({why[1]})"))
        except G.GitHubError as e:
            errors.append(f"the pull requests of {repo} cannot be read: {e}")
    out = [f"inbox: {len(rows)} for a person" + (", and not everything could be read" if errors else "")]
    for kind in ("urgent", *KINDS, "other"):  # the most blocking first
        mine = sorted(r for r in rows if r[0] == kind)
        if mine:
            out.append(f" {kind}: {len(mine)}")
            out += [f"  {created[:10]}  {name}  {title}{why}  {url}" for _, created, name, title, url, why in mine]
    return out + [f" unknown: {e}" for e in errors], bool(errors)


def stop_all(conf, gh):
    """The kill switch: (lines, failed). Everything is tried, also when a part of it fails."""
    out, failed = [], []

    def attempt(good, bad, action, *args):
        try:
            answer = action(*args)
            if good:
                out.append(good)
            return answer
        except G.GitHubError as e:
            failed.append(bad)
            out.append(f"FAILED to {bad}: {e}")
            return None

    private = conf["headquarters"]  # on the free plan a private repository cannot read the organisation's variables
    attempt("FACTORY_AUTO_MERGE is off: merge-gate stops what an app queues in every public repository",
            "set FACTORY_AUTO_MERGE of the organisation to off", gh.set_variable, "FACTORY_AUTO_MERGE", "off")
    attempt(f"FACTORY_AUTO_MERGE of {private} is off: nothing merges by itself there",
            f"set FACTORY_AUTO_MERGE of {private} to off", gh.set_variable, "FACTORY_AUTO_MERGE", "off", private)
    if failed:
        out.append("  An owner of the organisation sets it on GitHub, in the settings of the organisation or the repository: "
                   "Secrets and variables > Actions > Variables")
    every = attempt(None, "list the repositories of the organisation", gh.org_repos) or []
    for repo in list(dict.fromkeys(repos(conf) + every)):  # the waves, and also a repository that is in none of them
        for p in attempt(None, f"read the pull requests of {repo}", gh.open_pulls, repo) or []:
            if p["auto"]:
                name = f"{repo}#{p['number']}"
                attempt(f"{name}: auto-merge is off", f"turn off the auto-merge of {name}", gh.auto_merge_off, p["id"])
    return out + ["Builders go on, and their pull requests wait for a person. `stop` without --all stops new work."], bool(failed)
