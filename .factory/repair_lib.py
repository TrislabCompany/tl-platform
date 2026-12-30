# Generated from `tl-product-ideas` (.factory/repair_lib.py), do not edit here.
"""A pull request of the factory that conflicts with main and is no task's gets one repairer
(docs/v3/software-factory/quality.md, "Self-healing"). A task's own pull request is `tick`'s `fix` line.

`tick` calls due(), which starts `factory repair <repository> <pr>` apart. That command calls run(): a session of its own
in a new, detached worktree, so that the worktree of whoever opened the pull request is never touched.
"""
import contextlib
import os

import builder_lib as B
import notify_lib as N
import resource_lib as Q
import slot_lib
import waves_lib as W
import work_lib
from automerge_lib import RECORDS_BRANCH

ROLE = "builder-repair"
TRIES = 2
AFTER_MINUTES = 30  # the session that opened the pull request has this long to repair it itself
# whoever makes these makes them again from main
REMADE = ("release-please--", RECORDS_BRANCH)

TASK = """# Repair the merge conflict of #{number}: {title}

- **Goal:** the branch holds `origin/main` and keeps what both sides meant.
- **Allowed paths:** only these files, which conflict{also}
{files}
- **Push:** `git push origin HEAD:{branch}`, never forced. This worktree has no branch of its own.
- **Done when:** the merge is committed, the precheck passes and the push is taken.

The pull request is open already: do not open, mark, close or comment on one. When both sides cannot be kept, or the push
is refused, change nothing more and say why.

End with one line: repaired yes or no, and why.
"""


def _name(repo, number):
    return f"{repo}-{number}"


def unit(repo, number):
    return f"factory-repair-{_name(repo, number)}"


@contextlib.contextmanager
def held(ws, repo, number):
    """True when this process now is the only repairer of the pull request, False when another one runs."""
    os.makedirs(os.path.join(ws, ".slots"), exist_ok=True)
    fd = os.open(os.path.join(ws, ".slots", f"repair-{_name(repo, number)}.lock"), os.O_CREAT | os.O_RDWR)
    try:
        yield slot_lib.try_lock(fd)
    finally:
        os.close(fd)


def alive(ws, repo, number):
    with held(ws, repo, number) as free:
        return not free


def needed(pull, conf):
    """Whether this pull request is the factory's, ready and in conflict. A person's own is theirs."""
    return (pull.get("mergeable") is False and not pull["draft"] and pull["author"] in conf["auto_merge_authors"]
            and not pull["branch"].startswith(REMADE))


def due(ws, conf, gh, repos, tasked, start, dry, now):
    """Lines of the conflicts that are no task's. `tasked` holds (repository, number) of every task's open pull request.
    One repairer starts in a call: each one costs money."""
    out, started = [], False
    after = conf.get("repair_after_minutes", AFTER_MINUTES)
    for repo in repos:
        for listed in gh.open_pulls(repo):
            number = listed["number"]
            if listed["draft"] or listed["author"] not in conf["auto_merge_authors"] or (repo, number) in tasked:
                continue
            pull = gh.verify_pull(repo, number)
            if not needed(pull, conf):
                continue
            at, name = f"{repo}#{number}", _name(repo, number)
            if alive(ws, repo, number):
                out.append(f"{at}: its conflict is being repaired")
                continue
            seen = Q.remembered(ws, "repair", name)
            if not seen or seen["head"] != pull["head"]:  # a push of anyone starts the count again
                seen = {"head": pull["head"], "first": now,"starts": 0, "asked": False}
            title = f"The conflict of {at} is not repaired"
            if seen["starts"] >= TRIES:
                asked = any(i["open"] and i["title"] == title for i in gh.issues(conf["headquarters"], "needs-human"))
                if seen["asked"] and not asked:  # a person closed it, and wants it tried again
                    seen.update(starts=0, asked=False)
            left = after - (now - seen["first"]) / 60
            if seen["starts"] >= TRIES:
                out.append(f"{at}: its conflict is left to a person, {seen['starts']} repairs did not push")
                if not dry and not seen["asked"]:
                    if not asked:
                        N.tell(gh, conf, conf["headquarters"], title, "\n".join([
                            f"`{repo}` #{number} conflicts with main, and {seen['starts']} repair sessions pushed nothing.",
                            f"Their log: `journalctl --user -u {unit(repo, number)}`.", "",
                            "Repair it and close this issue. Closing it while it still conflicts tries again.", ""]))
                    seen["asked"] = True
            elif left > 0:
                out.append(f"{at}: conflicts with main; its own session has {left:.0f} more minutes, then a repairer starts")
            elif started:
                out.append(f"{at}: conflicts with main, its repair starts at a later tick")
            elif dry:
                out.append(f"{at}: would start its conflict repair")
                started = True
            else:
                try:
                    start(repo, number)
                except OSError as e:
                    out.append(f"{at}: its conflict repair does not start: {e}")
                    continue
                started = True
                seen["starts"] += 1
                out.append(f"{at}: its conflict repair starts")
            if not dry:
                Q.remember(ws, "repair", name, {k: seen[k] for k in ("head", "first", "starts", "asked")})
    return out


def _clear(clone, folder):
    """Removes the repairer's own worktree, also one that a killed repairer left."""
    if os.path.isdir(folder):
        with contextlib.suppress(OSError):
            W.git(clone, "worktree", "unlock", folder)
        W.git(clone, "worktree", "remove", "--force", folder)


def run(ws, conf, gh, repo, number, identify, work=work_lib.work, git=W.git):
    """Repairs one conflict and returns its line, or None when a repairer of it runs already."""
    with held(ws, repo, number) as free:
        if not free:
            return None
        at = f"{repo}#{number}"
        pull = gh.verify_pull(repo, number)
        if not needed(pull, conf):
            return f"{at}: nothing to repair"
        clone, branch = os.path.join(ws, repo), pull["branch"]
        folder = os.path.join(ws, f"{repo}-repair-{number}")
        git(clone, "fetch", "-q", "origin", "main", f"+{branch}:refs/remotes/origin/{branch}")
        _clear(clone, folder)
        git(clone, "worktree", "add", "-q", "--detach", "--lock", "--reason", f"repair-{number}: session working", folder,
            f"origin/{branch}")
        try:
            identify(folder)
            try:
                git(folder, "merge", "-q", "--no-edit", "origin/main")
            except OSError:
                pass  # the conflicts that the session is here for
            files = git(folder, "diff", "--name-only", "--diff-filter=U").splitlines()
            also = ":" if files else ". Git finds none here: look at what GitHub reports."
            B._write_task(folder, TASK.format(number=number, title=pull["title"], branch=branch, also=also,
                                              files="\n".join(f"  - `{f}`" for f in files)))
            report = work(folder, ROLE, "the branch conflicts with main: the merge is started in your worktree")
        finally:
            _clear(clone, folder)
        if gh.verify_pull(repo, number)["head"] == pull["head"]:
            return f"{at}: not repaired: {report}"
        said = ", ".join(f"`{f}`" for f in files) or "none that git found"
        gh.comment(repo, number, f"The factory merged `main` into this branch to repair a conflict. Conflicting files: "
                                 f"{said}. An approval or a verdict of the commit before does not cover this one.")
        return f"{at}: repaired: {report}"
