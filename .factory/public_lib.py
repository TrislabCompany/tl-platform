# Generated from `tl-product-ideas` (.factory/public_lib.py), do not edit here.
"""`factory check --public`: no private data in a backlog that becomes public (docs/v3/repositories.md, section 3).

The private list is read from the headquarters' clone each time and never written anywhere: the clients and their domains
from the catalogs, the contacts from the intakes, the prices from pricing.yaml and every cost.md. Names are compared
without capitals and accents. A false alarm costs a rewording; a person can also allow a word in docs/private-words.yaml.
"""
import os
import re
import subprocess
import unicodedata

import yaml

import plan_lib as P
from waves_lib import git

WORDS = "docs/private-words.yaml"
PEOPLE = ("people.contact_name", "people.decision_maker", "people.content_owner", "people.reviewer")
US = "trislab"
MAIL = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
MAIL_FINE = re.compile(r"(^|\.)(example(\.\w+)?|test|localhost|invalid)$")
SSH_USERS = {"git@github.com"}  # an SSH remote, not a mailbox
PHONE = re.compile(r"(?<![\w+])\+\d(?:[ ()/-]{0,2}\d){7,13}(?!\w)")
NUMBER = r"\d+(?:[., \u00a0\u202f]\d{3})*(?:[.,]\d{1,2})?|\d+(?:[.,]\d+)?"
MONEY = re.compile(rf"(?:€|\beur\b|\beuros?\b)\s*(?P<a>{NUMBER})(?![\w])|(?<![\w.,])(?P<b>{NUMBER})\s*(?:€|eur\b|euros?\b)", re.I)


def fold(text):
    """Lower case without accents, so that Žlička and zlicka are the same."""
    text = unicodedata.normalize("NFKD", str(text).replace("đ", "d").replace("Đ", "D"))
    return "".join(c for c in text if not unicodedata.combining(c)).casefold()


def amount(text):
    """2,640 and 2.640,00 and 2640 as the same number."""
    text = re.sub(r"\s", "", text)
    m = re.match(r"^(.*?)(?:[.,](\d{1,2}))?$", text)
    return float(re.sub(r"[.,]", "", m.group(1)) + "." + (m.group(2) or "0"))


# ---------------------------------------------------------------- the private list
def _client_words(name):
    """`Žlička (law office)` is Žlička; `Žlička (Blue Hill)` is both, because Blue Hill is a name too. The examples here are
    invented: this file is copied into public repositories."""
    main, inner = re.sub(r"\(.*?\)", " ", name).strip(), re.findall(r"\((.*?)\)", name)
    main = re.sub(r",?\s+(d\.\s?o\.\s?o\.|s\.\s?p\.)$", "", main)
    return [w for w in [main, *(i.strip() for i in inner if i.strip()[:1].isupper())] if w]


def _people(value):
    """The names in an answer, which may be a sentence: two or more capitalised words, or an answer of one word."""
    out = []
    for text in value if isinstance(value, list) else [value]:
        text, names = str(text or "").strip(), [[]]
        for token in re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)*|[^\w\s]", text):
            if token[0].isupper():
                names[-1].append(token)
            elif names[-1]:
                names.append([])
        out += [" ".join(n) for n in names if len(n) > 1] or ([text] if re.match(r"^\w+$", text) else [])
    return out


def _numbers(tree):
    """Every amount in euro under the key `trislab` of pricing.yaml."""
    out = []
    for k, v in tree.items():
        if isinstance(v, dict):
            out += _numbers(v)
        elif "eur" in k and isinstance(v, (int, float)):
            out.append(float(v))
    return out


def load(clone, ref, repo=None, folder=None):
    """{"words": {folded word: what it is}, "amounts": set} from a commit of the headquarters. The client that owns the
    repository `repo`, or the product with the backlog `folder`, is no secret there; its contacts and prices are."""
    texts = {}
    for part in ("product-website", "product-webapp", "product-saas"):
        texts.update({f"{part}/{n}": t for n, t in P.read_ref(clone, ref, part, ("intake.yaml", "catalog.yaml", "cost.md")).items()})
    for name in ("docs/pricing.yaml", WORDS):
        if git(clone, "ls-tree", "--name-only", ref, "--", name):
            texts[name] = git(clone, "show", f"{ref}:{name}")
    words, own, amounts = {}, set(), set()
    for rel, key in (("product-website/catalog.yaml", "websites"), ("product-webapp/catalog.yaml", "webapps")):
        for e in (yaml.safe_load(texts.get(rel, "")) or {}).get(key) or []:
            client = str(e.get("client") or "")
            if fold(client).startswith(US):
                continue
            mine = {fold(w): "a client's name" for w in _client_words(client)}
            mine |= {fold(e[k]): "a client's domain" for k in ("domain", "hostname") if e.get(k)}
            words |= mine
            if repo and e.get("repo") == repo or folder and folder.startswith(str(e.get("path") or "?")):
                own |= set(mine)
    for name, text in texts.items():
        if name.endswith("/intake.yaml"):
            answers = (yaml.safe_load(text) or {}).get("answers") or {}
            company = (answers.get("company.name") or {}).get("value")
            if fold(company or "").startswith(US):
                continue  # our own people sign decisions in public
            for q in PEOPLE:
                words |= {fold(p): "a contact's name" for p in _people((answers.get(q) or {}).get("value")) if fold(p) != US}
        elif name.endswith("/cost.md"):
            table = "\n".join(x for x in P.section(text, "Summary").splitlines() if x.startswith("|"))
            amounts |= {amount(n) for n in re.findall(rf"(?<![\w.,`-])(?:{NUMBER})(?![\w.,`])", table)}
    amounts |= set(_numbers((yaml.safe_load(texts.get("docs/pricing.yaml", "")) or {}).get("trislab") or {}))
    extra = yaml.safe_load(texts.get(WORDS, "")) or {}
    words |= {fold(w): "a private word" for w in extra.get("deny") or []}
    allowed = {fold(w) for w in extra.get("allow") or []} | own
    words = {w: what for w, what in words.items() if w not in allowed}
    if not words or not amounts - {0.0}:
        raise ValueError(f"the private list of {clone} is empty: nothing can be compared with it")
    return {"words": words, "amounts": amounts - {0.0}}


def find(text, private):
    """[(what it is, the words)] of the private data in a text."""
    flat, out = fold(text), []
    for word, what in private["words"].items():
        # `Blue Hill` is also blue-hill and bluehill
        pattern = r"[\s_.-]*".join(re.escape(part) for part in re.split(r"[\s_-]+", word) if part)
        m = re.search(rf"(?<![^\W_]){pattern}(?![^\W_])", flat)
        if m:
            out.append((what, m.group(0)))
    out += [("an e-mail address", m.group(0)) for m in MAIL.finditer(text)
            if not MAIL_FINE.search(m.group(1).lower()) and m.group(0).lower() not in SSH_USERS
            and any(c.isalpha() for c in m.group(1).rsplit(".", 1)[-1])]  # not `package@1.2.3`
    out += [("a phone number", m.group(0)) for m in PHONE.finditer(text)]
    out += [("one of our prices", m.group(0).strip()) for m in MONEY.finditer(text)
            if amount(m.group("a") or m.group("b")) in private["amounts"]]
    return out


# ---------------------------------------------------------------- what would become public
def added(diff):
    """[(commit or None, path, line number, text)] of the added lines in the output of `git diff -U0` or `git log -p -U0`."""
    out, commit, path, left, right, at = [], None, None, 0, 0, 0
    for line in diff.split("\n"):
        if left or right:
            if line.startswith("+"):
                out.append((commit, path, at, line[1:]))
                at, right = at + 1, right - 1
            elif line.startswith("-"):
                left -= 1
            continue
        if line.startswith("commit "):
            commit = line.split()[1]
        elif line.startswith("+++ "):
            path = line[6:].rstrip("\t")
        m = re.match(r"^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", line)
        if m:
            left, at, right = int(m.group(1) or 1), int(m.group(2)), int(m.group(3) or 1)
    return out


def _git(top, *args):
    """git's answer as it is: a line of a file may start or end with spaces."""
    r = subprocess.run(["git", "-C", top, "-c", "core.quotepath=off", *args], capture_output=True, timeout=120)
    if r.returncode:
        raise OSError(r.stderr.decode("utf-8", "replace").strip()[:200])
    return r.stdout.decode("utf-8", "replace")


def check(top, folder, base, private):
    """The private data that this branch adds to a backlog, as lines. A push publishes every commit, so a line that a later
    commit took away counts too."""
    how = ("-U0", "--no-color", "--no-ext-diff", "--no-textconv", "--no-renames", "--text", "--src-prefix=a/", "--dst-prefix=b/")
    now = added(_git(top, "diff", *how, base, "--", folder))
    for name in _git(top, "ls-files", "-z", "--others", "--exclude-standard", "--", folder).split("\0"):
        if name:
            with open(os.path.join(top, name), encoding="utf-8", errors="replace") as f:
                now += [(None, name, n, x) for n, x in enumerate(f.read().split("\n"), 1)]
    there = {(path, text) for _, path, _, text in now}
    before = [x for x in added(_git(top, "log", "-p", "--format=commit %h", *how, f"{base}..HEAD", "--", folder))
              if (x[1], x[3]) not in there]
    out = [f"{path}: its name holds {what}: {hit}" for path in dict.fromkeys(x[1] for x in now + before)
           for what, hit in find(path, private)]
    out += [f"{path}:{n}: {what}: {hit}" for _, path, n, text in now for what, hit in find(text, private)]
    out += [f"{path}: {what}: {hit}, in the commit {commit}; the push would publish it, so rewrite that commit"
            for commit, path, _, text in before for what, hit in find(text, private)]
    return list(dict.fromkeys(out))
