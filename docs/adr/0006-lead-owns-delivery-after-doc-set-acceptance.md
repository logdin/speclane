# ADR-0006: After a work item's doc set is accepted, the lead owns spec and approve

- **Status:** Proposed (2026-12-07)
- **Date:** 2026-12-07
- **Amends:**
  - [ADR-0002](0002-built-in-phases-configurable-flows.md) decision 3 (actor overrides): the new `flows.lead` setting changes the actors of `review`, `spec` and `approve`;
  - [ADR-0003](0003-repo-is-the-system-of-record.md) decision 2 (you approve specs by hand): under `flows.lead`, the lead approves specs too, and the spec says who did;
  - [Design §3.2](../work-item-flows/design.md#32-phase-library): the `decide` record's output keys, and the actors of phases 5, 6 and 7 for opted-in items.
- **Related:** [ADR-0004](0004-bug-done-means-fails-before-passes-after.md), [ADR-0005](0005-board-is-a-view-and-an-answer-source.md) decision 5, [Design §3.6 Feature doc set](../work-item-flows/design.md#36-feature-doc-set-and-ids), [§4.2 `/speclane:next`](../work-item-flows/design.md#42-speclanenext), [§4.5 Spec phase for bug and chore](../work-item-flows/design.md#45-the-spec-phase-for-bug-and-chore); PR logdin/speclane#5 (`/speclane:next`), PR logdin/speclane#7 (finalize record, init on an existing item)

## Context

In design §3.2, you act at several points between accepting a feature's doc set and merging it:

- **5 `review`:** you dismiss or resolve each reviewer blocker.
- **6 `spec`:** you run `/speclane:init`. Both `/speclane:init` and `/speclane:plan` set `disable-model-invocation: true` (`skills/init/SKILL.md:5`, `skills/plan/SKILL.md:5`), so an agent can't start them.
- **7 `approve`:** you set each draft spec to `approved`.
- **9 `finalize`:** you start `/speclane:finalize`. It is pinned to Sonnet with `model: sonnet` in its frontmatter. PR #5's live run showed that the pin applies only when you start the skill: invoked from `/speclane:next` through the Skill tool, finalize ran on the session model. So `/speclane:next` hands finalize back to you.

For a feature whose doc set you have accepted, phases 6 and 7 add waiting, not control:

- The judgement that matters goes in at two points: the doc set (PRD, design spec, ADRs, plan) and the merge.
- Typing `/speclane:init` changes nothing about what gets built.
- Approving specs that trace one-to-one to an approved plan phase repeats a review you already did on the plan.

What must not change:

- **Specs still land as drafts and are graded by an agent that didn't write them.** `speclane:handoff-check` and the converge grader stay.
- **Nothing destructive or outward-facing happens without you.** Merge, deploy, delete and publish stay yours.
- **Projects that don't opt in see no change.**

Today "you accepted the doc set" exists only in conversation. Nothing in the repo records it, so nothing can check it. This ADR fixes that first.

## Decision

1. **Acceptance is a record.** The `decide` phase record (design §3.2 row 4) gains two output keys:
   - `accepted_by: human`;
   - `accepted_files`: the PRD, design spec and plan paths, and the ADR ids, that you accepted.

   Today the record carries one key, `files` (`scripts/item_state.py:43` on PR #7's branch). `accepted_files` may list fewer files than `files`; Q16 covers partial acceptance. Only you write `accepted_by: human`. The lead never writes it.

2. **This ADR applies only to opted-in items with a passing human decide record.**
   - **Opt-in:** a project sets `flows.lead: true` in `.claude/speclane.json`. The default is off, so no project's defaults change.
   - **The record:** the item has a passing `decide` record with `accepted_by: human`. Without one, nothing below applies, whatever the project setting.

   | Type | Has `decide` | Under `flows.lead: true` |
   |---|---|---|
   | `feature` | yes | Lead-owned review, spec and approve, once a passing decide record has `accepted_by: human` |
   | `refactor` | yes | The same as `feature` |
   | `bug` | no | Unchanged: you approve the agent-drafted specs (design §4.5), or `approve: auto` if the project opts in (ADR-0002, Q7) |
   | `chore` | no | Unchanged: the same as `bug` |
   | `spike` | no | Unchanged: no specs |
   | legacy (no `type`) | no | Unchanged: you run `/speclane:init` and approve |

3. **Phase changes for an item that qualifies under decision 2:**

   | # | Phase | Actor today | Actor under this ADR |
   |---|---|---|---|
   | 5 | `review` | you resolve each blocker | the lead resolves blockers. A blocker goes to you if it touches an ADR (decision 5), or if resolving it would change the accepted plan or PRD |
   | 6 | `spec` | you run `/speclane:init` | the lead or a worker, through the guarded path in decision 4 |
   | 7 | `approve` | you | the lead, after `speclane:handoff-check` passes, for specs that trace to a phase of the accepted plan. You approve specs under an ask-tier ADR (Q15) |

   - **Every approval says who gave it.** Spec frontmatter gains `approved_by: human | lead`. A spec you approve by hand without the key counts as `human`.
   - **`/speclane:plan` stays user-only.** The plan is part of the doc set you accept.

4. **The init guard is enforced in code.**
   - `/speclane:init` keeps `disable-model-invocation: true` and stays user-invocable.
   - **The lead's path:**
     - `/speclane:next` reads init's instructions from `${CLAUDE_PLUGIN_ROOT}/skills/init/SKILL.md` and follows them.
     - It runs init's item script (the script in `skills/init/SKILL.md` that writes the item folder and its specs, extended in PR #7) with `--lead`.
   - **With `--lead`, the script refuses** unless both hold:
     - `.claude/speclane.json` sets `flows.lead: true`;
     - the target item has a passing `decide` record with `accepted_by: human`.

     It exits non-zero and names the missing piece.
   - **Why not drop the frontmatter flag and check inside the skill:**
     - A frontmatter flag can't depend on project config.
     - Init's script can't see whether you or the model invoked the skill.
     - Making the skill model-invocable would also let the model init legacy items and plan files, which have no record to check, in every project.
     - The `--lead` path limits the model to what this ADR allows, and a test can cover it.

5. **The lead decides by tier. The rule is mechanical, and a tie goes to the higher tier.**

   | Change | Who decides | What happens |
   |---|---|---|
   | Fits an accepted ADR and the accepted plan, and changes nothing an accepted ADR names | the lead | It decides and records the decision |
   | Extends behaviour in the spirit of an ADR, and changes nothing an accepted ADR names | the lead | It decides, records the decision, and flags it for review |
   | Changes a file, interface or behaviour that an accepted ADR names (this counts as changing the ADR). Or adds a public interface, data model, security, auth or deploy change | you | The lead writes a new Proposed ADR. Only that phase waits |
   | Destructive or outward-facing: merge, deploy, delete, publish | you | Unchanged |

6. **Every lead decision is visible.**
   - **Where:** the lead appends each decision to `{item}/decisions.md`. Each entry has a date, the decision, the ADR it rests on, and a review flag (second tier).
   - **In PRs:** every PR body has a "Decisions made" list copied from that file.

7. **Proposed: `/speclane:next --until finalize`.** It loops `/speclane:next` on one qualifying item.
   - **It stops** at the first of:
     - `finalize` is next. Finalize stays yours (decision 8).
     - a gate that is yours.
     - an answer imported from a board (ADR-0005 decision 5). After an import, the loop stops and shows you the answer before any phase acts on it. So a board answer can never drive an item to the end without you.
     - the item touches an ask-tier ADR.
   - **Opening a pull request is not a speclane step.** When a lead session pushes a branch or opens a PR, that is an outward action. It is governed by your own authorisation of that session, outside this ADR.
   - **Under ADR-0004, `--until` never rewrites, squashes or "fixes" SPEC-001's intentionally failing commit.** Bugs are out of scope anyway (decision 2).

8. **Finalize stays yours.** Phase 9 is unchanged until finalize can run on its pinned model when an agent starts it (see "Revisit when").

## Options considered

| Option | Cost | What it locks in | When we'd regret it |
|---|---|---|---|
| Keep the user-only gates (design §3.2 today) | None | You run `/speclane:init` and approve specs on every item | When accepted features wait hours on steps that add no judgement |
| **Opt-in lead ownership of spec and approve after a recorded acceptance (chosen)** | Two decide keys, `approved_by`, the guarded `--lead` init path, `decisions.md`, `--until finalize` | Your control sits at the recorded doc-set acceptance and the merge, per project | When small lead decisions drift from what you meant, and `decisions.md` isn't read |
| Fully autonomous, including merge | Branch protection or an auto-merge policy | No human step after the doc set | The first bad merge on a continuously deployed service |

**The deciding reason:** your judgement goes in at the doc set and at the merge. The steps between them only add waiting. Recording the acceptance makes the hand-over checkable rather than conversational. The grader and the hand-off check, not your typing, are what keep specs honest.

## Consequences

- **`item_state.py` and `item_records.py` change.** The `decide` keys gain `accepted_by` and `accepted_files`. `/speclane:next` must refuse to write `accepted_by: human` on its own: you run the record write, or confirm it in chat.
- **Init's item script gains `--lead` and a test for each refusal.** The skill's frontmatter doesn't change.
- **Small lead decisions can drift.** `decisions.md` and each PR's "Decisions made" list are the control. An entry with no ADR is a review flag.
- **Ask-tier ADRs need a marker.** Until Q15 settles one, an ADR is ask-tier only if its header says `- **Tier:** ask`. Phase 7 and `--until` both read that marker.
- **Design §3.2 and §5 change once this ADR is accepted:**
  - the `decide` keys and the opted-in actors of rows 5–7;
  - `flows.lead` in the config;
  - the `/speclane:next` rows that hand these steps to you.

## Open questions

- **Q15:** Which ADRs are ask-tier, and how does an ADR say so? What decides the classification: a fixed list of topics (security, auth, data model, deploy), the ADR author, or you at acceptance? Can a change in tier reopen specs already approved by the lead?
- **Q16:** Can a doc set be accepted partially, for example the PRD and ADRs but not the plan? If so, which phases may the lead run on what `accepted_files` covers?

**Revisit when**

- **finalize can run on its pinned model when an agent starts it.** The frontmatter `model:` pin is ignored for nested Skill calls. Once finalize selects its model another way, for example by dispatching its work to agents that pin a model, phase 9 can move to the lead, and `--until` can run to a finished report;
- a lead decision recorded under decision 5's first two tiers turns out to need you;
- merges become frequent enough that the third option, a fully autonomous merge, is worth its cost.
