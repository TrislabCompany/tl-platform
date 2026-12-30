# Generated from `tl-product-ideas` (.factory/tag_lib.py), do not edit here.
"""`factory tag`: a module's release tag, made by the factory app (ADR-034).

An agent never pushes a tag with git. This command makes one only when nothing speaks against it: the form
`<module>/v<x.y.z>[-rc.<n>]`, a commit that a merged pull request put on main with green checks, a version that is higher
than every released one of the module and not there yet. A module that release-please releases is refused: its release pull request
tags it.
"""
import json
import re

import github_lib as G

TAG = re.compile(r"^(?P<module>[a-z0-9][a-z0-9.-]*)/v(?P<version>(?:0|[1-9]\d*)(?:\.(?:0|[1-9]\d*)){2})"
                 r"(?:-rc\.(?P<rc>[1-9]\d*))?$")


class TagError(RuntimeError):
    pass


def release_please_modules(config):
    """The tag components that release-please owns, from the text of release-please-config.json (None: no file). A
    component-less package owns the plain `v*` tags."""
    if not config:
        return set()
    top = json.loads(config)
    out = set()
    for package in top.get("packages", {}).values():
        named = package.get("include-component-in-tag", top.get("include-component-in-tag", True))
        out.add(package.get("component") if named else None)
    return out


def _number(version):
    return tuple(map(int, version.split(".")))


def judge(name, existing, please, checks):
    """Why the tag `name` may not be made, or None. `existing`: every tag name of the repository; `please`: the modules
    of release-please; `checks`: [(name, conclusion or None while it runs)] of the merged pull request whose merge commit
    is to be tagged, or None when no pull request merged that commit into main."""
    m = TAG.match(name)
    if not m:
        return f"{name}: a module's tag is <module>/v<x.y.z> or <module>/v<x.y.z>-rc.<n>"
    module, version, rc = m.group("module"), _number(m.group("version")), m.group("rc")
    if module in please:
        return f"release-please releases {module}: merge its release pull request, which makes the tag"
    if name in existing:
        return f"{name} is there already: a tag is never moved or reused, a fix is a new version"
    released = [_number(t.group("version")) for t in map(TAG.match, existing)
                if t and t.group("module") == module and not t.group("rc")]
    if released and version <= max(released):
        return f"{name} is not higher than {module}/v{'.'.join(map(str, max(released)))}"
    if rc:
        earlier = [int(t.group("rc")) for t in map(TAG.match, existing)
                   if t and t.group("module") == module and t.group("rc") and _number(t.group("version")) == version]
        if earlier and int(rc) <= max(earlier):
            return f"{name} is not higher than the release candidate rc.{max(earlier)}"
    if checks is None:
        return "no merged pull request made this commit of main: a tag goes only on the merge commit of one"
    bad = sorted({n for n, conclusion in checks if conclusion is None or conclusion.upper() in G.RED})
    if bad:
        return f"the pull request's checks are not all green: {', '.join(bad)[:200]}"
    if not any((conclusion or "").upper() == "SUCCESS" for _, conclusion in checks):
        return "the pull request has no green check, so nothing says that the commit is good"
    return None


def make(repo, name, gh, sha=None, dry_run=False):
    """Makes the annotated tag `name` on `sha` (main's head when None); returns the lines to show."""
    sha = gh.commit_of(repo, sha or "main")
    why = judge(name, gh.tag_names(repo), release_please_modules(gh.file(repo, "release-please-config.json")),
                gh.merged_checks(repo, sha))
    if why:
        raise TagError(why)
    if dry_run:
        return [f"{repo}: would tag {sha[:7]} as {name} (dry run)"]
    gh.create_release_tag(repo, name, sha)
    return [f"{repo}: tagged {sha[:7]} as {name}"]
