# Generated from `tl-product-ideas` (.factory/update_lib.py), do not edit here.
"""`factory update-from-template`: opens the next template update of one product repository as a pull request.

It replaces the `template-update.yml` workflow of the starters (C3.10b). A person runs it on their computer; no workflow
holds a key that may change workflow files. It makes a `trislab-factory` token for the one repository, with workflow
rights (only a token with them may change `.github/workflows/`; a pull request of the workflow's own token would not
start `ci / ci`). The repository's own `scripts/update-from-template.mjs` chooses the next release, applies it by the
template's ownership rules and writes the pull request text. This module clones, commits as the app, pushes and opens
the pull request, the same steps the workflow had.

Every call to git, node and gh goes through `Shell`, so the tests need no network. No message holds the token.
"""
import base64
import os
import shutil
import stat
import subprocess
import tempfile

import github_lib as G

BOT = "trislab-factory"
BASE = "main"


class UpdateError(RuntimeError):
    pass


def _writable(func, path, _exc):
    os.chmod(path, stat.S_IWRITE)  # git's object files are read-only on Windows
    func(path)


class Shell:
    """git, node and gh with the token. Each returns stdout; a failure raises UpdateError without the token."""

    def __init__(self, token):
        self.token = token

    def _run(self, cmd, cwd, env):
        try:
            r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", timeout=600)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise UpdateError(f"{cmd[0]} did not run: {type(e).__name__}") from None
        if r.returncode:
            text = " ".join((r.stderr or r.stdout).split()).replace(self.token, "***")[:300]
            raise UpdateError(f"{cmd[0]} failed: {text}")
        return r.stdout

    def git(self, cwd, *args, auth=False):
        cmd = ["git"]
        if auth:
            pair = base64.b64encode(f"x-access-token:{self.token}".encode()).decode()
            cmd += ["-c", f"http.https://github.com/.extraheader=Authorization: Basic {pair}"]
        return self._run(cmd + list(args), cwd, os.environ)

    def node(self, cwd, *args):
        return self._run(["node", *args], cwd, os.environ)

    def gh(self, *args):
        return self._run(["gh", *args], None, dict(os.environ, GH_TOKEN=self.token))


def outputs(path):
    """The key=value lines that update-from-template.mjs appends."""
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return dict(line.rstrip("\n").split("=", 1) for line in f if "=" in line)


def run(repo, sh, work, dry_run=False):
    """Opens the update PR of `repo`; returns the lines to show. `work` is an empty folder of ours."""
    url = f"https://github.com/{G.ORG}/{repo}.git"
    clone = os.path.join(work, "repo")
    sh.git(None, "clone", "--quiet", url, clone, auth=True)
    if not os.path.exists(os.path.join(clone, ".template-version")):
        raise UpdateError(f"{repo} has no .template-version: it does not update from a template")
    if not os.path.exists(os.path.join(clone, "scripts", "update-from-template.mjs")):
        return [f"{repo}: no scripts/update-from-template.mjs; take the update with the update-from-template skill"]

    plan_file = os.path.join(work, "plan.txt")
    sh.node(clone, "scripts/update-from-template.mjs", "--wait-for-canary", "--outputs", plan_file)
    plan = outputs(plan_file)
    if plan.get("state") != "ready":
        more = f", {plan['target']}" if plan.get("target") else ""
        return [f"{repo}: nothing to open ({plan.get('state', 'no state')}{more})"]
    branch, title = plan["branch"], plan["title"]

    found = sh.gh("api", f"repos/{G.ORG}/{repo}/pulls?head={G.ORG}:{branch}&state=all", "--jq", ".[].html_url").split()
    if found:
        return [f"{repo}: a PR of {branch} exists already: {found[0]}"]
    if dry_run:
        return [f"{repo}: would open {title} on {branch} (dry run)"]

    sh.git(clone, "switch", "-c", branch)
    body, applied = os.path.join(work, "body.md"), os.path.join(work, "apply.txt")
    sh.node(clone, "scripts/update-from-template.mjs", "--apply", "--report", body, "--outputs", applied)
    needs_agent = outputs(applied).get("needs_agent") == "true"

    bot_id = sh.gh("api", f"users/{BOT}%5Bbot%5D", "--jq", ".id").strip()
    email = f"{bot_id}+{BOT}[bot]@users.noreply.github.com"
    sh.git(clone, "config", "user.name", f"{BOT}[bot]")
    sh.git(clone, "config", "user.email", email)
    sh.git(clone, "add", "-A")
    sh.git(clone, "commit", "-q", "-m", title)

    lines = []
    # A run that failed after its push leaves a branch without a PR. Replace it when every commit on it is the app's;
    # a person's commits are never overwritten.
    old = sh.git(clone, "ls-remote", url, f"refs/heads/{branch}", auth=True).split("\t")[0].strip()
    if old:
        sh.git(clone, "fetch", "-q", url, old, auth=True)
        authors = set(sh.git(clone, "log", "--format=%ae", f"origin/{BASE}..{old}").split())
        if authors and authors != {email}:
            raise UpdateError(f"the branch {branch} exists without a PR and has commits of others: "
                              "open its PR by hand, or delete the branch")
        lines.append(f"replaced the branch {branch}, which an earlier run left without a PR")
    sh.git(clone, "push", "-q", f"--force-with-lease=refs/heads/{branch}:{old}", url, f"HEAD:refs/heads/{branch}",
           auth=True)

    sh.gh("label", "create", "template-update", "--repo", f"{G.ORG}/{repo}", "--color", "0E8A16",
          "--description", "An update from the template", "--force")
    labels = ["--label", "template-update"]
    if needs_agent:
        sh.gh("label", "create", "needs-agent", "--repo", f"{G.ORG}/{repo}", "--color", "D93F0B", "--description",
              "An agent finishes it with the update-from-template skill", "--force")
        labels += ["--label", "needs-agent"]
    pr = sh.gh("pr", "create", "--repo", f"{G.ORG}/{repo}", "--base", BASE, "--head", branch, "--title", title,
               "--body-file", body, *labels).strip()
    lines.append(f"opened {pr}")
    if needs_agent:
        lines.append("it needs an agent: conflicts, kept files or upgrade steps (see the PR)")
    else:
        try:
            sh.gh("pr", "merge", pr, "--auto", "--squash")
        except UpdateError:
            lines.append(f"auto-merge could not be turned on for {pr}: merge it by hand once it is approved and green")
    return lines


def update(repo, token, dry_run=False, shell=None):
    """Runs `run` in a temporary folder and removes the folder."""
    work = tempfile.mkdtemp(prefix="factory-update-")
    try:
        return run(repo, shell or Shell(token), work, dry_run)
    finally:
        shutil.rmtree(work, onerror=_writable)
