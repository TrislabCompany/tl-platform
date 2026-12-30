# Generated from `tl-product-ideas` (.factory/factory.py), do not edit here.
"""The factory's command line (docs/v3/running-the-factory.md). C3 adds the commands one by one.

  python .factory/factory.py metrics --since <date> [--until <date>] [--usage <file>] [--write <page>]
      Lead time, CI first pass, rework, merged per day and tokens per step, from GitHub's history; the UAT rejections,
      verifier escapes and stops, from the factory log of this computer. In tl-product-ideas of every wave, v2's steps
      too; in another repository of its own. Only reads; --write replaces the part of a page between its metrics markers.
      --usage is the database written by tl-platform's observability/claude-code/usage.py; without it the tokens are
      "not measured".

  python .factory/factory.py next [<wave>]        what can start now, what runs, and why the rest is blocked
  python .factory/factory.py conflicts [<wave>]   the open steps whose paths overlap
  python .factory/factory.py board [<wave>]       every step by milestone, with its state
      Read from origin/main and GitHub each time; nothing is written. In tl-product-ideas they show every wave, in
      another repository its own. They exit with 1 when something could not be read.

  python .factory/factory.py session <step> [--item <id>] [--topic <words>] [--type feat] [--breaking] [--wave <wave>]
      Starts a builder on a ready step: a locked worktree from origin/main, TASK.md, and a draft pull request, which is
      how the step shows as in progress. Prints how to start the builder. It refuses a step that `next` does not list.
  python .factory/factory.py session <step> --resume [--item <id>] [--topic <words>] [--wave <wave>]
      Goes on with a started step, or with a start that failed half way. Nothing is deleted or written over.
      A four-part number is a task of the central plan (in tl-product-ideas only): it is claimed first, by creating its
      branch on GitHub, which only one can do, and given back when a claim at the same time changes the same files. A
      task of a public repository whose text holds private data is not started. Every session starts nothing new above the
      limits in factory.yaml, and a task of the central plan only when no higher wave needs the place.

  python .factory/factory.py next central         the tasks of the central plan, in the order in which they start
  python .factory/factory.py priority <wave> first
      In a worktree of tl-product-ideas. Moves a wave to the front of docs/v3/plan/priorities.yaml; a person merges it.
  python .factory/factory.py resources            the workers, load, memory, disk, heavy-run slots and tokens of today
  python .factory/factory.py context <task>
      In tl-product-ideas only. The rules, decisions and pages that the agents of a task read, which `session` writes into
      TASK.md, and the parts of the repository's context pack that are missing.

  python .factory/factory.py start [<wave> ...] [--dry-run]
      In tl-product-ideas only. Cleans up merged worktrees, updates the clones, and shows the inbox, the ready work and
      the capacity. With waves it also takes away their stops and opens a terminal with the lead of each.
      --dry-run only shows: it removes, changes and opens nothing.
  python .factory/factory.py inbox                everything that waits for a person, in every repository
  python .factory/factory.py stop [<wave>]        nothing new starts, in one wave or every wave seen here; what runs ends
  python .factory/factory.py stop --all           the kill switch: no pull request merges by itself, in any repository
  python .factory/factory.py breaker [<wave>] [--dry-run]
      Stops every running item that failed too often: a `blocked` issue holds it until a person closes the issue.
  python .factory/factory.py breaker <wave> --step <id> [--item <id>] --cause <text>
      Stops one item now, for a builder that reports it cannot finish.
  python .factory/factory.py log [add <event> --cause <text> [--repo <repository>] [--step <id>]]
      The last 20 lines of the factory log, or one more line, for an event that no command writes by itself.

  python .factory/factory.py step-done <step> [--wave <wave>]
      Whether a step is done: its `final` pull request has merged and its acceptance tests were green there. Writes
      nothing; it says what is missing and exits with 1 when the step is not done.

  python .factory/factory.py uat start <milestone> --reviews <file> [--wave <wave>] [--dry-run]
      Hands a built milestone to a person: tags main (m1-uat) and opens the `uat` issue with what to test, how, and the
      review results in the file. It refuses a milestone with a step that is not done, or a main that is not green.
  python .factory/factory.py uat approve <milestone> [--wave <wave>]
      Only a person runs this, in a terminal: it asks for the milestone's name. It unlocks the next milestone.
  python .factory/factory.py uat reject <milestone> --fix <step> "<what is wrong>" [--fix ...] [--wave <wave>] [--dry-run]
      Drafts one fix step for each --fix, as a pull request that a person approves; <step> is the one that built what is
      wrong. The texts are public: no client data in them.

  The central plan (docs/v3/software-factory/process.md), in tl-product-ideas only:
  python .factory/factory.py approve <wave|lane|phase|task> [--dry-run]
      Opens the pull request that writes `approved` on the draft tasks under the number. A person's merge approves them.
  python .factory/factory.py uat start <phase> --reviews <file> --walk <file> [--dry-run]
      Opens the `uat` issue of a merged phase, or a new round of it when the rejected tasks are fixed. The walk file is
      the walk through "What to test together" in a browser; its first line is `Walk: passed`.
  python .factory/factory.py uat run <phase>      puts the commits under test in folders of their own
  python .factory/factory.py uat accept <task|phase>
  python .factory/factory.py uat reject <task> "<what is wrong>" [--revert]
  python .factory/factory.py uat void <phase>
      Only a person runs these three, in a terminal, with their own GitHub login: they ask for the number. An app's answer
      does not count. --revert also takes the task out of main by a draft pull request, also when it was rejected before.
      void is for an issue where somebody changed or deleted an answer: look at it first. Nothing stays accepted.
  python .factory/factory.py records [--dry-run]
      Opens the pull request that writes `tested` on the tasks of accepted phases and `released` on those that a tag
      holds, with the evidence of each, and changes nothing else. It merges by itself.

  python .factory/factory.py merge <pr> [--repo <repository>] [--dry-run]
      Hands a pull request to the repository's merge queue, as trislab-factory. Refused unless CI, the verifier and the
      acceptance check are green, main is not red, no file of a person is changed and no release window holds it.
  python .factory/factory.py release [<repository> [<component>]] [--now] [--dry-run]
      Tags the next version of each part (the `release:` of a phase) whose merged tasks are all tested. Refused while one
      is untested or rejected, or main is not green. --now first opens the release window: phases that have merged
      something finish and are tested, the others wait with their first merge.
  python .factory/factory.py tick [<wave>] [--dry-run]
      In tl-product-ideas only. Does everything that is due: verifications, merges, records, releases, release windows,
      the circuit breaker and the alarm of a red main. Then lists the builders to start, resume or fix, and the phases
      ready for UAT. It keeps no memory: run it again after anything, also a restart. Without a wave it also starts
      `repair` for a factory pull request of no task that has conflicted with main for 30 minutes.
  python .factory/factory.py repair <repository> <pr>
      In tl-product-ideas only. Merges main into the pull request's branch in a worktree of its own, has a session resolve
      the conflicts and push, and removes the worktree. A person's pull request and a draft are left alone.
  python .factory/factory.py timer install|remove|status [--minutes 5]
      Linux: a systemd user timer that runs `tick` from the headquarters' main clone. A person runs it.

  python .factory/factory.py check [--pr <number>]
      Checks the files of this working tree: the backlog, and that no acceptance workflow gets a secret. With --pr also
      the `Step:` line and the branch of a pull request. In tl-product-ideas also that every decision has a public summary,
      and it names each changed go decision, score and priority: those wait for a person, and are no failure.
  python .factory/factory.py check --public
      Before a push: compares what this branch adds to docs/plan/ with the clients, contacts and prices in the clone of
      tl-product-ideas next to this one. Only on this computer. Without that clone it fails.

  python .factory/factory.py plan new wave --title <text> --kind <kind> --repo <repository> [--product <id>] [--number <n>]
  python .factory/factory.py plan new lane <wave> --title <text> --module <name> --paths <path> ... [--repo <repository>]
  python .factory/factory.py plan new phase <lane> --title <text> [--release <component>] [--needs <need> ...]
  python .factory/factory.py plan new task <phase> --title <text> --type <type> [--repo <repository>] [--paths <path> ...]
                              [--needs <need> ...] [--acceptance <text> ...] [--uat auto] [--priority <p>]
      In tl-product-ideas only, as every `plan` command: the central plan, docs/v3/plan/
      (docs/v3/software-factory/plan-format.md). Makes a valid file with the next free number, which was never used in any
      commit here. What is not known yet says TBD, and a task with TBD cannot be approved.
  python .factory/factory.py plan check [--base <ref>]
      Checks the plan and the evidence against the schemas in .factory/schemas/, and that the templates are the generated
      ones. With --base also that no field that only the factory writes differs from where this branch left that ref.
      `check` runs the same without --base. Needs jsonschema.
  python .factory/factory.py plan migrate [--dry-run]
      Converts every file of the plan to this version's schema, in this worktree, for one pull request.
  python .factory/factory.py plan templates [--write]
      The templates and the field reference in templates/plan/, generated from the schemas.
  python .factory/factory.py plan status [<number>]
      Where the planning of a wave or lane stands, from planning.yaml on the branch plan-<number> or on main: what is
      agreed, open and next, the pull request with the comments of people, and what changed since it was saved. Without a
      number: every unfinished planning.
  python .factory/factory.py plan claim <number>
  python .factory/factory.py plan release <number> [--force]
      One session plans a wave or lane at a time, on one computer. A claim ends with its session, or with release; --force
      takes another session's claim, only when the person says that session is finished.

  python .factory/factory.py digest [--write <repository>]
      In tl-product-ideas only, from its merged decisions. Shows in which repositories the decisions digest is out of date,
      and which milestones rest on a changed decision. --write opens a `question` issue that stops each of those, and then
      the pull request with the new digest.
  python .factory/factory.py request <repository> "<need>" --for <step or milestone> [--wave <wave>] [--dry-run]
      Asks another repository for work: a `work-request` issue there. While it is open, `next` shows the step, or every step
      of the milestone, as blocked. The text is public and is compared with our private data first.
  python .factory/factory.py deps [--write]
      The latest release of every NuGet and npm package and GitHub Action that is at least 7 days old; --write puts the
      versions into the files of this worktree. What breaks, the lock files and container images are the builder's.

  python .factory/factory.py key                  when the keys of the two GitHub Apps were stored, and when to replace them
  python .factory/factory.py key store <app> <file.pem>
      Puts an app's key in the Windows Credential Manager, or on Linux and macOS in a file only this user can read, in place
      of an older one. A person runs it; it prints no key.

  python .factory/factory.py token [factory] [--repo <repository>] [--workflows]
      Prints a token of the trislab-factory app for one repository (this one when --repo is left out): write access to
      contents, pull requests and issues, for an hour. --workflows adds the workflow files, and is refused in
      tl-product-ideas. The verifier's token is never printed: only `verify` makes it.
  python .factory/factory.py identity [<worktree>] [--workflows]
      Makes a worktree (this folder when left out) act as trislab-factory: its commits carry the app's name, and each push
      gets a fresh token. `session` does it by itself. --workflows lets its pushes change workflow files, and is refused
      in tl-product-ideas. Refused for a main clone.
  python .factory/factory.py evidence <pr> <link to the CI run> [--dry-run]
      Writes the `Evidence:` line into the text of a pull request of this repository, above the task.
  python .factory/factory.py end <wave> --cause <text>
      An orchestrator's last command, in tl-product-ideas: logs why it stops, then ends its session, so that the terminal
      which `start` opened closes by itself.
  python .factory/factory.py gh <pr|issue|label> <action> ...
      Runs one writing `gh` command as trislab-factory: pr create|edit|ready|comment|close, issue
      create|edit|comment|close, label create. Reading stays with plain `gh`.
  python .factory/factory.py credential get
      git's credential helper of such a worktree. Not for a person.
  python .factory/factory.py tag <repository> <module>/v<x.y.z>[-rc.<n>] [--sha <commit>] [--dry-run]
      A module's release tag, made as trislab-factory on the merge commit of a merged pull request (main's head when --sha
      is left out). Refused when the pull request's checks were not green, the version is not higher than the last one or
      the tag is there, and for a module that release-please releases, which its release pull request tags.
  python .factory/factory.py update-from-template <repository> [--dry-run]
      Opens the next template update of one product repository as a pull request by trislab-factory: it makes a token with
      workflow rights for that repository only, clones it, runs its scripts/update-from-template.mjs (which waits for the
      canary), pushes the branch and opens the PR, with the label needs-agent when it has conflicts and with auto-merge
      when it is clean. Nothing happens when a PR of that release exists. Replaces the template-update workflow. A
      person or the factory lead runs it; --dry-run only says what it would open. Refused for tl-product-ideas.
  python .factory/factory.py verify <pr> [--repo <repository>]
      The independent check of a pull request, by the wave lead. Fills a folder outside the pull request, runs the verifier
      role in a session of its own, and after it has ended posts its verdict as the verifier app. After pass the factory app
      turns on auto-merge, in a repository with a merge queue and when no path of the pull request belongs to a person.
  python .factory/factory.py gates [--write]
      Reads the changed paths on its input, one a line (`gh pr diff <n> --name-only | python .factory/factory.py gates`),
      and names those that a person owns, from .factory/gates.yaml. Exit 1 when there is one: the pull request waits.
      --write generates .github/CODEOWNERS from gates.yaml; `check` fails when the two differ.
  python .factory/factory.py auto-merge
      Run by .github/workflows/auto-merge.yml of tl-product-ideas, from main's copy. Merges each open pull request of the
      factory that has a green `verifier` status from the verifier app, green CI, an up-to-date branch, a green main, no
      owned path and no changed go decision, score or priority, while FACTORY_AUTO_MERGE is `on`; then starts CI on main.
  python .factory/factory.py rollback <repository> [--dry-run]
      A person's way back: removes the rulesets that the repository's adoption added (named factory-...) and turns off
      the auto-merge of its open pull requests.

  python .factory/factory.py slot [take|release <worktree folder>]    the slots for heavy runs on this computer
  python .factory/factory.py slot run <worktree folder> -- <command> ...
      Takes a slot, runs the command with a lower system priority, and releases the slot.
"""
import argparse
import datetime as dt
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def root():
    """The repository's root, the same from staging and from its final place."""
    return subprocess.run(["git", "-C", HERE, "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                          check=True).stdout.strip()


def cmd_metrics(args):
    import github_lib as G
    import log_lib as L
    import metrics_lib as M
    import waves_lib as W
    if args.until < args.since:
        sys.exit("--until is before --since")
    top, items, done = root(), [], set()
    if os.path.isfile(os.path.join(top, "scripts", "factory_lib.py")):  # only in tl-product-ideas, as long as v2 is there
        sys.path.insert(0, os.path.join(top, "scripts"))
        import factory_lib as F
        items, done = [i for _, plan in F.plans(top) for i in plan["items"]], F.done_steps(top)
    repo, workspace = W.here(HERE)
    conf = W.settings(HERE)
    repos = {w["repo"] for w in W.waves(conf, repo)}
    events = L.read(workspace, conf) if L.exists(workspace, conf) else None
    if events and repo != conf["headquarters"]:
        events = [e for e in events if e["repository"] == repo]
    try:
        text = M.measure(repos, items, done, events, conf, G.GitHub().pulls, args.since, args.until, args.usage)
    except RuntimeError as e:
        sys.exit(f"metrics: {e}")
    if not args.write:
        print(text)
        return
    with open(args.write, encoding="utf-8") as f:
        page = M.put(f.read(), text)
    with open(args.write, "w", encoding="utf-8", newline="\n") as f:
        f.write(page)
    print(f"written: {args.write}")


def cmd_report(args):
    import budget_lib as U
    import github_lib as G
    import inbox_lib
    import log_lib as L
    import metrics_lib as M
    import report_lib
    import run_lib as R
    import waves_lib as W
    import concurrent.futures
    conf, workspace, _ = _headquarters("report")
    until = dt.datetime.now(dt.timezone.utc).date()
    since = until - dt.timedelta(days=args.days - 1)
    gh = G.GitHub()
    try:
        plan, state = W.read(W.central(conf), workspace, gh)
        if state is None:
            sys.exit("report: there is no central plan yet")
        if state["error"]:
            sys.exit(f"report: {state['error']}")
        repos = sorted({t["repo"] for t in plan["steps"].values()})
        asked = sorted({*repos, conf["headquarters"]})
        with concurrent.futures.ThreadPoolExecutor(6) as pool:  # one repository after another takes over a minute
            pulls = [p for got in pool.map(lambda r: M.fetch_pulls(r, since, until, conf), repos) for p in got]
            runs = dict(zip(repos, pool.map(lambda r: M.fetch_runs(r, since, until, conf), repos)))
            issues = [(r, i) for r, got in zip(asked, pool.map(lambda r: gh.issues(r, "urgent"), asked)) for i in got]
        steps = M.step_rows(M.v3_step_pulls(pulls, gh.pulls), pulls, {})
        print(report_lib.render(since, until, plan, state, L.read(workspace, conf), pulls, runs, steps, issues,
                                R.tokens(U.today()), inbox_lib.inbox(conf, gh)[0]))
    except (*_errors(), RuntimeError) as e:
        sys.exit(f"report: {e}")


def cmd_read(args):
    import budget_lib as U
    import github_lib as G
    import run_lib as R
    import state_lib as S
    import waves_lib as W
    repo, workspace = W.here(HERE)
    conf = W.settings(HERE)
    try:
        central = args.wave == W.CENTRAL and repo == conf["headquarters"]
        chosen = [W.central(conf)] if central else W.waves(conf, repo, args.wave)
    except ValueError as e:
        sys.exit(str(e))
    gh, failed, used = G.GitHub(), False, U.today() if args.command == "next" else None
    for wave in chosen:
        plan, state = W.read(wave, workspace, gh)
        if state is None:
            print(f"{wave['name']}: no backlog in the v3 layout yet ({wave['repo']}/{wave['folder']})")
            continue
        failed = failed or bool(state["error"]) or any(u["state"] == S.UNKNOWN for u in state["units"])
        if args.command == "next":
            lines = S.next_lines(wave["name"], state, R.hold(conf, gh, wave["name"], used))
            if wave["name"] == W.CENTRAL and plan and "priorities" in plan:
                lines.insert(1, f" order of the waves: {', '.join(map(str, plan['priorities']['order'])) or 'none'}")
        elif args.command == "conflicts":
            lines, _ = S.conflict_lines(wave["name"], plan, state)
        else:
            lines = S.board_lines(wave["name"], plan, state)
        print("\n".join(lines))
    sys.exit(1 if failed else 0)


class App:
    """The factory app's identity on this computer (ADR-034). Without its key everything goes on with the person's login,
    and says so."""

    def __init__(self):
        import key_lib as K
        import waves_lib as W
        self.conf = W.settings(HERE)
        repo, workspace = W.here(HERE)
        script = os.path.join(workspace, repo, ".factory", "factory.py")  # the main clone outlives a worktree
        main = os.path.exists(os.path.join(os.path.dirname(script), "identity_lib.py"))
        self.script = script if main else os.path.abspath(__file__)
        try:
            self.there = bool(K.read("trislab-factory"))
        except K.KeyStoreError:
            self.there = False
        if not self.there:
            print("no key of trislab-factory on this computer: this acts with your own GitHub login", file=sys.stderr)
        self._email = None

    def token(self, repo, workflows=False):
        import github_lib as G
        import key_lib as K
        import token_lib as T
        try:
            return T.mint(T.FACTORY, repo, self.conf, K.read, dt.datetime.now(dt.timezone.utc).timestamp(),
                          workflows=workflows)[0]
        except (T.TokenError, K.KeyStoreError) as e:
            raise G.GitHubError(f"no token of the factory app for {repo}: {e}") from None

    @property
    def email(self):
        import github_lib as G
        import identity_lib as I
        self._email = self._email or I.bot_email(G._gh)
        return self._email

    def github(self):
        import github_lib as G
        import identity_lib as I
        if not self.there:
            return G.GitHub()
        return G.GitHub(app=self.token, git_options=I.options(self.script, self.email))

    def setup(self, folder, workflows=False):
        import identity_lib as I
        I.setup(folder, self.script, self.email, workflows)


def cmd_identity(args):
    import github_lib as G
    import identity_lib as I
    import waves_lib as W
    try:
        app = App()
        if not app.there:
            sys.exit("identity: nothing changed")
        top = W.git(os.path.abspath(args.folder), "rev-parse", "--show-toplevel")
        if args.workflows and W.here(top)[0] == app.conf["headquarters"]:
            sys.exit("identity: the app never changes a workflow file here: a person does")
        app.setup(top, args.workflows)
    except (I.IdentityError, G.GitHubError, OSError) as e:
        sys.exit(f"identity: {e}")
    print(f"{top}: commits and pushes are trislab-factory's")


def cmd_credential(args):
    import github_lib as G
    import identity_lib as I
    try:
        workflows = subprocess.run(["git", "config", "--get", "factory.workflows"], capture_output=True,
                                   text=True).stdout.strip() == "true"
        # From a main clone git gives its helper `GIT_DIR=.git`, which means nothing to `git -C <another folder>`
        os.environ.pop("GIT_DIR", None)
        asked = sys.stdin.read() if args.action == "get" else ""
        sys.stdout.write(I.credential(args.action, asked, workflows, lambda repo, w: App().token(repo, w)))
    except (G.GitHubError, OSError) as e:
        print(f"credential: {e}", file=sys.stderr)
        sys.stdout.write("quit=true\n")


def _origin():
    """The repository of the folder that the command runs in."""
    import identity_lib as I
    import waves_lib as W
    return I.repo_of("/".join(re.split(r"[/:]", W.git(".", "remote", "get-url", "origin").rstrip("/"))[-2:]))


def _as_app(repo):
    """The environment in which `gh` writes to this repository as the app."""
    app = App()
    return dict(os.environ, GH_TOKEN=app.token(repo)) if app.there else None


def cmd_evidence(args):
    """Writes the `Evidence:` line, so that no worker sends the whole text of its pull request through a shell."""
    import builder_lib as B
    import github_lib as G
    import identity_lib as I
    try:
        repo = _origin()
        if not re.fullmatch(rf"https://github\.com/{G.ORG}/{re.escape(repo)}/actions/runs/\d+(/job/\d+)?", args.url):
            sys.exit(f"evidence: not a link to a CI run of {G.ORG}/{repo}: {args.url}")
        env = _as_app(repo)
    except (I.IdentityError, G.GitHubError, ValueError, OSError) as e:
        sys.exit(f"evidence: {e}")
    where = [str(args.pr), "-R", f"{G.ORG}/{repo}"]
    said = {"capture_output": True, "text": True, "encoding": "utf-8", "env": env}
    read = subprocess.run(["gh", "pr", "view", *where, "--json", "body", "-q", ".body"], **said)
    if read.returncode:
        sys.exit(f"evidence: {read.stderr.strip()}")
    text = B.with_evidence(read.stdout, args.url)
    if args.dry_run:
        print(f"evidence: #{args.pr} would get `Evidence: {args.url}`")
        return
    wrote = subprocess.run(["gh", "pr", "edit", *where, "--body-file", "-"], input=text, **said)
    if wrote.returncode:
        sys.exit(f"evidence: {wrote.stderr.strip()}")
    print(f"evidence: added to #{args.pr}")


def cmd_end(args):
    """The last command of an orchestrator: logs why it stops and ends its session, so its terminal closes."""
    import log_lib as L
    import waves_lib as W
    import work_lib
    conf, workspace, _ = _headquarters("end")
    try:
        L.write(workspace, conf, "stop", W.here(HERE)[0], None, args.cause)
        work_lib.end(workspace, args.wave)
    except (ValueError, OSError) as e:
        sys.exit(f"end: {e}")
    print(f"end: logged; the session of wave {args.wave} ends now")


def cmd_gh(rest):
    """Not through argparse: everything after `gh` is gh's. An issue that waits for a person is assigned to the owners, so
    that GitHub notifies them (notify_lib)."""
    import github_lib as G
    import identity_lib as I
    import notify_lib as N
    import waves_lib as W
    try:
        repo = I.gh_target(rest, _origin())
        env = _as_app(repo)
        rest, labels = N.addressed(rest, W.settings(HERE).get("owners") or ())
    except (I.IdentityError, G.GitHubError, ValueError, OSError) as e:
        sys.exit(f"gh: {e}")
    for label in labels:  # `gh` refuses a label that the repository does not have; one that is there stays as it is
        subprocess.run(["gh", "label", "create", label, "-R", f"{G.ORG}/{repo}"], env=env, capture_output=True)
    sys.exit(subprocess.run(["gh", *rest], env=env).returncode)


TASK_NUMBER = re.compile(r"^\d+\.\d+\.\d+\.\d+$")


def _identify(app, conf, repo):
    """identify(folder, task) for builder_lib: the worktree acts as the app, with workflow rights when its paths need them."""
    def identify(folder, task):
        paths = [line for line in task.splitlines() if "Allowed paths:" in line]
        app.setup(folder, repo != conf["headquarters"] and any(".github/workflows" in x for x in paths))
    return identify if app.there else None


def _branch_in(folder):
    import waves_lib as W
    return W.git(folder, "rev-parse", "--abbrev-ref", "HEAD")


def _ready(gh, repo, branch):
    """The head commit of the branch's pull request that waits as ready, or None: who goes on with such a one is a fix."""
    return next((p["head"] for p in gh.pulls(repo) if p["branch"] == branch and not p["merged"] and not p["draft"]), None)


def _room(workspace, conf, workers, repo, step):
    """Refuses new work above the limits of this computer."""
    import resource_lib as Q
    import run_lib as R
    why = Q.over(Q.measure(workspace, conf, workers), conf["limits"])
    if why:
        R.log_refused(workspace, conf, repo, step, "; ".join(why))
        sys.exit(f"session: nothing new starts on this computer: {'; '.join(why)}")


def cmd_session(args):
    import budget_lib as U
    import builder_lib as B
    import github_lib as G
    import resource_lib as Q
    import run_lib as R
    import waves_lib as W
    repo, workspace = W.here(HERE)
    conf, app, used = W.settings(HERE), App(), U.today()
    try:
        gh = app.github()
        if TASK_NUMBER.match(args.step):
            target, folder, role = _session_task(args, repo, workspace, conf, app, gh, used)
        else:
            seen = W.waves(conf, repo, args.wave)
            wave = seen[0] if args.wave else next(w for w in seen if w["repo"] == repo)
            target, role = wave["repo"], "builder"
            with Q.lock(workspace):  # read inside the lock: a session that waited decides on what is there now
                plan, state = W.read(wave, workspace, gh)
                if state is None:
                    sys.exit(f"{wave['name']}: no backlog in the v3 layout yet")
                held = None if args.resume else R.hold(conf, gh, wave["name"], used)
                if held:
                    sys.exit(f"session: nothing new starts: {held}")
                unit = B.find(state, args.step, args.item) if not state["error"] else None
                item = unit["item"] if unit else args.item
                workers = Q.running(workspace, gh, conf["breaker"]["ignore_checks"],
                                    lambda w, why: R.log_end(workspace, conf, w, why))
                if not any((w["repo"], w["task"]) == (target, args.step + (f"-{item}" if item else "")) for w in workers):
                    _room(workspace, conf, workers, target, args.step)
                folder, _ = B.run(plan, state, wave, workspace, gh, args.step, args.item, args.topic, args.resume,
                                  args.type or "feat", args.breaking, identify=_identify(app, conf, target))
                branch = _branch_in(folder)
                Q.register(workspace, target, args.step, folder, branch, None, item, fix=_ready(gh, target, branch))
    except (B.SessionError, G.GitHubError, ValueError, OSError) as e:
        sys.exit(f"session: {e}")
    _log_start(workspace, conf, used, target, args.step, args.item)
    print("\n".join(B.commands(folder, role)))


def _log_start(workspace, conf, used, target, step, item=None):
    import run_lib as R
    try:
        R.log_limits(workspace, conf, used)
        R.log_start(workspace, conf, target, step, item)
    except OSError as e:  # the builder is there; only the log is not
        print(f"not in the factory log: {e}")


def cmd_work(args):
    """Claims tasks of the central plan, runs each worker as a session in its task's worktree and waits for them."""
    import budget_lib as U
    import github_lib as G
    import waves_lib as W
    import work_lib
    repo, workspace = W.here(HERE)
    conf, app, used = W.settings(HERE), App(), U.today()
    if args.tell and len(args.tasks) != 1:
        sys.exit("work: --tell is for one task")
    try:
        gh = app.github()
    except (G.GitHubError, ValueError, OSError) as e:
        sys.exit(f"work: {e}")
    jobs, targets, failed = [], {}, False
    for number in dict.fromkeys(args.tasks):  # one after another: each claim sees the ones before it
        one = argparse.Namespace(command="work", step=number, item=None, topic=None, wave=None, type=None,
                                 breaking=False, resume=args.resume or bool(args.tell))
        try:
            if not TASK_NUMBER.match(number):
                sys.exit(f"work: {number} is not a task of the central plan")
            target, folder, role = _session_task(one, repo, workspace, conf, app, gh, used)
        except (SystemExit, G.GitHubError, RuntimeError, ValueError, OSError) as e:
            print(f"{number}: not started: {e}")
            failed = True
            continue
        jobs.append((number, folder, role, work_lib.told(workspace, number, args.tell)))
        targets[number] = target
    for number, target in targets.items():
        _log_start(workspace, conf, used, target, number)

    def spent(number):
        def stop(cause):
            import run_lib as R
            now = app.github()  # the worker ran for hours: neither the token nor what was read then still holds
            _, state = _central(args, repo, workspace, conf, now)
            line, = R.stop_task(workspace, conf, state, None, number, cause, now)
            return line.removeprefix(f"{number}: ")
        return work_lib.out_of_turns(workspace, number, stop)
    for line in work_lib.work_all(jobs, spent=spent, ended=lambda number: work_lib.forget_told(workspace, number)):
        print(line, flush=True)  # each as it comes: a wait that is cut off has shown what ended before it
    sys.exit(1 if failed else 0)


def cmd_orchestrate(args):
    import work_lib
    _, workspace, top = _headquarters("orchestrate")
    try:
        code = work_lib.orchestrate(workspace, top, args.wave, args.headless)
    except OSError as e:
        sys.exit(f"orchestrate: {e}")
    if code is None:
        sys.exit(f"orchestrate: an orchestrator of wave {args.wave} runs already")
    sys.exit(code)


def cmd_repair(args):
    """Repairs the merge conflict of one pull request that is no task's, in a worktree of its own."""
    import repair_lib
    conf, workspace, _ = _headquarters("repair")
    try:
        app = App()
        if not app.there:
            sys.exit("repair: not run. Without the factory app's key it would push under your own name")
        line = repair_lib.run(workspace, conf, app.github(), args.repository, args.pr,
                              lambda folder: app.setup(folder, False))
    except (*_errors(), RuntimeError) as e:  # RuntimeError: the identity could not be set
        sys.exit(f"repair: {e}")
    if line is None:
        sys.exit(f"repair: {args.repository}#{args.pr} is being repaired already")
    print(line)


def _central(args, repo, workspace, conf, gh):
    """(plan, state) of the central plan, for a command about one of its tasks."""
    import waves_lib as W
    if repo != conf["headquarters"]:
        sys.exit(f"{args.command}: a task of the central plan is handled in {conf['headquarters']}")
    plan, state = W.read(W.central(conf), workspace, gh)
    if state is None:
        sys.exit(f"{args.command}: there is no central plan yet")
    if state["error"]:
        sys.exit(f"{args.command}: {state['error']}")
    return plan, state


def _context(plan, workspace, number):
    """(lines of TASK.md, missing parts) of a task, from origin/main of its repository."""
    import context_lib as X
    import waves_lib as W
    task = plan["steps"][number]
    clone = os.path.join(workspace, task["repo"])
    W.git(clone, "fetch", "-q", "origin", "main")
    return X.lines(clone, "origin/main", task, plan["milestones"][task["milestone"]]["decisions"])


def _session_task(args, repo, workspace, conf, app, gh, used):
    """`session` of a task of the central plan. Returns (its repository, the worktree folder, the role that builds it)."""
    import builder_lib as B
    import public_lib
    import resource_lib as Q
    import run_lib as R
    import state_lib as S
    import waves_lib as W
    number = args.step
    if args.item or args.topic or args.wave:
        sys.exit("session: a task has no --item, --topic or --wave: its number says all")
    with Q.lock(workspace):  # read inside the lock: a session that waited decides on what is there now
        plan, state = _central(args, repo, workspace, conf, gh)
        if number not in plan["steps"]:
            sys.exit(f"session: there is no task {number} in the central plan")
        held = None if args.resume else R.hold(conf, gh, W.CENTRAL, used)
        if held:
            sys.exit(f"session: nothing new starts: {held}")
        target = plan["steps"][number]["repo"]
        if not args.resume:  # a repair of a red main goes before everything (resources.md)
            import automerge_lib as A
            red = A.red_checks(gh, target, conf)
            if red:
                sys.exit(f"session: nothing new starts in {target} while its main is red ({', '.join(red[:3])}): "
                         "repair it first")
        workers = Q.running(workspace, gh, conf["breaker"]["ignore_checks"],
                            lambda w, why: R.log_end(workspace, conf, w, why))
        unit = next(u for u in state["units"] if u["step"] == number)
        at_work = Q.at_work(workspace, [Q.wave_of(number), unit["wave"]])
        limit, reserved = conf["limits"]["workers"], plan["priorities"]["reserved"]
        why = Q.no_room(workspace, conf, plan, state, unit, workers, args.resume, at_work,
                        Q.measure(workspace, conf, workers))
        if why:
            R.log_refused(workspace, conf, target, number, why)
            sys.exit(f"session: {why}")
        wave = Q.place(limit, Q.by_wave(workers), reserved, unit)
        try:
            context, _ = _context(plan, workspace, number)
            public = None
            if target != conf["headquarters"]:
                private = public_lib.load(os.path.join(workspace, conf["headquarters"]), "origin/main", target)
                public = lambda text: public_lib.find(text, private)  # noqa: E731
            folder, _ = B.run_central(plan, state, workspace, gh, number, args.resume, args.type, args.breaking,
                                      identify=_identify(app, conf, target), context=context,
                                      options=gh.git_options, public=public)
        except B.Lost:
            raise
        except (B.SessionError, ValueError, OSError):
            if unit["state"] == S.READY:
                Q.start_failed(workspace, number)  # it keeps no lower task waiting for an hour
            raise
        Q.start_worked(workspace, number)
        branch = _branch_in(folder)
        Q.register(workspace, target, number, folder, branch, unit["wave"] if wave is None else wave,
                   fix=_ready(gh, target, branch))
    return target, folder, B.worker(plan["steps"][number]["type"])


def cmd_context(args):
    import github_lib as G
    import waves_lib as W
    repo, workspace = W.here(HERE)
    conf = W.settings(HERE)
    try:
        plan, _ = _central(args, repo, workspace, conf, G.GitHub())
        if args.task not in plan["steps"]:
            sys.exit(f"context: there is no task {args.task} in the central plan")
        found, missing = _context(plan, workspace, args.task)
    except (OSError, subprocess.TimeoutExpired, G.GitHubError) as e:
        sys.exit(f"context: {e}")
    print("\n".join([f"{args.task} reads, in {plan['steps'][args.task]['repo']}:", *found,
                     *([f"missing in the context pack: {', '.join(missing)}"] if missing else [])]))


def cmd_resources(args):
    import budget_lib as U
    import github_lib as G
    import resource_lib as Q
    import run_lib as R
    import waves_lib as W
    _, workspace = W.here(HERE)
    conf = W.settings(HERE)
    workers = Q.running(workspace, G.GitHub(), conf["breaker"]["ignore_checks"],
                        lambda w, why: R.log_end(workspace, conf, w, why))
    seen = Q.measure(workspace, conf, workers)
    print("\n".join([*Q.lines(seen, conf), f" today: {R.tokens(U.today())}",
                     *(f"  {w['repo']} {w['task']} since {w['since'][:16]}" for w in workers)]))
    why = Q.over(seen, conf["limits"])
    print(f"nothing new starts: {'; '.join(why)}" if why else "there is room for new work")


def cmd_priority(args):
    import plan_schema_lib as PS
    import resource_lib as Q
    import waves_lib as W
    repo, _ = W.here(HERE)
    conf, top = W.settings(HERE), root()
    if repo != conf["headquarters"]:
        sys.exit(f"priority: the order of the waves is in {conf['headquarters']}")
    if os.path.isdir(os.path.join(top, ".git")):
        sys.exit("priority: this is a main clone; change it in a worktree, for a pull request")
    folder = os.path.join(top, PS.PLAN)
    entries, _ = PS.entries(PS.read_files(folder))
    waves = sorted(int(n) for n, e in entries.items() if e["level"] == "wave")
    if args.wave not in waves:
        sys.exit(f"priority: there is no wave {args.wave}; there are: {', '.join(map(str, waves)) or 'none'}")
    path = os.path.join(folder, Q.PRIORITIES)
    now = {"order": waves, "reserved": {}}
    try:
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                now = Q.read_priorities(f.read(), {"steps": {}})
    except (PS.PlanError, KeyError, TypeError, ValueError) as e:
        sys.exit(f"priority: {path}: {e}")
    new = Q.put_first(now, args.wave)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(Q.order_text(new))
    print(f"order of the waves: {', '.join(map(str, new['order']))}. Running tasks finish; merge "
          f"{PS.PLAN}/{Q.PRIORITIES} for the next starts to follow it.")


def _wave(args):
    """(settings, workspace, GitHub, wave, plan, state) for a command about one wave: the named one, else this repository's."""
    import github_lib as G
    import waves_lib as W
    repo, workspace = W.here(HERE)
    conf, gh = W.settings(HERE), G.GitHub()
    seen = W.waves(conf, repo, args.wave)
    wave = seen[0] if args.wave else next(w for w in seen if w["repo"] == repo)
    plan, state = W.read(wave, workspace, gh)
    if state is None:
        raise ValueError(f"{wave['name']}: no backlog in the v3 layout yet")
    return conf, workspace, gh, wave, plan, state


def cmd_step_done(args):
    import finish_lib as F
    import github_lib as G
    try:
        conf, _, gh, wave, plan, state = _wave(args)
        why = F.step_open(plan, state, wave["repo"], args.step, conf["acceptance_check"], gh)
    except (F.FinishError, ValueError, OSError, G.GitHubError) as e:
        sys.exit(f"step-done: {e}")
    print("\n".join([f"{args.step} is not done:", *(f"  {w}" for w in why)]) if why else f"{args.step} is done")
    sys.exit(1 if why else 0)


def _own_terminal():
    """Whether a person can answer here. An agent's command has no terminal, and one that it makes itself (`script`) is
    still inside its session."""
    return sys.stdin.isatty() and not os.environ.get("CLAUDECODE")


def confirmed(milestone, wave):
    """Whether a person at a terminal types the milestone's name."""
    if not _own_terminal():
        return False
    try:
        return input(f"You have tested {milestone} of {wave}. Type {milestone} to approve it: ").strip() == milestone
    except EOFError:
        return False


def _headquarters(command):
    """(conf, workspace, the folder of this working tree), only in the headquarters."""
    import waves_lib as W
    repo, workspace = W.here(HERE)
    conf = W.settings(HERE)
    if repo != conf["headquarters"]:
        sys.exit(f"{command}: the central plan is in {conf['headquarters']}")
    return conf, workspace, root()


def _today():
    return dt.datetime.now(dt.timezone.utc).date().isoformat()


def typed(action, number):
    """Whether a person at a terminal types the number."""
    if not _own_terminal():
        return False
    try:
        return input(f"Your answer is recorded under your name. Type {number} to {action} it: ").strip() == number
    except EOFError:
        return False


def _text(path):
    if not path:
        return ""
    with open(path, encoding="utf-8") as f:
        return f.read()


def cmd_uat_phase(args):
    import finish_lib as F
    import github_lib as G
    import plan_schema_lib as S
    import records_lib as R
    conf, workspace, top = _headquarters("uat")
    action, number = args.action, args.target
    if action == "approve" or args.fix or args.wave:
        sys.exit("uat: a phase or task of the central plan takes start, run, return, accept, reject and void, without --fix "
                 "and --wave")
    if args.new and action != "run":
        sys.exit("uat: --new belongs to run")
    try:
        files, _, names = R.merged_plan(top, conf)
        entries = R.load(files, names)
        if action in ("accept", "reject", "void"):
            if args.dry_run:
                sys.exit(f"uat: {action} has no --dry-run")
            if action == "accept":  # the issue's text can be changed: show what the answer is about before it is given
                for line in F.under_test(entries, number, conf, G.GitHub()):
                    print(line)
            if not typed(action, number):
                sys.exit(f"uat: nothing recorded. Only a person answers a UAT, in a terminal, by typing {number}")
            gh = G.GitHub()  # the person's own login: an app's answer does not count
            if action == "accept":
                lines = F.accept(entries, number, conf, gh)
            elif action == "void":
                lines = F.void(entries, number, conf, gh)
            else:
                app = App()
                factory_gh = app.github()

                def log(event, cause):
                    import log_lib as L
                    try:
                        L.write(workspace, conf, event, entries[number]["fields"]["repo"], number, cause)
                    except OSError as e:  # the rejection is on GitHub; only the log is not written
                        print(f"not in the factory log: {e}")
                lines = F.reject_task(entries, number, args.reason, conf, gh, factory_gh, again=args.revert, log=log)
                if args.revert:
                    lines += F.revert(entries, number, conf, gh, factory_gh, workspace, factory_gh.git_options)
        elif action == "run":
            lines = F.run_phase(entries, number, conf, G.GitHub(), workspace, args.new)
        elif action == "return":
            gh = G.GitHub() if args.dry_run else App().github()
            lines = F.return_task(entries, number, args.reason, conf, gh, args.dry_run)
        else:
            gh = G.GitHub() if args.dry_run else App().github()
            lines = F.start_phase(entries, number, {"reviews": _text(args.reviews), "walk": _text(args.walk),
                                                    "commits": F.walked_commits(entries, number, workspace)}, conf, gh,
                                  args.dry_run)
    except (F.FinishError, R.RecordError, S.PlanError, ValueError, OSError, subprocess.TimeoutExpired,
            G.GitHubError) as e:
        sys.exit(f"uat: {e}")
    print("\n".join(lines))


def cmd_approve(args):
    import finish_lib as F
    import github_lib as G
    import plan_schema_lib as S
    import records_lib as R
    conf, _, top = _headquarters("approve")
    number = args.number
    branch = f"approve-{number}-{dt.datetime.now(dt.timezone.utc):%Y%m%d-%H%M%S}"  # a merged branch stays on GitHub
    try:
        files, _, names = R.merged_plan(top, conf)
        new = R.approve(files, names, number, _today())
        if args.dry_run:
            print("\n".join(f"would approve {S.PLAN}/{p}" for p in new))
            return
        gh = App().github()
        waiting = [p["url"] for p in gh.pulls(conf["headquarters"])
                   if p["branch"].startswith(f"approve-{number}-") and not p["merged"]]
        if waiting:
            sys.exit(f"approve: {waiting[0]} already waits for a person")
        title = f"docs(plan): approve {number}"
        F.push(top, branch, {f"{S.PLAN}/{p}": t for p, t in new.items()}, title, gh.git_options)
        url = gh.create_pull(conf["headquarters"], branch, title, "\n".join([
            "Merging this approves these tasks. It changes nothing but their `approved` date.", "",
            *(f"- [{p}]({S.PLAN}/{p})" for p in new), ""]), draft=False)
    except (R.RecordError, S.PlanError, ValueError, OSError, subprocess.TimeoutExpired, G.GitHubError) as e:
        sys.exit(f"approve: {e}")
    print(f"{len(new)} tasks, approved when a person merges: {url}")


def _records(conf, top, gh, dry):
    """The lines of `records`: opens the pull request of what is due, unless one is open."""
    import finish_lib as F
    import plan_schema_lib as S
    import records_lib as R
    import release_lib as Rel
    hq = conf["headquarters"]
    files, evidence, names = R.merged_plan(top, conf)
    waiting = [p["url"] for p in gh.pulls(hq) if p["branch"].startswith("records-") and not p["merged"]]
    if waiting:
        return [f"records: {waiting[0]} is still open; the rest comes after it"]
    entries = R.load(files, names)
    import log_lib as L
    import waves_lib as W
    log = L.read(W.here(HERE)[1], conf)
    new, written, notes = R.records_of(files, names, conf, gh, lambda n: R.approval_of(top, conf, gh, entries, n),
                                       Rel.recorded(entries, gh), evidence, lambda n: L.ran_on(log, n))
    lines = [f"records: {n}" for n in notes]
    if not new:
        return lines + ["records: nothing to record"]
    out = {**{f"{S.PLAN}/{p}": t for p, t in new.items()}, **{f"{S.EVIDENCE}/{p}": t for p, t in written.items()}}
    if dry:
        return lines + [f"would write {p}" for p in out]
    branch = f"records-{dt.datetime.now(dt.timezone.utc):%Y%m%d-%H%M%S}"
    title = "chore(plan): records"
    F.push(top, branch, out, title, gh.git_options)
    url = gh.create_pull(hq, branch, title, "\n".join([
        "Written by `factory records`: the factory's fields and the evidence, and nothing else.", "",
        *(f"- {p}" for p in out), ""]), draft=False)
    return lines + [f"records: {url}"]


def cmd_records(args):
    import finish_lib as F
    import github_lib as G
    import plan_schema_lib as S
    import records_lib as R
    conf, _, top = _headquarters("records")
    try:
        lines = _records(conf, top, G.GitHub() if args.dry_run else App().github(), args.dry_run)
    except (F.FinishError, R.RecordError, S.PlanError, ValueError, OSError, subprocess.TimeoutExpired,
            G.GitHubError) as e:
        sys.exit(f"records: {e}")
    print("\n".join(lines))


def _plan_entries(conf, workspace):
    """The entries of the central plan as merged, read from the headquarters clone."""
    import records_lib as R
    files, _, names = R.merged_plan(os.path.join(workspace, conf["headquarters"]), conf)
    return R.load(files, names)


def _window_hold(conf, workspace, gh):
    """(repository, task) -> why the plan keeps its pull request from merging (release_lib.hold), or None. Only a task of
    the central plan is looked up."""
    import release_lib as Rel

    def hold(repo, number):
        if not number or not TASK_NUMBER.match(number):
            return None
        return Rel.hold(_plan_entries(conf, workspace), conf, gh, repo, number)
    return hold


def _errors():
    import finish_lib as F
    import github_lib as G
    import plan_schema_lib as S
    import records_lib as R
    import release_lib as Rel
    import tag_lib as T
    return (F.FinishError, R.RecordError, S.PlanError, Rel.ReleaseError, T.TagError, G.GitHubError, ValueError, OSError,
            subprocess.SubprocessError)


def cmd_merge(args):
    import automerge_lib as A
    import waves_lib as W
    repo, workspace = W.here(HERE)
    conf = W.settings(HERE)
    try:
        app = App()
        if not app.there and not args.dry_run:
            sys.exit("merge: not done. Only the factory app hands a pull request over, never a person's login")
        gh = app.github()
        line, ok = A.hand_over(args.repo or repo, args.pr, conf, gh, _window_hold(conf, workspace, gh), dry=args.dry_run)
    except _errors() as e:
        sys.exit(f"merge: {e}")
    print(line)
    sys.exit(0 if ok or args.dry_run else 1)


def _log_release(workspace, conf, repo, lines):
    """What `release` said it tagged and what the tag holds, for the log."""
    import log_lib as L
    try:
        L.once(workspace, conf, "release", repo, cause="; ".join(lines))
    except OSError as e:  # the tag is there; only the log is not
        print(f"not in the factory log: {e}")


def cmd_release(args):
    import release_lib as Rel
    import waves_lib as W
    _, workspace = W.here(HERE)
    conf = W.settings(HERE)
    failed = False
    try:
        app = App()
        if not app.there and not args.dry_run:
            sys.exit("release: not made. Only the factory app tags and opens windows, never a person's login")
        gh = app.github()
        entries = _plan_entries(conf, workspace)
        chosen = [(r, c) for r, c in Rel.parts(entries)
                  if args.repository in (None, r) and args.component in (None, c)]
        if not chosen:
            sys.exit("release: the central plan releases nothing there")
        for repo, comp in chosen:
            if args.now:
                if args.repository is None:
                    sys.exit("release: `--now` takes the repository whose window opens")
                print(f"{repo} {comp}: would open a release window" if args.dry_run
                      else Rel.open_window(conf, gh, repo, comp, "a person asked for the release now"))
            lines, done = Rel.release(entries, conf, gh, repo, comp, args.dry_run)
            if done:
                _log_release(workspace, conf, repo, lines)
            failed = failed or not done
            print("\n".join(lines))
    except _errors() as e:
        sys.exit(f"release: {e}")
    sys.exit(1 if failed and args.repository and not args.dry_run and not args.now else 0)


def cmd_tick(args):
    import automerge_lib as A
    import budget_lib as U
    import github_lib as G
    import key_lib as K
    import resource_lib as Q
    import run_lib as Run
    import slot_lib
    import tick_lib
    import verify_lib as V
    import token_lib as T
    import waves_lib as W
    conf, workspace, top = _headquarters("tick")
    os.makedirs(os.path.join(workspace, ".slots"), exist_ok=True)
    lock = os.open(os.path.join(workspace, ".slots", "tick.lock"), os.O_CREAT | os.O_RDWR)
    if not slot_lib.try_lock(lock):
        print("tick: another tick runs; it does what is due")
        return
    try:
        app = App()
        if not app.there and not args.dry_run:
            sys.exit("tick: not run. Without the factory app's key it would act under your own name")
        gh = app.github()
        plan, state = W.read(W.central(conf), workspace, gh)
        if state is None:
            sys.exit("tick: there is no central plan yet")
        if state["error"]:
            sys.exit(f"tick: {state['error']}")
        entries = _plan_entries(conf, workspace)
        hold = _window_hold(conf, workspace, gh)

        def verify(repo, number):
            # `tick` hands over itself, after the same rules as `merge`: the verification turns nothing on
            return V.verify(repo, number, conf, G.GitHub(), workspace, dt.datetime.now(dt.timezone.utc).timestamp(),
                            K.read, held=lambda target, pull: "`factory tick` hands it to the merge queue")[0]

        import work_lib
        import repair_lib

        def repair(repo, number):
            work_lib.apart(top, repair_lib.unit(repo, number), ["repair", repo, str(number)],
                           f"run `factory repair {repo} {number}`")
        do = tick_lib.Actions(verify, lambda repo, number: A.hand_over(repo, number, conf, gh, hold)[0],
                              lambda: _records(conf, top, gh, False), lambda wave: work_lib.alive(workspace, wave),
                              lambda wave: work_lib.start_apart(top, wave), repair)
        used = U.today()
        held = Run.hold(conf, gh, W.CENTRAL, used)
        print("\n".join(tick_lib.tick(entries, plan, state, conf, workspace, gh, do, held, args.wave, args.dry_run,
                                      boot=tick_lib.boot_time(), limited=bool(used and used["limited"]),
                                      released=lambda repo, lines: _log_release(workspace, conf, repo, lines))))
    except (*_errors(), T.TokenError, K.KeyStoreError) as e:
        sys.exit(f"tick: {e}")
    finally:
        os.close(lock)


def G_step(pull):
    """The task of a pull request as verify sees it, or None."""
    import github_lib as G
    return G.step_of({"number": pull["number"], "branch": pull.get("branch", ""), "title": pull["title"],
                      "body": pull["body"]})[0]


def cmd_timer(args):
    import tick_lib
    import waves_lib as W
    repo, workspace = W.here(HERE)
    conf = W.settings(HERE)

    def run(command):
        r = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", timeout=60)
        return r.returncode, r.stdout + r.stderr
    try:
        tick_lib.timer(args.action, os.path.join(workspace, conf["headquarters"]), run, args.minutes)
    except (ValueError, OSError, subprocess.TimeoutExpired) as e:
        sys.exit(f"timer: {e}")


def cmd_uat(args):
    import finish_lib as F
    import github_lib as G
    if re.fullmatch(r"\d+(\.\d+){2,3}", args.target):
        return cmd_uat_phase(args)
    if (args.reviews and args.action != "start" or args.fix and args.action != "reject"
            or args.dry_run and args.action == "approve"):
        sys.exit("uat: --reviews belongs to start, --fix to reject, and --dry-run to both of them")
    if args.action in ("accept", "run", "return", "void") or args.reason or args.walk or args.revert or args.new:
        sys.exit("uat: a milestone takes start, approve and reject; accept, run, return, --walk, --new and --revert are for "
                 "a phase")
    args.milestone = args.target
    try:
        conf, workspace, gh, wave, plan, state = _wave(args)
        if args.action != "approve" and not args.dry_run:  # what a person approves stays a person's
            gh = App().github()
        if args.action == "start":
            text = ""
            if args.reviews:
                with open(args.reviews, encoding="utf-8") as f:
                    text = f.read()
            lines = F.start(plan, state, wave, args.milestone, text, conf, gh, args.dry_run)
        elif args.action == "reject":
            lines = F.reject(plan, state, wave, workspace, args.milestone, args.fix or [], conf, gh, args.dry_run)
        elif confirmed(args.milestone, wave["name"]):
            lines = F.approve(plan, state, wave, args.milestone, gh)
        else:
            sys.exit("uat: not approved. Only a person approves a milestone, in a terminal, by typing its name")
    except (F.FinishError, ValueError, OSError, G.GitHubError) as e:
        sys.exit(f"uat: {e}")
    print("\n".join(lines))


def cmd_start(args):
    import github_lib as G
    import start_lib
    import waves_lib as W
    repo, workspace = W.here(HERE)
    conf = W.settings(HERE)
    if repo != conf["headquarters"]:
        sys.exit(f"start runs in {conf['headquarters']}; here a wave is started with: claude --agent wave-lead")
    sys.path.insert(0, os.path.join(root(), "scripts"))
    import finish_lib
    import workspace_lib  # the cleanup after a merge is still v2's

    def clean(remove):
        lines = workspace_lib.worktrees(workspace, remove=remove, merged=True)[0]
        try:
            return lines + finish_lib.clear_folders(conf, G.GitHub(), workspace, remove)
        except G.GitHubError as e:
            return [*lines, "  uat", f"    the folders of walks and tests were not looked at: {e}"]
    try:
        failed = start_lib.start(conf, workspace, G.GitHub(), args.waves, dry=args.dry_run, clone=root(), clean=clean)
    except (ValueError, OSError, G.GitHubError) as e:
        sys.exit(f"start: {e}")
    sys.exit(1 if failed else 0)


def cmd_stop(args):
    import github_lib as G
    import inbox_lib
    import log_lib as L
    import run_lib as R
    import waves_lib as W
    repo, workspace = W.here(HERE)
    conf = W.settings(HERE)
    if args.all and args.wave:
        sys.exit("stop --all is for every repository: it takes no wave")
    if args.all:
        lines, failed = inbox_lib.stop_all(conf, G.GitHub())
        print("\n".join(lines))
        try:
            L.write(workspace, conf, "stop", conf["headquarters"], cause="kill switch" + (", not complete" if failed else ""))
        except OSError as e:
            print(f"not in the factory log: {e}")
        sys.exit(1 if failed else 0)
    try:
        home = repo == conf["headquarters"]
        central = [W.central(conf)] if home and args.wave in (None, W.CENTRAL) else []
        gh = G.GitHub()
        for wave in (central if args.wave == W.CENTRAL and home else W.waves(conf, repo, args.wave) + central):
            url = R.stop(conf, gh, wave["name"])
            if url:
                try:
                    L.write(workspace, conf, "stop", wave["repo"], cause=f"a person stopped the wave {wave['name']}")
                except OSError as e:  # the wave is stopped; only the log is not written
                    print(f"not in the factory log: {e}")
            print(f"{wave['name']}: nothing new starts on any computer; what runs finishes. Close "
                  f"{url or 'its factory-stop issue'} or run `start {wave['name']}` to go on")
    except (ValueError, OSError, G.GitHubError) as e:
        sys.exit(f"stop: {e}")


def cmd_inbox(args):
    import github_lib as G
    import inbox_lib
    import waves_lib as W
    lines, failed = inbox_lib.inbox(W.settings(HERE), G.GitHub())
    print("\n".join(lines))
    sys.exit(1 if failed else 0)


def cmd_breaker(args):
    import builder_lib as B
    import github_lib as G
    import run_lib as R
    import waves_lib as W
    repo, workspace = W.here(HERE)
    conf, gh, failed = W.settings(HERE), G.GitHub() if args.dry_run else App().github(), False
    if bool(args.step) != bool(args.cause) or args.item and not args.step or args.step and not args.wave:
        sys.exit("breaker: to stop one item, give its wave, --step and --cause")
    try:
        if (args.wave or "").isdigit() or args.wave == W.CENTRAL or TASK_NUMBER.match(args.step or ""):
            if args.item:
                sys.exit("breaker: a task of the central plan has no --item: its number says all")
            _, state = _central(args, repo, workspace, conf, gh)
            wave = int(args.wave) if (args.wave or "").isdigit() else None

            def private(target, text):
                import public_lib
                if target == conf["headquarters"]:
                    return []
                top = os.path.join(workspace, conf["headquarters"])
                return public_lib.find(text, public_lib.load(top, "origin/main", target))
            print("\n".join(R.stop_task(workspace, conf, state, wave, args.step, args.cause, gh, private, args.dry_run)
                            if args.step else R.breaker_of_wave(workspace, conf, state, wave, gh, args.dry_run)))
            return
        for wave in W.waves(conf, repo, args.wave):
            _, state = W.read(wave, workspace, gh)
            if state is None or state["error"]:
                print(f"{wave['name']}: " + (f"unknown: {state['error']}" if state else "no backlog in the v3 layout yet"))
                failed = failed or bool(state or args.step)
                continue
            if not args.step:
                print("\n".join([wave["name"], *R.breaker(workspace, conf, wave["repo"], state, gh, args.dry_run)]))
                continue
            unit = B.find(state, args.step, args.item)
            if unit["stopped"]:
                print(f"{args.step}: stopped already, #{unit['stopped']}")
            else:
                print(f"{args.step}: " + ("would stop" if args.dry_run else
                                          f"stopped: {R.trip(workspace, conf, wave['repo'], unit, args.cause, gh)}"))
    except (B.SessionError, ValueError, OSError, G.GitHubError) as e:
        sys.exit(f"breaker: {e}")
    sys.exit(1 if failed else 0)


def cmd_log(args):
    import log_lib as L
    import waves_lib as W
    repo, workspace = W.here(HERE)
    conf = W.settings(HERE)
    if args.action == "show":
        print("\n".join(L.lines(L.read(workspace, conf)[-20:]) or ["the factory log is empty"]))
        return
    if not args.event or not args.cause:
        sys.exit("log add needs an event and --cause")
    try:
        L.write(workspace, conf, args.event, args.repo or repo, args.step, args.cause)
    except (ValueError, OSError) as e:
        sys.exit(f"log: {e}")


def cmd_slot(args):
    import slot_lib as L
    import waves_lib as W
    _, workspace = W.here(HERE)
    count = W.settings(HERE)["slots"]
    if args.action == "run":
        command = args.rest[1:] if args.rest[:1] == ["--"] else args.rest
        if not args.name or not command:
            sys.exit("slot run needs the worktree folder, then `--` and the command")
        try:
            sys.exit(L.run(workspace, count, args.name, command))
        except OSError as e:
            sys.exit(f"slot: {e}")
    if args.rest:
        sys.exit(f"slot {args.action} takes no command")
    if args.action == "status":
        print("\n".join(L.status(workspace, count)))
    elif not args.name:
        sys.exit(f"slot {args.action} needs a name: the worktree folder")
    elif args.action == "take":
        line, ok = L.take(workspace, count, args.name)
        print(line)
        sys.exit(0 if ok else 1)
    else:
        print(L.release(workspace, count, args.name))


def cmd_check(args):
    import check_lib as C
    import github_lib as G
    import public_lib
    import waves_lib as W
    if args.public and args.pr:
        sys.exit("check: --public reads this branch, not a pull request: use them one after the other")
    repo, workspace = W.here(HERE)
    conf, top, person = W.settings(HERE), root(), []
    home = repo == conf["headquarters"]
    try:
        if args.public:
            clone, ref = (top, "HEAD") if home else (os.path.join(workspace, conf["headquarters"]), "origin/main")
            if not home:
                W.git(clone, "fetch", "-q", "origin", "main")
            # in the headquarters only the backlogs of products without a repository move to a public one
            folders = [f for f in C.folders(top, conf, repo) if f != W.PLAN] if home else [W.PLAN]
            seen, bad = [f"{f} has no private data" for f in folders] or ["no backlog here becomes public"], []
            for f in folders:
                bad += public_lib.check(top, f, C.base_of(top), public_lib.load(clone, ref, None if home else repo, f))
        else:
            private = public_lib.load(top, "HEAD") if home else None
            pull = G.GitHub().pull(repo, args.pr) if args.pr else None
            seen, bad, person = C.run(top, conf, repo, pull, (lambda text: public_lib.find(text, private)) if home else None,
                                        os.path.join(HERE, "gates.yaml"))
    except (ValueError, OSError, subprocess.TimeoutExpired, G.GitHubError) as e:
        sys.exit(f"check: {e}")
    print("\n".join(bad + [f"a person decides: {p}" for p in person]
                    + ([f"check: {len(bad)} problems"] if bad else [f"check: ok ({'; '.join(seen)})"])))
    sys.exit(1 if bad else 0)


def _denied(clone):
    """Finds our private data in a text that becomes public, from the merged records in a clone of the headquarters."""
    import public_lib
    private = public_lib.load(clone, "origin/main")
    return lambda text: public_lib.find(text, private)


def cmd_digest(args):
    import digest_lib as D
    import finish_lib as F
    import github_lib as G
    import plan_lib as P
    import waves_lib as W
    repo, workspace = W.here(HERE)
    conf, top, gh = W.settings(HERE), root(), G.GitHub()
    if repo != conf["headquarters"]:
        sys.exit(f"digest runs in {conf['headquarters']}, where the decisions are")
    waves = {w["repo"]: w for w in W.waves(conf, repo) if w["repo"] != repo}
    if args.write and args.write not in waves:
        sys.exit(f"digest: no repository {args.write}; there are: {', '.join(waves)}")
    try:
        W.git(top, "fetch", "-q", "origin", "main")
        files = P.read_ref(top, "origin/main", D.DECISIONS)
        entries, names = D.decisions(files, _denied(top)), D.moved(files.get("map.md"))
        mine = D.per_repository(files, entries, [args.write] if args.write else list(waves), conf.get("starters", []),
                                gh.product_ids)
        if args.write:
            lines = D.write(waves[args.write], workspace, gh, mine[args.write], names, conf, App().github())
        else:
            lines = [line for repo, seen in mine.items() for line in D.show([waves[repo]], workspace, gh, seen, names)]
    except (D.DigestError, F.FinishError, ValueError, OSError, subprocess.TimeoutExpired, G.GitHubError) as e:
        sys.exit(f"digest: {e}")
    print("\n".join(lines))


def cmd_request(args):
    import github_lib as G
    import request_lib
    import waves_lib as W
    try:
        conf, workspace, gh, wave, plan, state = _wave(args)
        if state["error"]:
            raise ValueError(state["error"])
        home = os.path.join(workspace, conf["headquarters"])
        W.git(home, "fetch", "-q", "origin", "main")
        lines = request_lib.run(plan, wave, conf, gh, args.repo, args.need, args.target, _denied(home), args.dry_run)
    except (request_lib.RequestError, ValueError, OSError, subprocess.TimeoutExpired, G.GitHubError) as e:
        sys.exit(f"request: {e}")
    print("\n".join(lines))


def cmd_deps(args):
    import deps_lib as D
    import github_lib as G
    import waves_lib as W
    conf, top = W.settings(HERE), root()
    today, days = dt.datetime.now(dt.timezone.utc).date(), conf["deps_min_age_days"]
    try:
        if args.write and W.git(top, "branch", "--show-current") in ("", "main"):
            sys.exit("deps: --write changes files: run it in the worktree of the step")
        rows, by_hand, failed = D.plan(top, D.Registry(conf, G.GitHub()), today, days)
        if args.write:
            D.write(top, rows)
    except (D.DepsError, OSError, subprocess.TimeoutExpired) as e:
        sys.exit(f"deps: {e}")
    print("\n".join(D.lines(rows, by_hand, today - dt.timedelta(days=days), args.write)))
    sys.exit(1 if failed else 0)


def cmd_key(args):
    import key_lib as K
    try:
        if args.action == "store":
            if not args.app or not args.file:
                sys.exit("key store needs the app and its .pem file")
            K.store(args.app, args.file)
            print(f"the key of {args.app} is stored and reads back the same. Now delete {args.file}, also from the recycle bin")
            return
        lines, good = K.status(dt.datetime.now(dt.timezone.utc))
    except K.KeyStoreError as e:
        sys.exit(str(e))
    print("\n".join(lines))
    sys.exit(0 if good else 1)


def cmd_token(args):
    import key_lib as K
    import token_lib as T
    import waves_lib as W
    repo, _ = W.here(HERE)
    conf = W.settings(HERE)
    app = T.VERIFIER if args.app == "verifier" else T.FACTORY
    try:
        token, _ = T.mint(app, args.repo or repo, conf, K.read, dt.datetime.now(dt.timezone.utc).timestamp(),
                          workflows=args.workflows)
    except (T.TokenError, K.KeyStoreError) as e:
        sys.exit(f"token: {e}")
    print(token)


def cmd_tag(args):
    import github_lib as G
    import tag_lib
    try:
        app = App()
        if not app.there:
            sys.exit("tag: not made. Only the factory app tags, never a person's login")
        lines = tag_lib.make(args.repo, args.name, app.github(), args.sha, args.dry_run)
    except (tag_lib.TagError, G.GitHubError, ValueError) as e:
        sys.exit(f"tag: {e}")
    print("\n".join(lines))


def cmd_update_from_template(args):
    import key_lib as K
    import token_lib as T
    import update_lib as U
    import waves_lib as W
    conf = W.settings(HERE)
    try:
        token, _ = T.mint(T.FACTORY, args.repo, conf, K.read, dt.datetime.now(dt.timezone.utc).timestamp(),
                          workflows=True)
        lines = U.update(args.repo, token, args.dry_run)
    except (T.TokenError, K.KeyStoreError, U.UpdateError) as e:
        sys.exit(f"update-from-template: {e}")
    print("\n".join(lines))


def cmd_plan(args):
    import plan_lib as P
    import plan_schema_lib as S
    import waves_lib as W
    repo, workspace = W.here(HERE)
    conf, top = W.settings(HERE), root()
    if repo != conf["headquarters"]:
        sys.exit(f"plan: the central plan is in {conf['headquarters']}")
    folder = os.path.join(top, S.PLAN)
    try:
        if args.action in ("status", "claim", "release"):
            import planning_lib as L
            mine, pid = L.session()
            if args.action == "status":
                print("\n".join(L.status(top, workspace, args.number, App().github(), mine)))
            elif args.action == "claim":
                print(L.claim(workspace, args.number, mine, pid))
            else:
                print(L.release(workspace, args.number, mine, args.force))
            return
        files = S.read_files(folder)
        if args.action == "import":
            import import_lib as I
            print("\n".join(I.run(top, S.known(top, conf), args.dry_run)))
        elif args.action == "new":
            options = {k: getattr(args, k) for k in ("title", "kind", "repo", "product", "number", "module", "paths",
                                                     "release", "needs", "type", "acceptance", "uat", "priority")}
            path, text = S.new(files, S.known(top, conf), args.level, args.parent, options, S.used_numbers(top))
            S._write(os.path.join(folder, path), text)
            print(f"{S.PLAN}/{path}")
        elif args.action == "templates":
            if args.write:
                S.write_templates(top)
            stale = S.stale_templates(top)
            print("\n".join(stale) if stale else f"{S.TEMPLATES}: as the schemas generate them")
            sys.exit(1 if stale else 0)
        elif args.action == "migrate":
            out, was, now = S.migrate(files)
            changed = sorted(p for p in out if out[p] != files.get(p))
            if not args.dry_run:
                for path in changed:
                    S._write(os.path.join(folder, path), out[path])
            print(f"schema {was} -> {now}: {len(changed)} files {'would change' if args.dry_run else 'changed'}")
        else:
            evidence = S.read_files(os.path.join(top, S.EVIDENCE), (".yaml",))
            errors = S.check(files, evidence, S.known(top, conf))
            errors += S.stale_templates(top)
            if args.base:
                import github_lib as G
                import records_lib as R
                since = W.git(top, "merge-base", args.base, "HEAD").strip()  # main may have been stamped since
                changed = [p for command in (("diff", "--name-only", "--no-renames", since),
                                             ("ls-files", "--others", "--exclude-standard"))
                           for p in W.git(top, *command).splitlines()]
                before, gh = P.read_ref(top, since, S.PLAN, (".md", ".yaml", ".yml")), G.GitHub()
                read = {S.PLAN: (".md", ".yaml", ".yml"), S.EVIDENCE: (".yaml",)}  # what the check reads of each folder
                errors += R.check_changes(
                    before, files, P.read_ref(top, since, S.EVIDENCE, (".yaml",)), evidence,
                    {p for p in changed if not any(p.startswith(f + "/") and p.endswith(e) for f, e in read.items())},
                    conf, gh, S.known(top, conf),
                    lambda n: R.approval_of(top, conf, gh, S.entries(before)[0], n))
            print("\n".join(errors) if errors else f"plan check: ok ({len(files)} files)")
            sys.exit(1 if errors else 0)
    except (ValueError, OSError) as e:  # PlanError, and a file that is not UTF-8
        sys.exit(f"plan: {e}")


def cmd_verify(args):
    import github_lib as G
    import key_lib as K
    import token_lib as T
    import verify_lib as V
    import waves_lib as W
    repo, workspace = W.here(HERE)
    conf = W.settings(HERE)
    try:
        gh = G.GitHub()
        hold = _window_hold(conf, workspace, gh)
        lines, ok = V.verify(args.repo or repo, args.pr, conf, gh, workspace,
                             dt.datetime.now(dt.timezone.utc).timestamp(), K.read,
                             held=lambda target, pull: hold(target, G_step(pull)))
    except (V.VerifyError, T.TokenError, K.KeyStoreError, *_errors()) as e:
        sys.exit(f"verify: {e}")
    print("\n".join(lines))
    sys.exit(0 if ok else 1)


def cmd_gates(args):
    import gates_lib
    import github_lib as G
    path = os.path.join(HERE, "gates.yaml")
    try:
        with open(path, encoding="utf-8") as f:
            team, entries = gates_lib.load(f.read())
        if args.write:
            target = os.path.join(root(), ".github", "CODEOWNERS")
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "w", encoding="utf-8", newline="\n") as f:
                f.write(gates_lib.codeowners(team, entries, G.ORG))
            print(f"{target}: {len(entries)} owned paths")
            return
    except (ValueError, OSError) as e:
        sys.exit(f"gates: {e}")
    lines = gates_lib.report(entries, [x.strip() for x in sys.stdin.read().splitlines() if x.strip()])
    print("\n".join(lines) if lines else "gates: no path of a person is touched")
    sys.exit(1 if lines else 0)


def cmd_auto_merge(args):
    import automerge_lib
    import gates_lib
    import github_lib as G
    import waves_lib as W
    repo, _ = W.here(HERE)
    conf = W.settings(HERE)
    if repo != conf["headquarters"]:
        sys.exit(f"auto-merge runs in {conf['headquarters']}; other repositories use the merge queue")
    try:
        with open(os.path.join(HERE, "gates.yaml"), encoding="utf-8") as f:
            entries = gates_lib.load(f.read())[1]
        lines, failed = automerge_lib.auto_merge(repo, conf, G.GitHub(), root(), entries)
    except (ValueError, OSError, subprocess.SubprocessError, G.GitHubError) as e:
        sys.exit(f"auto-merge: {e}")
    print("\n".join(lines))
    sys.exit(1 if failed else 0)


def cmd_rollback(args):
    import github_lib as G
    import rollback_lib
    import waves_lib as W
    lines, failed = rollback_lib.rollback(args.repo, W.settings(HERE), G.GitHub(), args.dry_run)
    print("\n".join(lines))
    sys.exit(1 if failed else 0)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="factory", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    m = commands.add_parser("metrics", help="delivery metrics from GitHub's history")
    m.add_argument("--since", type=dt.date.fromisoformat, required=True)
    m.add_argument("--until", type=dt.date.fromisoformat, default=dt.datetime.now(dt.timezone.utc).date())
    m.add_argument("--usage")
    m.add_argument("--write")
    m.set_defaults(run=cmd_metrics)
    for name, text in (("next", "what can start now"), ("conflicts", "open steps whose paths overlap"),
                       ("board", "every step with its state")):
        c = commands.add_parser(name, help=text)
        c.add_argument("wave", nargs="?", help="a wave; in the headquarters also `central`, the plan in docs/v3/plan/")
        c.set_defaults(run=cmd_read)
    s = commands.add_parser("session", help="start a builder on a step, or continue it")
    s.add_argument("step")
    s.add_argument("--item")
    s.add_argument("--topic")
    s.add_argument("--wave")
    s.add_argument("--type")
    s.add_argument("--breaking", action="store_true")
    s.add_argument("--resume", action="store_true")
    s.set_defaults(run=cmd_session)
    k = commands.add_parser("work", help="claim tasks of the central plan and run their workers (a lane agent's)")
    k.add_argument("tasks", nargs="+")
    k.add_argument("--resume", action="store_true")
    k.add_argument("--tell", help="one failure to repair, or the answer to the worker's question; implies --resume")
    k.set_defaults(run=cmd_work)
    o = commands.add_parser("orchestrate", help="run the orchestrator of one wave of the central plan")
    o.add_argument("wave", type=int)
    o.add_argument("--headless", action="store_true")
    o.set_defaults(run=cmd_orchestrate)
    rp = commands.add_parser("repair", help="repair the merge conflict of one pull request that is no task's")
    rp.add_argument("repository")
    rp.add_argument("pr", type=int)
    rp.set_defaults(run=cmd_repair)
    n = commands.add_parser("end", help="an orchestrator's last command: log why it stops and close its session")
    n.add_argument("wave", type=int)
    n.add_argument("--cause", required=True)
    n.set_defaults(run=cmd_end)
    v = commands.add_parser("evidence", help="write the `Evidence:` line of a pull request")
    v.add_argument("pr", type=int)
    v.add_argument("url")
    v.add_argument("--dry-run", action="store_true")
    v.set_defaults(run=cmd_evidence)
    a = commands.add_parser("start", help="clean up, show what waits and what is ready, and start waves")
    a.add_argument("waves", nargs="*")
    a.add_argument("--dry-run", action="store_true")
    a.set_defaults(run=cmd_start)
    commands.add_parser("inbox", help="everything that waits for a person").set_defaults(run=cmd_inbox)
    rp = commands.add_parser("report", help="progress, delivery, what went wrong and what waits for a person")
    rp.add_argument("--days", type=int, default=14)
    rp.set_defaults(run=cmd_report)
    x = commands.add_parser("stop", help="start nothing new, or with --all merge nothing by itself")
    x.add_argument("wave", nargs="?")
    x.add_argument("--all", action="store_true")
    x.set_defaults(run=cmd_stop)
    b = commands.add_parser("breaker", help="stop the items that failed too often")
    b.add_argument("wave", nargs="?")
    b.add_argument("--step")
    b.add_argument("--item")
    b.add_argument("--cause")
    b.add_argument("--dry-run", action="store_true")
    b.set_defaults(run=cmd_breaker)
    g = commands.add_parser("log", help="the factory log")
    g.add_argument("action", nargs="?", choices=("show", "add"), default="show")
    g.add_argument("event", nargs="?")
    g.add_argument("--cause")
    g.add_argument("--repo")
    g.add_argument("--step")
    g.set_defaults(run=cmd_log)
    d = commands.add_parser("step-done", help="whether a step is done, and what is missing")
    d.add_argument("step")
    d.add_argument("--wave")
    d.set_defaults(run=cmd_step_done)
    u = commands.add_parser("uat", help="hand a built milestone to a person, approve it or reject it")
    u.add_argument("action", choices=("start", "approve", "reject", "run", "return", "accept", "void"))
    u.add_argument("target", help="a milestone, or a phase or task of the central plan")
    u.add_argument("reason", nargs="?", help="of `reject <task>`, a person's, and of `return <task>`, the factory's own")
    u.add_argument("--walk")
    u.add_argument("--new", action="store_true", help="of `run`: main as it is now, for another round of an open UAT")
    u.add_argument("--revert", action="store_true")
    u.add_argument("--wave")
    u.add_argument("--reviews")
    u.add_argument("--fix", nargs=2, action="append", metavar=("STEP", "TEXT"))
    u.add_argument("--dry-run", action="store_true")
    u.set_defaults(run=cmd_uat)
    ap = commands.add_parser("approve", help="open the pull request that approves draft tasks")
    ap.add_argument("number", help="a wave, lane, phase or task")
    ap.add_argument("--dry-run", action="store_true")
    ap.set_defaults(run=cmd_approve)
    rc = commands.add_parser("records", help="open the pull request of what is tested, with its evidence")
    rc.add_argument("--dry-run", action="store_true")
    rc.set_defaults(run=cmd_records)
    mg = commands.add_parser("merge", help="hand a green pull request to the merge queue")
    mg.add_argument("pr", type=int)
    mg.add_argument("--repo")
    mg.add_argument("--dry-run", action="store_true")
    mg.set_defaults(run=cmd_merge)
    rl = commands.add_parser("release", help="tag tested work")
    rl.add_argument("repository", nargs="?")
    rl.add_argument("component", nargs="?")
    rl.add_argument("--now", action="store_true", help="open the release window first")
    rl.add_argument("--dry-run", action="store_true")
    rl.set_defaults(run=cmd_release)
    tk = commands.add_parser("tick", help="do everything that is due in the central plan")
    tk.add_argument("wave", nargs="?", type=int)
    tk.add_argument("--dry-run", action="store_true")
    tk.set_defaults(run=cmd_tick)
    tm = commands.add_parser("timer", help="run tick every few minutes (systemd, Linux)")
    tm.add_argument("action", choices=("install", "remove", "status"))
    tm.add_argument("--minutes", type=int, default=5)
    tm.set_defaults(run=cmd_timer)
    c = commands.add_parser("check", help="the backlog, the acceptance workflows, a pull request; --public: private data")
    c.add_argument("--pr", type=int)
    c.add_argument("--public", action="store_true")
    c.set_defaults(run=cmd_check)
    pl = commands.add_parser("plan", help="the central plan: new, check, migrate, templates")
    actions = pl.add_subparsers(dest="action", required=True)
    n = actions.add_parser("new", help="a new wave, lane, phase or task with the next free number")
    n.add_argument("level", choices=("wave", "lane", "phase", "task"))
    n.add_argument("parent", nargs="?", help="the number of the wave, lane or phase it is in")
    for name in ("title", "kind", "repo", "product", "number", "module", "release", "type", "uat", "priority"):
        n.add_argument(f"--{name}")
    for name in ("paths", "needs", "acceptance"):
        n.add_argument(f"--{name}", nargs="+")
    k = actions.add_parser("check", help="every problem of the plan")
    k.add_argument("--base", help="a git ref, such as origin/main")
    actions.add_parser("migrate", help="convert the plan to this schema").add_argument("--dry-run", action="store_true")
    actions.add_parser("templates", help="the generated templates").add_argument("--write", action="store_true")
    actions.add_parser("import", help="the old plans as drafts; runs once").add_argument("--dry-run",
                                                                                      action="store_true")
    actions.add_parser("status", help="where planning stands").add_argument("number", nargs="?")
    actions.add_parser("claim", help="this session plans a wave or lane").add_argument("number")
    r = actions.add_parser("release", help="give a wave or lane back")
    r.add_argument("number")
    r.add_argument("--force", action="store_true")
    pl.set_defaults(run=cmd_plan)
    i = commands.add_parser("digest", help="the decisions digest of the other repositories")
    i.add_argument("--write", metavar="REPOSITORY")
    i.set_defaults(run=cmd_digest)
    r = commands.add_parser("request", help="ask another repository for work")
    r.add_argument("repo")
    r.add_argument("need")
    r.add_argument("--for", dest="target", required=True, metavar="STEP_OR_MILESTONE")
    r.add_argument("--wave")
    r.add_argument("--dry-run", action="store_true")
    r.set_defaults(run=cmd_request)
    e = commands.add_parser("deps", help="the latest release of every dependency that is old enough")
    e.add_argument("--write", action="store_true")
    e.set_defaults(run=cmd_deps)
    k = commands.add_parser("key", help="the keys of the two GitHub Apps")
    k.add_argument("action", nargs="?", choices=("status", "store"), default="status")
    k.add_argument("app", nargs="?", choices=("trislab-factory", "trislab-verifier"))
    k.add_argument("file", nargs="?")
    k.set_defaults(run=cmd_key)
    o = commands.add_parser("token", help="a token of the factory app for one repository")
    o.add_argument("app", nargs="?", choices=("factory", "verifier"), default="factory")
    o.add_argument("--repo")
    o.add_argument("--workflows", action="store_true")
    o.set_defaults(run=cmd_token)
    i = commands.add_parser("identity", help="make a worktree act as the factory app")
    i.add_argument("folder", nargs="?", default=".")
    i.add_argument("--workflows", action="store_true")
    i.set_defaults(run=cmd_identity)
    c = commands.add_parser("credential", help="git's credential helper of such a worktree")
    c.add_argument("action")
    c.set_defaults(run=cmd_credential)
    commands.add_parser("gh", help="a writing gh command as the factory app: gh pr|issue|label ...")
    g = commands.add_parser("tag", help="a module's release tag, made by the factory app")
    g.add_argument("repo")
    g.add_argument("name")
    g.add_argument("--sha")
    g.add_argument("--dry-run", action="store_true")
    g.set_defaults(run=cmd_tag)
    u2 = commands.add_parser("update-from-template", help="open the next template update of a product repository")
    u2.add_argument("repo")
    u2.add_argument("--dry-run", action="store_true")
    u2.set_defaults(run=cmd_update_from_template)
    v = commands.add_parser("verify", help="the independent check of a pull request")
    v.add_argument("pr", type=int)
    v.add_argument("--repo")
    v.set_defaults(run=cmd_verify)
    h = commands.add_parser("gates", help="which paths belong to a person")
    h.add_argument("--write", action="store_true")
    h.set_defaults(run=cmd_gates)
    commands.add_parser("auto-merge", help="merge the pull requests that nothing speaks against").set_defaults(
        run=cmd_auto_merge)
    w = commands.add_parser("rollback", help="remove the rulesets that an adoption added")
    w.add_argument("repo")
    w.add_argument("--dry-run", action="store_true")
    w.set_defaults(run=cmd_rollback)
    t = commands.add_parser("slot", help="the slots for heavy runs")
    t.add_argument("action", nargs="?", choices=("status", "take", "release", "run"), default="status")
    t.add_argument("name", nargs="?")
    t.add_argument("rest", nargs=argparse.REMAINDER)
    t.set_defaults(run=cmd_slot)
    commands.add_parser("resources", help="what this computer can still carry").set_defaults(run=cmd_resources)
    p = commands.add_parser("priority", help="move a wave to the front of the order")
    p.add_argument("wave", type=int)
    p.add_argument("place", choices=("first",))
    p.set_defaults(run=cmd_priority)
    x = commands.add_parser("context", help="what the agents of a task read")
    x.add_argument("task")
    x.set_defaults(run=cmd_context)
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["gh"]:
        cmd_gh(argv[1:])
    args = parser.parse_args(argv)
    args.run(args)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
