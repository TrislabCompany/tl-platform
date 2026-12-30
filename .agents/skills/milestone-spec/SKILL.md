---
# Generated from `tl-product-ideas` (.claude/skills/milestone-spec/SKILL.md), do not edit here.
name: milestone-spec
description: Draft the spec of one milestone for a person to approve — its steps with paths and acceptance, data models, contracts, the acceptance tests and a one-page summary — as one pull request; or bring a spec change found while building to the right place. Use when a wave has no approved milestone, when the next one can be drafted, or when a step shows that the spec is wrong.
---

# milestone-spec

Run by the **wave lead**. This is the one moment where a person decides what is built, so the spec must be short enough to read in one sitting and complete enough to build from without asking. The commands are `python .factory/factory.py <command>`, shown here as `factory <command>`.

## Before you start

- **Sources:** this repository (`docs/plan/`, `docs/product/`, the code), the product's `brief.md` and `handoff.yaml`, and the decisions that bind it (`docs/decisions-digest.md`). Never the intake, the analysis or the costs of a product. Draft on the laptop only.
- **The place:** a worktree of its own from `origin/main`, locked, on the branch `spec-m<n>-<topic>`. A spec pull request has no `Step:` line.

## Draft

1. **Choose the steps:** at most 8, which together give the user something that can be tested. Take the `needs` and the tiers into account. A step that only a later milestone uses stays out.
2. **The first step updates the dependencies.** It runs `factory deps`: every dependency, our own packages included, goes to its latest release that is at least 7 days old, and what breaks is fixed in the same pull request. **The last step integrates:** it replaces the fakes with the real thing, and its `needs` name released versions (`tl-framework>=0.9`).
3. **Write the steps** from `templates/step.md` of `tl-product-ideas`, with the headings kept:
   - `paths:` as narrow as the work allows. `factory conflicts` shows which steps cannot run at the same time; the lanes of a wave own different paths;
   - `acceptance:` what proves that it is done;
   - `items:` only when one pull request would be too large to judge.
4. **Agree the data models and the contracts** in `data-models/` and `contracts/`, with an example message for each contract. A contract that another repository provides is requested there, not written here: `factory request <repository> "<need>" --for <step>`, once the spec pull request is open.
5. **Write the acceptance tests** in `tests/acceptance/`, before the code:
   - black-box: over HTTP as the contract says, or through the browser. They compile without any product code;
   - each tagged with its step: `[Trait("step", "1.2.3")]` or `@step-1.2.3`;
   - for each step the normal case, the most likely mistake and, where there is a permission, the user who is refused;
   - every external system is a fake, and no secret is needed;
   - the routes and `data-testid` values they use stand in the step, because the builder must keep to them.
6. **Write the milestone** from `templates/milestone.md` of `tl-product-ideas`: the summary on at most one page for a reader who does not read code, the scenarios by title, what to test at UAT, and `decisions:` with every decision it rests on.

## Hand it over

1. Read it once as the builder of each step: what would you have to ask? Answer it in the step, or put it under Open questions.
2. `factory check`, then `factory check --public`. The second one compares the texts with the private records. Reword what it finds; never work around it.
3. Open the pull request. Its text starts with the milestone's summary and the open questions. Open a `needs-human` issue with the label `spec-approval`, the link, and a line `Milestone: m<n>`.
4. Work in what the person says. When it has merged, close the issue. `factory next` then shows the steps as ready.

## A change found while building

The spec is changed first, the code after it.

| The change | Where it goes |
| --- | --- |
| A contract gains an optional field | A pull request with the label `additive-contract` |
| A selector, a route or a wait in an acceptance test, with no assertion changed | A pull request with the label `test-fixup` |
| A step needs one more path, and `factory conflicts` shows no running step there | A pull request with the label `paths-widen` |
| Anything else | The step stops. Open a `question` issue (labels `needs-human` and `question`) with a line `Milestone: m<n>`, then a spec pull request for the person |

You open the first three yourself, one kind of change in each, and run `factory verify <pr>`; the verifier merges what passes. When in doubt, it is "anything else": the labels are for changes that decide nothing.

## After a rejected UAT

`factory uat reject` has drafted the fix steps as a spec pull request. Complete them: the acceptance test that would have caught the defect, and the paths. Then hand it over as above.
