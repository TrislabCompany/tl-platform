# Generated from `tl-product-ideas` (.factory/request_lib.py), do not edit here.
"""Work that one repository asks of another (docs/v3/way-of-working.md, section 1): a `work-request` issue in the
provider's repository with a line `For: <repository> <step or milestone>`. While it is open, `next` shows that step, or
every step of that milestone, as blocked: state_lib reads the issues, and here they are opened.
"""
import plan_lib as P
import state_lib as S

LABEL = "work-request"
TITLE_LENGTH = 120


class RequestError(RuntimeError):
    pass


def _target(plan, pulls, target):
    """(the milestone, a note). A step or milestone that is still in an open spec pull request is accepted too."""
    if target in plan["milestones"]:
        return target, None
    if target in plan["steps"]:
        return plan["steps"][target]["milestone"], None
    if not P.MILESTONE.match(target) and not P.STEP.match(target):
        raise RequestError(f"{target} is neither a step such as 1.2.3 nor a milestone such as m2")
    if not any(not p["merged"] and p["branch"].startswith("spec-") for p in pulls):
        raise RequestError(f"{target} is not in the backlog on main, and no spec pull request is open")
    return None, f"{target} is not on main yet: it is blocked from the moment its spec merges"


def run(plan, wave, conf, gh, provider, need, target, denied, dry=False):
    repo, need = wave["repo"], " ".join(need.split())
    if provider not in {w["repo"] for w in conf["waves"]}:
        raise RequestError(f"{provider} has no wave in factory.yaml")
    if provider == repo:
        raise RequestError("work in this repository is a step of its own backlog, not a request")
    if not need:
        raise RequestError("say what is needed")
    private = [] if provider == conf["headquarters"] else denied(need)
    if private:
        raise RequestError("the request would be public and holds " + ", ".join(f"{what}: {hit}" for what, hit in private))
    mid, note = _target(plan, gh.pulls(repo), target)
    for r in gh.requests():
        if r["repo"] == provider and S.asked_for(r) == (repo, target) and need in (r["body"] or "").splitlines():
            return [f"asked already: {r['url']}"]
    title = need if len(need) <= TITLE_LENGTH else need[:TITLE_LENGTH - 1].rstrip() + "…"
    body = "\n".join([
        f"For: {repo} {target}", "", need, "",
        f"`{repo}` needs this for {target}" + (f", a step of its milestone {mid}" if mid and mid != target else "")
        + ". The wave lead of this repository puts it into the next milestone spec, and closes this issue when the version "
        f"that holds it is released. Until then `factory next` shows {target} of `{repo}` as blocked.", ""])
    if dry:
        return [f"would open in {provider}: {title}", "", body]
    return [f"asked: {gh.open_issue(provider, title, body, (LABEL,))}", *([f"note: {note}"] if note else [])]
