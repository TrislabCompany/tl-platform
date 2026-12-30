# Generated from `tl-product-ideas` (.factory/evidence_lib.py), do not edit here.
"""The record of one finished task, docs/v3/evidence/<wave>/<task>.yaml (docs/v3/software-factory/quality.md). CI
artifacts expire; this does not. It holds only what git and GitHub say, but for the computer and the profile, which the
factory log of the computer that wrote it says; `unknown` where the log has no start of the task.

Not measured yet: the tokens, which are 0. The verifier's status names no reviewers, so that list is empty.
"""
import yaml

import github_lib as G
import plan_schema_lib as PS


def _proof(runs, checks):
    """(the run that proves the work, None), or (None, why nothing does). The first of `checks` that ran proves it."""
    for wanted in checks:
        mine = [(answer, run) for name, answer, run in runs if name.split(" / ")[-1] == wanted]
        if mine:
            found = [(answer, run) for answer, run in mine if answer != "CANCELLED"]  # a double that a newer run ended
            if found and all(answer == "SUCCESS" for answer, _ in found) and found[-1][1]:
                return found[-1][1], None
            return None, f"the check `{wanted}` is not green"
    return None, f"no check {' or '.join(f'`{c}`' for c in checks)} ran"


def proof_checks(conf, repo):
    """The checks that prove the work in a repository: factory.yaml names them; else acceptance, or `ci` without one."""
    named = (conf.get("proof_checks") or {}).get(repo)
    return [named] if named else [conf["acceptance_check"], "ci"]


def build(number, entry, conf, gh, approval, date, answer, issue, ran=None):
    """(the fields, None), or (None, why it cannot be recorded). Nothing is filled in that was not read. `ran` is
    {computer, profile} where they are known."""
    repo, fields = entry["fields"]["repo"], entry["fields"]
    if not approval:
        return None, "the merge that approved it cannot be found"
    if approval["by"] not in conf["owners"]:
        return None, f"it was approved by {approval['by']}, not by a person of factory-owners"
    pulls, info = [], []
    for p in sorted((p for p in gh.pulls(repo) if p["merged"] and G.step_of(p)[0] == number), key=lambda p: p["number"]):
        merged = gh.merged(repo, p["number"])
        run, why = _proof(gh.runs(repo, merged["head"]), proof_checks(conf, repo))
        if why:
            return None, f"#{p['number']}: {why}"
        verified = any(context == "verifier" and state == "success" for context, state, _ in gh.statuses(repo, merged["head"]))
        pulls.append({"number": p["number"], "commit": merged["sha"][:7], "ci_run": run,
                      "verdict": "approved" if verified else "person", "reviewers": []})
        info.append(merged)
    if not pulls:
        return None, "no pull request of it has merged"
    person = fields["uat"] == "person"
    uat = {"by": answer["accepted"][0] if person else "auto", "date": date,
           "rejections": [{"date": when[:10], "reason": reason} for when, reason in answer["rejections"]]}
    if person:
        uat["issue"] = issue
    out = {"task": number, "title": fields["title"], "repo": repo, "approved": approval, "pulls": pulls,
           "acceptance": {"result": "passed", "run": pulls[-1]["ci_run"]}, "uat": uat,
           "effort": {"rounds": len(pulls), "tokens": 0, "started": min(m["created"] for m in info)[:10],
                      "finished": max(m["at"] for m in info)[:10], "computer": "unknown", "profile": "unknown",
                      **(ran or {})}}
    bad = PS.validate("evidence", out)
    return (None, "; ".join(bad)) if bad else (out, None)


def dump(found):
    return yaml.safe_dump(found, sort_keys=False, allow_unicode=True, width=120)
