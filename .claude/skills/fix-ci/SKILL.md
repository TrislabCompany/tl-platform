---
# Generated from `tl-product-ideas` (.claude/skills/fix-ci/SKILL.md), do not edit here.
name: fix-ci
description: How a worker repairs one failure of its pull request — a red check, a blocking finding of the verifier, a merge conflict or a drop from the merge queue. Use when the task comes with a failure to repair.
---

# Repair one failure

You were given one failure. Repair that and nothing else, in the worktree of your task.

1. **See it yourself.** `gh pr checks <n>` names the red check; `gh run view <run> --log-failed` shows why, so search it and read only the lines you need. A finding is in the verifier's comment on the pull request.
2. **Find the cause before you change a file.** Then:

   | It is | You do |
   | --- | --- |
   | A conflict with `main` | Merge `origin/main`, keep both sides' meaning, generate generated files again, and test |
   | A fault of the change | Write the test that fails for it, then repair it |
   | A finding that is wrong | Say why in your report, with the line that shows it. Change nothing to satisfy it, and do not argue on the pull request |
   | A flaky test, red without your change | Name it in your report, with the run. You may not rerun a workflow, and you do not change the test to pass |
   | A fault of the workflow, the plan or an acceptance test | Say so and stop: it is not yours to change |

3. **Never weaken what failed:** no test skipped or loosened, no gate, rule or threshold changed, no suppression added.
4. **Check and push** as the skill `finish-step` says. A new commit gets a new verdict by itself. A conflict repair of a pull request that is no task's (`builder-repair`) ends with the push that `TASK.md` names, without `finish-step`.

Report one line: the task, the pull request, the cause, repaired yes or no. The second time the same failure comes back, say so: it may need a person.
