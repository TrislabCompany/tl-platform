# tl-platform

> The versioned building parts of the Trislab platform: the `landing-zone` module, the stamp templates, their building blocks, the reusable app workflows and the platform's own images. `tl-cloud-infrastructure` and the app repositories pin each one by its release tag.

This file is the guide for every AI coding tool (Claude Code, Cursor, Codex, …). `CLAUDE.md` only imports it. The platform spec (spec v2) lives in `tl-cloud-infrastructure` under `docs/spec/v2/` and is not published; where it is named below, ask a member of `devops` for it when you don't have the local clone.

## Role

The same block starts the `AGENTS.md` of every Trislab repository, so an agent in any of them knows where a change belongs.

- **For:** the versioned building parts that `tl-cloud-infrastructure` and the app repositories pin by tag.
- **Contains:**
  - the `landing-zone` module;
  - the stamp templates, such as `aca-app`, with their building blocks and generators;
  - the reusable app workflows `app-ci`, `app-deploy`, `app-release` and `app-promote`;
  - the platform's own images.
  - the local telemetry stack for developer computers (`observability/`).
- **Never contains:** live state or credentials; anything applied from here; framework or product code; customer names.
- **A change goes elsewhere when it is:**
  - using a module (a landing zone, a stamp, a hostname, a repository, an Environment): `tl-cloud-infrastructure`;
  - a framework building block or reusable module: `tl-framework` (today `tl-template-saas`);
  - starter scaffolding: `tl-product-saas` (not created yet), `tl-product-webapp` (today `tl-template-webapp`) or `tl-template-website`;
  - a product's own code: its product repository;
  - a product idea, plan, decision or hand-off plan: `tl-product-ideas` (private).
- **Released as:** a tag `<module>/vX.Y.Z` per module, which `factory tag` or an organization owner creates on the merge commit (see Rules).
- **Skills:** `.agents/skills/`, listed under [Skills](#skills).
- **Scripts:** each stamp template's `generate.ps1`, and the commands under [Checks](#checks).
  - `observability/claude-code/usage.py` summarises Claude Code's local session logs per day, repository and branch and compares them with the local stack; `--publish`, which `setup.py` schedules, sends the stack the daily totals by repository worked in (`observability/README.md`).
  - `.github/scripts/check-config-manifest.py` checks an app's settings against its `config-manifest.json` (D-47). The three app workflows that deploy embed it, and its tests (`test_check_config_manifest.py`) fail when a copy differs: change the script, then paste it into all three.
  - Add a script when the same kind of work comes back and a script makes it faster and cheaper in tokens. Name it here, and in the skill that uses it. Write none for one-off work.
  - A script prints a summary and the errors, not a dump.

## Repository map

| Path | What | Released as |
| --- | --- | --- |
| `landing-zone/` | Builds one application landing zone from its `landing-zones/<lz>.yaml` (spec 05). Called once per landing zone by `landing-zones/_root` in `tl-cloud-infrastructure` | `landing-zone/vX.Y.Z` |
| `stamps/<template>/` | A stamp template, such as `aca-app`, with its generator `generate.ps1`, `stamp.schema.json` and catalog (spec 06) | `<template>/vX.Y.Z`, e.g. `aca-app/v1.0.3` |
| `blocks/<block>/` | Building blocks the stamp templates use by relative path | Not on their own: with the template that uses them |
| `.github/workflows/app-*.yml` | The reusable app workflows `app-ci.yml`, `app-deploy.yml`, `app-release.yml`, `app-promote.yml` (spec 13 section 9) | `app-workflows/vX.Y.Z`, tested first as `app-workflows/vX.Y.Z-rc.<n>` |
| `.github/workflows/verifier*.yml`, `acceptance.yml`, `merge-gate.yml`, `pr-title.yml`, `security-scan.yml`, `release.yml` | The reusable workflows of the factory's v3, with their scripts in `.github/scripts/`. How a repository calls one is in the comment at the top of the file | A caller pins a commit of `main`; tags come with this repository's adoption of v3 |
| `images/<image>/` | The platform's own container images, such as `platform-placeholder`; built by their workflow on a tag | `<image>/vX.Y.Z` |
| `observability/` | The local telemetry stack: Docker Compose with the OpenTelemetry Collector, Prometheus, Loki, Tempo and Grafana, and the script that switches on Claude Code's export. Its `README.md` says how to start it | Not released |
| `renovate/default.json` | The Renovate preset every Trislab repository extends (`github>TrislabCompany/tl-platform//renovate/default`): weekly grouped updates, digests pinned, security updates at once, auto-merge once a person approves | Read from `main` by Renovate |
| `.github/workflows/check.yml` | The required check `check` on every PR | Not released |
| `.claude/rules/` | The coding rules, loaded by path (below) | Not released |
| `.agents/skills/`, `.claude/` | The skills below, their Claude Code pointers, and `.claude/settings.json`, which denies creating or pushing tags, `tofu apply` and signing in | Not released |

Each module's `README.md` ends with a **Changes** section: one entry per release, newest first.

## Coding rules

The rules for writing code are in `.claude/rules/`. Each has `paths:` front matter, so Claude Code loads it when you touch a matching file; other tools: read the rule before working in that area. Each rule says which check enforces it; the prose is what review has to catch.

| Working on… | Read |
| --- | --- |
| Any `.tf` file: module layout, variables, types, names, `for_each`, comments | `coding-hcl.md` |
| `tests/*.tftest.hcl`: scenarios, rejected cases, mocks | `testing.md` |
| `.github/`: workflows, pins, permissions, logging in a run, scripts | `workflows.md` |
| Inputs, outputs, schemas and the app workflows' interface: what a consumer relies on | `contracts.md` |

## Git and review

- Branch from `main` with a short kebab-case topic; a release branch is `<module>-v<x.y.z>` (`release-module` skill). One change per PR; a workflow change goes in its own PR.
- **Worktrees and cleanup** follow [Working on a change](#working-on-a-change): one worktree per parallel change, removed with its branches as soon as it is merged.
- The PR title is an imperative plain sentence of 72 characters or fewer, a release `<module> vX.Y.Z`; it becomes the squash commit.
- A PR merges with the check `check` green and one CODEOWNERS approval (`devops`), never your own. The author resolves the threads.
- A review checks: the consumer's view (`contracts.md`: is this a major?), a rejected case for each new limit, pins, permissions, the README's Changes entry, no secrets or customer names.

## Working on a change

These steps work from a clone of this repository alone. This repository's own rules below say how to write its code.

**Before you change a file** (every person and agent):

1. Read this `AGENTS.md`.
2. Read each file in `.claude/rules/` whose `paths:` front matter matches a file you will change, and each rule without `paths:`.
3. When the task matches a skill in `.agents/skills/`, read its `SKILL.md` and follow it.
4. A rule or skill that no longer matches the code is fixed in the same pull request.

**Before you open a pull request,** and before you push to one that is open, run this repository's precheck: `python .github/scripts/precheck.py`. It runs what this repository's CI runs on your changes without building or testing them, Markdown lint included. Fix every failure, also an older one in a file you touched, because CI checks the whole file. Then run this repository's tests. Anything it reports as not run, run another way or name in the pull request. When CI gains or changes a check of this kind, change the precheck in the same pull request.

| Topic | Rule |
| --- | --- |
| Branches | One branch from an up-to-date `main` per change, named for what it does. Work in parallel in `git worktree`s, one per branch; never switch a checkout someone else is using. |
| Task file | When a `TASK.md` is in your worktree (never committed), it is your scope: it names you, the item, its allowed paths and its commands. Change files only in your own worktree and inside its allowed paths, run its commands, report what it asks. A change outside the allowed paths is a question to the person or lead who started you. |
| Product docs | In a product repository, `docs/product/` says what the product does for its users. A change that adds, changes or removes a feature, module, role, permission, screen, rule or integration updates its page and the feature list in `docs/product/README.md` in the same pull request; a new module gets its page in the pull request that creates it. |
| Ending | A builder's work ends when its pull request is open and CI is green: report the item, the pull request and whether Done when holds, then stop. Review fixes are a new task on the same worktree and `TASK.md`. |
| Messages | Builders working together may message each other for questions and handoffs. A decision or a contract change goes to the person or lead who started you and is written down before code depends on it, never only agreed in a message. |
| Refusals | When a hook, a permission rule or the permission mode refuses an action, report it; never retry it another way (another tool, a script, a subagent). Change files only with the Edit and Write tools, never with a shell command (`sed -i`, `>`, `tee`). |
| Merging | A person merges; an agent never does. |
| Reviews | Before asking for review, check the diff, read-only. This repository has no review agents: apply the rules of this file and `.claude/rules/`. |
| Docker | Docker Compose runs `observability/docker-compose.yml`; [observability/README.md](observability/README.md) says where it runs from and when to stop it. Worktrees share one Docker, so no second copy is started from a worktree. |
| Heavy runs | At most two at once on one computer: integration tests, browser test suites, image builds, `docker compose up --build`. Never repeat a run without an edit in between. |
| Cleanup | After a merge, delete the branch and its worktree. Never remove a worktree with `rm -rf`: it can follow a link and delete another folder. |
| Waiting | Wait for CI with `gh pr checks <n> --watch`, never with `sleep`. |

## Rules

- **Tags.** A release tag is `<module>/v<major>.<minor>.<patch>`, where `<module>` is the folder's last path segment. It goes on the merge commit of a merged PR. An agent creates it only with `factory tag` (skill `release-module`), never with `git tag` and a push; an organization owner may also create it by hand. A tag is never moved, deleted or reused, a deleted rc included; a fix is a new version. Never tag `v*`.
- **Semantic versioning** by what a consumer must do:
  - stamp template (spec 06 section 8): major when a stamp needs a `stamp.yaml` change or the plan recreates a resource that holds data or traffic; minor for new optional fields or resources; patch for a fix with no interface change;
  - `app-workflows` (spec 13 section 9): major for a new required input, a permission the callers must grant, or a `platform.yaml` field; minor for a feature; patch for a fix. Renovate never bumps a major, so the bump PR makes the caller changes;
  - `landing-zone`: major when a landing zone's `lz.yaml` or the root's call must change; minor for a new optional input; patch for a fix. Under `0.x`, a breaking change is a minor bump.
- **Nothing signs in from this repository.** No cloud credentials, no `tofu apply`, no state. The modules are tested offline with mock providers.
- **The repository is public.** No customer names, secrets, subscription IDs or internal URLs in code, docs, PRs or commits.
- **Pins.** Actions are pinned by full commit SHA with the version in a comment. Images are pinned by version and digest.
- **No AI attribution.** No `Co-Authored-By:` trailer and no "generated with" line in a commit, PR title, description or comment. Commit with your Trislab account.
- **Writing.** Write "section N", never "§", and a change set by its full name (`CS-NN-short-description`), never the bare number.
- **The spec is local.** Spec v2 (`docs/spec/v2/` in `tl-cloud-infrastructure`) is git-ignored on purpose: never commit, push or quote it in a PR.
- **Startup phase.** Build only what the pilots need; defer the rest, and name the trigger that brings it back.

## Checks

Run before every push, as `check.yml` does:

```bash
tofu fmt -check -diff -recursive
# in each folder with a versions.tf:
tofu -chdir=<dir> init -backend=false && tofu -chdir=<dir> validate
tofu -chdir=<dir> test          # where a tests/ folder exists
actionlint
python3 .github/scripts/check-pins.py      # every uses: pinned by full SHA, with the version in a comment
shellcheck .github/scripts/*.sh
python3 .github/scripts/check-skills.py
python3 .github/scripts/precheck.py      # before a pull request: these checks and Markdown lint, on what changed
python3 -m unittest discover -s .github/scripts -p 'test_*.py'
```

## Skills

Skills live only in `.agents/skills/<name>/SKILL.md`. When a task matches a skill, read that file and follow it. Claude Code finds skills only in `.claude/skills/`, so each skill also has a pointer `.claude/skills/<name>/SKILL.md`, with the same front matter and a body that sends the agent to the real file. Add one with every new skill; `check` fails without it (`.github/scripts/check-skills.py`).

| Skill | Use when |
| --- | --- |
| [`release-module`](.agents/skills/release-module/SKILL.md) | Releasing a module: choosing its version, writing its Changes entry and opening the release PR; after the merge, creating the tag with `factory tag` |
| [`rollout-module`](.agents/skills/rollout-module/SKILL.md) | Taking a released module version to its consumers: the bump PRs in `tl-cloud-infrastructure` ring by ring, or in the app repositories and templates |
