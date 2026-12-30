# Generated from `tl-product-ideas` (.factory/waves_lib.py), do not edit here.
"""Which waves a command sees, and their plans as merged on origin/main of the local clones."""
import os
import re
import subprocess
import time

import yaml

import plan_lib as P
import state_lib as S

PLAN = "docs/plan"
CENTRAL = "central"  # the name under which the headquarters reads its plan of every wave, docs/v3/plan/


# What a fetch says when another one, of a session beside this one, moved the same branch at that moment
RACE = re.compile(r"cannot lock ref|incorrect old value|unable to update local ref|\.lock': File exists")


def git(folder, *args, timeout=120):
    for again in (0.2, 0.5, 1, 2, None):
        try:
            r = subprocess.run(["git", "-C", folder, *args], capture_output=True, text=True, encoding="utf-8", timeout=timeout)
        except subprocess.TimeoutExpired as e:  # every caller handles a git that failed, so this is one
            raise OSError(f"git {' '.join(args[:3])} gave no answer in {e.timeout:.0f} seconds") from e
        if not r.returncode or again is None or args[0] != "fetch" or not RACE.search(r.stderr):
            break
        time.sleep(again)
    if r.returncode:
        raise OSError((r.stderr.strip() or f"git {args[0]} failed").splitlines()[-1][:200])
    return r.stdout.strip()


def here(folder):
    """(the repository's name, the workspace folder that holds the clones), also from a worktree."""
    url = git(folder, "remote", "get-url", "origin")
    common = git(folder, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return re.split(r"[/:]", url.rstrip("/"))[-1].removesuffix(".git"), os.path.dirname(os.path.dirname(common))


def settings(folder):
    with open(os.path.join(folder, "factory.yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f)


def waves(conf, repo, name=None):
    """The waves that a command in this repository sees: all of them in the headquarters, else only its own."""
    every = [{"folder": PLAN, **w} for w in conf["waves"]]
    if repo != conf["headquarters"]:
        every = [w for w in every if w["repo"] == repo] or [{"name": repo, "repo": repo, "folder": PLAN}]
    chosen = [w for w in every if name in (None, w["name"])]
    if not chosen:
        raise ValueError(f"no wave {name} here; there are: {', '.join(w['name'] for w in every)}")
    return chosen


def central(conf):
    """The central plan, as a wave that read() takes. It is not one of waves(): until step 10 of the build plan nothing
    is built from it, and it is read only when it is asked for."""
    import plan_schema_lib as PS
    return {"name": CENTRAL, "repo": conf["headquarters"], "folder": PS.PLAN, "conf": conf}


def _read_central(clone, conf, gh):
    """read() of the central plan, with the catalogs and decisions of the same commit."""
    import plan_schema_lib as PS  # needs jsonschema, which no other repository has to have
    ref = "origin/main"

    def names(folder):
        return git(clone, "ls-tree", "--name-only", ref, "--", folder).splitlines()
    try:
        git(clone, "fetch", "-q", "origin", "main")
        files = P.read_ref(clone, ref, PS.PLAN, (".md", ".yaml", ".yml"))
        if not files:
            return None, None
        catalogs = {p: git(clone, "show", f"{ref}:{p}") for p in PS.CATALOGS if names(p)}
        decisions = [os.path.basename(p) for p in names(PS.DECISIONS + "/")]
        errors = PS.check(files, {}, PS.names_of(conf, catalogs, decisions))  # evidence says nothing about a state
    except (OSError, subprocess.TimeoutExpired, PS.PlanError) as e:
        return None, {"error": f"the central plan cannot be read: {e}", "units": []}
    if errors:
        return None, {"error": "the central plan has errors:\n  " + "\n  ".join(errors), "units": []}
    import finish_lib as F
    import resource_lib as Q
    entries = PS.entries(files)[0]
    plan = P.central(entries)
    plan["priorities"] = Q.read_priorities(files.get(Q.PRIORITIES), plan)
    return plan, Q.rank(plan, S.read_central(plan, gh, back=F.sent_back(entries, conf, gh)), plan["priorities"])


def read(wave, workspace, gh):
    """(plan, state) of one wave. (None, None) when it has no backlog in this layout yet."""
    clone = os.path.join(workspace, wave["repo"])
    if wave["name"] == CENTRAL and "conf" in wave:
        return _read_central(clone, wave["conf"], gh)
    try:
        git(clone, "fetch", "-q", "origin", "main")
        files = P.read_ref(clone, "origin/main", wave["folder"])
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, {"error": f"{clone} cannot be read: {e}", "units": []}
    if not files:
        return None, None
    plan = P.load(files)
    if plan["errors"]:
        return plan, {"error": "the backlog has errors:\n  " + "\n  ".join(plan["errors"]), "units": []}
    hold = None if wave["folder"] == PLAN else "the product has no repository yet (onboard-product)"
    return plan, S.read(plan, wave["repo"], gh, hold, wave.get("uat") != "none")
