# Generated from `tl-product-ideas` (.factory/automerge_lib.py), do not edit here.
"""The private headquarters' own auto-merge (docs/v3/quality-gates.md section 4).

The organisation's free plan has no rulesets, code owners or merge queue in a private repository, so this decides, and
`.github/workflows/auto-merge.yml` runs it from `main`'s copy. It merges a pull request only when nothing speaks against it:
every reason is a line, and one line is enough to leave it for a person.
"""
import os
import shutil
import subprocess
import tempfile

import gates_lib
import github_lib as G

RECORDS_BRANCH = "records-"
VERIFIER_APP = "trislab-verifier[bot]"
CI_OK = G.GREEN
PASSES = {"behind": 0, "ci": [("-", "SUCCESS")], "main_green": True, "touched": [], "person": [], "check": [],
          "statuses": [("verifier", "success", VERIFIER_APP)]}


def reasons(pull, conf, switch, facts):
    """Why a pull request is not merged; [] when it may be. `facts` come from `gather`."""
    why = []
    if (switch or "").strip().lower() != "on":
        why.append("FACTORY_AUTO_MERGE is not on")  # a capital, a space or any other value is off
    if pull["draft"]:
        why.append("it is a draft")
    if pull["author"] not in conf["auto_merge_authors"]:
        why.append(f"opened by {pull['author']}, not by the factory")
    if facts["behind"]:
        why.append(f"it is {facts['behind']} commits behind main")
    if not facts["ci"] or any(a not in CI_OK for _, a in facts["ci"]):
        why.append("CI is not green on its head" + (" (no check has run)" if not facts["ci"] else ""))
    if not facts["main_green"]:
        why.append("main is not green")
    records = "records" in facts  # `factory records` writes these: the plan's check judges them, not a verifier
    # what a person owns is theirs to judge: an owner's approval of this commit stands for the verdict too, because the
    # verifier fails a pull request that changes a gate file
    approved = bool(facts["touched"] or facts["person"]) and bool(facts.get("approved"))
    if records:
        why += facts["records"]
    elif not approved and not _verified(facts["statuses"]):
        why.append(f"no green `verifier` status posted by {VERIFIER_APP}")
    if facts["touched"] and not approved:
        why.append("it touches a path that a person owns, and no owner has approved its last commit: "
                   + ", ".join(facts["touched"][:3]))
    if facts["person"] and not approved:
        why.append("a person decides: " + "; ".join(facts["person"][:3]))
    return why + facts["check"]


def _verified(statuses):
    return any(c == "verifier" and s == "success" and who == VERIFIER_APP for c, s, who in statuses)


def merge_reasons(repo, pull, conf, switch, facts):
    """Why `factory merge` does not hand a pull request to the merge queue; [] when it may. `facts`: ci [(check, answer)],
    main_red [check], statuses, touched [path] or None when the repository has no gates.yaml, window (text or None)."""
    why = []
    if (switch or "").strip().lower() != "on":
        why.append("FACTORY_AUTO_MERGE is not on")
    if repo in conf["person_merges"]:
        why.append(f"a person merges everything in {repo}")
    if repo == conf["headquarters"]:
        why.append(f"{repo} has no merge queue: its auto-merge workflow merges, within about 15 minutes, once the verifier "
                   "passes it, or once an owner approves it on GitHub when it touches what a person owns")
    if pull["draft"]:
        why.append("it is a draft")
    if pull["author"] not in conf["auto_merge_authors"]:
        why.append(f"opened by {pull['author']}, not by the factory")
    ci = [(name.split(" / ")[-1], answer) for name, answer in facts["ci"]]  # two workflows may name a check alike
    bad = sorted({n for n, a in ci if a not in CI_OK})
    if bad or not ci:
        why.append("CI is not green on its head: " + (", ".join(bad) if bad else "no check has run"))
    proof = (conf.get("proof_checks") or {}).get(repo) or conf["acceptance_check"]
    proven = [a for n, a in ci if n == proof]
    if not proven or any(a != "SUCCESS" for a in proven):
        why.append(f"the check `{proof}` has not passed")
    if not _verified(facts["statuses"]):
        why.append(f"no green `verifier` status posted by {VERIFIER_APP}")
    if pull.get("mergeable") is False:
        why.append("it conflicts with main")
    if facts["main_red"] and "fix-main" not in pull["labels"]:
        why.append("main is red: " + ", ".join(facts["main_red"][:3]))
    if facts["touched"] is None:
        why.append("the repository has no .factory/gates.yaml, so nothing says what a person owns")
    elif facts["touched"]:
        why.append("it touches a path that a person owns: " + ", ".join(facts["touched"][:3]))
    if facts["window"]:
        why.append(facts["window"])
    return why


def red_checks(gh, repo, conf):
    """The red checks of main's head. A check that still runs is not red."""
    return sorted(n for n, a in gh.checks(repo, gh.head(repo))
                  if a in G.RED and n.split(" / ")[-1] not in conf["breaker"]["ignore_checks"])


def hand_over(repo, number, conf, gh, window=None, switch=None, dry=False):
    """(line, done): `factory merge`. `window(repo, task)` says why a release window holds the task's merge."""
    pull = gh.verify_pull(repo, number)
    if switch is None:
        switch = gh.variable(conf["headquarters"], "FACTORY_AUTO_MERGE")
    text = gh.file(repo, ".factory/gates.yaml")
    task = G.step_of({"number": number, "branch": pull["branch"], "title": pull["title"], "body": pull["body"]})[0]
    facts = {"ci": [(n, a) for n, a in gh.checks(repo, pull["head"])
                    if n.split(" / ")[-1] not in conf["breaker"]["ignore_checks"]],
             "main_red": red_checks(gh, repo, conf), "statuses": gh.statuses(repo, pull["head"]),
             "touched": [f for f, _ in gates_lib.owned(gates_lib.load(text)[1], gh.pull_files(repo, number))]
                        if text else None,
             "window": window(repo, task) if window and task else None}
    why = merge_reasons(repo, pull, conf, switch, facts)
    if why:
        return f"{repo}#{number}: not handed over, " + "; ".join(why), False
    if pull.get("auto"):
        return f"{repo}#{number}: it is with the merge queue already", False
    if dry:
        return f"{repo}#{number}: would hand it to the merge queue (dry run)", False
    gh.hand_over(repo, pull["id"])
    return f"{repo}#{number}: handed to the merge queue", True


def _records_facts(folder, repo, pull, gh, run):
    """Why the pull request is not a true records change. main's checker judges the pull request's files as data."""
    import records_lib as R

    def show(ref, path):
        r = run(["git", "-C", folder, "show", f"{ref}:{path}"], capture_output=True, text=True, encoding="utf-8",
                timeout=60)
        return r.stdout if r.returncode == 0 else None
    changes = {p: (show("origin/main", p), show(pull["head"], p)) for p in gh.pull_files(repo, pull["number"])}
    why = R.not_records(changes)
    if why:
        return why
    r = run(["python", os.path.join(folder, ".factory", "factory.py"), "plan", "check", "--base", "origin/main"],
            capture_output=True, text=True, encoding="utf-8", timeout=600)
    if r.returncode:
        return ["`factory plan check --base` fails: " + " ".join((r.stdout + r.stderr).split())[-300:]]
    return []


def gather(repo, pull, conf, gh, trusted, entries, run=subprocess.run):
    """The facts about one pull request. `trusted` is the checkout of main whose .factory runs `check` on the pull
    request's tree, which is checked out beside it as data."""
    head = pull["head"]
    ci = [(n, a) for n, a in gh.checks(repo, head) if n not in conf["breaker"]["ignore_checks"]]
    main = [(n, a) for n, a in gh.checks(repo, gh.head(repo)) if n not in conf["breaker"]["ignore_checks"]]
    facts = {"behind": gh.behind(repo, head), "ci": ci, "main_green": all(a in CI_OK for _, a in main),
             "statuses": gh.statuses(repo, head),
             "touched": [f for f, _ in gates_lib.owned(entries, gh.pull_files(repo, pull["number"]))], "person": [],
             "check": []}
    records = pull.get("branch", "").startswith(RECORDS_BRANCH)
    facts["approved"] = [] if records else sorted(set(gh.approvers(repo, pull["number"], head)) & set(conf.get("owners") or []))
    if records:
        facts["touched"] = []  # the plan and the evidence are a person's, but for exactly these fields
    elif facts["touched"] and not facts["approved"]:
        return facts  # it waits anyway
    folder = tempfile.mkdtemp(prefix="auto-merge-")
    try:
        url = f"https://github.com/{G.ORG}/{repo}.git"
        for cmd in (["git", "clone", "-q", url, folder], ["git", "-C", folder, "fetch", "-q", "origin", f"pull/{pull['number']}/head"],
                    ["git", "-C", folder, "checkout", "-q", head]):
            run(cmd, check=True, capture_output=True, timeout=300)
        shutil.rmtree(os.path.join(folder, ".factory"), ignore_errors=True)  # main's checker, never the pull request's
        # a records check compares the tree with main, so there nothing of main's .factory may be left out
        shutil.copytree(os.path.join(trusted, ".factory"), os.path.join(folder, ".factory"),
                        ignore=shutil.ignore_patterns("__pycache__", "log", *([] if records else ["tests"])))
        if records:
            facts["records"] = _records_facts(folder, repo, pull, gh, run)
            return facts
        r = run(["python", os.path.join(folder, ".factory", "factory.py"), "check"], capture_output=True, text=True,
                encoding="utf-8", timeout=600)
        out = r.stdout.splitlines()
        facts["person"] = [x.removeprefix("a person decides: ") for x in out if x.startswith("a person decides: ")]
        if r.returncode:
            facts["check"].append("`factory check` fails: " + " ".join(out[-1:]))  # no approval outweighs this
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    return facts


def auto_merge(repo, conf, gh, trusted, entries, gather=gather):
    """(lines, failed): every open pull request is judged, and those with no reason against them are merged."""
    # A workflow's own token may not read a variable through the API, so the workflow hands the value in.
    switch, out, failed = os.environ.get("FACTORY_AUTO_MERGE"), [], False
    if switch is None:
        switch = gh.variable(repo, "FACTORY_AUTO_MERGE")
    for p in gh.open_pulls(repo):
        pull = gh.verify_pull(repo, p["number"])
        why = reasons(pull, conf, switch, PASSES)  # the cheap reasons first: no clone for a draft or a switch that is off
        if not why:
            why = reasons(pull, conf, switch, gather(repo, pull, conf, gh, trusted, entries))
        if why:
            out.append(f"#{p['number']}: left, " + "; ".join(why))
            continue
        try:
            gh.merge(repo, p["number"], pull["head"])
        except G.GitHubError as e:
            failed = True
            out.append(f"#{p['number']}: not merged: {e}")
            continue
        try:  # GitHub starts no workflow for a merge that a workflow made, so CI on main is started here
            gh.dispatch(repo, conf.get("ci_workflow", "ci.yml"))
            out.append(f"#{p['number']}: merged, and CI started on main")
        except G.GitHubError as e:
            failed = True
            out.append(f"#{p['number']}: merged, but CI could not be started on main: {e}")
    return out or ["no open pull request"], failed
