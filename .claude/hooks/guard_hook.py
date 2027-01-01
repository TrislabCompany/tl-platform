# Generated from `tl-product-ideas` (scripts/guard_hook.py), do not edit here.
"""PreToolUse hook for builder sessions (ADR-033, docs/v2/factory-lanes.md section 4.5). Copy the entry from
docs/v2/hooks-template.md into a repository's .claude/settings.json. Reads the tool call as JSON on stdin; exit 2
with a message on stderr refuses it.

Refuses: `gh pr merge`, from every session: a person merges, or the factory's workflows do. Also refuses: a forced `git push` or `git worktree remove`, wherever the flag stands; an
edit inside a main clone (work happens in a worktree); an edit outside the Allowed paths of the TASK.md in the
worktree; an edit in a worktree whose TASK.md names another teammate than the call's agent_type; a Bash command that
writes a file (sed -i, >, >>, tee) where an edit would be refused; a heavy run (dotnet test, playwright, docker build,
docker compose up --build) while the session holds no slot, see `product.py slot`. The slot rule applies only in a
workspace that has the tl-product-ideas clone next to the repository; a clone elsewhere runs heavy freely.
A call that the hook cannot check, because it fails itself, is refused too.
v3 of the software factory adds: a merge by `gh api`, from every session; a tag or release by `gh api` or `gh release`
from a role or the factory app; `factory merge`,
`release`, `tick` or `timer` from a builder; an agent started by a role that may not start it (MAY_START).
v3 (ADR-034, docs/v3/quality-gates.md) adds: a push to `main` is refused; `factory token verifier`, reading an app's key
(`cmdkey`, the Credential Manager, `key_lib`) and any `gh auth` command are refused, as is `factory rollback` (a person's);
a push in a repository with `.factory/factory.py` runs `check --public` first and is refused when it fails; an allowed
in a worktree that acts as the factory app (`factory identity`), a writing `gh pr|issue|label` without
`factory gh` is refused; a lead, builder or worktree of the app pushes no tag with git (`factory tag` makes it); a path may hold `*` (one folder) and `**` (across folders); a write target that starts with a shell variable is judged by
what the variable holds, and allowed when it cannot be known (a quoted target is missed as well).
A teammate's calls carry the lead's cwd, so a Bash command's folder comes from its leading `cd <folder> &&` (a heavy
run also from `-C <folder>`), else from cwd. A write outside any worktree with a TASK.md (/dev/null, temp folders) is
allowed.
"""

import itertools
import json
import os
import re
import shlex
import subprocess
import sys
import urllib.parse

HEAVY = re.compile(
    r"\b(dotnet\s+test|playwright\s+test|docker\s+build|docker\s+compose\s+up\b.*--build|npx\s+playwright)"
)
# a heavy run that takes its own slot: `factory.py slot run <folder> -- <command>`, up to the end of that command
OWN_SLOT = re.compile(r"(?:factory|product)\.py[\"']?\s+slot\s+run\s+(\"[^\"]*\"|'[^']*'|\S+)\s+--[ \t][^;&|\n]*")
SCRIPT_PATH = re.compile(r"[\"'][^;&|\n]*(?:factory|product)\.py[\"']")  # a quoted path of the script stays readable
# what the shell reads as one piece: an escaped character, a quoted text, a comment
SHELL_PIECE = re.compile(r"\\.|\"(?:\\.|[^\"\\])*\"|'[^']*'|(?<![^\s;&|(])#[^\n]*", re.S)
RUNS_FIRST = re.compile(r"\$\(|`|[<>]\(|\$'")  # the shell runs these before `slot run` has its slot


def without_own_slot(cmd):
    """The command without each part that runs under its own slot. Where such a part ends is found with quoted texts and
    escaped characters hidden, so that `-- bash -c "a && b"` is one part and a quote cannot hide the next command."""
    cmd = cmd.replace("\\\r\n", " ").replace("\\\n", " ")  # a line that goes on

    def hide(m):
        piece = m[0]
        return piece if len(piece) < 2 or SCRIPT_PATH.fullmatch(piece) else piece[0] + "x" * (len(piece) - 2) + piece[-1]
    hidden = SHELL_PIECE.sub(hide, cmd)
    out, end = [], 0
    for m in OWN_SLOT.finditer(hidden):
        if not RUNS_FIRST.search(cmd[m.start():m.end()]):
            out.append(cmd[end:m.start()])
            end = m.end()
    return " ".join([*out, cmd[end:]])
MERGE = re.compile(r"\bgh\s+pr\s+merge\b")
# a line that finish_lib reads as an answer; one that is only mentioned in a sentence is none
UAT_COMMENT = re.compile(r"^\s*uat-(?:accept|reject|reverted|round|void):", re.M)
ISSUE_COMMENTS = re.compile(r"issues/(?:comments/|[^/\s]+/comments\b)")
ISSUE = re.compile(r"(?:repos/([\w.-]+/[\w.-]+)/)?issues/(\d+|[^/]*[$`][^/]*)/?$")
LABELS_OFF = re.compile(r"issues/[^/]+/labels/?$|/labels/(?:uat|[^/]*[$`][^/]*)/?$", re.I)
# the options of `gh api` and `gh label` that take a value, which is no endpoint and no label
API_VALUES = ("-f", "-F", "--field", "--raw-field", "--input", "-H", "--header", "-X", "--method", "-q", "--jq", "-t",
              "--template", "-p", "--preview", "--hostname", "--cache")
LABEL_VALUES = ("-R", "--repo", "-n", "--name", "-c", "--color", "-d", "--description")
ISSUE_VALUES = ("-R", "--repo", "-b", "--body", "-F", "--body-file", "-t", "--title", "-m", "--milestone", "--add-label",
                "--remove-label", "--add-assignee", "--remove-assignee", "--add-project", "--remove-project",
                "--type", "-c", "--comment", "-r", "--reason", "--duplicate-of")
MERGE_VALUES = ("-R", "--repo", "-t", "--subject", "-b", "--body", "-F", "--body-file", "-A", "--author-email",
                "--match-head-commit")
SUBSTITUTION = re.compile(r"\$\(([^()\"'<]*)\)")
VARIABLE = re.compile(r"[$`]")  # what a variable or another command gives is not known here
ISSUE_MUTATION = re.compile(r"\baddComment\b|IssueComment\b|\b(?:delete|transfer|update)Issue\b"
                            r"|\b(?:removeLabelsFrom|clearLabelsFrom)Labelable\b|\b(?:delete|update)Label\b")
ISSUE_VERBS = ("create", "list", "status", "view", "comment", "close", "reopen", "edit", "delete", "transfer", "develop",
               "lock", "unlock", "pin", "unpin")
WRITERS = ("tee", "cp", "mv", "ln", "install", "dd", "curl", "wget")
HEREDOC = re.compile(r"<<-?\s*([\"']?)(\w+)\1([^\n]*)\n(.*?)\n[ \t]*\2(?=\s|\)|\"|$)", re.S)
SHELLS = ("bash", "sh", "zsh", "dash", "script", "eval", "pwsh", "su", "watch", "xargs")
INTERPRETERS = ("python", "python3", "node", "perl", "ruby")
CODE_MARKS = re.compile(r"[\"',\[\]()]")
ARG = r"(\"[^\"]+\"|'[^']+'|[^\s;&|<>]+)"
CD = re.compile(r"^\s*cd\s+" + ARG + r"\s*&&")
DASH_C = re.compile(r"\s-C\s+" + ARG)
REDIRECT = re.compile(r"(?<![=>-])\d?>{1,2}(?!&)\s*" + ARG)
WRITTEN = re.compile(r">\|?\s*" + ARG)
TEE = re.compile(r"\btee\s+(?:-\w+\s+)*" + ARG)
SED = re.compile(r"\bsed\b([^;&|]*)")
QUOTED = re.compile(r"\"[^\"]*\"|'[^']*'")
SHELL_C = re.compile(r"\b(?:(?:ba|z)?sh\s+-\w*c|eval|python3?(?:\.exe)?\s+-c|node\s+-e|pwsh(?:\.exe)?\s+-c\w*)\s+(\"[^\"]*\"|'[^']*')")
GIT = r"\bgit(?:\.exe)?(?:\s+-[Cc]\s+\S+|\s+--?[\w-]+(?:=\S+)?)*\s+"
PUSH = re.compile(GIT + r"push\b([^;&|\n]*)")
FORCE_PUSH = re.compile(r"--force|-[nqdvu46]*f|\+.")  # also --force-with-lease, and +<branch>, which forces one branch
REMOVE = re.compile(GIT + r"worktree\s+remove\b([^;&|\n]*)")
FORCE_REMOVE = re.compile(r"--force|-f")


MAIN_PUSH = re.compile(r"(?:^|[:\s+])(?:refs/heads/)?main$")
IDENTITY = re.compile(r"\bfactory(?:\.py)?\s+token\s+(?:\S+\s+)*verifier\b|\bgh\s+auth\b|\bcmdkey\b|\bkey_lib\b"
                      r"|tl-factory/trislab|Credential\s*Manager|\bCredRead|\bfactory(?:\.py)?\s+rollback\b")


BARE_GH = re.compile(r"(?<!factory\.py )(?<![\w.-])gh\s+(?:pr\s+(?:create|edit|ready|comment|close)"
                     r"|issue\s+(?:create|edit|comment|close)|label\s+create)\b")


def acts_as_app(folder):
    """Whether `factory identity` has made the worktree at folder act as the factory app."""
    r = subprocess.run(["git", "-C", folder, "config", "--get", "factory.identity"], capture_output=True, text=True)
    return r.returncode == 0 and bool(r.stdout.strip())


TAG_REF = re.compile(r"refs/tags/|^--(?:tags|follow-tags|mirror)$|(?:^|[:/])v\d+\.\d+\.\d+(?:-rc\.\d+)?$")


def pushes_tag(cmd):
    """Whether a `git push` in cmd names a tag or a version."""
    plain = code_of(cmd)
    return any(TAG_REF.search(a) for m in PUSH.finditer(plain) for a in m.group(1).split())


def code_of(cmd):
    """The command without the text of quotes that hold a space (a commit message is data), but with the command given
    to `bash -c` or `eval`, which runs."""
    plain = QUOTED.sub(lambda m: '""' if re.search(r"\s", m.group(0)) else m.group(0)[1:-1], cmd.replace("\\\n", " "))
    return plain + " ; " + " ; ".join(code_of(m.group(1)[1:-1]) for m in SHELL_C.finditer(cmd))


def pushes_main(cmd):
    """Whether a `git push` in cmd names main as a branch or as the end of a refspec. A bare `git push` is judged by the
    current branch elsewhere: only a call that says `main` is refused here."""
    plain = code_of(cmd)
    return any(MAIN_PUSH.search(a) for m in PUSH.finditer(plain) for a in m.group(1).split() if not a.startswith("-"))


def forced(cmd):
    """A refusal when cmd forces a git push or a worktree removal, else None. Quoted text with a space in it is data (a
    commit message), except the command given to `bash -c` or `eval`; other quotes are only taken off."""
    for m in SHELL_C.finditer(cmd):
        msg = forced(m.group(1)[1:-1])
        if msg:
            return msg
    plain = QUOTED.sub(lambda m: '""' if re.search(r"\s", m.group(0)) else m.group(0)[1:-1], cmd.replace("\\\n", " "))
    if any(FORCE_PUSH.match(a) for m in PUSH.finditer(plain) for a in m.group(1).split()):
        return "An agent never forces a push: merge origin/main into your branch and push normally, or report it."
    if any(FORCE_REMOVE.match(a) for m in REMOVE.finditer(plain) for a in m.group(1).split()):
        return "An agent never forces a worktree removal: it can delete uncommitted work. Report it."
    return None


def _abs(folder, base):
    """folder (quotes stripped, git-bash /c/x turned into C:/x on Windows) as an absolute path, relative to base. A path
    that starts with a shell variable is expanded; one that stays unknown ($X, $(..), `..`, ~) returns None."""
    f = folder.strip("\"'")
    if "$" in f or "`" in f or f.startswith("~"):
        f = os.path.expandvars(os.path.expanduser(f))
        if "$" in f or "`" in f or f.startswith("~"):
            return None
    if os.name == "nt" and re.match(r"^/[a-zA-Z]/", f):
        f = f[1] + ":" + f[2:]
    return os.path.abspath(os.path.join(base, f))


def _base(cmd, cwd):
    """The folder a command runs in: its leading `cd <folder> &&`, else cwd."""
    m = CD.match(cmd)
    return (_abs(m.group(1), cwd) or cwd) if m else cwd


def write_targets(cmd, cwd):
    """The absolute paths a Bash command writes with sed -i, >, >> or tee. The common forms, not every shell trick.
    Quoted text is blanked first, so a `>` or a sed script inside quotes is no target (a quoted target is missed)."""
    base, plain = _base(cmd, cwd), QUOTED.sub('""', cmd)
    out = [m.group(1) for m in REDIRECT.finditer(plain)] + [m.group(1) for m in TEE.finditer(plain)]
    for m in SED.finditer(plain):
        args = m.group(1).split()
        if not any(a == "--in-place" or re.match(r"-[a-zA-Z]*i", a) for a in args if a.startswith("-")):
            continue
        scripted = any(a in ("-e", "-f") for a in args)
        pos, skip = [], False
        for a in args:
            if skip:
                skip = False
            elif a in ("-e", "-f"):
                skip = True
            elif not a.startswith("-"):
                pos.append(a)
        out += pos if scripted else pos[1:]
    # a `cd` that is not the leading `cd <folder> &&` moves the folder in a way we do not follow: a relative path is unknown
    moved = not CD.match(cmd) and re.search(r"(^|[;&|\n(]\s*)cd\s", plain)
    out = [p for p in out if not (moved and not re.match(r"^(/|~|\$|[a-zA-Z]:)", p))]
    paths = [_abs(p, base) for p in out if p != '""' and not p.startswith("/dev/")]
    return [p for p in paths if p]


def _top(path):
    d = path
    while d and not os.path.isdir(d) and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    r = subprocess.run(["git", "-C", d, "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def allowed_paths(task_file):
    """The paths listed after `Allowed paths:` in TASK.md, or None when the line names none."""
    if not os.path.isfile(task_file):
        return None
    for ln in open(task_file, encoding="utf-8"):
        m = re.match(r"- \*\*Allowed paths:\*\* (.*?)(?:;|$)", ln)
        if m:
            parts = [p.strip() for p in m.group(1).split(",")]
            return None if parts[0].startswith("the folders of this item") else parts
    return None


def teammate(task_file):
    """The teammate named in TASK.md, or None (a solo builder, or no TASK.md)."""
    if not os.path.isfile(task_file):
        return None
    for ln in open(task_file, encoding="utf-8"):
        m = re.match(r"- \*\*Teammate:\*\* (\S+)", ln)
        if m:
            return m.group(1)
    return None


def glob(allowed):
    """The expression of an allowed path with `*` (within one folder) or `**` (across folders, also none)."""
    out, i = "", 0
    while i < len(allowed):
        if allowed.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif allowed.startswith("**", i):
            out, i = out + ".*", i + 2
        elif allowed[i] == "*":
            out, i = out + "[^/]*", i + 1
        else:
            out, i = out + re.escape(allowed[i]), i + 1
    return re.compile(out + r"(?:/.*)?\Z")


def inside(path, top, allowed):
    """Whether path is the allowed file or folder (relative to top) or lies below it: src/Foo is not src/FooBar. An allowed
    path may hold * and **."""
    rel = os.path.relpath(path, top).replace("\\", "/")
    a = os.path.normpath(allowed.strip("/") or ".").replace("\\", "/")
    if "*" in a:
        return bool(glob(a).match(rel))
    return a == "." or rel == a or rel.startswith(a + "/")


def task_refusal(path, agent):
    """A refusal when path lies in a worktree with a TASK.md that it breaks (another teammate's, or outside the
    Allowed paths), else None."""
    top = _top(path)
    if not top:
        return None
    if os.path.isdir(os.path.join(top, ".git")):
        return f"{top} is a main clone: work in your own worktree."
    task = os.path.join(top, "TASK.md")
    mate = teammate(task)
    if mate and agent and mate != agent:
        return f"{top} belongs to teammate {mate}, not {agent}: work only in your own worktree."
    allowed = allowed_paths(task)
    if allowed and not any(inside(path, top, a) for a in allowed):
        return f"{path} is outside the Allowed paths of TASK.md ({', '.join(allowed)}): ask the person who started you."
    return None


def _name(word):
    return re.split(r"[/\\]", word)[-1].removesuffix(".exe")


def simple_commands(cmd):
    """The words of every simple command in cmd, with the quotes taken off: also of what is given to `bash -c` and the
    like, and in `$(...)`. A quoted text stays one word, so a commit message that names a command is none."""
    bodies = [m.group(4) for m in HEREDOC.finditer(cmd)
              if re.search(r"\b(?:ba|z|da)?sh(?:\s+-\w+)*\s*$", cmd[:m.start()])]
    bodies += [CODE_MARKS.sub(" ", m.group(4)) for m in HEREDOC.finditer(cmd)
               if re.search(r"\b(?:" + "|".join(INTERPRETERS) + r")(?:\s+-\w*)*\s*$", cmd[:m.start()])]
    plain = HEREDOC.sub(lambda m: f"<<{m.group(2)}{m.group(3)}\n", cmd.replace("\\\n", " "))
    while SUBSTITUTION.search(plain):  # `$(cat n)` becomes one word without a space, and its command is read by itself
        bodies += SUBSTITUTION.findall(plain)
        plain = SUBSTITUTION.sub("$__substitution__", plain)  # a variable that nobody sets
    # `2>&1`, `&>f` and `>|f` do not end a command; after an escaped `\>` the `&` or `|` does
    plain = re.sub(r"(?<=[<>])(?<!\\[<>])[&|]|&(?=>)", "", plain)
    lexer = shlex.shlex(plain, posix=True, punctuation_chars="();|&\n")
    lexer.whitespace, lexer.commenters, lexer.whitespace_split = " \t\r", "", True
    try:
        words = list(lexer)
    except ValueError:  # an open quote, such as an apostrophe: every word by itself
        words = [w.strip("\"'") for w in re.findall(r"[();|&\n]+|[^\s();|&]+", plain)]
    out = [[]]
    for w in words:
        if w and not w.strip("();|&\n"):
            out.append([])
        else:
            out[-1].append(w)
    for found in [c for c in out if c]:
        for i, w in enumerate(found):
            more = [x for x in found[i + 1:] if re.search(r"\s", x)]
            if _name(w) in SHELLS:
                bodies += more
            elif _name(w) in INTERPRETERS:
                bodies += [CODE_MARKS.sub(" ", x) for x in more]
            bodies += re.findall(r"\$\(\s*((?:gh|python3?)\s.*)\)", w, re.S)
    return [c for c in out if c] + [c for body in bodies for c in simple_commands(body)]


def _options(args, *names):
    """The values of these options, also in the forms -Fx and --name=x."""
    out = []
    for i, a in enumerate(args):
        for name in names:
            if a == name:
                out.append(args[i + 1] if i + 1 < len(args) else "")
            elif a.startswith(name + "=" if name.startswith("--") else name) and not (name[1] != "-" and a.startswith("--")):
                out.append(a[len(name):].removeprefix("="))
    return out


def _writes(cmd, path):
    """Whether cmd itself seems to write a file of this name, so that what the file holds now says nothing."""
    names = [m.group(1).strip("\"'") for m in WRITTEN.finditer(cmd)]
    for words in simple_commands(cmd):  # the writer may come after `X=1` or `sudo`
        names += words[next((i + 1 for i, w in enumerate(words) if _name(w) in WRITERS), len(words)):]
    return _name(path) in [_name(n) for n in names]


def _file_text(path, cmd, base):
    """What a body file holds, or None when that cannot be known now. The standard input is known only from a heredoc in
    cmd."""
    if path == "-" or path.startswith(("/dev/", "/proc/")):
        return cmd if "<<" in cmd else None
    if _writes(cmd, path):
        return None
    path = _abs(path, base)
    try:
        with open(path or "", encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return None


def _is_uat(label):
    """Whether this is, or could be, the label `uat`. GitHub does not look at the case of a label."""
    return label.strip().lower() == "uat" or bool(VARIABLE.search(label))


def _is_stop(label):
    return label.strip().lower() == "factory-stop"


def is_uat_issue(number, repo, base, run=subprocess.run, wanted=_is_uat):
    """Whether an issue has the label `uat`, or one that `wanted` knows, asked of GitHub. One that cannot be looked up
    counts as such."""
    try:
        r = run(["gh", "issue", "view", number, *(("-R", repo) if repo else ()), "--json", "labels"], cwd=base,
                capture_output=True, text=True, encoding="utf-8", timeout=20)
        return r.returncode != 0 or any(wanted(x["name"]) for x in json.loads(r.stdout)["labels"])
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
        return True


def _hides_issue(verb, args, base):
    """Whether `gh issue <verb>` deletes or moves a `uat` issue, changes its text or takes its label off: the factory
    would no longer see the answers in it."""
    if verb == "edit":
        if any(_is_uat(label) for v in _options(args, "--remove-label") for label in v.split(",")):
            return True
        if not _options(args, "--body", "-b", "--body-file", "-F"):
            return False
    elif verb not in ("delete", "transfer"):
        return False
    return _names_issue(args, base, _is_uat)


def _names_issue(args, base, wanted):
    """Whether the words of a `gh issue` call name an issue with a label that `wanted` knows, or one not known here."""
    plain = _plain_words(args, ISSUE_VALUES)  # a number or a `$` in a comment names no issue
    numbers = [m.group(1) for a in plain for m in [re.match(r"(?:#|https?://\S+/issues/)?(\d+)$", a)] if m]
    links = [m.group(1) for a in plain for m in [re.match(r"https?://[^/]+/([^/]+/[^/]+)/issues/\d+$", a)] if m]
    repo = (_options(args, "-R", "--repo") + links + [None])[0]
    unknown = any(VARIABLE.search(a) for a in plain)
    return not numbers or unknown or any(_has(n, repo, base, wanted) for n in numbers)


def _has(number, repo, base, wanted):
    return is_uat_issue(number, repo, base) if wanted is _is_uat else is_uat_issue(number, repo, base, wanted=wanted)


def goes_on(cmd, base="."):
    """Whether a command takes a person's stop away: it closes, deletes, moves or renames a `factory-stop` issue, or takes
    its label off. The common forms, not every shell trick."""
    for words in simple_commands(cmd):
        for i, w in enumerate(words):
            args = words[i + 1:]
            if _name(w) != "gh":
                continue
            if "label" in args and ("delete" in args or "edit" in args) and any(map(_is_stop, _plain_words(args, LABEL_VALUES))):
                return True
            verb = next((a for a in args[args.index("issue") + 1:] if a in ISSUE_VERBS), "") if "issue" in args else ""
            if verb in ("close", "delete", "transfer") or verb == "edit" and _options(args, "--remove-label", "--title", "-t"):
                if _names_issue(args, base, _is_stop):
                    return True
            if "api" in args and _api_goes_on(args, cmd, base):
                return True
    return False


def _api_goes_on(args, cmd, base):
    """The same for `gh api`. An issue that GraphQL closes has an id that is not known here, so any counts."""
    method, fields, inputs, ends = _api_call(args)
    paths = _paths(ends)
    if _is_graphql(paths) \
            and any(t is None or re.search(r"\bcloseIssue\b", t) for t in _queries(fields, inputs, cmd, base)):
        return True
    if method == "GET":
        return False
    for a in paths:
        path, _, label = a.partition("/labels")
        label = label.strip("/")
        if label and not ISSUE.search(path) and (_is_stop(label) or VARIABLE.search(label)):
            return True  # the label itself, so every stop at once
        if path != a and (method == "POST" or label and not _is_stop(label) and not VARIABLE.search(label)):
            continue  # a label more, or another one off
        m = ISSUE.search(path)
        if m and (VARIABLE.search(a) or _has(m.group(2), m.group(1), base, _is_stop)):
            return True
    return False


def _api_call(args):
    """(method, fields, body files, endpoint words) of the `gh api` call in args, the words after `gh`: options may stand
    before `api` too. With fields or a body and no method, `gh` sends a POST."""
    values, ends = _api_words(args)
    ends = ends[ends.index("api") + 1:] if "api" in ends else ends
    fields = [v for name in ("-f", "-F", "--field", "--raw-field") for v in values.get(name, [])]
    inputs = values.get("--input", [])
    # `gh` takes the last one typed; a `GET` does not count after another, because it may stand in a comment
    methods = [re.split(r"[<>]", m)[0].upper() for m in values.get("-X", [])]
    methods = [m for m in methods if m != "GET"] or methods
    return methods[-1] if methods else "POST" if fields or inputs else "GET", fields, inputs, ends


def _paths(ends):
    """The endpoint words as GitHub reads an address: without what follows a `?`, decoded, with single slashes."""
    return [re.sub("/{2,}", "/", urllib.parse.unquote(re.split(r"[?#]", a)[0])).rstrip("/") for a in ends]


def _is_graphql(paths):
    """Any plain word says so, because which one `gh` takes as the endpoint is not sure: a variable before it may be empty.
    The checks of a REST call run as well."""
    return any(map(GRAPHQL.fullmatch, paths))


def _queries(fields, inputs, cmd, base):
    """The texts of a GraphQL call; None is one that cannot be read."""
    texts = [f.partition("=")[2] for f in fields if f.startswith("query=")]
    return [_file_text(t[1:], cmd, base) if t.startswith("@") else t for t in texts] \
        + [_file_text(p, cmd, base) for p in inputs]


def _plain_words(args, valued):
    """The words that are no option, no value of one of the options `valued`, and no redirect or its file. A redirect may
    follow a word without a space: `uat>/dev/null` is the word `uat`."""
    out, skip = [], False
    for a in args:
        redirect = re.match(r"\d*[<>]+(.*)", a, re.S)
        if skip:
            skip = False
        elif a in valued or redirect and not redirect.group(1):
            skip = True
        elif not redirect and not a.startswith("-"):
            out.append(re.split(r"[<>]", a)[0])
    return out


def _hides_label(args):
    """Whether `gh label delete|edit` is about the label `uat`."""
    return ("label" in args and ("delete" in args or "edit" in args)
            and any(_is_uat(a) for a in _plain_words(args, LABEL_VALUES)))


def _gh_answers(args, cmd, base):
    """Whether `gh <args>` writes, or could write, an answer on an issue, or hides one. A text that cannot be read counts
    as one."""
    unread = lambda text: text.lstrip().startswith(("$", "`")) and "<<" not in text  # a variable or another command
    verb = next((a for a in args[args.index("issue") + 1:] if a in ISSUE_VERBS), "") if "issue" in args else ""
    if _hides_label(args) or _hides_issue(verb, args, base):
        return True
    if verb in ("comment", "close", "reopen"):
        texts = _options(args, "--body", "-b", "--comment", "-c")
        if "--edit-last" in args or "--delete-last" in args or UAT_COMMENT.search(cmd):
            return True
        texts += [_file_text(p, cmd, base) for p in _options(args, "--body-file", "-F")] if "comment" in args else []
        return any(t is None or unread(t) or UAT_COMMENT.search(t) for t in texts)
    if "api" not in args:
        return False
    method, fields, inputs, ends = _api_call(args)
    endpoints = _paths(ends)
    if _is_graphql(endpoints) \
            and any(t is None or unread(t) or ISSUE_MUTATION.search(t) for t in _queries(fields, inputs, cmd, base)):
        return True
    if method == "GET":
        return False
    if any(ISSUE_COMMENTS.search(a) for a in endpoints):
        return True
    if method != "POST" and any(LABELS_OFF.search(a) for a in endpoints):
        return True
    changed = inputs or any(re.match(r"body=|labels\b", f) for f in fields)
    return bool(changed) and any(VARIABLE.search(a) or is_uat_issue(m.group(2), m.group(1), base)
                                 for a in endpoints for m in [ISSUE.search(a)] if m)


EXPANDS = re.compile(r"[$`{*?\[]")  # what bash may turn into another word
UAT_ACTIONS = {"start", "run", "return", "approve", "reject"}  # what an agent may name; `accept` and `void` never


def _uat_answers(rest):
    """Whether `factory.py <rest>` answers a UAT, or could: the subcommand and the action stand there as plain words, at
    their own place."""
    while rest[:1] and rest[0].startswith("-"):
        rest = rest[1:]
    if not rest or rest[0] != "uat":
        return bool(rest) and bool(EXPANDS.search(rest[0]))
    if len(rest) == 1 or rest[1] in ("-h", "--help"):
        return False
    if rest[1] not in UAT_ACTIONS or "accept" in rest or "void" in rest:
        return True
    return rest[1] == "reject" and not re.fullmatch(r"m\d+", "".join(rest[2:3]))  # a milestone's is the lead's


PYTHON = re.compile(r"(?:python|pypy)[\d.]*|py|uv|uvx")
READERS = {"cat", "head", "tail", "wc", "grep", "rg", "ls", "echo", "printf", "diff", "stat", "file", "sort"}  # run nothing
XARGS_VALUES = ("-I", "-n", "-P", "-L", "-d", "-s", "-E", "-a")
ANSWER = re.compile(r"\b(?:accept|void|reject)\b")


def _only_reads(words, i):
    """Whether the program of a simple command, or the one that its `xargs` starts, only reads the word at i."""
    start = 0
    if _name(words[0]) == "xargs":
        start = 1
        while words[start:start + 1] and words[start].startswith("-"):
            start += 2 if words[start] in XARGS_VALUES else 1
    return start < i and _name(words[start]) in READERS and not any(PYTHON.fullmatch(_name(w)) for w in words[:i])


def _script_answers(words, i, cmd):
    """Whether the word at i is the factory's script, or could be, and gets an answer to a UAT, or words that are not known
    here."""
    w, rest, by_python = words[i], words[i + 1:], any(PYTHON.fullmatch(_name(x)) for x in words[:i])
    while rest[:1] and rest[0].startswith("-"):
        rest = rest[1:]
    module = re.fullmatch(r"(-[A-Za-z]*m)?(?:factory|product)", w)
    if _name(w) in ("factory.py", "product.py") \
            or by_python and module and (module[1] or re.fullmatch(r"-[A-Za-z]*m|runpy", words[i - 1])):
        if _uat_answers(rest):
            return True
        if "xargs" not in map(_name, words[:i]):
            return False
        filled = _options(words[:i], "-I", "-i", "--replace")  # what xargs puts its input in the place of
        return rest[:1] in ([], ["uat"]) or any(x in rest[0] for x in filled)
    if by_python and re.fullmatch(r"-[A-Za-z]*c", words[i - 1]):  # code, which can import the script
        return bool(re.search(r"\bfactory\b", w) and re.search(r"\buat\b", w) and ANSWER.search(w))
    if EXPANDS.search(w) or module:  # it could be the script
        if rest[:1] == ["uat"] and rest[1:]:
            return bool(ANSWER.fullmatch(rest[1]) or EXPANDS.search(rest[1]) or rest[1].startswith("-")) and _uat_answers(rest)
        return by_python and rest[:1] != [] and bool(EXPANDS.search(rest[0])) and any(map(ANSWER.fullmatch, rest))
    # `xargs` gives Python words that stand elsewhere in the command
    return bool(PYTHON.fullmatch(_name(w)) and "xargs" in map(_name, words[:i]) and re.search(r"\buat\b", cmd)
                and ANSWER.search(cmd))


def answers_uat(cmd, base="."):
    """Whether a command answers a UAT of the central plan, whose answers are comments under a person's name. The common
    forms, not every shell trick: `factory uat` also asks a person at a terminal."""
    for words in simple_commands(cmd):
        for i, w in enumerate(words):
            if not _only_reads(words, i) and _script_answers(words, i, cmd):
                return True
            if _name(w) == "gh" and _gh_answers(words[i + 1:], cmd, base):
                return True
    return False


# who may start whom (docs/v3/software-factory/roles.md). A role that is not listed, and a plain session, may start any.
BUILDERS = ("builder", "builder-backend", "builder-frontend", "builder-infra", "builder-docs", "builder-upgrade",
            "builder-repair")
REVIEWERS = ("security-reviewer", "data-reviewer", "perf-reviewer", "ui-reviewer", "accessibility-reviewer",
             "architecture-guard", "iac-reviewer", "code-reviewer", "starter-guard")
MAY_START = {
    "orchestrator": ("lane-agent", "security-reviewer", "perf-reviewer", "ui-reviewer"),
    "lane-agent": (),  # its workers are sessions that `factory work` starts
    "wave-lead": ("builder", "security-reviewer", "perf-reviewer", "ui-reviewer", "iac-reviewer", "Explore"),
    "verifier": ("security-reviewer", "data-reviewer", "perf-reviewer", "ui-reviewer", "accessibility-reviewer",
                 "architecture-guard", "iac-reviewer", "starter-guard"),
    **dict.fromkeys(BUILDERS, ("code-reviewer", "architecture-guard", "iac-reviewer", "Explore", "docs-writer")),
    **dict.fromkeys(REVIEWERS, ()),
    "docs-writer": (),
}
# The roles that only coordinate run only these: {role: the factory's subcommands}. Everything else they run only reads.
FACTORY_OF = {
    "orchestrator": {"next", "board", "conflicts", "tick", "verify", "merge", "release", "resources", "context", "breaker",
                     "log", "inbox", "gh", "uat", "slot", "end"},
    "lane-agent": {"next", "board", "conflicts", "session", "work", "resources", "context", "breaker", "log", "gh"},
}
READS = {"cd", "pwd", "ls", "cat", "head", "tail", "wc", "grep", "echo"}
GIT_READS = {"status", "log", "diff", "show", "fetch", "rev-parse", "ls-files", "ls-tree"}
GH_READS = {("pr", "view"), ("pr", "list"), ("pr", "checks"), ("pr", "diff"), ("issue", "view"), ("issue", "list"),
            ("run", "view"), ("run", "list"), ("run", "watch")}
# The orchestrator also starts the product, to walk through a phase before a person tests it: {tool: (the options before
# the subcommand with what their value looks like, {subcommand: what each word after it looks like})}. Only what is named
# here, because many options run a file or a program: `--script-shell`, `-p:` of MSBuild. And only in the folder that
# `uat run` made for the walk (_in_walk), because its browser can save files elsewhere.
_HOST = r"localhost|127\.0\.0\.1|0\.0\.0\.0"
_PATH = r"/?[\w.][\w./ -]*"
_WEB_INSTALL = r"--frozen-lockfile|--no-audit|--no-fund|--prefer-offline"
# no other script: `npm run env` is built in, and shows every token
_WEB_RUN = rf"(?:dev|start|preview|build)(?::[\w-]+)?|\d+|--|--port(?:=\d+)?|--host(?:=(?:{_HOST}))?|{_HOST}"
_DOTNET = (rf"{_PATH}|--project|-c|--configuration|--launch-profile|--no-build|--no-restore|--no-launch-profile|--"
           rf"|--urls|http://(?:{_HOST}):\d+")
_COMPOSE = r"\w[\w.-]*|-d|--detach|--build|--wait|--remove-orphans|-a|--all|-f|--follow|-n|--tail(?:=\d+)?"
COMPOSE_FILE = r"(?:docker-)?compose[\w.-]*\.ya?ml"
STARTS = {
    "npm": ({"--prefix": _PATH}, {"ci": _WEB_INSTALL, "install": _WEB_INSTALL, "run": _WEB_RUN, "start": _WEB_RUN}),
    "pnpm": ({"--dir": _PATH}, {"install": _WEB_INSTALL, "run": _WEB_RUN, "start": _WEB_RUN, "dev": _WEB_RUN}),
    "dotnet": ({}, dict.fromkeys(("run", "build", "restore"), _DOTNET)),
    # a compose file at the top of the folder, beside the `.env` that names the walk's own project: so no `-p` either
    "docker compose": ({"-f": rf"(?:\./)?{COMPOSE_FILE}"},
                       {**dict.fromkeys(("up", "stop", "ps", "logs"), _COMPOSE),
                        "down": rf"{_COMPOSE}|-v|--volumes|--rmi=local"}),  # `local`: only the images built for the walk
}
START_TOOLS = {tool.split()[0] for tool in STARTS}
WALK_FOLDER = re.compile(r"[\w.-]+-walk-\d+(?:\.\d+)+")  # finish_lib.run_phase() names it
WALK_PROJECT = re.compile(r"^COMPOSE_PROJECT_NAME=[\w-]+-walk-[\w-]+$", re.M)  # finish_lib._walk_env() writes it
ITS_UAT = {"start", "run", "return"}
ENVIRONMENT = re.compile(r"(?:^|/)proc(?:/|$)|(?:^|/)environ$|^/+[^/]*[*?\[]")  # files that show a session's tokens
# an address on this computer, also of a tenant (`a.localhost`), and nothing that a browser could read as another
LOCAL_PAGE = re.compile(rf"(?:(?:https?://)?(?:(?:[\w-]+\.)*localhost|127\.0\.0\.1|\[::1\])(?::\d+)?(?:[/?#][^\\\s]*)?"
                        r"|about:blank)", re.I)
# The redirects of a coordinating role: only to nowhere, or 2>&1. The target has to end there.
TO_NOWHERE = re.compile(r"(?:(?:&>|>>?)[ \t]*/dev/null|>&\d)(?=[ \t\n;|&()]|$)")
# The planning roles have no shell, and write only here (from the root of their worktree)
WRITES = {"test-author": (r"(?:^|.*/)tests/acceptance/.+", "the acceptance tests"),
          "architect": (r"(?:docs/plan|docs/v3/plan|product-(?:saas|webapp)/.+/plan)/.+", "the plan and its data models"),
          "docs-writer": (r"(?:^|.*/)docs/product/.+", "the user documentation")}


def _starts(words):
    """Whether one simple command only starts, stops or shows a product, as STARTS says."""
    tool, rest = words[0], words[1:]
    if tool == "docker":
        tool, rest = " ".join(words[:2]), words[2:]
    if tool not in STARTS:
        return False
    before, subcommands = STARTS[tool]
    while rest[:1] and rest[0] in before:
        if not re.fullmatch(before[rest[0]], "".join(rest[1:2])):
            return False
        rest = rest[2:]
    return rest[:1] != [] and rest[0] in subcommands and all(re.fullmatch(subcommands[rest[0]], w) for w in rest[1:])


def _walk_top(path, cwd):
    """The real path of a walk's folder, given by its whole path, or None when it is not one beside the clones."""
    folder = os.path.normpath(path)
    r = subprocess.run(["git", "-C", cwd, "rev-parse", "--path-format=absolute", "--git-common-dir"], capture_output=True,
                       text=True)
    if r.returncode or not os.path.isabs(path) or not WALK_FOLDER.fullmatch(os.path.basename(folder)) \
            or not os.path.isdir(folder) or os.path.islink(folder):
        return None
    top, workspace = os.path.realpath(folder), os.path.dirname(os.path.dirname(r.stdout.strip()))
    return top if os.path.dirname(top) == os.path.realpath(workspace) else None


def _in_a_walk(path, cwd):
    """Whether a file, by its whole path, is in the folder of a walk, also when a link leads to it."""
    top = path = os.path.realpath(path) if os.path.isabs(path) else ""
    while top and not WALK_FOLDER.fullmatch(os.path.basename(top)):
        top = os.path.dirname(top) if os.path.dirname(top) != top else ""
    return bool(top) and path != top and _walk_top(top, cwd) is not None


def _in_walk(commands, joints, cwd):
    """Whether the commands that start something run in the folder of the walk, beside the clones, and name no path outside
    it. The `cd` into it comes first, and what follows runs only when it worked: `cd <folder> && ...`."""
    first, rest = commands[0], commands[1:]
    if first[0] != "cd" or len(first) != 2 or joints[:1] != ["&&"] or set(joints) - {"&&", "|"} \
            or any(w[0] == "cd" for w in rest):
        return False
    top = _walk_top(first[1], cwd)
    if not top:
        return False
    inside = lambda w: (os.path.realpath(os.path.join(top, w)) + os.sep).startswith(top + os.sep)
    starts = [w for w in rest if w[0] in START_TOOLS]
    if not all(inside(w) for words in starts for w in words):
        return False
    composed = any(re.fullmatch(COMPOSE_FILE, name) for name in os.listdir(top))
    if composed and any(w[0] == "dotnet" for w in starts):
        return False  # an AppHost names its containers after the product, so it would take the person's
    return not any(w[0] == "docker" for w in starts) or bool(WALK_PROJECT.search(_file_or_nothing(os.path.join(top, ".env"))))


def _file_or_nothing(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except (OSError, ValueError):
        return ""


def _listed(role, words):
    """Whether one simple command is in the list of `role`."""
    name, rest = words[0], words[1:]
    if name in READS:
        return not any(map(ENVIRONMENT.search, rest))
    if name in ("python", "python3"):
        if rest[1:2] == ["slot"] and rest[2:3] and rest[2] not in ("status", "take", "release"):
            return False  # `slot run` would run any command
        if rest[1:2] == ["uat"] and rest[2:3] and rest[2] not in ITS_UAT:
            return False
        return rest[:1] == [".factory/factory.py"] and rest[1:2] != [] and rest[1] in FACTORY_OF[role]
    if role == "orchestrator" and name in START_TOOLS:
        return _starts(words)
    if name == "gh":
        return tuple(rest[:2]) in GH_READS
    if name == "git":
        rest = rest[2:] if rest[:1] == ["-C"] else rest
        return rest[:2] == ["worktree", "list"] or rest[:1] != [] and rest[0] in GIT_READS \
            and not any(a.startswith(("--out", "--upl")) for a in rest)  # git takes shortened options too
    return False


def _in_quotes(cmd, i):
    """(the text, where it ends) of the double quotes that begin at i, or (None, 0) when bash would change the text."""
    text, i = "", i + 1
    while i < len(cmd) and cmd[i] != '"':
        if cmd[i] in "`$":
            return None, 0
        if cmd[i] == "\\" and i + 1 < len(cmd):
            follows = cmd[i + 1]
            text += "" if follows == "\n" else follows if follows in '$`"\\' else "\\" + follows
            i += 2
        else:
            text, i = text + cmd[i], i + 1
    return (text, i + 1) if i < len(cmd) else (None, 0)


def _strict_commands(cmd, joints=None):
    """The words of every simple command in cmd, read one character at a time as bash does. None when bash would run other
    words than stand there (any `$`, backtick or `{` that is not quoted, a comment, a here-document), or it holds a
    redirect that is not TO_NOWHERE, or an open quote. A `*`, `?` or `[` becomes the names of files, which can look like
    an option, so it stands only in a command that can do no more than read (READS). What joins the commands, such as `&&`,
    is added to the list `joints`."""
    commands, words, word, i = [], [], None, 0  # word is None between two words: '' is a word
    begun, joined = 0, -1  # where the word that is being read began, and where the last joint ended
    while i < len(cmd):
        c = cmd[i]
        if c in " \t\n;|&()<>":
            redirect = TO_NOWHERE.match(cmd, i)
            if c in "<>" and not redirect:
                return None
            # the 2 of 2>&1 is no word; a quoted one is, and so is the 2 of 2&>x, and a number too long for bash
            number = c == ">" and re.fullmatch("[0-9]+", cmd[begun:i].replace("\\\n", ""))
            if number and len(number[0]) > 2:
                return None
            if word is not None and not number:
                words.append(word)
            word, begun = None, redirect.end() if redirect else i + 1
            if redirect:
                i = begun
                continue
            if c not in " \t":
                commands, words = [*commands, words], []
                if joints is not None:
                    joints[-1:] = [joints[-1] + c] if joined == i else [*joints[-1:], c]
                joined = i + 1
            i += 1
        elif c in "`${" or c == "#" and word is None or c in "*?[" and "".join(words[:1]) not in READS:
            return None
        elif c == "\\":
            if i + 1 == len(cmd):
                return None
            if cmd[i + 1] != "\n":
                word = (word or "") + cmd[i + 1]
            i += 2
        elif c == "'":
            end = cmd.find("'", i + 1)
            if end < 0:
                return None
            word, i = (word or "") + cmd[i + 1:end], end + 1
        elif c == '"':
            text, i = _in_quotes(cmd, i)
            if text is None:
                return None
            word = (word or "") + text
        else:
            word, i = (word or "") + c, i + 1
    return [w for w in [*commands, words + ([word] if word is not None else [])] if w]


def _only_listed(role, cmd, cwd="."):
    """Whether every command of cmd is in the list of `role`, read strictly: what cannot be read is not."""
    joints = []
    commands = _strict_commands(cmd, joints)
    if commands is None or not all(_listed(role, w) for w in commands):
        return False
    return not any(w[0] in START_TOOLS for w in commands) or _in_walk(commands, joints, cwd)


def outside_list(role, cmd, cwd="."):
    """A refusal when a coordinating role runs what is not in its list, else None."""
    if role not in FACTORY_OF or _only_listed(role, cmd, cwd):
        return None
    return (f"A {role} may run only `python .factory/factory.py {'|'.join(sorted(FACTORY_OF[role]))}` and commands that "
            "read (git, gh, ls, cat, grep), with no comment and no redirect to a file. A text with `$`, `{`, `*` or a "
            "backtick goes in single quotes." + (
                " It starts a product only in the folder that `uat run` made for the walk, as `cd <the whole path>-walk-<phase> "
                "&& ...`, with the plain options of docker compose, npm, pnpm, or dotnet where there is no compose file."
                if role == "orchestrator" else ""))


def outside_browser(role, tool, inp, cwd="."):
    """A refusal when the browser of a session with a role would run code outside the page, or when that of the orchestrator
    or a reviewer would write a file, leave this computer or upload what is not the walk's, else None. A page under test
    could ask it to. A link in a page is not seen here."""
    if role and tool.endswith("browser_run_code_unsafe"):
        return "The browser of a role runs no code outside the page."
    if role != "orchestrator" and role not in REVIEWERS:
        return None
    if inp.get("filename"):
        return f"The browser of a role that only reviews ({role}) saves and loads no named file: leave `filename` out."
    if role == "orchestrator" and tool.endswith("browser_evaluate"):  # code in a page can open any address
        return f"The {role} walks through a product as a person would, and runs no code in the page."
    if inp.get("url") and not LOCAL_PAGE.fullmatch(str(inp["url"])):
        return f"The browser of the {role} opens only the product on this computer, http://localhost:<port>."
    paths = inp.get("paths") or []
    if not all(_in_a_walk(str(p), cwd) for p in ([paths] if isinstance(paths, str) else paths)):
        return (f"The browser of the {role} uploads only a file from the folder that `uat run` made for the walk, by its "
                "whole path.")
    return None


def outside_writes(role, path):
    """A refusal when a planning role or the orchestrator writes a file that is not its own, else None."""
    top = _top(path)
    if role == "orchestrator":  # the results that `uat start` reads, outside every repository
        if not top and re.fullmatch(r".*/\.uat/[^/]+\.md", path.replace("\\", "/")):
            return None
        return f"A {role} may write only the UAT results, <workspace>/.uat/<name>.md, not {path}."
    if role not in WRITES:
        return None
    pattern, what = WRITES[role]
    if top and re.fullmatch(pattern, os.path.relpath(path, top).replace("\\", "/")):
        return None
    return f"A {role} may write only {what}, not {path}."


MERGE_MUTATION = re.compile(r"\b(?:mergePullRequest|enqueuePullRequest|enablePullRequestAutoMerge|mergeBranch"
                            r"|updateRefs?|createCommitOnBranch)\b")
TAG_MUTATION = re.compile(r"\b(?:create|update|delete)Release\b|\bdeleteRef\b|refs/tags/")  # only in a mutation
GRAPHQL = re.compile(r"(?:https?:/+[^/]+(?:/api)?)?/?graphql", re.I)  # the address may be written in full
MERGE_API = re.compile(r"(?:^|/)(?:pulls/[^/\s]+/merge|merges|git/refs/heads/main)$")
TAG_API = re.compile(r"(?:^|/)(?:releases(?:/\d+)?|git/tags)$|git/refs/tags/")
FILE_API = re.compile(r"(?:^|/)contents/")  # writes a commit, on main when no branch is named


def may_not_start(caller, wanted):
    """A refusal when the role `caller` may not start an agent of the type `wanted`, else None."""
    allowed = MAY_START.get(caller)
    if allowed is None or wanted in allowed:
        return None
    return f"A {caller} may start " + (f"only {', '.join(allowed)}" if allowed else "no agent") + f", not {wanted or 'a general one'}."


def _query(text):
    """The query and the variables of a GraphQL body. One that is no JSON by itself, such as a command with a heredoc, is
    taken as it is, with its escaped new lines as spaces."""
    try:
        body = json.loads(text or "")
    except ValueError:
        return text and re.sub(r"\\[nrt]", " ", text)
    return f"{body.get('query')} {body.get('variables')}" if isinstance(body, dict) else str(body)


def _may_be_main(ends, fields, files):
    """Whether a call that writes a file by the contents API may write to main: it names main, no branch, or one that
    cannot be known here."""
    named = [f.partition("=")[2] for f in fields if f.startswith("branch=")]
    named += [b for a in ends for b in urllib.parse.parse_qs(a.partition("?")[2].split("#")[0]).get("branch", [])]
    for text in files:
        try:
            body = json.loads(text or "")
        except ValueError:
            return True
        named.append(str(body.get("branch") or "main") if isinstance(body, dict) else "main")
    return not named or any(VARIABLE.search(b) or b.startswith("@") or re.sub(r"^(?:refs/)?heads/", "", b) in ("", "main")
                            for b in named)


def _api_words(args):
    """The words of a `gh api` call as gh's own option parser reads them: ({option: its values}, the plain words). Short
    options may be grouped, as in -iXPUT, and the value of an option is never taken for an option. `--method` is
    kept as `-X`."""
    values, plain, words = {}, [], iter(args)

    def redirected(word):  # `x>` and `x<`: the next word is the redirect's file
        if word.endswith(("<", ">")):
            next(words, None)

    def keep(name, value):
        if name in ("-X", "--method"):
            name = "-X"
            redirected(value)
        values.setdefault(name, []).append(value)

    for a in words:
        redirect = re.match(r"\d*[<>]+(.*)", a, re.S)
        if redirect:
            if not redirect.group(1):
                next(words, None)
        elif a.startswith("--"):
            name, eq, value = a.partition("=")
            if name in API_VALUES:
                keep(name, value if eq else next(words, ""))
            else:
                redirected(a)
        elif a.startswith("-") and len(a) > 1:
            for k, letter in enumerate(a[1:], 2):
                if letter in "=<>":  # a value of an option that takes none, or a redirect: no more options
                    redirected(a)
                    break
                if "-" + letter in API_VALUES:  # the rest of the word, or the next one, is its value
                    keep("-" + letter, a[k:].removeprefix("=") if a[k:] else next(words, ""))
                    break
        else:
            plain.append(re.split(r"[<>]", a)[0])
            redirected(a)
    return values, plain


def merges_or_tags(cmd, base="."):
    """"merge" or "tag" when a `gh` command does by itself what only the factory's commands may, else None. A merge
    anywhere in cmd wins over a tag. It reads what a command spells out: a shell variable, a `gh` alias or `curl` gets past
    it, so GitHub's branch rules are what keeps `main`."""
    tag = None
    for words in simple_commands(cmd):
        for i, w in enumerate(words):
            args = words[i + 1:]
            if _name(w) != "gh":
                continue
            said = _plain_words(args, ("-R", "--repo"))
            # read again with the values of `gh pr merge`, which may stand before the word `merge`
            if said[:2] == ["pr", "merge"] or _plain_words(args, MERGE_VALUES)[:2] == ["pr", "merge"]:
                return "merge"
            if said[:1] == ["release"] and said[1:2] and said[1] in ("create", "new", "edit", "delete", "upload"):
                tag = "tag"
            if "api" not in args:
                continue
            method, fields, inputs, ends = _api_call(args)
            files = [_file_text(p, cmd, base) for p in inputs]
            paths = _paths(ends)
            if _is_graphql(paths):  # the REST check below runs as well
                texts = [f.partition("=")[2] for f in fields if f.startswith("query=")]
                texts = [_file_text(t[1:], cmd, base) if t.startswith("@") else t for t in texts] + [_query(t) for t in files]
                # a query that cannot be read, from a file or a variable, may be one of these
                if any(t is None or re.fullmatch(r"\$\{?\w+\}?", t) or MERGE_MUTATION.search(t) for t in texts):
                    return "merge"
                if any(re.search(r"\bmutation\b", t) for t in texts) \
                        and any(TAG_MUTATION.search(t) for t in [*texts, *fields]):
                    tag = "tag"
            if method != "GET":  # a call that writes
                if any(MERGE_API.search(a) for a in paths) \
                        or any(FILE_API.search(a) for a in paths) and _may_be_main(ends, fields, files):
                    return "merge"
                sent = fields + [t if t is not None else "refs/tags/ unread" for t in files]
                if any(TAG_API.search(a) for a in paths) \
                        or any("git/refs" in a for a in paths) and any("refs/tags/" in f for f in sent):
                    tag = "tag"
    return tag


def factory_command(cmd):
    """The subcommands of the factory that cmd runs, also through `product.py`, which hands them on."""
    return {words[i + 1] for words in simple_commands(cmd) for i, w in enumerate(words[:-1])
            if _is_factory(words, i)}


def _is_factory(words, i):
    """Whether the word at i is the factory's script, also as `python -m factory`."""
    return _name(words[i]) in ("factory.py", "product.py") or (
        words[i] in ("factory", "product") and i > 1 and bool(re.fullmatch(r"-[A-Za-z]*m", words[i - 1]))
        and any(PYTHON.fullmatch(_name(w)) for w in words[:i]))


def starts_waves(cmd):
    """Whether cmd runs `factory start`, other than to show what it would do or its help."""
    for words in simple_commands(cmd):
        for i in range(len(words) - 1):
            if _is_factory(words, i) and words[i + 1] == "start":
                # up to a redirect, a comment or a `--`: after those `--dry-run` is no option
                known = itertools.takewhile(lambda w: w != "--" and re.fullmatch(r"[\w.-]+", w), words[i + 2:])
                if not {"--dry-run", "--help", "-h"} & set(known):
                    return True
    return False


def decide(call, slots_held=None, public_check=None):
    """Returns a refusal message, or None to allow. slots_held: names holding a slot, None when unknown. public_check: what
    runs before a push, given the folder: a refusal message or None (`public_before_push`)."""
    tool, inp, cwd = call.get("tool_name"), call.get("tool_input") or {}, call.get("cwd") or os.getcwd()
    if tool == "Bash":
        cmd = inp.get("command", "")
        if MERGE.search(cmd):
            return "An agent never runs gh pr merge: a person merges."
        msg = forced(cmd)
        if msg:
            return msg
        if IDENTITY.search(code_of(cmd)):
            return ("An agent never asks for the verifier's token, reads an app's key, runs `gh auth` or rolls a "
                    "repository back: those are a person's, or `factory verify`'s. Report it.")
        if answers_uat(cmd, _base(cmd, cwd)):
            return ("Only a person answers a UAT, in their own terminal: an agent never runs `uat accept` or `uat reject` "
                    "for a task or phase, never writes or changes an answer on the issue, and never deletes a `uat` issue, "
                    "changes its text or takes its label off. Give them the command. In another `uat` command the action "
                    "comes right after `uat`, as a plain word. For "
                    "another comment use `gh issue comment` with the text in --body, or in a file that is there already.")
        if pushes_main(cmd):
            return "An agent never pushes to main: push your branch and open a pull request."
        m = CD.match(cmd) or DASH_C.search(cmd)
        where = (_abs(m.group(1), cwd) if m else None) or cwd
        if BARE_GH.search(code_of(cmd)) and acts_as_app(where):
            return ("This worktree acts as the factory app: write to GitHub with `python .factory/factory.py gh ...`, "
                    "or the pull request or comment is the person's.")
        if pushes_tag(cmd) and (call.get("agent_type") or acts_as_app(where)):
            return ("An agent never pushes a tag with git: `python .factory/factory.py tag <repository> "
                    "<module>/v<x.y.z>` checks it and makes it.")
        caller = call.get("agent_type")
        by_hand = merges_or_tags(cmd, _base(cmd, cwd))
        # a merge in any form is refused in every session; a tag only for a role or the factory app
        if by_hand == "merge" or by_hand and (caller or acts_as_app(where)):
            return ("An agent never merges by itself: `python .factory/factory.py merge <pr>` hands it to the merge queue."
                    if by_hand == "merge" else
                    "An agent never makes a tag or a release by itself: `factory release` or `factory tag` do.")
        if caller in BUILDERS and factory_command(cmd) & {"merge", "release", "tick", "timer", "work", "orchestrate",
                                                          "repair", "start"}:
            return "A builder never merges, releases or runs the factory: end with your report."
        if caller and "timer" in factory_command(cmd):
            return "Only a person installs or removes the factory's timer."
        folder = os.path.basename(_top(where)) or "<worktree folder>"
        if HEAVY.search(without_own_slot(cmd)) and slots_held is not None and folder not in slots_held:
            return (
                f"Heavy run: at most two run at once. Run it in a slot: `python <the tl-product-ideas clone next to this "
                f"repository>/scripts/product.py slot run {folder} -- <command>`. For a run of several commands, "
                f"`slot take {folder}` there, and `slot release {folder}` when done."
            )
        if PUSH.search(cmd) and public_check:
            msg = public_check(where)
            if msg:
                return msg
        for path in write_targets(cmd, cwd):
            msg = task_refusal(path, call.get("agent_type"))
            if msg:
                return msg + " Report it; never write the file another way."
        msg = outside_list(caller, cmd, cwd)
        if not msg and caller and (starts_waves(cmd) or goes_on(cmd, _base(cmd, cwd))):
            msg = ("Only a person takes a stop away: a role never runs `factory start`, and never closes, moves or renames "
                   "a `factory-stop` issue or takes its label off. Report that the wave is stopped.")
        return msg
    if (tool or "").startswith("mcp__playwright__"):
        return outside_browser(call.get("agent_type"), tool, inp, cwd)
    if tool in ("Agent", "Task"):
        return may_not_start(call.get("agent_type"), inp.get("subagent_type"))
    if tool in ("Edit", "Write", "NotebookEdit"):
        path = os.path.abspath(inp.get("file_path") or inp.get("notebook_path") or "")
        return task_refusal(path, call.get("agent_type")) or outside_writes(call.get("agent_type"), path)
    return None


def public_before_push(folder, run=subprocess.run):
    """`factory check --public` of the repository that holds folder, before a push. None when it has no .factory/factory.py
    (v2 repositories) or the check passes; else the refusal, with the last lines of its answer."""
    top = _top(folder)
    script = os.path.join(top, ".factory", "factory.py") if top else ""
    if not os.path.isfile(script):
        return None
    try:
        r = run([sys.executable, script, "check", "--public"], cwd=top, capture_output=True, text=True, encoding="utf-8",
                timeout=300)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"`factory check --public` could not run before the push ({type(e).__name__}), so the push is refused. Report it."
    if r.returncode:
        tail = " | ".join((r.stdout + r.stderr).strip().splitlines()[-5:])
        return f"`factory check --public` fails, so nothing is pushed: {tail[:600]}"
    return None


def slots_held(ws):
    """Names holding a slot in the workspace ws, or None when ws has no tl-product-ideas clone (no slots there)."""
    if not os.path.isfile(os.path.join(ws, "tl-product-ideas", "scripts", "product.py")):
        return None
    d = os.path.join(ws, ".slots")
    if not os.path.isdir(d):
        return []
    out = []
    for f in os.listdir(d):
        try:
            slot = json.load(open(os.path.join(d, f), encoding="utf-8"))
            if not slot.get("run"):  # the slot of a `slot run` covers its own command only
                out.append(slot["name"])
        except (OSError, ValueError, KeyError, AttributeError):
            pass
    return out


def main():
    try:
        call = json.load(sys.stdin)
        top = _top(call.get("cwd") or os.getcwd())
        msg = decide(call, slots_held(os.path.dirname(top)) if top else None, public_before_push)
    except Exception as e:  # any other exit code than 2 lets the call through
        msg = f"The guard hook failed, so this call is not checked and is refused ({type(e).__name__}: {e}). Report it."
    if msg:
        print(msg, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
