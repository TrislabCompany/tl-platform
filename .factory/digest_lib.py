# Generated from `tl-product-ideas` (.factory/digest_lib.py), do not edit here.
"""The decisions digest of every repository, and the milestones that a changed decision stops (docs/v3/repositories.md,
section 3).

The digest holds the id, title and public summary of each decision, so a decision counts as changed when one of these
changes. Every milestone that rests on it and is not approved yet first gets a `question` issue, and only then does the
pull request with the new digest open: a change never arrives without its stop.
"""
import hashlib
import os
import re

import builder_lib as B
import finish_lib as F
import notify_lib as N
import plan_lib as P
import state_lib as S
import waves_lib as W
from check_lib import STATUS, SUMMARY, SUMMARY_LENGTH

PATH = "docs/decisions-digest.md"
DECISIONS = "docs/v3/decisions"
HEAD = """# Decisions digest

The decisions that bind this repository, each in one or two sentences. `factory digest` writes this file: never edit it.
The full texts are with the factory's headquarters, which is private.
"""
TITLE = re.compile(r"^# (ADR-\d{3}): (.+?)[ \t]*$", re.M)
ENTRY = re.compile(r"^## ((?:ADR|D)-\d+): (.+)\n\n(.+)$", re.M)  # D-n: a digest from before the new numbers
NOT_IN_STARTERS = re.compile(r"^\|[ \t]*\*\*In starters\*\*[ \t]*\|[ \t]*`?no\b", re.M | re.I)
OURS = "trislab"  # the company, not a product: its site has this id
APPLIES_TO = re.compile(r"^\|[ \t]*\*\*Applies to\*\*[ \t]*\|.*$", re.M)
ROOT_LINK = re.compile(r"\]\(\.\./\.\./\.\./([^)#\s]+)")  # from docs/v3/decisions/ to the top of the headquarters
MOVED = re.compile(r"^\| (D-\d+) \| (\[ADR-\d{3}\].*)$", re.M)


class DigestError(RuntimeError):
    pass


def decisions(files, denied):
    """{id: (title, public summary)} of the decisions that hold. Any problem stops the digest: it becomes public."""
    out, bad = {}, []
    for name, text in sorted(files.items()):
        if not re.match(r"^adr-\d{3}-.+\.md$", name):
            continue
        title, status, summary = TITLE.search(text), STATUS.search(text), SUMMARY.search(text)
        if not title or not status:
            bad.append(f"{name}: no title or no status")
            continue
        if status.group(1) != "decided":
            continue  # open, or superseded by another one
        words = summary.group(1) if summary else ""
        if not words or words.startswith("<") or words == "TBD":
            bad.append(f"{name}: no public summary")
            continue
        if len(words) > SUMMARY_LENGTH:
            bad.append(f"{name}: the public summary has {len(words)} characters, at most {SUMMARY_LENGTH}")
        bad += [f"{name}: {what}: {hit}" for what, hit in denied(f"{title.group(2)}\n{words}")]
        number = title.group(1)
        if number in out:
            bad.append(f"{name}: {number} is there twice")
        out[number] = title.group(2), words
    if bad:
        raise DigestError("\n  ".join(["nothing is written, the decisions have problems:", *bad]))
    if not out:
        raise DigestError("there are no decisions")
    return out


def _names(product, text):
    words = "[- ]".join(map(re.escape, product.split("-")))
    return re.search(rf"(?<![\w-])(?:trislab-(?:saas|webapp)-)?{words}(?![\w-])", text, re.I)


def _binds(text, product):
    """Whether the decision's row `Applies to` links to the product or to its family."""
    row = APPLIES_TO.search(text)
    folder = product["path"].rstrip("/")
    mine = {f"{folder}/README.md", f"{folder.rpartition('/')[0]}/README.md"}
    return bool(row and mine & set(ROOT_LINK.findall(row.group(0))))


def for_repository(files, entries, products, repo):
    """The entries of a repository. A decision marked `In starters: no` binds only some products: it stays out, except in
    the repository of a product that its row `Applies to` links to. None of the entries holds another product's id, also
    with spaces for hyphens, with capitals or as `trislab-saas-<id>`. That check is a net for a forgotten mark, not a
    proof: a repository or working name that differs from the id passes it."""
    own = [p for p in products if p["repo"] == repo]
    skip = set()
    for text in files.values():
        title = TITLE.search(text)
        if title and NOT_IN_STARTERS.search(text) and not any(_binds(text, p) for p in own):
            skip.add(title.group(1))
    out = {n: entry for n, entry in entries.items() if n not in skip}
    others = sorted({p["id"] for p in products} - {p["id"] for p in own} - {OURS})
    bad = [f"{n}: names the product {i}" for n, (title, words) in sorted(out.items()) for i in others
           if _names(i, f"{title}\n{words}")]
    if bad:
        raise DigestError("\n  ".join([f"nothing is written, the digest of {repo} names other products (change the "
                                       "summary, or mark the decision `In starters: no`):", *bad]))
    return out


def per_repository(files, entries, repos, products):
    """{repo: its entries}. `products` gives the products and sites of the catalogs, as {id, repo, path}."""
    known = products()
    if not known:
        raise DigestError("the catalogs name no product, so a digest cannot be checked")
    return {repo: for_repository(files, entries, known, repo) for repo in repos}


def _id(number):
    """ADR-002 and D-2 are the same decision."""
    return re.sub(r"^D-0+", "D-", number)


def moved(text):
    """{old id: [new ids]} from the map of the old numbers (docs/v3/decisions/map.md). The first is its place; the others
    took over some of its rules."""
    return {_id(old): list(dict.fromkeys(re.findall(r"\[(ADR-\d{3})\]", row))) for old, row in MOVED.findall(text or "")}


def text_of(entries):
    return HEAD + "".join(f"\n## {n}: {title}\n\n{words}\n" for n, (title, words) in sorted(entries.items()))


def parse(text):
    return {_id(n): (title, words) for n, title, words in ENTRY.findall(text or "")}


def changes(old, new, names=None):
    """{id: "is new", "changed" or "no longer holds"}. `names` gives an old number its new ones, so a decision that only got
    a new number is no change, and one that was merged from several is."""
    before = {}
    for n, entry in old.items():
        before.setdefault((names or {}).get(n, [n])[0], []).append(entry)
    out = {n: "is new" if n not in before else "changed" for n in new if before.get(n) != [new[n]]}
    return dict(sorted({**out, **{n: "no longer holds" for n in before if n not in new}}.items()))


def _named(numbers):
    return ", ".join(numbers)


def stops(plan, state, changed, names=None):
    """[(milestone, the changed decisions it rests on)] of the milestones that are not approved yet."""
    out = []
    for mid, m in plan["milestones"].items():
        rests = {n for d in m["decisions"] for n in (names or {}).get(_id(d), [_id(d)])}
        mine = [n for n in changed if n in rests]
        if mine and state["milestones"].get(mid) != S.APPROVED:
            out.append((mid, mine))
    return out


def question(mid, mine, entries, changed, mark):
    rows = [f"- **{n}** {changed[n]}" + (f": {entries[n][1]}" if n in entries else "") for n in mine]
    return "\n".join([f"Milestone: {mid}", f"Digest: {mark}", "", f"{mid} rests on decisions that have changed:", "", *rows,
                      "", "Nothing new starts in this milestone while this issue is open. Either its spec still holds, and a "
                      "person closes this issue, or a spec pull request adapts it first.", ""])


def look(wave, workspace, gh, entries, names=None):
    """(the digest on main, what changed, the milestones that stop, the open specs) of one repository."""
    plan, state = W.read(wave, workspace, gh)  # also fetches main
    if state and state["error"]:
        raise DigestError(f"{wave['repo']}: {state['error']}")
    folder, name = os.path.split(PATH)
    old = P.read_ref(os.path.join(workspace, wave["repo"]), "origin/main", folder).get(name)
    if old is None:  # its first digest: the specs were written from the full texts, so nothing stops
        return old, changes({}, entries), [], []
    changed = changes(parse(old), entries, names)
    specs = [p for p in gh.pulls(wave["repo"]) if not p["merged"] and p["branch"].startswith("spec-")] if changed else []
    return old, changed, stops(plan, state, changed, names) if plan else [], specs


def _lines(repo, old, changed, stopped, specs, same):
    if same:
        return [f"{repo}: up to date"]
    if old is None:
        return [f"{repo}: has no digest yet ({len(changed)} decisions)"]
    out = [f"{repo}: " + (", ".join(f"{n} {how}" for n, how in changed.items()) or "only the form of the file changes")]
    out += [f"  stops {mid}, which rests on {_named(mine)}" for mid, mine in stopped]
    return out + [f"  #{p['number']} is an open spec: check that it fits {_named(changed)}" for p in specs]


def show(waves, workspace, gh, entries, names=None):
    """What --write would do in each repository; changes nothing."""
    out = []
    for w in waves:
        seen = look(w, workspace, gh, entries, names)
        out += _lines(w["repo"], *seen, seen[0] == text_of(entries))
    return out


def write(wave, workspace, gh, entries, names=None, conf=None, factory_gh=None):
    """Opens the questions and then the pull request. A run that failed half way is run again. `factory_gh` writes both:
    GitHub notifies nobody of an issue that they opened themselves, and nobody approves their own pull request."""
    repo, text = wave["repo"], text_of(entries)
    old, changed, stopped, specs = look(wave, workspace, gh, entries, names)
    out = _lines(repo, old, changed, stopped, specs, old == text)
    if old == text:
        return out
    mark = hashlib.sha256(f"{old}\0{text}".encode("utf-8")).hexdigest()[:10]  # of this change, so never used twice
    branch, mine_open = f"digest-{mark}", None
    for p in gh.pulls(repo):
        if not p["merged"] and p["branch"] == branch:
            mine_open = p["url"]
        elif not p["merged"] and p["branch"].startswith("digest-"):
            raise DigestError(f"#{p['number']} of {repo} holds an older digest: merge or close it first")
    asked = [i for i in gh.issues(repo, "question") if f"Digest: {mark}" in (i["body"] or "").splitlines()]
    for mid, mine in stopped:
        if any(S.milestone_of(i) == mid for i in asked):
            continue  # by a run that failed later
        url = N.tell(factory_gh or gh, conf or {}, repo, f"{mid}: {_named(mine)} changed",
                     question(mid, mine, entries, changed, mark), "question")
        out.append(f"  asked: {url}")
    if mine_open:
        return [*out, f"  the pull request is open already: {mine_open}"]
    clone, title = os.path.join(workspace, repo), "docs: update the decisions digest"
    app = factory_gh or gh  # the commit and the pull request are the app's: a main clone's identity is a person's, or none
    if branch not in B.branches(clone)[1]:
        F.push(clone, branch, {PATH: text}, title, getattr(app, "git_options", ()))
    rows = []
    for n, how in changed.items():
        held = [mid for mid, mine in stopped if n in mine]
        rows.append(f"- {n} {how}" + (f" (stops {', '.join(held)})" if held else ""))
    body = "\n".join(["What changed since the last digest:", "", *(rows or ["- only the form of the file"]), "",
                      f"`factory digest` generated `{PATH}` from the public summaries. Nothing else changes.", ""])
    return [*out, f"  opened: {app.create_pull(repo, branch, title, body, draft=False)}"]
