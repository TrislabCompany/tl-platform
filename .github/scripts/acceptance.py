#!/usr/bin/env python3
"""Chooses and runs the acceptance tests of a pull request or of main (acceptance.yml).

  acceptance.py choose <plan.json>              what has to run, from GitHub and docs/plan/
  acceptance.py run <plan.json> <evidence dir>  runs it

Every test in tests/acceptance/ is tagged with its step: [Trait("step", "1.2.3")] in .NET, @step-1.2.3 in Playwright.
The rules are in docs/v3/quality-gates.md section 5 and docs/v3/backlog-layout.md in tl-product-ideas. A test's own
fixture starts the product; nothing here does.

Run from the root of the calling repository. PyYAML comes with GitHub's runners."""
import json
import os
import pathlib
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

TESTS, PLAN = "tests/acceptance", "docs/plan"
STEP_LINE = re.compile(r"^Step: (\d+\.\d+\.\d+)( final)?[ \t]*\r?$", re.M)
QUEUE_REF = re.compile(r"/pr-(\d+)-[0-9a-f]+$")
MERGED = """query($owner:String!,$name:String!,$base:String!,$endCursor:String){repository(owner:$owner,name:$name){
pullRequests(states:[MERGED],baseRefName:$base,first:100,after:$endCursor){pageInfo{hasNextPage endCursor}
nodes{body headRefName}}}}"""


# ---------------------------------------------------------------- what GitHub and docs/plan say
def gh(*args):
    r = subprocess.run(["gh", "api", *args], capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        sys.exit(f"::error::GitHub did not answer: {' '.join(r.stderr.split())[:300]}")
    return r.stdout


def step_of(body, branch):
    """(step, final), or (None, False) when the `Step:` line is missing or does not agree with the branch."""
    m = STEP_LINE.search(body or "")
    if not m or not branch.startswith(m.group(1) + "-"):
        return None, False
    return m.group(1), bool(m.group(2))


def fields_of(path):
    import yaml
    parts = path.read_text(encoding="utf-8").replace("\r\n", "\n").split("---\n", 2)
    if len(parts) < 3 or parts[0].strip():
        return {}
    try:
        fields = yaml.safe_load(parts[1])
    except yaml.YAMLError as e:
        sys.exit(f"::error file={path.as_posix()}::The fields at the top are not valid YAML: {e.__class__.__name__}")
    return fields if isinstance(fields, dict) else {}


def backlog(root):
    """({step: its fields}, the fields of the backlog)."""
    steps = {}
    for path in sorted((root / PLAN).glob("*/*.md")):
        fields = fields_of(path)
        if fields.get("step"):
            steps[str(fields["step"])] = fields
    readme = root / PLAN / "README.md"
    return steps, fields_of(readme) if readme.is_file() else {}


def touches(pattern, file):
    """Whether a path of a step names this file. Up to its first wildcard, as the factory does: too often, never too seldom."""
    p, f = pattern.strip("/").lower(), file.lower()
    wild = re.search(r"[*?\[]", p)
    return f.startswith(p[:wild.start()]) if wild else f == p or f.startswith(p + "/")


def choose(steps, conf, merged, pull=None):
    """What has to run. `merged` is [(body, branch)] of the merged pull requests; `pull` is the pull request, None on main."""
    done = {s for s, final in (step_of(*m) for m in merged) if final} | {str(s) for s in conf.get("finished_before") or []}
    plan = {"blocking": sorted(done), "trial": [], "must_have_tests": None, "build": True}
    if pull is None:
        return plan
    own, final = step_of(pull["body"], pull["branch"])
    shared = [str(p) for p in conf.get("shared") or []]
    files = [f for f in pull["files"] if not any(touches(p, f) for p in shared)]
    if not any(touches(TESTS, f) for f in files):  # a change of the tests themselves runs everything that is live
        done = {s for s in done if any(touches(str(p), f) for p in steps.get(s, {}).get("paths") or [] for f in files)}
        plan["build"] = False
    if own and (final or own in done):
        done.add(own)
    elif own:
        plan["trial"] = [own]
    if final and steps.get(own, {}).get("acceptance"):
        plan["must_have_tests"] = own
    plan["blocking"] = sorted(done)
    plan["build"] = plan["build"] or bool(plan["blocking"] or plan["trial"])
    return plan


def read_pull(repo, number):
    p = json.loads(gh(f"repos/{repo}/pulls/{number}"))
    files = gh("--paginate", f"repos/{repo}/pulls/{number}/files?per_page=100", "--jq",
               ".[] | .filename, (.previous_filename // empty)").split("\n")
    return {"body": p["body"], "branch": p["head"]["ref"], "files": [f for f in files if f]}


def read_merged(repo, base):
    owner, name = repo.split("/")
    lines = gh("graphql", "--paginate", "-f", f"query={MERGED}", "-f", f"owner={owner}", "-f", f"name={name}", "-f", f"base={base}",
               "--jq", ".data.repository.pullRequests.nodes[] | [.body, .headRefName] | @json")
    return [json.loads(line) for line in lines.splitlines() if line]


# ---------------------------------------------------------------- running
def dotnet_filter(steps):
    return "|".join(f"step={s}" for s in steps)


def playwright_grep(steps):
    return "@step-(" + "|".join(re.escape(s) for s in steps) + r")(?![\d.])"


def trx_total(folder):
    total = 0
    for path in folder.rglob("*.trx"):
        total += sum(int(c.get("total", 0)) for c in ET.parse(path).getroot().iter() if c.tag.endswith("}Counters"))
    return total


def playwright_total(report):
    if not report.is_file():
        return 0
    stats = json.loads(report.read_text(encoding="utf-8"))["stats"]
    return stats["expected"] + stats["unexpected"] + stats["flaky"]


def call(args, cwd, env=None):
    print(f"::group::{' '.join(args)}", flush=True)
    code = subprocess.run(args, cwd=cwd, env={**os.environ, **(env or {})}).returncode
    print("::endgroup::", flush=True)
    return code == 0


def suites(root):
    """(the .NET projects, the folders with a Playwright configuration)."""
    def ours(p):
        return not {"node_modules", "bin", "obj"} & set(p.parts)
    top = root / TESTS
    return ([p for p in sorted(top.rglob("*.csproj")) if ours(p)],
            sorted({p.parent for p in top.rglob("playwright.config.*") if ours(p)}))


def run(root, steps, evidence):
    """(all green, how many tests ran) for these steps; with no step it only proves that the tests build."""
    ok, count = True, 0
    projects, browsers = suites(root)
    for n, project in enumerate(projects):
        if not steps:
            ok = call(["dotnet", "build", str(project), "--nologo"], root) and ok
            continue
        out = evidence / f"dotnet-{n}"
        ok = call(["dotnet", "test", str(project), "--nologo", "--filter", dotnet_filter(steps), "--logger", "trx",
                   "--results-directory", str(out)], root) and ok
        count += trx_total(out)
    for n, folder in enumerate(browsers):
        if not steps:
            ok = call(["npx", "playwright", "test", "--list"], folder) and ok
            continue
        out = evidence / f"playwright-{n}"
        ok = call(["npx", "playwright", "test", "--grep", playwright_grep(steps), "--pass-with-no-tests", "--reporter=list,json",
                   "--output", str(out)], folder, {"PLAYWRIGHT_JSON_OUTPUT_NAME": str(out / "report.json")}) and ok
        count += playwright_total(out / "report.json")
    return ok, count


def carry_out(root, plan, evidence, runner=run):
    """(exit code, the lines of the summary)."""
    lines, bad = [], False
    own = plan["must_have_tests"]
    rest = [s for s in plan["blocking"] if s != own]
    if own:
        ok, count = runner(root, [own], evidence / "own")
        if not count:
            lines.append(f"- **{own}: no test ran.** Its step lists `acceptance`, so `{TESTS}/` must hold tests tagged with it")
        else:
            lines.append(f"- {own} (this step, final): {count} tests, {'green' if ok else '**red**'}")
        bad = not ok or not count
    if rest:
        ok, count = runner(root, rest, evidence / "done")
        lines.append(f"- Done steps {', '.join(rest)}: {count} tests, {'green' if ok else '**red**'}")
        bad = bad or not ok
    if plan["trial"]:
        ok, count = runner(root, plan["trial"], evidence / "trial")
        lines.append(f"- {plan['trial'][0]} (this step, not final yet): {count} tests, "
                     f"{'green' if ok else 'red, which does not block before the final pull request'}")
    if not (own or rest or plan["trial"]) and plan["build"]:
        ok, _ = runner(root, [], evidence)
        lines.append(f"- No step's tests apply. The tests {'build' if ok else '**do not build**'}")
        bad = bad or not ok
    return int(bad), lines or ["- No acceptance test applies to this change"]


def main(args):
    root = pathlib.Path(".")
    if args[0] == "choose":
        repo, event = os.environ["REPO"], os.environ["EVENT"]
        steps, conf = backlog(root)
        queue = QUEUE_REF.search(os.environ.get("QUEUE_REF") or "")
        number = queue.group(1) if queue else os.environ.get("PR")
        if event in ("pull_request", "merge_group") and not number:
            sys.exit("::error::This run belongs to no pull request")
        pull = read_pull(repo, number) if event in ("pull_request", "merge_group") else None
        plan = choose(steps, conf, read_merged(repo, os.environ["BASE"].removeprefix("refs/heads/")), pull)
        projects, browsers = suites(root)
        plan["build"] = plan["build"] and bool(projects or browsers)
        pathlib.Path(args[1]).write_text(json.dumps(plan), encoding="utf-8")
        print(json.dumps(plan, indent=1))
        needed = plan["build"] or bool(plan["must_have_tests"])
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write(f"dotnet={str(needed and bool(projects)).lower()}\n")
            f.write(f"browsers={' '.join(p.as_posix() for p in browsers) if needed else ''}\n")
        return 0
    plan = json.loads(pathlib.Path(args[1]).read_text(encoding="utf-8"))
    evidence = pathlib.Path(args[2]).resolve()
    evidence.mkdir(parents=True, exist_ok=True)
    code, lines = carry_out(root, plan, evidence)
    print("\n".join(lines))
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
        f.write("### Acceptance tests\n\n" + "\n".join(lines) + "\n")
    if code:
        print("::error::The acceptance tests are not green; the job summary says which step")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
