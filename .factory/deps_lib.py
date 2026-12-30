# Generated from `tl-product-ideas` (.factory/deps_lib.py), do not edit here.
"""`factory deps`: the latest release of every dependency that is old enough (docs/v3/quality-gates.md, section 7).

It reads and changes the versions that stand in a repository's files: NuGet packages and .NET tools, npm packages, and
GitHub Actions with the reusable workflows. Our own packages are dated by the releases of their repository. What it cannot
date, such as container images, it names for the builder. It never goes down a version, and a version that cannot be read
stays as it is.
"""
import concurrent.futures
import datetime as dt
import fnmatch
import functools
import gzip
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

import github_lib as G
from waves_lib import git

NUMBER = re.compile(r"^(\d+(?:\.\d+){0,3})(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$")
NUGET = re.compile(r"<(?:PackageVersion|PackageReference|GlobalPackageReference)\b[^>]*?\bInclude=\"(?P<name>[^\"]+)\"[^>]*?"
                   r"\bVersion(?:Override)?=\"(?P<version>[^\"]+)\"", re.S)
PROPERTY = re.compile(r"^\$\((\w+)\)$")
RANGE = re.compile(r"^([\^~]?)(\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)$")
USES = re.compile(r"^[ \t]*(?:-[ \t]+)?uses:[ \t]*(?P<name>[\w.-]+/[\w.-]+)(?P<path>/[^@\s]+)?@(?P<ref>[^\s#]+)"
                  r"(?:[ \t]+#[ \t]*(?P<note>\S+))?", re.M)
TAG = re.compile(r"^(?P<before>(?:[\w.-]+/)?v?)(?P<version>\d+(?:\.\d+){0,2})$")
SHA = re.compile(r"^[0-9a-f]{40}$")
BY_HAND = ("Dockerfile", "docker-compose*.yml", "compose*.yaml", "global.json", ".nvmrc", "*.tf", "requirements*.txt",
           "pyproject.toml")


class DepsError(RuntimeError):
    pass


def key(version):
    """What versions are sorted by, a pre-release before its release; None when it is no version."""
    m = NUMBER.match(version)
    if not m:
        return None
    numbers = [int(n) for n in m.group(1).split(".")]
    pre = tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in (m.group(2) or "").split(".") if p)
    return tuple(numbers + [0] * (4 - len(numbers))), not pre, pre


# ---------------------------------------------------------------- what the registries answer
def _get(url):
    request = urllib.request.Request(url, headers={"Accept-Encoding": "gzip", "User-Agent": "deps-check"})
    try:
        with urllib.request.urlopen(request, timeout=60) as r:
            raw = r.read()
        return json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)
    except (OSError, EOFError, ValueError) as e:  # an HTTP error is an OSError
        raise DepsError(f"no answer ({e})") from None


class Registry:
    """{version: the day it was published} of a dependency."""

    def __init__(self, conf, gh, get=_get):
        self.own, self.gh, self.get = conf["own_packages"], gh, get

    @functools.lru_cache(maxsize=None)
    def versions(self, kind, name):
        try:
            repo = next((r for pattern, r in self.own.items() if fnmatch.fnmatchcase(name, pattern)), None)
            if repo:
                return {t[1:]: day for t, day in self.gh.releases(f"{G.ORG}/{repo}") if G.VERSION.match(t) and t[0] == "v"}
            if kind == "action":
                return dict(self.gh.releases(name))
            return self._npm(name) if kind == "npm" else self._nuget(name)
        except G.GitHubError as e:
            raise DepsError(str(e)) from None
        except (KeyError, TypeError, AttributeError):
            raise DepsError("the answer of the registry has another form than expected") from None

    def _npm(self, name):
        got = self.get("https://registry.npmjs.org/" + urllib.parse.quote(name, safe="@"))
        top = key(got["dist-tags"]["latest"])  # a higher version is one its authors do not recommend yet
        return {v: got["time"][v][:10] for v, one in got["versions"].items()
                if v in got["time"] and not one.get("deprecated") and key(v) and key(v) <= top}

    def _nuget(self, name):
        out = {}
        base = "https://api.nuget.org/v3/registration5-gz-semver2/"
        for page in self.get(f"{base}{urllib.parse.quote(name.lower())}/index.json")["items"]:
            for e in (x["catalogEntry"] for x in page.get("items") or self.get(page["@id"])["items"]):
                if e.get("listed", True) and not e.get("deprecation"):
                    out[e["version"].split("+")[0]] = e["published"][:10]
        return out


# ---------------------------------------------------------------- the files
def _spot(kind, names, rel, span, now, version, **more):
    return {"kind": kind, "names": names, "file": rel, "span": span, "now": now, "version": version, **more}


def _nuget(rel, text):
    out, shared = [], {}
    for m in NUGET.finditer(text):
        of = PROPERTY.match(m.group("version"))
        if of:
            shared.setdefault(of.group(1), []).append(m.group("name"))
        else:
            out.append(_spot("nuget", [m.group("name")], rel, m.span("version"), m.group("version"), m.group("version")))
    for prop, names in shared.items():
        m = re.search(rf"<{prop}>([^<]+)</{prop}>", text)
        if m:
            out.append(_spot("nuget", list(dict.fromkeys(names)), rel, m.span(1), m.group(1), m.group(1), label=prop))
    return out


def _json(rel, text, block, kind, pick=None):
    """The versions in the object `block` of a JSON file, with their place in the text."""
    out, start = [], re.search(rf'"{block}"\s*:\s*\{{', text)
    for name, value in (json.loads(text.lstrip("\ufeff")).get(block) or {}).items():
        value = value.get(pick) if pick else value
        m = start and re.compile(rf'"{re.escape(name)}"\s*:\s*' + (rf'\{{[^}}]*?"{pick}"\s*:\s*' if pick else "")
                                 + rf'"({re.escape(str(value))})"').search(text, start.end())
        of = RANGE.match(str(value))
        if m:
            out.append(_spot(kind, [name], rel, m.span(1), value, of.group(2) if of else "", before=of.group(1) if of else ""))
    return out


def _actions(rel, text):
    out = []
    for m in USES.finditer(text):
        sha = bool(SHA.match(m.group("ref")))
        now = (m.group("note") or "") if sha else m.group("ref")
        tag = TAG.match(now)
        if not sha and not tag:
            continue  # a branch, such as our own workflows at @main
        end = m.end("note") if sha and m.group("note") else m.end("ref")
        out.append(_spot("action", [m.group("name")], rel, (m.start("ref"), end), now or m.group("ref")[:7],
                         tag.group("version") if tag else "", before=tag.group("before") if tag else "", sha=sha))
    return out


def scan(top):
    """(every version in the files that git knows, the files that a builder looks at by hand)."""
    spots, by_hand = [], []
    for rel in git(top, "ls-files").splitlines():
        name = rel.rsplit("/", 1)[-1]
        read = None
        if name.endswith((".props", ".targets", ".csproj")):
            read = _nuget
        elif name == "package.json":
            def read(rel, text):
                return _json(rel, text, "dependencies", "npm") + _json(rel, text, "devDependencies", "npm")
        elif name == "dotnet-tools.json":
            def read(rel, text):
                return _json(rel, text, "tools", "nuget", "version")
        elif re.search(r"(^|/)\.github/.+\.ya?ml$", rel) or name in ("action.yml", "action.yaml"):
            read = _actions
        elif any(fnmatch.fnmatchcase(name, p) for p in BY_HAND):
            by_hand.append(rel)
        if read and os.path.exists(os.path.join(top, rel)):
            with open(os.path.join(top, rel), encoding="utf-8", newline="") as f:
                text = f.read()
            try:
                spots += read(rel, text)
            except (ValueError, AttributeError) as e:
                raise DepsError(f"{rel} cannot be read: {e}") from None
    return spots, by_hand


# ---------------------------------------------------------------- what moves
def choose(spot, versions, until):
    """(the version to take or None, a note). `versions` has one {version: day} for each package that shares the version."""
    now, before = key(spot["version"]), spot.get("before", "") if spot["kind"] == "action" else ""
    if not now:
        return None, f"{spot['now']} is no plain version"
    real = [{v[len(before):]: day for v, day in one.items() if v.startswith(before)} for one in versions]
    every = {v for v in real[0] if key(v) and all(v in one for one in real)}
    steady = {v for v in every if key(v)[1] or not now[1]}  # a pre-release only for what is on one
    higher = sorted((v for v in steady if key(v) > now), key=key)
    old = [v for v in higher if max(one[v] for one in real) <= until.isoformat()]
    if old:
        return old[-1], None
    if higher:
        return None, f"{higher[-1]} is too young"
    return None, None if any(key(v) == now for v in every) or spot["kind"] == "action" and every else "no release of it was found"


def plan(top, registry, today, days):
    """([(spot, new text or None, note)], what to do by hand, whether something could not be read)."""
    spots, by_hand = scan(top)
    until, asked, failed = today - dt.timedelta(days=days), {}, False

    def ask(what):
        try:
            return what, registry.versions(*what)
        except DepsError as e:
            return what, e

    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        asked = dict(pool.map(ask, dict.fromkeys((s["kind"], n) for s in spots for n in s["names"])))
    rows, commits = [], {}
    for s in spots:
        answers = [asked[s["kind"], n] for n in s["names"]]
        wrong = next((a for a in answers if isinstance(a, DepsError)), None)
        if wrong:
            rows.append((s, None, f"cannot be read: {wrong}"))
            failed = True
            continue
        version, note = choose(s, answers, until)
        new = version and s.get("before", "") + version
        if new and s.get("sha"):
            try:
                at = s["names"][0], new
                commits[at] = commits.get(at) or registry.gh.commit(*at)
                new = f"{commits[at]} # {new}"
            except G.GitHubError as e:
                new, note, failed = None, f"the commit of {new} cannot be read: {e}", True
        rows.append((s, new, note))
    return rows, by_hand, failed


def write(top, rows):
    """Puts the new versions into the files, and returns the files."""
    files = {}
    for s, new, _ in rows:
        if new:
            files.setdefault(s["file"], []).append((s["span"], new))
    for rel, edits in files.items():
        path = os.path.join(top, rel)
        with open(path, encoding="utf-8", newline="") as f:
            text = f.read()
        for (start, end), new in sorted(edits, reverse=True):
            text = text[:start] + new + text[end:]
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)
    return list(files)


def lines(rows, by_hand, until, written):
    """The report: each change and each note once, however many files it is in."""
    moved, kept, same = {}, {}, 0
    for s, new, note in rows:
        name = s.get("label") or s["names"][0]
        if new:
            moved.setdefault(f"  {name}: {s['now']} -> {new.split(' # ')[-1]}", set()).add(s["file"])
        elif note:
            kept.setdefault(f"  {name}: stays at {s['now']}: {note}", set()).add(s["file"])
        else:
            same += 1

    def show(found):
        return [f"{line}  ({next(iter(files)) if len(files) == 1 else f'{len(files)} files'})"
                for line, files in sorted(found.items(), key=lambda kv: kv[0].lower())]
    out = [f"deps: {len(moved)} to move" + (", written" if written and moved else "") + f"; {same} places are up to date "
           f"(releases until {until})", *show(moved)]
    if kept:
        out += [f" not moved: {len(kept)}", *show(kept)]
    if by_hand:
        out += [f" by hand, with the same age: {', '.join(by_hand[:12])}"
                + (f" and {len(by_hand) - 12} more" if len(by_hand) > 12 else "")]
    folders = sorted({os.path.dirname(s["file"]) or "." for s, new, _ in rows if new and s["file"].endswith("package.json")})
    if written and folders:
        out += [" then bring the lock file up to date, also without a younger release:",
                *(f"  (cd {f} && npm install --before={until})" for f in folders)]
    return out
