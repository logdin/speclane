# ADR-0006: After a work item's doc set is accepted, the lead owns spec and approve

- **Status:** Accepted (2026-12-08)
- **Date:** 2026-12-07
- **Amends:**
  - [ADR-0002](0002-built-in-phases-configurable-flows.md) decision 3 (actor overrides): the new per-type `flows.<type>.lead` setting changes the actors of `review`, `spec` and `approve`;
  - [ADR-0003](0003-repo-is-the-system-of-record.md) decision 2 (you approve specs by hand): under `flows.<type>.lead`, the lead approves specs too, and the spec says who did;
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
   - **Opt-in, per type:** a project sets `flows.<type>.lead: true` in `.claude/speclane.json`, for example `"flows": {"feature": {"lead": true}}`. This is a per-type setting, as ADR-0002 decision 3 allows. A top-level `flows.lead` would be read as a type named `lead`. The default is off, so no project's defaults change.
   - **The record:** the item has a passing `decide` record with `accepted_by: human`. Without one, nothing below applies, whatever the project setting.

   | Type | Has `decide` | Under `flows.<type>.lead: true` |
   |---|---|---|
   | `feature` | yes | Lead-owned review, spec and approve, once a passing decide record has `accepted_by: human` |
   | `refactor` | yes | Lead-owned spec only. Approval stays yours: a refactor's decide needs only the ADR and has no plan (design §3.3), so its specs trace to no plan phase. Its flow has no `review` phase |
   | `bug` | no | Unchanged: you approve the agent-drafted specs (design §4.5), or `approve: auto` if Q7 settles it as a per-project opt-in (ADR-0002 decision 5) |
   | `chore` | no | Unchanged: the same as `bug` |
   | `spike` | no | Unchanged: no specs |
   | legacy (no `type`) | no | Unchanged: you run `/speclane:init` and approve |

3. **Phase changes for an item that qualifies under decision 2:**

   | # | Phase | Actor today | Actor under this ADR |
   |---|---|---|---|
   | 5 | `review` | you resolve each blocker | the lead resolves blockers. A blocker goes to you if it touches an ADR (decision 5), or if resolving it would change the accepted plan or PRD |
   | 6 | `spec` | you run `/speclane:init` | the lead or a worker, through the guarded path in decision 4 |
   | 7 | `approve` | you | the lead, after `speclane:handoff-check` passes, for specs that trace to a phase of the accepted plan. You approve specs under an ask-tier ADR (Q15) |

   - **For `refactor`, only row 6 applies.** Its flow has no `review` phase, and its approvals stay yours (decision 2).
   - **Every approval says who gave it.** Spec frontmatter gains `approved_by: human | lead`. A spec you approve by hand without the key counts as `human`. Only the approval writer in decision 4 sets `approved_by: lead`.
   - **`/speclane:plan` stays user-only.** The plan is part of the doc set you accept.

4. **Guards live in the scripts that write.** `/speclane:init` keeps `disable-model-invocation: true` and stays user-invocable. Init has no script that writes the item: it writes the README and specs with Write and Edit, and its only script is the lane check (`skills/init/SKILL.md:131`). So the guards go into `scripts/item_records.py`, which already writes every record:
   - **`item_records.py lead-check <item>`** exits 0 only if both hold:
     - `.claude/speclane.json` sets `flows.<type>.lead: true` for the item's type;
     - the item has a passing `decide` record with `accepted_by: human`.

     Otherwise it exits non-zero and names the missing piece. In lead mode, `/speclane:next` must run it, and stop on failure, before it reads `${CLAUDE_PLUGIN_ROOT}/skills/init/SKILL.md` and follows init's instructions.
   - **`item_records.py approve --lead <item> <spec>...`** is the only writer of `approved_by: lead`. It runs the same check, and refuses for a type whose approvals stay yours (`refactor`, decision 2). It also refuses a spec under an ask-tier ADR. Then it sets `status: approved` and `approved_by: lead`, and commits.
   - **This is a guard against mistakes, not enforcement.**
     - A model that reads `SKILL.md` can always write files itself, as it can today.
     - `accepted_by: human` is a convention, backed by the commit log: the record's commit shows who wrote it and when.
     - The guards stop the lead from taking the documented path by accident. Review of the commit log and `decisions.md` catches the rest.
   - **Why the frontmatter flag stays:**
     - A frontmatter flag can't depend on project config.
     - Making the skill model-invocable would let the model init legacy items and plan files, which have no record to check, in every project.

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
| **Opt-in lead ownership of spec and approve (spec only for `refactor`) after a recorded acceptance (chosen)** | Two decide keys, `approved_by`, `lead-check` and `approve --lead` in `item_records.py`, `decisions.md`, `--until finalize` | Your control sits at the recorded doc-set acceptance and the merge, per project | When small lead decisions drift from what you meant, and `decisions.md` isn't read |
| Fully autonomous, including merge | Branch protection or an auto-merge policy | No human step after the doc set | The first bad merge on a continuously deployed service |

**The deciding reason:** your judgement goes in at the doc set and at the merge. The steps between them only add waiting. Recording the acceptance makes the hand-over checkable rather than conversational. The grader and the hand-off check, not your typing, are what keep specs honest.

## Consequences

- **`item_state.py` and `item_records.py` change.**
  - The `decide` keys gain `accepted_by` and `accepted_files`.
  - `/speclane:next` never writes `accepted_by: human`. You write the decide record yourself, with `item_records.py write <item> decide accepted_by=human accepted_files=…`.
  - `accepted_by` differs from the record's existing `checked_by` field (`--by`, default `agent`). `checked_by` says who ran the exit check, and any caller can set it. `accepted_by` is the one acceptance marker the guards read.
- **`approve --lead` writes spec frontmatter.** ADR-0003's Context calls spec frontmatter a cache that only `/speclane:execute` writes, apart from your hand approval (ADR-0003 decision 2). `approve --lead` makes that same hand edit for the lead, through a script, as `/speclane:next` already requires for item files.
- **`/speclane:next` changes, and depends on plan phase 6.** Today its `spec` row only tells you to run `/speclane:init`. It gains the lead-mode path: `lead-check`, then init's instructions, then `approve --lead`. `decide` and `review` aren't built until plan phase 6, so this ADR can't take effect before then.
- **`item_records.py` gains `lead-check` and `approve --lead`, each with a test for every refusal.** Init's frontmatter doesn't change.
- **The config check changes.** `item_state.py` accepts only `waive` and `run` under `flows.<type>` (`scripts/item_state.py:166-173`), so `lead` is a pre-flight error until it is added. The error text at `:168` ("waive and/or run") changes too.
- **Small lead decisions can drift.** `decisions.md` and each PR's "Decisions made" list are the control. An entry with no ADR is a review flag.
- **Ask-tier ADRs need a marker.** Until Q15 settles one, an ADR is ask-tier only if its header says `- **Tier:** ask`. Phase 7 and `--until` both read that marker.
- **Design §3.2 and §5 change once this ADR is accepted:**
  - the `decide` keys and the opted-in actors of rows 5–7;
  - `flows.<type>.lead` in the config;
  - the `/speclane:next` rows that hand these steps to you.

## Open questions

- **Q15:** Which ADRs are ask-tier, and how does an ADR say so? What decides the classification: a fixed list of topics (security, auth, data model, deploy), the ADR author, or you at acceptance? Can a change in tier reopen specs already approved by the lead?
- **Q16:** Can a doc set be accepted partially, for example the PRD and ADRs but not the plan? If so, which phases may the lead run on what `accepted_files` covers?

**Revisit when**

- **finalize can run on its pinned model when an agent starts it.** The frontmatter `model:` pin is ignored for nested Skill calls. Once finalize selects its model another way, for example by dispatching its work to agents that pin a model, phase 9 can move to the lead, and `--until` can run to a finished report;
- a lead decision recorded under decision 5's first two tiers turns out to need you;
- merges become frequent enough that the third option, a fully autonomous merge, is worth its cost.
