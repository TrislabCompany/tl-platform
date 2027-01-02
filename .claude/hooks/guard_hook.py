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
v3 of the software factory adds: a `gh api` call that is not in its plain form (API_FORM), and a merge by `gh api`, both
from every session, as is a command that only spells out such a merge (`spells_merge`); a tag or release by `gh api` or `gh release`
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
import signal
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
HEREDOC_TEXT = re.compile(r"\$\(\s*cat\s*<<-?[ \t]*['\"\\]?\w+['\"]?[ \t]*\n")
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
API_FLAGS = ("-i", "--include", "--paginate", "--silent", "--slurp", "--verbose")  # those that take none
API_FORM = ("The hook lets a `gh api` call through only in its plain form, which it can read exactly: `gh api <endpoint> "
            "[options]`, with `api` right after `gh`, one endpoint, known options each by itself (`-i -X PUT`, not "
            "`-iXPUT`), at most one method and the name of each field written out, and a value that holds a variable, braces or "
            "a file pattern in quotes, as a word by itself (`-q \"$X\"`, not `-q\"$X\"`). "
            "Write the call that way; do not look for another way around.")
RELEASE_WRITES = {"create", "new", "edit", "delete", "upload"}
VARIABLE = re.compile(r"[$`]")  # what a variable or another command gives is not known here
ISSUE_MUTATION = re.compile(r"\baddComment\b|IssueComment\b|\b(?:delete|transfer|update)Issue\b"
                            r"|\b(?:removeLabelsFrom|clearLabelsFrom)Labelable\b|\b(?:delete|update)Label\b")
ISSUE_VERBS = ("create", "list", "status", "view", "comment", "close", "reopen", "edit", "delete", "transfer", "develop",
               "lock", "unlock", "pin", "unpin")
WRITERS = ("tee", "cp", "mv", "ln", "install", "dd", "curl", "wget")
SHELLS = ("bash", "sh", "zsh", "dash", "script", "eval", "pwsh", "su", "watch", "xargs")
INTERPRETERS = ("python", "python3", "node", "perl", "ruby")
CODE_MARKS = re.compile(r"[\"',\[\]()#<>]")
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


class Word(str):
    """A word as the shell hands it to a program. `surely` is "one" for a word that is certainly there as it stands, "gone"
    for one that an empty variable takes away, and "" where the shell makes several of it or the command was not readable."""
    surely = "one"
    script = ""  # what a shell that runs the word reads: an escaped `$` or backtick expands there
    filled = False  # a part of it comes from a variable or another command, also in quotes, and may be empty
    loose = False  # such a part, or a file pattern, stands outside quotes, or is a `$@`: it may split the word


ESCAPED = "\ue000"  # stands before a `$` or backtick that the quotes around it keep from expanding


def _word_of(text, surely):
    word = Word(text.replace(ESCAPED, "\\"))
    word.surely, word.script = surely, text.replace(ESCAPED, "")
    return word


class _Shell:
    """Splits a command as bash does: quotes, comments, redirects, heredocs and substitutions. `commands` holds the words of
    each simple command, also of those in `$(...)`, without the redirects; `inputs` the texts that a command reads from a
    heredoc or `<<<`, with its words. Raises ValueError or IndexError for what bash cannot read, or what is not read for
    certain here: the command is then taken apart word by word, and no word of it is certain."""
    REDIRECT = re.compile(r"&>>?|<<<|<<-?|<>|<&|>>|>&|>\||[<>]")
    ARITHMETIC = re.compile(r"\$?\(\((?:[^()]|\([^()]*\))*\)\)")
    ANSI = re.compile(r"\$'((?:\\.|[^'\\])*)'", re.S)
    BEFORE_COMMAND = {"if", "then", "elif", "else", "while", "until", "do", "{", "!", "time", "-p", "--", "coproc"}
    ESCAPE = r"\\(x\{[0-9a-fA-F]{1,8}\}|x[0-9a-fA-F]{1,2}|[0-7]{1,3}|u[0-9a-fA-F]{1,4}|U[0-9a-fA-F]{1,8}|.)"
    BACKTICKS = re.compile(r"`((?:\\.|[^`\\])*)`", re.S)
    NAME = re.compile(r"\$(?:\w+|[@*#?$!-])")

    def __init__(self, text):
        self.text, self.commands, self.inputs = text, [], []
        self.heredocs = []  # those whose text begins after the next new line
        if re.search(r"\$(?:\w*\w\\\n\w|\\\n)|[<>&]\\\n[<>&(]|\r|" + ESCAPED, text):
            raise ValueError("a line that goes on inside a name or an operator, or a character that is easily misread")
        self.read(0, "")
        if self.heredocs:
            raise ValueError("a heredoc without a text")

    def substitution(self, i):
        """Reads the commands of a `$(` or `<(` from i; returns the index after its `)`."""
        outer, self.heredocs = self.heredocs, []
        i = self.read(i, ")")
        if self.heredocs:
            raise ValueError("a heredoc whose text is not in its substitution")
        self.heredocs = outer
        return i

    def arithmetic(self, m, loop=False):
        """Reads the commands that stand in the arithmetic m, or in the head of a `for ((...))`; returns the index after it."""
        i, rest = m.start() + m[0].index("((") + 2, []
        while i < m.end():
            if self.text[i] in "$`":
                i = self.expansion(i, True)[1]
                rest.append("1")
            else:
                rest.append(self.text[i])
                i += 1
        if i != m.end() or re.search(r"\w\s+\w|['\"\\]" if loop else r"\w\s+\w|[;'\"\\]", "".join(rest)):
            raise ValueError("these may be commands in two subshells")
        return i

    def read(self, i, end):
        """Reads commands from i up to `end`, a `)` or the end of the text; returns the index after it."""
        s, words = self.text, []
        self.commands.append(words)
        while i < len(s):
            c, arithmetic = s[i], self.ARITHMETIC.match(s, i)
            redirect = None if re.match(r"[<>]\(", s[i:i + 2]) else self.REDIRECT.match(s, i)
            if s.startswith("((", i) and not arithmetic:
                raise ValueError("arithmetic or two subshells")
            if c in " \t":
                i += 1
            elif s.startswith("\\\n", i):
                i += 2
            elif c == "#":
                i = s.find("\n", i) if "\n" in s[i:] else len(s)
            elif redirect:
                op, i = redirect[0], redirect.end()
                while s[i:i + 1] in (" ", "\t") or s.startswith("\\\n", i):
                    i += 2 if s[i] == "\\" else 1
                start = i
                if s[i:i + 1] not in ("", "\n", ";", "|", "&", ")"):
                    target, i = self.word(i)
                    if op == "<<<":
                        self.inputs.append((words, target))
                    elif op in ("<<", "<<-"):
                        self.heredocs.append((words, target, op == "<<-", s[start:i] != target))
            elif c in "\n;|&()" and not arithmetic:
                i += 1
                if c == ")" and end:
                    return i
                if c == "(":
                    i = self.read(i, ")")
                elif c == "\n":
                    heredocs, self.heredocs = self.heredocs, []
                    for heredoc in heredocs:
                        i = self.heredoc(i, *heredoc)
                words = []
                self.commands.append(words)
            elif arithmetic and c == "(":
                i = self.arithmetic(arithmetic, words == ["for"])
            else:
                start = i
                word, i = self.word(i)
                if end and word == "case" and all(w in self.BEFORE_COMMAND for w in words):
                    raise ValueError("the `)` of a pattern looks like the end")
                if not (s[i:i + 1] in ("<", ">") and re.fullmatch(r"\d+|\{\w+\}", s[start:i])):  # else the redirect's number
                    words.append(word)
        if end:
            raise ValueError("no end")
        return i

    def heredoc(self, i, words, mark, tabs, quoted):
        lines = []
        if re.search(r"[$`\\]", mark):
            raise ValueError("an end mark that bash may read otherwise")
        while True:
            if i >= len(self.text):
                raise ValueError("a heredoc without its end mark")
            stop = self.text.find("\n", i)
            line = self.text[i:stop if stop >= 0 else len(self.text)]
            start, i = i, i + len(line) + 1
            if (line.lstrip("\t") if tabs else line) == mark:
                break
            if not quoted and line.endswith("\\"):
                raise ValueError("a line of a heredoc that goes on, maybe over the end mark")
            lines.append(line)
            j = start
            while not quoted and j < start + len(line):  # bash runs what stands in it
                if self.text[j] in "$`":
                    j = self.expansion(j, True)[1]
                    if j > i:  # a substitution over several lines: the line where it ends is read to its end
                        stop = self.text.find("\n", j)
                        line = self.text[start:stop if stop >= 0 else len(self.text)]
                        lines[-1], i = line, start + len(line) + 1
                        if line.endswith("\\"):
                            raise ValueError("a line of a heredoc that goes on, maybe over the end mark")
                else:
                    j += 2 if self.text[j] == "\\" else 1
        text = "\n".join(lines)
        self.inputs.append((words, text if quoted else re.sub(r"\\([`$\\])", r"\1", text)))
        return i

    def word(self, i):
        s, out, bare, solid, several, filled, loose = self.text, [], [], False, False, False, False
        while i < len(s) and (s[i] not in " \t\n;|&()<>" or re.match(r"[<>]\(", s[i:i + 2])):
            c, ansi = s[i], self.ANSI.match(s, i)
            bare.append(c if c in "{},.*?[]" else "x")
            if c == "\\":
                out.append("" if s[i + 1:i + 2] == "\n" else s[i + 1:i + 2] or c)
                solid, i = solid or s[i + 1:i + 2] != "\n", i + 2
            elif c == "'":
                j = s.index("'", i + 1)
                out.append(s[i + 1:j])
                solid, i = True, j + 1
            elif c == '"':
                text, i = self.quoted(i + 1)
                out.append(text)
                solid = solid or not re.fullmatch(r"\$@|\$\{[^}]*@[^}]*\}", text)
                filled = filled or bool(re.search(rf"(?<!{ESCAPED})[$`]", text))
                loose = loose or bool(re.search(rf"(?<!{ESCAPED})\$(?:@|\{{[^}}]*@)", text))
            elif ansi:
                out.append(re.sub(self.ESCAPE, self.escaped, ansi[1], flags=re.S).split("\0")[0])  # bash ends it at a NUL
                solid, i = True, ansi.end()
            elif s.startswith('$"', i):
                i += 1
            elif c in "$`":
                text, i = self.expansion(i, False)
                out.append(text)
                solid, several = solid or text == "$", several or re.match(r"\$\{[^}]*\s", text)  # `${x:-a b}` is two words
                filled, loose = filled or text != "$", loose or text != "$"
            elif c in "<>":
                i = self.substitution(i + 2)
                out.append("$__substitution__")
                solid = True
            else:
                out.append(c)
                solid, i = True, i + 1
        several = several or re.search(r"\{.*(?:,|\.\.).*\}", "".join(bare))
        word = _word_of("".join(out), "" if several else "one" if solid else "gone")
        word.filled, word.loose = filled, loose or bool(re.search(r"[*?]|\[[^\]]+\]", "".join(bare)))
        return word, i

    @staticmethod
    def escaped(m):
        code = m[1]
        if code[0] in "xuU" and len(code) > 1:
            return chr(int(code[1:].strip("{}"), 16) & (255 if code[0] == "x" else -1))
        if code[0] in "01234567":
            return chr(int(code, 8) & 255)
        return {"n": "\n", "t": "\t", "r": "\r", "a": "\a", "b": "\b", "e": "\x1b", "E": "\x1b", "f": "\f", "v": "\v"}.get(
            code, code if code in "\\'\"?" else "\\" + code)

    def quoted(self, i):
        """The text in double quotes from i, and the index after them. An escaped `$` or backtick is marked, so that it is
        not taken for one that expands."""
        s, out = self.text, []
        while s[i] != '"':
            if s[i] == "\\":
                out.append({'"': '"', "\\": "\\", "\n": "", "$": ESCAPED + "$", "`": ESCAPED + "`"}.get(s[i + 1], s[i:i + 2]))
                i += 2
            elif s[i] in "$`":
                text, i = self.expansion(i, True)
                out.append(text)
            else:
                out.append(s[i])
                i += 1
        return "".join(out), i + 1

    def expansion(self, i, in_quotes):
        """The text that stands for the `$...` or backticks at i, and the index after it. Its commands are read too."""
        s, start = self.text, i
        arithmetic, name = self.ARITHMETIC.match(s, i), self.NAME.match(s, i)
        if s[i] == "`":
            m = self.BACKTICKS.match(s, i)
            if not m:
                raise ValueError("no end")
            inner = _Shell(re.sub(r"\\([`$\\\"])" if in_quotes else r"\\([`$\\])", r"\1", m[1]))
            self.commands += inner.commands
            self.inputs += inner.inputs
            return "$__substitution__", m.end()
        if arithmetic:
            return "$__substitution__", self.arithmetic(arithmetic)
        if s.startswith("$((", i):
            raise ValueError("arithmetic or a subshell")
        if s.startswith("$(", i):
            i = self.substitution(i + 2)
            # a text from a heredoc stays readable; any other is a variable that nobody sets
            return s[start:i] if "<<" in s[start:i] else "$__substitution__", i
        if s.startswith("${", i):
            i += 2
            if s[i] in " \t\n|":
                raise ValueError("`${ command; }` runs a command in newer versions of bash")
            while s[i] != "}":
                if s.startswith("$'", i) and not in_quotes:
                    raise ValueError("a quoted text with escapes inside `${...}`")
                if s[i] == "\\":
                    i += 2
                elif s[i] == '"':
                    i = self.quoted(i + 1)[1]
                elif s[i] == "'" and not in_quotes:
                    i = s.index("'", i + 1) + 1
                elif s[i] in "$`":
                    i = self.expansion(i, in_quotes)[1]
                elif s.startswith(("<(", ">("), i) and not in_quotes:
                    i = self.substitution(i + 2)
                else:
                    i += 1
            return s[start:i + 1], i + 1
        return (name[0], name.end()) if name else ("$", i + 1)


def _bare(cmd):
    """Readings of cmd without its quotes, backslashes and carriage returns, in which `g''h`, `g\\h` and `$'\\x67h'` are `gh`.
    How many quotes stand around a part is not known here. So a character written as a number is read wherever it stands,
    and a line that ends in a backslash is joined with the next one in several ways: after up to 1, 2, ... backslashes, never,
    after an odd number of them, and the same but not in a comment. `\\n` is a new line where none is joined."""
    cmd = re.sub(r"\\+(x\{[0-9a-fA-F]{1,8}\}|x[0-9a-fA-F]{1,2}|[0-7]{1,3}|u[0-9a-fA-F]{1,4}|U[0-9a-fA-F]{1,8})", _number, cmd)
    cut = re.sub(r"\0[^'\n]*", "", cmd)  # `$'...'` ends at a NUL
    joined = re.sub(r"(?<!\\)((?:\\\\)*)\\\n", r"\1", cmd)
    no_comments = re.sub(r"(?m)(^|[\s;|&(])#.*$", r"\1", cmd)
    runs = sorted({len(m) for m in re.findall(r"(\\+)\n", cmd)})[:20]  # each level of quotes doubles the backslashes
    return list(dict.fromkeys(re.sub(r"\$(?=['\"\\])|[\\'\"\r]", "", text) for text in (
        *(re.sub(r"(?<!\\)\\{1,%d}\n" % n, "", cmd) for n in runs), re.sub(r"\\+[nrt]", "\n", cmd), joined,
        re.sub(r"(?<!\\)((?:\\\\)*)\\\n", r"\1", no_comments), cut)))


def _number(m):
    try:
        return _Shell.escaped(m)
    except (ValueError, OverflowError):  # no such character
        return m[0]


def simple_commands(cmd, seen=None):
    """The words of every simple command in cmd as bash makes them, without the quotes, redirects and comments: also of
    what is given to `bash -c` and the like, and in `$(...)`. A quoted text stays one word, so a commit message that names
    a command is none. `seen` holds the texts read so far: each is read once, and too many of them are an error, which
    refuses the call."""
    seen = set() if seen is None else seen
    if cmd in seen:
        return []
    seen.add(cmd)
    if len(seen) > 300:
        raise ValueError("too many commands inside each other")
    try:
        shell = _Shell(cmd)
        out, inputs = [c for c in shell.commands if c], shell.inputs
    except (ValueError, IndexError, RecursionError):  # such as an open quote: every word by itself
        out = [[_word_of(w, "") for w in part.split()]
               for bare in _bare(cmd) for target in (r"[ \t]*[^\s;|&()<>`]*", "")  # without the file of a redirect, and with it
               for part in re.split(r"[();|&\n`]+", re.sub(r"[<>&]*[<>][<>&|]*" + target, " ", bare))]
        out, inputs = [c for c in out if c], []
    bodies = []
    for found in out:
        for i, w in enumerate(found):
            more = [x for x in found[i + 1:] if re.search(r"\s|\{.*,", x)]  # `{gh,api}` needs no space
            if _name(w) in SHELLS:
                bodies += [x.script for x in more]
                if any("<<" in x for x in more):  # `bash -c "$(cat <<E ...)"`
                    bodies += [text for _, text in inputs]
                if w == "eval" and more:  # it runs its words as one text
                    bodies.append(" ".join(x.script for x in found[i + 1:]))
            elif _name(w) in INTERPRETERS and not (_name("".join(found[i + 1:i + 2])) == "factory.py"
                                                   and found[i + 2:i + 3] == ["gh"]):  # that hands its words to `gh` as they are
                bodies += [CODE_MARKS.sub(" ", x.script) for x in more]
    for words, text in inputs:  # a program runs what it reads, unless a script is named right after it
        for i, w in enumerate(words):
            if re.match(r"(?!/dev/|/proc/)[^-]", "".join(words[i + 1:i + 2])) and not {"-", "-s", "/dev/stdin"} & set(words):
                continue
            if _name(w) in SHELLS:
                bodies.append(getattr(text, "script", text))  # of `<<<`, where an escaped `$` expands in the inner shell
            elif _name(w) in INTERPRETERS:
                bodies.append(CODE_MARKS.sub(" ", text))
    return out + [c for body in bodies for c in simple_commands(body, seen)]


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
    """What a body file holds, or None when that cannot be known now. The standard input is known only from a heredoc or a
    here-string in cmd."""
    if path == "-" or path.startswith(("/dev/", "/proc/")):
        try:
            texts = [text for _, text in _Shell(cmd).inputs]
        except (ValueError, IndexError, RecursionError):
            texts = []
        if texts:
            return "\n".join([*texts, cmd])
        return cmd if "<<" in cmd and "<<<" not in cmd else None  # such as a heredoc inside `bash -c`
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
    call = _api_call(args)
    if not call:
        return False  # `api_refusal` has refused it
    method, fields, inputs, end = call
    whole = _path(end)
    if GRAPHQL.fullmatch(whole):
        return any(t is None or re.search(r"\bcloseIssue\b", t) for t in _queries(fields, inputs, cmd, base))
    if method == "GET":
        return False
    path, _, label = whole.partition("/labels")
    label = label.strip("/")
    if label and not ISSUE.search(path) and (_is_stop(label) or VARIABLE.search(label)):
        return True  # the label itself, so every stop at once
    if path != whole and (method == "POST" or label and not _is_stop(label) and not VARIABLE.search(label)):
        return False  # a label more, or another one off
    m = ISSUE.search(path)
    return bool(m) and bool(VARIABLE.search(whole) or _has(m.group(2), m.group(1), base, _is_stop))


def _shifts(option):
    """Whether what is not known in an option may change what the words behind it are: it splits the word, or it is the
    value of a short option, which takes the next word when it turns out empty (`-p$X` and `-p"$X"`)."""
    return option.loose or option.filled and not option.startswith("--")


def _command(args):
    """(group, verb): the first two plain words after `gh`, such as `pr` and `view` in `gh -R o/r pr view`. None where that
    is not sure: another option stands before them, which `gh` may skip together with the next word, or a variable."""
    out, skip = [], False
    for a in args:
        if skip:
            skip = False
            if a.surely != "one":
                break
        elif a in ("-R", "--repo"):
            skip = True
        elif a.startswith(("-R", "--repo=")) and a.surely == "one" and not _shifts(a):
            continue
        elif not a or a.startswith("-") or a.surely != "one" or EXPANDS.search(a):
            break
        else:
            out.append(a)
            if len(out) == 2:
                break
    return tuple((out + [None, None])[:2])


def _said(args):
    """Every word of args, and the parts of one that the shell makes several of, such as `{merge,5}`."""
    return set(args) | {part for a in args if a.surely != "one" for part in re.findall(r"[\w-]+", a)}


def api_refusal(cmd):
    """A refusal when cmd holds a `gh api` call that is not in the plain form that `_api_call` reads, else None. The hook
    does not guess what `gh` and the shell would make of another spelling: every check of a call relies on this one. The
    help passes only by itself: a `--help=false` behind it makes the call run after all."""
    for words in simple_commands(cmd):
        for i, w in enumerate(words):
            args = words[i + 1:]
            if _makes_gh(w) and "api" in _said(words[i:]):
                return API_FORM
            if _name(w) == "gh" and "api" in _said(args) and _command(args)[0] in ("api", None):
                known = args in (["api", "--help"], ["api", "-h"]) or _api_call(args)
                if not known or _gets_more(words[:i]):
                    return API_FORM
    return None


def _makes_gh(w):
    """Whether the shell may make `gh` of the braces in a word: `{gh,api,...}` is a whole call, `{,gh}` its first word."""
    return not w.surely and bool(re.search(r"[{,](?:[^{},]*/)?gh(?:\.exe)?[,}]", w))


def _by_xargs(before):
    """The options of an `xargs` before a command, without those of a program that it starts; None without an `xargs`."""
    names = [_name(w) for w in before]
    if "xargs" not in names:
        return None
    own, words = [], iter(before[names.index("xargs") + 1:])
    for w in words:
        if not w.startswith("-"):
            break
        own.append(w)
        if _shifts(w):
            return []
        if w in XARGS_VALUES:
            own.append(next(words, ""))
        elif not re.fullmatch(r"-[InPLdsEa].+|-[ilert0px]|-[il].+|--replace(?:=.*)?|--[a-z-]+=.*"
                              r"|--(?:null|no-run-if-empty|verbose|interactive|exit|open-tty)", w, re.S):
            return []  # a group or a long option with its value apart: what comes after it is not sure
    return own


def _gets_more(before):
    """Whether an `xargs` before a command gives it words that are not known here, at its end. A count after `-I` takes
    the `-I` away."""
    own = _by_xargs(before)
    if own is None:
        return False
    fills = [i for i, w in enumerate(own) if w.startswith(("-I", "-i", "--replace"))]
    return not fills or any(w.startswith(("-n", "-L", "-l", "--max-args", "--max-lines")) for w in own[fills[-1] + 1:])


def _filled(before, words):
    """Whether an `xargs -I` before a command puts words that are not known here in the place of one of these."""
    own = _by_xargs(before) or []
    marks = _options(own, "-I") + [re.sub(r"^(?:-i|--replace=?)", "", w) or "{}" for w in own if re.match("-i|--replace", w)]
    return any(m in (w or "") for m in marks for w in words)


def _api_call(args):
    """(method, fields, body files, endpoint) of the `gh api` call in args, the words after `gh`, or None when it is not in
    the plain form. A word that the shell may take away or make several of moves the ones behind it, so only the endpoint
    may be a bare variable. With fields or a body and no method, `gh` sends a POST."""
    if args[:1] != ["api"] or not all(a.surely for a in args):
        return None
    methods, fields, inputs, ends, words = [], [], [], [], iter(args[1:])
    for a in words:
        if a.startswith("-"):
            if _shifts(a):
                return None
            name, attached, value = a.partition("=") if a.startswith("--") else (a[:2], a[2:], a[2:])
            if name in API_FLAGS and not attached:
                continue
            if name not in API_VALUES:
                return None
            if not attached:
                value = next(words, None)
            if value is None or getattr(value, "surely", "one") != "one" or getattr(value, "loose", False) \
                    or not a.startswith("--") and attached.startswith("="):
                return None
            if name in ("-f", "-F", "--field", "--raw-field") and VARIABLE.search(value.partition("=")[0]):
                return None  # which field it sets is not known
            if name in ("-X", "--method"):
                methods.append(value.upper())
            elif name in ("-f", "-F", "--field", "--raw-field"):
                fields.append(value)
            elif name == "--input":
                inputs.append(value)
        elif re.search(r"\$(?:[@*]|\{(?:[@*]|!?\w+\[[@*]\]))", a):
            return None  # a list, such as `$@`: any number of words, also options
        else:
            ends.append(re.sub(r"\$\{\w+[#%][^{}$`]*\}", "$_", a))  # `${p#*:}` is a variable, and its `#` no fragment
    if len(ends) != 1 or len(methods) > 1 or not all(re.fullmatch("[A-Z]+", m) for m in methods):
        return None
    if re.search(r"[\\<>#`]", ends[0]) or re.search(r"(?:^|/)\.\.?(?:/|$)", _path(ends[0])):
        return None
    return methods[0] if methods else "POST" if fields or inputs else "GET", fields, inputs, ends[0]


def _path(end):
    """The endpoint as GitHub reads an address: without what follows a `?`, decoded, with single slashes."""
    return re.sub("/{2,}", "/", urllib.parse.unquote(end.partition("?")[0])).rstrip("/")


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
    # a variable or another command; only a `cat` of a heredoc alone can be read
    unread = lambda text: text.lstrip().startswith(("$", "`")) and not HEREDOC_TEXT.match(text.lstrip())
    verb = next((a for a in args[args.index("issue") + 1:] if a in ISSUE_VERBS), "") if "issue" in args else ""
    if _hides_label(args) or _hides_issue(verb, args, base):
        return True
    if verb in ("comment", "close", "reopen"):
        texts = _options(args, "--body", "-b", "--comment", "-c")
        if "--edit-last" in args or "--delete-last" in args or any(map(UAT_COMMENT.search, [cmd, *_bare(cmd)])):
            return True
        texts += [_file_text(p, cmd, base) for p in _options(args, "--body-file", "-F")] if "comment" in args else []
        return any(t is None or unread(t) or UAT_COMMENT.search(t) for t in texts)
    call = _api_call(args)
    if not call:
        return False  # no call of the API, or `api_refusal` has refused it
    method, fields, inputs, end = call
    path = _path(end)
    if GRAPHQL.fullmatch(path):
        return any(t is None or unread(t) or ISSUE_MUTATION.search(t) for t in _queries(fields, inputs, cmd, base))
    if method == "GET":
        return False
    if ISSUE_COMMENTS.search(path) or method != "POST" and LABELS_OFF.search(path):
        return True
    changed, m = inputs or any(re.match(r"body=|labels\b", f) for f in fields), ISSUE.search(path)
    return bool(changed and m) and bool(VARIABLE.search(path) or is_uat_issue(m.group(2), m.group(1), base))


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
# `gh` puts the branch of the folder, maybe main, in the place of `{branch}` and `:branch`
MERGE_API = re.compile(r"(?:^|/)(?:pulls/[^/\s]+/merge|merges|git/refs/heads/(?:main|\{branch\}|:branch))$")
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


def _may_be_main(end, fields, files):
    """Whether a call that writes a file by the contents API may write to main: it names main, no branch, or one that
    cannot be known here."""
    named = [f.partition("=")[2] for f in fields if f.startswith("branch=")]
    named += urllib.parse.parse_qs(end.partition("?")[2]).get("branch", [])
    for text in files:
        try:
            body = json.loads(text or "")
        except ValueError:
            return True
        named.append(str(body.get("branch") or "main") if isinstance(body, dict) else "main")
    return not named or any(VARIABLE.search(b) or b.startswith("@") or re.sub(r"^(?:refs/)?heads/", "", b) in ("", "main", "{branch}", ":branch")
                            for b in named)


def merges_or_tags(cmd, base="."):
    """"merge" or "tag" when a `gh` command does by itself what only the factory's commands may, else None. A merge
    anywhere in cmd wins over a tag. It reads what a command spells out: a shell variable, a `gh` alias or `curl` gets past
    it, so GitHub's branch rules are what keeps `main`."""
    tag = None
    for words in simple_commands(cmd):
        for i, w in enumerate(words):
            args = words[i + 1:]
            if _makes_gh(w):
                said = _said(words[i:])
                if {"pr", "merge"} <= said:
                    return "merge"
                if "release" in said and RELEASE_WRITES & said:
                    tag = "tag"
            if _name(w) != "gh":
                continue
            (group, verb), said = _command(args), _said(args)
            named = [a for a in args if not a.startswith("-")][:2]
            if group in ("pr", None) and verb is None and _filled(words[:i], named) or _filled(words[:i], [group, verb]):
                return "merge"  # `xargs` makes the group or the verb
            if group in ("pr", None) and verb != "merge" and "xargs" in map(_name, words[:i]) and not _by_xargs(words[:i]) \
                    and any(x.startswith("-") for x in words[[_name(x) for x in words].index("xargs") + 1:i]):
                return "merge"  # its options are not read for certain, so neither is what it fills in
            # where the group or the verb is not sure, the word anywhere counts
            if group in ("pr", None) and "pr" in said and (verb == "merge" or verb is None and "merge" in said):
                return "merge"
            if verb is None and group in ("pr", None) and _gets_more(words[:i]):
                return "merge"
            if group in ("release", None) and "release" in said \
                    and (verb in RELEASE_WRITES or verb is None and (
                        RELEASE_WRITES & said or _gets_more(words[:i]) or _filled(words[:i], named))):
                tag = "tag"
            call = _api_call(args)
            if not call:
                continue  # no call of the API, or `api_refusal` has refused it
            method, fields, inputs, end = call
            files, path = [_file_text(p, cmd, base) for p in inputs], _path(end)
            if GRAPHQL.fullmatch(path):
                texts = [f.partition("=")[2] for f in fields if f.startswith("query=")]
                texts = [_file_text(t[1:], cmd, base) if t.startswith("@") else t for t in texts] + [_query(t) for t in files]
                # a query that cannot be read, from a file or a variable, may be one of these
                if any(t is None or t.startswith(("$", "`")) or MERGE_MUTATION.search(t) for t in texts):
                    return "merge"
                if any(re.search(r"\bmutation\b", t) for t in texts) \
                        and any(TAG_MUTATION.search(t) for t in [*texts, *fields]):
                    tag = "tag"
            elif method != "GET":  # a call that writes
                if _filled(words[:i], [end]):
                    return "merge"  # to an address that `xargs` makes
                if MERGE_API.search(path) or FILE_API.search(path) and _may_be_main(end, fields, files):
                    return "merge"
                sent = fields + [t if t is not None else "refs/tags/ unread" for t in files]
                if TAG_API.search(path) or "git/refs" in path and any("refs/tags/" in f for f in sent):
                    tag = "tag"
    return tag


REVIEW_MUTATION = re.compile(r"\b(?:add|submit|update)PullRequestReview\b")
REVIEW_API = re.compile(r"(?:^|/)pulls/[^/]+/reviews(?:/|$)")


def approves(cmd, base="."):
    """Whether a `gh` command approves a pull request, or could: a person's approval releases what a person owns. A review
    that only comments or asks for changes passes."""
    for words in simple_commands(cmd):
        for i, w in enumerate(words):
            args = words[i + 1:]
            if _name(w) != "gh":
                continue
            (group, verb), said = _command(args), _said(args)
            if group in ("pr", None) and "pr" in said and (verb == "review" or verb is None and "review" in said):
                if _gets_more(words[:i]) or _filled(words[:i], args) or any(
                        re.match(r"--approve|-[a-z]*a", a) or a.surely != "one" or a.loose for a in args):
                    return True
            call = _api_call(args)
            if not call:
                continue  # no call of the API, or `api_refusal` has refused it
            method, fields, inputs, end = call
            if GRAPHQL.fullmatch(_path(end)):
                if any(t is None or REVIEW_MUTATION.search(t) for t in _queries(fields, inputs, cmd, base)):
                    return True
            elif method != "GET" and REVIEW_API.search(_path(end)) and (inputs or any(
                    f.startswith("event") and f not in ("event=COMMENT", "event=REQUEST_CHANGES") for f in fields)):
                return True
    return False


_REPO = r"(?:\s+(?:-R\s*|--repo(?:=|\s+))\S+)*"  # one way to read each word, or many of them take for ever
MERGE_WORDS = re.compile(rf"\bgh{_REPO}\s+pr{_REPO}\s+merge\b")


def spells_merge(cmd):
    """Whether cmd spells out a merge by `gh` anywhere, whatever stands around it: the safety net under `simple_commands`,
    which reads the shell by rule and may miss a form. It looks at the words alone, so a comment or a text that spells out
    a whole merge is refused too. Words that stand elsewhere, as with `xargs`, are not seen here."""
    return any(map(_spells_merge, _bare(cmd)))


def _spells_merge(bare):
    bare = re.sub(r"\{(\w)\.\.\1\}|\[(\w)\]", lambda m: m[1] or m[2], bare)  # `p{r..r}` and `g[h]`
    if MERGE_WORDS.search(re.sub(r"[{},<>]", " ", bare)):
        return True
    gh = re.search(r"\bgh\b", bare)
    if not gh or not re.search(r"\bapi\b", bare[gh.end():]):
        return False
    writes = re.search(r"(?:\b|-X)(?:PUT|POST|PATCH)\b|(?:-X|--method)[\s=]*(?:put|post|patch)\b", bare, re.I)
    fields = re.search(r"\s-[fF]|--(?:raw-)?field\b|--input\b", bare)
    return bool(writes and re.search(r"pulls/[^/\s]+/merge\b|git/refs/heads/main\b", bare)
                or (writes or fields and not re.search(r"\bX?GET\b", bare)) and re.search(r"repos/\S{1,200}/merges\b", bare)
                or re.search(r"\bgraphql\b", bare) and re.search(r"\bmutation\b", bare) and MERGE_MUTATION.search(bare))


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
        msg = api_refusal(cmd)  # before every check that reads a `gh api` call
        if msg:
            return msg
        if answers_uat(cmd, _base(cmd, cwd)):
            return ("Only a person answers a UAT, in their own terminal: an agent never runs `uat accept` or `uat reject` "
                    "for a task or phase, never writes or changes an answer on the issue, and never deletes a `uat` issue, "
                    "changes its text or takes its label off. Give them the command. In another `uat` command the action "
                    "comes right after `uat`, as a plain word. For "
                    "another comment use `gh issue comment` with the text in --body, or in a file that is there already.")
        if approves(cmd, _base(cmd, cwd)):
            return ("Only a person approves a pull request: an approval releases what a person owns. A review that comments or "
                    "asks for changes may pass: `gh pr review <n> --comment --body \"...\"`, each option by itself.")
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
        if spells_merge(cmd):
            return ("An agent never merges by itself, and this command spells out a merge by `gh`. If that is only a text, "
                    "such as a comment or a message, write it to a file with the Write tool and pass the file.")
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


SECONDS = 30  # a call that takes longer to judge is refused, before Claude Code gives up on the hook


class TooLong(BaseException):
    """The time is up. No `except` for a file or a lookup takes it for an error of its own."""


def _limit(seconds):
    """Raises TooLong after so many seconds; 0 takes the limit away. Windows has no such alarm."""
    def stop(*_):
        raise TooLong(f"no answer in {SECONDS} seconds")
    if hasattr(signal, "SIGALRM"):
        signal.signal(signal.SIGALRM, stop)
        signal.alarm(seconds)


def _unlimited_public(folder):
    """`public_before_push`, which takes the time that it needs."""
    _limit(0)
    try:
        return public_before_push(folder)
    finally:
        _limit(SECONDS)


def main():
    try:
        _limit(SECONDS)
        call = json.load(sys.stdin)
        top = _top(call.get("cwd") or os.getcwd())
        msg = decide(call, slots_held(os.path.dirname(top)) if top else None, _unlimited_public)
        _limit(0)
    except (Exception, TooLong) as e:  # any other exit code than 2 lets the call through
        msg = f"The guard hook failed, so this call is not checked and is refused ({type(e).__name__}: {e}). Report it."
    if msg:
        print(msg, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except TooLong as e:  # the alarm went off while `main` wrote another refusal
        print(f"The guard hook failed, so this call is refused ({e}). Report it.", file=sys.stderr)
        sys.exit(2)
