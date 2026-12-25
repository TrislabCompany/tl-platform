#!/usr/bin/env python3
"""What CI runs on a change without deploying or planning it, run locally before a pull request.

The checks of check.yml (not tofu validate and test) and the Markdown lint of app-ci.yml.
This repository's own checks: keep them equal to its CI. It only reads.

    python .github/scripts/precheck.py [--base <ref>]    (default base: origin/main)

A check whose tool is missing is NOT RUN, never passed. Exit code 1 when a check fails.
"""

import argparse
import glob
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MARKDOWNLINT = "markdownlint-cli2@0.24.0"  # the version CI pins
# CI's config for a repository without its own .markdownlint* file.
MARKDOWN_CONFIG = (
    '{ "config": { "default": true, "MD013": false, "MD024": { "siblings_only": true }, '
    '"MD033": false, "MD041": false, "MD060": false } }'
)

# (name, command, endings of changed files that call for it)
CHECKS = [
    ("tofu fmt", ["tofu", "fmt", "-check", "-diff", "-recursive", "-no-color"], (".tf",)),
    ("actionlint", ["actionlint", "-no-color", "-ignore", 'property "workflow_(repository|sha)" is not defined'],(".yml", ".yaml")),
    ("action pins", ["python", ".github/scripts/check-pins.py"], (".yml", ".yaml")),
    ("shellcheck", ["shellcheck", ".github/scripts/*.sh"], (".sh",)),
    ("skill pointers", ["python", ".github/scripts/check-skills.py"], (".md",)),
    ("script tests", ["python", "-m", "unittest", "discover", "-s", ".github/scripts", "-p", "test_*.py"], (".py",)),
]


def git(*args: str) -> str:
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    return r.stdout.strip() if r.returncode == 0 else ""


def changed_files(base: str) -> list[str]:
    """The files that differ from where the branch left the base, committed or not, new ones included."""
    since = git("merge-base", base, "HEAD") or base
    names = git("diff", "--name-only", "--diff-filter=d", since).splitlines()
    names += git("ls-files", "--others", "--exclude-standard").splitlines()
    return sorted(set(names))


def run(command: list[str]) -> tuple[int | None, str]:
    """Exit code and output; the code is None when the tool is missing."""
    tool = sys.executable if command[0] == "python" else shutil.which(command[0])
    if not tool:
        return None, f"{command[0]} is not installed"
    args = []
    for arg in command[1:]:
        if "*" in arg and "/" in arg:  # a path pattern; a bare one belongs to the command
            args += [os.path.relpath(m, ROOT) for m in glob.glob(os.path.join(glob.escape(ROOT), arg))]
        else:
            args.append(arg)
    r = subprocess.run([tool, *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode, (r.stdout + r.stderr).strip()


def markdown_config() -> str:
    """CI's default config, written inside .git so that it is never committed."""
    path = os.path.join(git("rev-parse", "--absolute-git-dir"), ".markdownlint-cli2.jsonc")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(MARKDOWN_CONFIG)
    return path


def checks(files: list[str]) -> list[tuple[str, list[str]]]:
    """What to run for these changed files."""
    todo = []
    markdown = [f for f in files if f.endswith(".md")]
    if markdown:
        todo.append(("markdown lint", ["npx", "--yes", MARKDOWNLINT, "--config", markdown_config(), *markdown]))
    todo += [(name, command) for name, command, endings in CHECKS if any(f.endswith(endings) for f in files)]
    return todo


def main() -> int:
    parser = argparse.ArgumentParser(description="Run CI's static checks on the changed files.")
    parser.add_argument("--base", default="origin/main")
    files = changed_files(parser.parse_args().base)
    if not files:
        print("precheck: nothing changed")
        return 0
    print(f"precheck: {len(files)} changed files")
    failed = skipped = 0
    for name, command in checks(files):
        code, out = run(command)
        if code is None:
            skipped += 1
            print(f"  NOT RUN  {name}: {out}")
        elif code:
            failed += 1
            print(f"  FAILED   {name}")
            for line in out.splitlines()[-15:]:
                print(f"    {line[:200]}")
        else:
            print(f"  ok       {name}")
    note = "; say in the pull request what was not run" if skipped else ""
    print(f"{failed} failed, {skipped} not run{note}. tofu validate and test run as the module's README says.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
