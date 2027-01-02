# Generated from `tl-product-ideas` (.factory/verify_lib.py), do not edit here.
"""`factory verify <pr>`: the independent check of one pull request (docs/v3/way-of-working.md section 4, ADR-034).

The wave lead runs it, never a builder. It fills a folder outside the pull request's files, runs the `verifier` role in a
session of its own, and only after that session has ended makes the verifier's token and posts the verdict as the
`trislab-verifier` app. The session never holds a token, has no shell and runs no code. After a green verdict the factory
app turns on auto-merge, in a repository where the merge queue merges.
"""
import contextlib
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

import gates_lib
import github_lib as G
import log_lib as L
import token_lib as T
import yaml

LANES = ("additive-contract", "test-fixup", "paths-widen")
JSON_BLOCK = re.compile(r"\{.*\}", re.S)
SECRET_ENV = ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "ANTHROPIC_API_KEY")
AUTO = "mutation($id:ID!){enablePullRequestAutoMerge(input:{pullRequestId:$id,mergeMethod:SQUASH}){pullRequest{number}}}"


class VerifyError(RuntimeError):
    pass


def triggered(triggers, files):
    """([reviewer], high_risk) for the changed files, from the text of review-triggers.yaml."""
    hits, high = [], False
    for t in (yaml.safe_load(triggers) or {}).get("triggers", []):
        if any(gates_lib.pattern(p).match(f) for p in t["paths"] for f in files):
            hits.append(t["reviewer"])
            high = high or bool(t.get("high_risk"))
    return list(dict.fromkeys(hits)), high


def parse(text, head):
    """The verdict in the session's answer, validated: (verdict, findings). Raises VerifyError when it cannot be trusted."""
    m = JSON_BLOCK.search(text or "")
    try:
        v = json.loads(m.group(0)) if m else None
    except ValueError:
        v = None
    if not isinstance(v, dict) or v.get("verdict") not in ("pass", "fail") or not isinstance(v.get("findings"), list):
        raise VerifyError("the verifier gave no verdict in the agreed form")
    if v.get("head") != head:
        raise VerifyError(f"the verifier checked {str(v.get('head'))[:10]}, not the head commit {head[:10]}")
    blocking = [f for f in v["findings"] if isinstance(f, dict) and f.get("severity") == "blocking"]
    if v["verdict"] == "pass" and blocking:
        raise VerifyError("the verdict is pass, but a finding blocks: it counts as fail")
    return v["verdict"], v["findings"]


def describe(verdict, findings):
    """The text of the status, at most 140 characters (GitHub's limit)."""
    if verdict == "pass":
        return "verifier: pass"
    first = next((f for f in findings if f.get("severity") == "blocking"), {})
    text = f"verifier: fail, {first.get('file', '?')}:{first.get('line', '?')} {first.get('problem', '')}"
    return " ".join(text.split())[:140]


TASK_NUMBER = re.compile(r"\d+(\.\d+){3}")  # a task of the central plan
CENTRAL_PLAN = "docs/v3/plan"


def step_of(pull):
    """The step or task that a pull request builds, or None."""
    return G.step_of({"number": pull["number"], "branch": pull.get("branch", ""), "title": pull.get("title") or "",
                      "body": pull.get("body") or ""})[0]


def _spec(folder, clone, paths):
    """These paths of the clone's origin/main, into the folder. One that is not there is left out."""
    ref = "origin/main"
    listed = subprocess.run(["git", "-C", clone, "ls-tree", "--name-only", ref, "--", *paths],
                            capture_output=True, text=True, encoding="utf-8", timeout=60)
    if listed.returncode:
        raise VerifyError(f"{ref} cannot be read from {clone}: fetch it first")
    if listed.stdout.splitlines():  # git archive fails as a whole on a path that is not there
        _unpack(folder, clone, ref, listed.stdout.splitlines())


def _unpack(folder, clone, ref, paths):
    archive = subprocess.run(["git", "-C", clone, "archive", "--format=tar", ref, *paths], capture_output=True,
                             timeout=300)
    if archive.returncode:
        raise VerifyError(f"{ref} cannot be read from {clone}: fetch it first")
    subprocess.run(["tar", "-x", "-C", folder], input=archive.stdout, check=True, timeout=300)


def fill(folder, repo, pull, files, diff, workspace, triggers, ids=None, headquarters=None):
    """The folder that the verifier reads. `head/` and `spec/` come from git, never from the working tree. The plan of a
    task of the central plan is in the headquarters, in whatever repository it is built."""
    os.makedirs(folder)
    meta = (f"# #{pull['number']}\n\n- head: {pull['head']}\n- author: {pull['author']}\n- title: {pull['title']}\n"
            f"- labels: {', '.join(pull['labels']) or 'none'}\n\n{pull['body'] or ''}\n")
    for name, text in (("pull-request.md", meta), ("diff.patch", diff), ("files.txt", "\n".join(files) + "\n"),
                       ("review-triggers.yaml", triggers), ("ci.json", json.dumps(pull["checks"], indent=1))):
        with open(os.path.join(folder, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    if ids is not None:
        with open(os.path.join(folder, "product-ids.txt"), "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(ids) + "\n")
    clone = os.path.join(workspace, repo)
    head, spec = os.path.join(folder, "head"), os.path.join(folder, "spec")
    os.makedirs(head)
    os.makedirs(spec)
    _unpack(head, clone, pull["head"], [])
    _spec(spec, clone, ["docs/plan", "tests/acceptance"])
    if headquarters:
        _spec(spec, os.path.join(workspace, headquarters), [CENTRAL_PLAN])
    roles = os.path.join(folder, ".claude", "agents")  # the roles come from main, never from the pull request
    os.makedirs(roles)
    names = subprocess.run(["git", "-C", clone, "ls-tree", "--name-only", "origin/main", ".claude/agents/"],
                           capture_output=True, text=True, encoding="utf-8", timeout=60).stdout.split()
    for n in names:
        text = subprocess.run(["git", "-C", clone, "show", f"origin/main:{n}"], capture_output=True, text=True,
                              encoding="utf-8", timeout=60).stdout
        with open(os.path.join(roles, os.path.basename(n)), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)


def session(folder, high, run=subprocess.run):
    """Runs the verifier in its own session and returns its answer. The folder is outside the pull request's files, so no
    setting or hook of the pull request loads; no token is in its environment."""
    env = {k: v for k, v in os.environ.items() if k not in SECRET_ENV}
    cmd = ["claude", "-p", "Check the pull request in this folder, as your role says.", "--agent", "verifier",
           "--model", "opus" if high else "sonnet", "--output-format", "json", "--max-turns", "60",
           "--allowedTools", "Read,Grep,Glob,Agent", "--disallowedTools", "Bash,Edit,Write,NotebookEdit,WebFetch,WebSearch"]
    try:
        r = run(cmd, cwd=folder, env=env, capture_output=True, text=True, encoding="utf-8", timeout=3600)
    except (OSError, subprocess.TimeoutExpired) as e:
        error = VerifyError(f"the verifier session did not finish: {type(e).__name__}")
        error.not_started = isinstance(e, OSError)  # no `claude` here: that says nothing about the pull request
        raise error from None
    if r.returncode:
        raise VerifyError("the verifier session failed: " + " ".join((r.stderr or "").split())[-200:])
    try:
        return json.loads(r.stdout)["result"]
    except (ValueError, KeyError, TypeError):
        raise VerifyError("the verifier session gave an answer that cannot be read") from None


def post(repo, head, verdict, findings, token, request=T._request):
    """The `verifier` status, as the verifier app."""
    state = "success" if verdict == "pass" else "failure"
    request("POST", f"{T.API}/repos/{G.ORG}/{repo}/statuses/{head}", _headers(token),
            {"state": state, "context": "verifier", "description": describe(verdict, findings)})


def _headers(token):
    return {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
            "Authorization": f"Bearer {token}"}


def auto_merge(node_id, token, request=T._request):
    request("POST", f"{T.API}/graphql", _headers(token), {"query": AUTO, "variables": {"id": node_id}})


COPIED = ("AGENTS.md", ".mcp.json", ".factory/", ".claude/", ".agents/")  # where `agent-docs` writes


def sweep(repo, pull, files, conf, workspace, run=subprocess.run):
    """The commit of the headquarters' main whose copies are all that the pull request changes, or None. `agent-docs` of that
    main writes the copies anew on the commit that the branch started from, and the whole tree must then be the pull
    request's, to the byte. Nothing of the pull request runs. Its source was judged when it merged in the headquarters."""
    home = conf["headquarters"]
    if repo == home or not files or not all(f.startswith(COPIED) for f in files):
        return None

    def git(folder, *args):
        r = run(["git", "-C", folder, *args], capture_output=True, text=True, encoding="utf-8", timeout=300)
        if r.returncode:
            raise VerifyError(f"git {args[0]} in {os.path.basename(folder)}: " + " ".join(r.stderr.split())[-200:])
        return r.stdout.strip()
    clone, source = os.path.join(workspace, repo), os.path.join(workspace, home)
    git(clone, "fetch", "-q", "origin", "+refs/heads/main:refs/remotes/origin/main", f"refs/pull/{pull['number']}/head")
    git(source, "fetch", "-q", "origin", "+refs/heads/main:refs/remotes/origin/main")
    made = git(source, "rev-parse", "origin/main")
    base = git(clone, "merge-base", "origin/main", pull["head"])
    # worktrees next to the clones: `agent-docs` reads the kits of the other repositories there
    there = [(source, os.path.join(workspace, f".sweep-{os.getpid()}-source"), made),
             (clone, os.path.join(workspace, f".sweep-{os.getpid()}-copy"), base)]
    try:
        for owner, folder, commit in there:
            git(owner, "worktree", "add", "-q", "--detach", folder, commit)
        run([sys.executable, os.path.join(there[0][1], "scripts", "product.py"), "agent-docs", "--write", there[1][1]],
            cwd=there[0][1], capture_output=True, text=True, encoding="utf-8", timeout=600)  # the trees say how it went
        git(there[1][1], "add", "-A")
        return made if git(there[1][1], "write-tree") == git(clone, "rev-parse", pull["head"] + "^{tree}") else None
    finally:
        for owner, folder, _ in there:
            run(["git", "-C", owner, "worktree", "remove", "--force", folder], capture_output=True, timeout=120)


def verify(repo, number, conf, gh, workspace, now, find_key, session_run=session, request=T._request, work=tempfile.mkdtemp,
           held=None, swept=sweep):
    """Checks one pull request. Returns (lines, ok). `held(repo, pull)` says why a release window holds its merge. One that
    only holds generated copies needs no session: `swept` compares it with its source."""
    pull = gh.verify_pull(repo, number)
    if pull["draft"]:
        return [f"#{number} is a draft: the builder is not done"], False
    if pull["author"] not in conf["auto_merge_authors"]:
        return [f"#{number} was opened by {pull['author']}, not by the factory: a person reviews it"], False
    files, diff = gh.pull_files(repo, number), gh.pull_diff(repo, number)
    pull["checks"] = {"checks": gh.checks(repo, pull["head"]),
                      "acceptance_output": gh.acceptance_output(repo, pull["head"], conf["acceptance_check"])}
    triggers = gh.file(repo, ".factory/review-triggers.yaml") or "triggers: []\n"
    reviewers, high = triggered(triggers, files)
    ids = gh.product_ids() if repo in conf.get("starters", []) else None
    made = swept(repo, pull, files, conf, workspace)
    if made:
        answer, reviewers = json.dumps({"verdict": "pass", "head": pull["head"], "findings": []}), []
    else:
        folder = work(prefix="verify-")
        shutil.rmtree(folder)
        try:
            central = TASK_NUMBER.fullmatch(step_of(pull) or "")
            fill(folder, repo, pull, files, diff, workspace, triggers, ids, conf["headquarters"] if central else None)
            answer = session_run(folder, high)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
    with spent():
        verdict, findings = parse(answer, pull["head"])
        if gh.verify_pull(repo, number)["head"] != pull["head"]:
            return [f"#{number} has a new head commit since the check: nothing is posted, run verify again"], False
        token, _ = T.mint(T.VERIFIER, repo, conf, find_key, now, internal=True, request=request)
        post(repo, pull["head"], verdict, findings, token, request)
        note(workspace, conf, repo, pull, verdict)
        out = [f"#{number}: {verdict} on {pull['head'][:10]}"
               + (f", reviewers: {', '.join(reviewers)}" if reviewers else "")
               + (f", a generated sweep: exactly the copies that {conf['headquarters']} makes at {made[:10]}" if made else "")]
        out += [f"  {f.get('severity')}: {f.get('file')}:{f.get('line')} {f.get('problem')}" for f in findings]
        if verdict == "pass":
            lane = [l for l in pull["labels"] if l in LANES]
            if repo in conf["person_merges"] or repo == conf["headquarters"]:
                out.append("a person merges here, or the repository's own auto-merge does; nothing is turned on")
            elif gates_lib.owned(*_gates(gh, repo), files):
                out.append("it touches a path that a person owns: it waits for that person's approval")
            elif held and held(repo, pull):
                out.append(f"auto-merge is not turned on: {held(repo, pull)}")
            else:
                factory, _ = T.mint(T.FACTORY, repo, conf, find_key, now, request=request)
                auto_merge(pull["id"], factory, request)
                out.append("auto-merge is on" + (f" (lane {lane[0]})" if lane else ""))
    return out, verdict == "pass"


@contextlib.contextmanager
def spent():
    """Marks what fails once the verifier's session has run: it was paid for, so the attempt counts, whatever failed."""
    try:
        yield
    except Exception as e:
        e.after_session = True
        raise


def note(workspace, conf, repo, pull, verdict):
    """The verdict in the factory log. It is posted on GitHub already, so a log that cannot be written stops nothing."""
    step = step_of(pull)
    try:
        L.write(workspace, conf, "verdict", repo, step, f"#{pull['number']}: {verdict}")
    except (OSError, KeyError):
        pass


def _gates(gh, repo):
    text = gh.file(repo, ".factory/gates.yaml")
    return (gates_lib.load(text)[1] if text else [],)
