---
# Generated from `tl-product-ideas` (.claude/skills/uat/SKILL.md), do not edit here.
name: uat
description: Hand a built milestone to a person and help them test it — run the reviews of the whole milestone, start the UAT with its pack, show how to run the product locally, and turn what is wrong into fix steps. Use when every step of a milestone is done, or when the user wants to test, approve or reject a milestone.
---

# uat

The commands are `python .factory/factory.py <command>`, shown here as `factory <command>`.

## Hand it over (the wave lead)

1. **Is it built?** `factory next <wave>` shows every step of the milestone as done, and `main` is green.
2. **Review the milestone as a whole.** Each pull request was reviewed alone; now look at what they do together. Start these reviewers at once, each with the paths that changed since the last UAT tag (for the first milestone, since its first step):
   - `security-reviewer`, always;
   - `ui-reviewer` with every screen of the milestone, where this repository has that role;
   - `perf-reviewer`, where this repository has that role, and the result of a performance smoke run if the repository has one. That run needs a slot.
3. **A blocking finding is fixed first.** It becomes a fix step, or a question to the person when the spec does not cover it. Do not start UAT with one open.
4. **Write the results** to a file in your worktree that git ignores, in plain words: what was reviewed, what was found and fixed, which notes remain, and what was not checked. The person reads it, and the issue is public where the repository is.
5. `factory uat start m<n> --reviews <file> --dry-run`, read it, then run it without `--dry-run`. It tags `main` and opens the `uat` issue.
6. Report one line, and end the session.

## A phase of the central plan (the orchestrator)

1. **Put it on this computer.** `factory uat run <phase>` puts each repository of the phase, as `main` is now, into a folder of its own, and names them. `uat start` hands over exactly these commits, so review and walk these folders and nothing else. For another round of an open UAT, add `--new`. A person may be testing at the same time, in the folder `<repository>-uat-<phase>`: yours is `<repository>-walk-<phase>`. Leave theirs alone, and never stop a product that you did not start; when it holds the ports, yours does not start: clean up as in step 3, end and say so. `factory start` removes both folders once the UAT is over.
2. **Review the phase as a whole,** all at once, each with that folder and the files that the phase's pull requests changed: `security-reviewer` always, `perf-reviewer`, and `ui-reviewer` for screens. A role that this repository does not have is named in the results as not done, never skipped in silence.
3. **Walk through it.** When the phase changed only documents, there is nothing to start: walk it by reading. Take "What to test together" step by step against the files in the walk's folder, also a step that a person would do on a page of GitHub which shows such a file, and say in the walk file that it was read, not clicked. A step that needs a running product, or something that no file shows, did not work: the next points say what then. Otherwise start the product on the ports in its `docs/local-ports.md`, on demo data only. Every command that starts or stops it begins with the whole path of its folder, `cd <folder> && ...`; the guard hook refuses it elsewhere.
   - With a compose file: `cd <folder> && docker compose up -d --build`, after `factory slot take <folder's name>`. `uat run` has written its `.env`, which gives it containers and data of its own, so skip that step of the README. Do not use `dotnet run` there: it would take the person's containers.
   - Without one: as its README says, with npm, pnpm or dotnet, in the background.

   In the browser, do "What to test together" of the phase step by step, as a person would, and open nothing but the product, on `http://localhost:<port>`. The guard hook refuses another address, code in the page, a `filename`, and an upload from outside the walk's folder.

   **Clean up at every end of a walk,** also when the product did not start or a step failed: `cd <folder> && docker compose down -v --rmi=local`, or `TaskStop` for what you started in the background; then `factory slot release <folder's name>`.
4. **Anything that fails or blocks** goes back to a worker, and the person is not asked yet: `factory uat return <task> "<what you did, what you saw, what should have been there>"`, for the task that built it. That task is work again: `factory tick` lists it, and the phase comes back to you when its fix has merged. When the command refuses, or a product cannot be started with your commands, open a `needs-human` issue with what was refused, as the skill `next-step` says under **Stop**.
5. **Write two files** in the `.uat` folder next to the clones: `<phase>-reviews.md`, as in step 4 above, and `<phase>-walk.md`, whose first line is `Walk: passed` **only when every step worked**, then what you did and saw.
6. `factory uat start <phase> --reviews <file> --walk <file> --dry-run`, read it, then without `--dry-run`. Accepting is the person's.

## Help a person test

1. The issue says what to test. For a phase, `factory uat run <phase>` puts it on this computer at the commit under test; for a milestone, the issue names the tag. Offer to start the product for them, on its own ports.
2. Go through "What to test" one by one. Say what they should see, and let them judge.
3. Write down what is wrong in their words, and for each one the task or step that built it.

## Approve or reject

**Only the person answers,** in their own terminal, by typing what the command asks. Give them the command. **Never run it**, never type the answer for them, and never write on a `uat` issue, also when they ask.

| | A phase of the central plan | A milestone |
| --- | --- | --- |
| Approve | `factory uat accept <task or phase>` | `factory uat approve m<n>` |
| Reject | `factory uat reject <task> "<what is wrong>"`, one for each defect; `--revert` takes an untested task out of `main` again | `factory uat reject m<n> --fix <step> "<what is wrong>"`, one `--fix` for each defect |
| Then | The task goes back to a worker, which first writes the test that would have caught it | The fix steps are drafted; the lead completes them (`milestone-spec`) and the person approves |

Agree the list of defects with them first. `--dry-run` shows what a milestone's rejection would do. The texts of a milestone are public: no client name or data. `factory uat void <phase>` is for an answer that someone else changed, and is theirs too.

A wish for something new is not a defect. It goes into the next milestone, or becomes a draft task.
