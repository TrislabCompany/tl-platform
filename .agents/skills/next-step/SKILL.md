---
# Generated from `tl-product-ideas` (.claude/skills/next-step/SKILL.md), do not edit here.
name: next-step
description: Run what is due in a wave — for the orchestrator of the central plan, what `factory tick` lists, through one lane agent for each lane; for the lead of a repository's own backlog, start builders, verify and repair. Use when the orchestrator or a wave lead looks for work, or when the user asks what is next or wants a step started.
---

# next-step

The commands are `python .factory/factory.py <command>`, shown here as `factory <command>`. Take the part that fits: the central plan (`docs/v3/plan/`), or a backlog in one repository's `docs/plan/`.

## The central plan (the orchestrator)

1. `factory tick <wave>`. It verifies, hands green pull requests to the merge queue, writes records, releases and stops what failed too often by itself. It reads the plan and GitHub each time, so keep no list of your own. What is left is under "To do" and "Problems".
2. Act on each line:

   | It says | You do |
   | --- | --- |
   | `start`, `resume` or `fix` a task | Give it to the lane agent of its lane, the first two parts of its number. One `lane-agent` for each lane with work, all at once, in the background, with its lines as they are |
   | A phase is merged | The skill `uat`, its part for a phase |
   | `look at` a task, or a line under "Problems" | Read what it names. What a command of your list cannot settle goes to a person |
   | `held:` | Start nothing new; let what runs finish |

3. Wait for events: a lane agent that ends, or the checks of a pull request (`gh pr checks <n> --watch --repo <repository>` in the background). Never `sleep`. Then go back to 1.

Never give a lane to a second lane agent while its first one runs. Before you start many, run `factory resources`.

**Stop**, and report why in one line, when the wave has no approved work left, everything left waits for a person, a person stopped it, or the subscription's window is used up. `factory inbox` shows what waits for a person: it must be an open issue there. For one that is missing, write its text with Write to `<workspace>/.uat/issue.md`, the folder next to the clones, and run `factory gh issue create --label needs-human --title "<one line>" --body-file <that file>`. A `--body` of more than one line is refused.

Your last command is then `factory end <wave> --cause "<why, in one line>"`: it logs the stop and ends your session, so that the terminal closes by itself. **Run it every time,** also when an issue could not be opened: the cause then says so, and what a person has to do. Never leave the session open for somebody to read your report. Never run it while a lane agent or a worker still runs. The next orchestrator goes on from git and GitHub.

## A repository's own backlog (the wave lead)

### 1. Choose

1. `factory next <wave>` lists what is ready, what runs, and why the rest waits. Start only what it lists as ready.
2. Take P0 before P1, then the step that the most other steps need. Start items that were cut off (`factory session <step> --resume`) before new ones.
3. Start as many as there are free slots (`factory slot`), and at most four builders. More only wait for each other.

When nothing is ready, go back to the wave lead's loop: a spec, UAT, or stop.

### 2. Start

1. `factory session <step>`, with `--item <id>` for one item of a step. It makes the worktree, `TASK.md` and the draft pull request. Use `--type` when the change is not a feature (`fix`, `docs`, `refactor`, …), and `--breaking` when a contract breaks.
2. Start a `builder` teammate with the name and the prompt that it prints, unchanged.

If it refuses, read why. Do not make the worktree by hand.

### 3. Verify

When a builder reports and CI is green:

1. `factory verify <pr>`. Only you run it, never the builder. It starts the verifier in a session of its own and posts the verdict.
2. **Green:** there is nothing to do. The pull request merges by itself, or waits for a person where one owns a path.
3. **Red:** go to 4.

A new commit needs a new verdict: run it again after every push.

### 4. When something failed

This is for red CI, a red verdict, a merge conflict, or a pull request that the merge queue dropped.

1. `factory breaker <wave>`. It counts the failures, and after too many it stops the item with a `blocked` issue. A stopped item stays stopped until a person closes the issue; go on with steps that do not need it.
2. Otherwise `factory session <step> --resume`, with `--item <id>` for an item, and start a **new** builder on that worktree. Add to its prompt only the blocking findings or the failing check with its link.
3. When a builder says that it cannot finish: `factory breaker <wave> --step <id> --cause "<why>"`.

Do not argue with the verdict, and do not ask the verifier again without a change. If a finding is wrong because the spec is, see `milestone-spec`.

When `main` is red, nothing merges. The fix goes before every other step.

A session cut off by a used-up subscription window has not failed: resume it after the reset.

### 5. After a merge

`factory next <wave>` again. For the last pull request of a step, `factory step-done <step>` says whether the step counts as done, and what is missing if not.
