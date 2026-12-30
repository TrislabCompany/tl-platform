# Generated from `tl-product-ideas` (.factory/identity_lib.py), do not edit here.
"""Agents act as the `trislab-factory` app, not as the person at the computer (ADR-034).

A worktree gets the app's name, a credential helper that mints a token at every push, and the mark `factory.identity`,
by which the guard hook knows it. All of it is in the worktree's own git config: the main clone and the person's commits
stay as they are. No token is written to a file.
"""
import os
import sys

import github_lib as G
import token_lib as T
import waves_lib as W

BOT = T.FACTORY
HOST = "credential.https://github.com"
WRITES = {"pr": {"create", "edit", "ready", "comment", "close"}, "issue": {"create", "edit", "comment", "close"},
          "label": {"create"}}


class IdentityError(RuntimeError):
    pass


def bot_email(gh):
    """The noreply address by which GitHub links a commit to the app."""
    number = gh("api", f"users/{BOT}%5Bbot%5D")["id"]
    return f"{number}+{BOT}[bot]@users.noreply.github.com"


def setup(folder, script, email, workflows=False, git=W.git):
    """Makes the worktree `folder` act as the app. `script` is the factory.py that its credential helper runs."""
    if os.path.isdir(os.path.join(folder, ".git")):
        raise IdentityError(f"{folder} is a main clone, where a person commits: give a worktree")
    git(folder, "config", "extensions.worktreeConfig", "true")

    def put(*args):
        git(folder, "config", "--worktree", *args)

    put("user.name", f"{BOT}[bot]")
    put("user.email", email)
    put("commit.gpgsign", "false")  # a person's key never signs what an agent wrote
    put("tag.gpgsign", "false")
    # the empty value drops every helper of the person, so that a failed token never falls back to their login
    put("--replace-all", f"{HOST}.helper", "")
    python, path = (x.replace("\\", "/") for x in (sys.executable, script))
    put("--add", f"{HOST}.helper", f'!"{python}" "{path}" credential')
    put(f"{HOST}.useHttpPath", "true")
    put("--replace-all", "url.https://github.com/.insteadOf", "git@github.com:")
    put("--add", "url.https://github.com/.insteadOf", "ssh://git@github.com/")
    put("factory.identity", BOT)
    put("factory.workflows", "true" if workflows else "false")


def options(script, email):
    """The same identity as `-c` settings of one git call, for a push that is made without a worktree."""
    python, path = (x.replace("\\", "/") for x in (sys.executable, script))
    pairs = [f"user.name={BOT}[bot]", f"user.email={email}", "commit.gpgsign=false", f"{HOST}.helper=",
             f'{HOST}.helper=!"{python}" "{path}" credential', f"{HOST}.useHttpPath=true"]
    return tuple(x for pair in pairs for x in ("-c", pair))


def repo_of(path):
    """The repository of `TrislabCompany/<name>[.git]`, or None for anything else."""
    parts = (path or "").strip("/").removesuffix(".git").split("/")
    return parts[-1] if len(parts) == 2 and parts[0].lower() == G.ORG.lower() else None


def credential(action, asked, workflows, mint):
    """The answer to git's credential helper protocol. `mint(repo, workflows)` gives a token. Only `get` is answered;
    `quit` stops git from asking anybody else."""
    if action != "get":
        return ""
    got = dict(line.split("=", 1) for line in asked.splitlines() if "=" in line)
    repo = repo_of(got.get("path"))
    if got.get("protocol") != "https" or got.get("host") != "github.com" or not repo:
        return "quit=true\n"
    return f"username=x-access-token\npassword={mint(repo, workflows)}\n"


def gh_target(args, origin_repo):
    """The repository of a `factory gh` call. Only the writes of WRITES pass: no other gh command ever gets the token."""
    if len(args) < 2 or args[1] not in WRITES.get(args[0], ()):
        allowed = "; ".join(f"{k} {'|'.join(sorted(v))}" for k, v in WRITES.items())
        raise IdentityError(f"only these run as the app: {allowed}")
    named = None
    for i, a in enumerate(args):
        if a in ("-R", "--repo") and i + 1 < len(args):
            named = args[i + 1]
        elif a.startswith("--repo="):
            named = a[len("--repo="):]
        elif a.startswith("-R") and len(a) > 2:
            named = a[2:].lstrip("=")
    repo = repo_of(named) if named else origin_repo
    if not repo:
        raise IdentityError(f"only repositories of {G.ORG}: {named}")
    return repo
