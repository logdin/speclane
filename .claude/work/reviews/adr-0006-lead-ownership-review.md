# Plan Review: .claude/work/plans/adr-0006-lead-ownership.md

**Date**: 2026-12-08 | **Agents**: architecture (general-purpose), code-quality (general-purpose) | **Plan revision reviewed**: 1

Reviewers read the plan file from disk (the workflow was given its path, not its content) and checked line references at `46d9704`. No model overrides.

## Summary

| Reviewer (name / agent) | Verdict | Critical | Warnings |
|-------|---------|----------|----------|
| architecture / general-purpose | APPROVE_WITH_CHANGES | 2 | 6 |
| code-quality / general-purpose | REQUEST_CHANGES | 1 | 9 |

**Overall Verdict**: REQUEST_CHANGES (addressed in plan revision 2; see the plan's "Review resolution")

## architecture review (general-purpose)

- 🔴 **Lead path through /speclane:next contradicts next's own write rule and tool list; SPEC-007 doesn't amend them** (plan Decision 10, SPEC-007; skills/next/SKILL.md:6-11, :19, :98)

  In lead mode /speclane:next reads init's SKILL.md and follows it. Init writes the README and specs with Write/Edit and dispatches speclane:handoff-check with the Agent tool. But next's SKILL.md says "Never write or edit anything under {workDir}/items/ yourself" (:19) and "never edit spec frontmatter" (:98). Its allowed-tools list only Read, Bash, Glob, Grep and Skill, with no Write, Edit or Agent. SPEC-007's criteria add §3c rows but never scope those rules or extend allowed-tools. Decision 9 also leans on the :19 rule to justify a script writer for decisions.md, so the plan uses the rule in one place and breaks it in another. Fix: SPEC-007 should add allowed-tools Write, Edit and Agent, and narrow :19/:98 to 'except while following init in --lead mode, and then only specs/, README.md and reports/handoff-check.md'. Add a static test for each. Also say in the runbook that the default workDir under .claude/ prompts on every Write (docs/config.md workDir section), which puts back the waiting this ADR removes.

- 🔴 **Inbox scans of other branches can't resolve repo ADRs, so lead state differs by branch or the item errors** (plan Decisions 3, 5, 7; scripts/item_state.py:431-448 (checkout_for_reading), :380-395)

  reconcile() will call lead_status(), and through it resolve_accepted() and is_ask_tier(). For a branch that no worktree holds, --inbox and elsewhere() read the item from a temporary worktree that has only .claude/ and {workDir}/ on disk. The fallback {repo}/docs/adr/NNNN-*.md is not there, so an ADR-NNNN entry in accepted_files fails to resolve. resolve_accepted() is specified to raise Error, which turns the row into state: error. If it doesn't raise, lead.on goes false and the same item reads waiting-on-human on one branch and active on another. Fix: (a) lead_status must never raise; an unresolvable entry gives on:false with a why; (b) read repo ADRs with `git show <ref>:docs/adr/...` for those copies, or add docs/adr/ to checkout_for_reading's keep list; (c) add a SPEC-003 criterion for an item on a branch no worktree holds.

- 🟡 **Trace check reads a 'Specification Breakdown' table that init's existing-item mode may never use** (plan Decision 8.3, Decision 6; skills/init/SKILL.md:47; design §3.6, §2.5)

  Init's existing-item mode takes its source from docs/design.md (or context/PLAN.md), not docs/plan.md. So a feature's spec IDs come from the design spec, while the trace looks for '| SPEC-NNN |' rows under a 'Specification Breakdown' heading in an accepted file. That heading comes from skills/plan/plan-template.md:49; a doc-set plan (§2.5, 'each plan phase ships as one PR') has no reason to contain it. The trace then either never matches, so every approve waits on you, or matches only because SPEC-001..N line up by number, which proves nothing. The ADR's wording, 'trace to a phase of the accepted plan', can also mean the item's delivery phase. Fix: say which accepted file init reads in --lead mode (and add docs/plan.md to init's source order if that is the intent), require that file to be in accepted_files, and record the reading of 'trace' as a lead decision or a question for the ADR.

- 🟡 **Building lead mode before plan phase 6 contradicts the ADR's Consequences; waiving review is invented policy** (plan Decision 1; ADR-0006 Consequences ('this ADR can't take effect before then'))

  The ADR says decide and review aren't built until plan phase 6, 'so this ADR can't take effect before then'. Decision 1 makes it take effect now and has the runbook tell users to waive review on feature items to reach lead mode. ADR decision 3 row 5 moves review-blocker resolution to the lead. It does not drop review. Telling users to waive the reviewer phase to get lead ownership removes a check the ADR keeps. Either limit the pre-phase-6 path to refactor (no review phase) and have lead_status refuse features whose review is waived, or get an erratum or explicit sign-off on the ADR before building.

- 🟡 **Handoff gate passes when the report is unparsed; mtime test is unreliable after checkout** (plan Decision 8.4, Decision 6; skills/init/SKILL.md:196; agents/handoff-check.md:67)

  The gate checks that the spec has 'no Blockers row'. When the agent returns no JSON, init writes '## Unparsed output' with no Blockers table, so every spec passes. Require a positive signal instead: the spec is listed on the '**Clean**:' line, or it has only Warnings/Notes, and there is no '## Unparsed output' section. The mtime comparison also gives arbitrary results after a clone, checkout or rebase. reconcile (Decision 6) has no mtime test, so it can report approve as active while approve --lead refuses on mtime. --until then hits stop 5 with an unclear reason. Record the commit or a content hash of each spec in handoff-check.md, or use git commit order. At least make reconcile and approve --lead share one predicate, as Decision 5 already does for lead_status.

- 🟡 **No shared function for the per-spec checks used by reconcile and approve --lead** (plan Key Interfaces, Decisions 5/6/8, SPEC-003/004)

  Decision 5 puts lead qualification in one function so the writer and the checker can't disagree. But the per-draft trace, hand-off and ask-tier checks are needed by both reconcile (SPEC-003, Decision 6) and approve --lead (SPEC-004, Decision 8), and Key Interfaces names no function for them. Add e.g. `lead_approvable(root, item_abs, lead, specs) -> {spec_id: reason|None}` in item_state.py. Put it in SPEC-003's Interfaces and have SPEC-004 reuse it.

- 🟡 **Board-answer and ask-tier stops run after a pass, not before the phase acts** (plan Decision 11 stops 3-4; ADR-0006 decision 7)

  The ADR says that after a board import the loop stops 'before any phase acts on it'. When the importer lands, it runs inside /speclane:next's pass, before §3c acts. A stop checked only after each pass lets that pass's phase act on the imported answer first. Ask-tier is also known at entry when an accepted ADR is ask-tier, yet the loop only checks it after the first pass, by which time that pass may already have drafted or approved specs. Evaluate stops 2-4 between §3b and §3c on every pass, including the first, and add a static test that asserts this order.

- 🟡 **ADR decision 5 row 3 ('only that phase waits') has no mechanism** (plan Decision 9 (--tier ask refused); ADR-0006 decision 5)

  For an ask-tier change, the plan only refuses `decision --tier ask`. The ADR wants the lead to write a Proposed ADR and that phase to wait. Nothing makes item_state.py report waiting-on-human for it. Suggest that `decision --tier ask --adr <new Proposed ADR path>` appends an open question to questions.md, which finish() already turns into waiting-on-human, and commits it with the ADR file. Or state explicitly that this is out of scope and why.

- 🟢 **The ADR's own decide command fails on the required `files` key, and checked_by defaults to agent** (ADR-0006 Consequences; scripts/item_state.py:43; item_records.py:126-128, :336; plan Key Interfaces example)

  `item_records.py write <item> decide accepted_by=human accepted_files=…` is refused: 'decide: a pass record needs files'. The plan's example record also shows checked_by "human", which needs --by human; the default is agent. Have the runbook and SPEC-009 give the full command (files=… accepted_by=human accepted_files=… --by human). Consider having write refuse accepted_by=human unless --by human, which costs nothing and keeps the two fields consistent. Compare files and accepted_files by resolved path, not raw string, so 'docs/plan.md' and './docs/plan.md' count as the same entry.

- 🟢 **Init's ${CLAUDE_SKILL_DIR} and $ARGUMENTS don't resolve when next reads SKILL.md raw** (plan Decision 10, SPEC-007; skills/init/SKILL.md:19, :76, :82, :169)

  When /speclane:next Reads init's SKILL.md and follows it, nothing substitutes ${CLAUDE_SKILL_DIR} (template paths) or $ARGUMENTS. SPEC-007's row should say to treat ${CLAUDE_SKILL_DIR} as ${CLAUDE_PLUGIN_ROOT}/skills/init and $ARGUMENTS as '{item} --lead', with a static test for that.

- 🟢 **The lead fixing drafts and re-running the hand-off check is policy the ADR doesn't settle** (plan Decision 10; skills/init/SKILL.md:194)

  Init says 'Don't fix the specs yourself … never an automatic loop'. Decision 10 lets the lead fix drafts and run a second dispatch. That is probably within the ADR's 'lead after handoff-check passes', but it is new behaviour. Flag it as a plan-level lead decision for your approval, and make sure the fixed spec is re-graded (it is, by the second dispatch).

- 🟢 **The undecided-decide hint doesn't tell opted-in users about the acceptance record** (scripts/item_state.py:72 (HUMAN_HINT['decide']); plan Decision 6)

  For a type with flows.<type>.lead: true, a missing or unaccepted decide record should give a hint naming the write command with accepted_by/accepted_files. Likewise the spec hint 'run /speclane:init' should say that lead-check failed and why. Otherwise the user can't tell why lead mode didn't engage.

- 🟢 **Docs and risk coverage gaps** (plan SPEC-009, Risks)

  SPEC-009 should also update design §3.4 (item layout gains decisions.md). The risk table omits tests/static_test.py and tests/check_examples.py, which the parallel-lanes branch also edits (its plan line 169, and its diff vs origin/main). Decision 6 says non-lead output differs 'only by the lead key', but SPEC-008 adds board_answers too. Note that the schema 'flowLead' must be a full copy of 'flow': check_examples.py's validator has no allOf.

- 🟢 **Revoking acceptance doesn't reopen lead approvals** (plan Decision 5; item_records.py redo)

  `redo <item> decide` removes the acceptance, but specs already carrying approved_by: lead stay approved, so execute can still run them. This sits next to Q15's tier-change question. Either have lead_status/reconcile treat approved_by: lead specs as needing you when lead.on is false, or record this as an open question for the ADR.

## code-quality review (general-purpose)

- 🔴 **The lead path in /speclane:next can't do what init does: it lacks Write, Edit and Agent, and its rules forbid writing item files** (plan Decision 10, SPEC-007; skills/next/SKILL.md:7-11, :19, :98; design.md §4.5)

  In lead mode, /speclane:next reads init's SKILL.md and follows it. Init writes README.md, context/PLAN.md and specs/*.md with Write and Edit, and dispatches speclane:handoff-check with Agent. next's allowed-tools are Read, Bash, Glob, Grep and Skill. next:19 says "Never write or edit anything under {workDir}/items/ yourself", and :98 says never edit spec frontmatter or git add/commit item files. Design §4.5 says agent-drafted specs are written "through a script, so nothing hits the .claude/ approval prompt" (N6). With the default workDir (.claude/work), every Write or Edit would raise a permission prompt. That defeats lead-owned spec and breaks the Success Criteria live check. SPEC-007 should add Write, Edit and Agent to allowed-tools and carve a lead-mode exception into :19 and :98. The plan must also settle N6: either accept the prompts and document them, or route spec and README writes through an item_records.py writer. A static test should cover the result.

- 🟡 **After a failed approve --lead, the mtime guard refuses every retry; checkouts also make it arbitrary** (plan Decision 8 item 4; scripts/item_records.py:84-91)

  When commit_writes fails (for example, a hook rejects the commit), it rolls back by rewriting each spec's old text with open(p,'w'). That bumps the spec's mtime past reports/handoff-check.md, so every retry refuses with "handoff report older than spec" until the hand-off check runs again. A rebase, a checkout, or a fresh worktree also resets mtimes; the plan's own Execution Order step 2 does a rebase or merge. Better: make handoff-check.md record a content hash for each checked spec (or the blob SHA), and compare against that. At minimum, add a test for a failed commit followed by a retry.

- 🟡 **The hand-off check only looks for a Blockers row, so a report with no parsable result passes** (plan Decision 8 item 4, Decision 6; skills/init/SKILL.md:173-196)

  Init omits empty tables. When the agent returns no parsable JSON, init writes the report under "## Unparsed output" with no Blockers table. "No Blockers row for the spec" is then true for every spec, and approve --lead would approve all of them. Make the check positive: the spec id must appear on the **Clean** line, and there must be no "## Unparsed output" section. Add both cases to SPEC-004's refusal list.

- 🟡 **reconcile and approve --lead check different things for each spec, which breaks Decision 5's single-source rule** (plan Decision 6 vs Decision 8; Key Interfaces)

  Decision 6 makes approve waiting-on-human for three causes: ask-tier, untraced, or a handoff blocker. Decision 8 also refuses when the report is missing, older than the spec, or the spec isn't draft. So item_state can report approve as active (lead) while approve --lead refuses. /speclane:next would print refusals every pass, and --until relies on its "no progress" stop. Put one helper in item_state.py, for example approvable(root, item_abs, spec_id) returning the reason or None. Both callers should use it, and Key Interfaces should name it along with the plan-table and handoff parsers, which are now unnamed.

- 🟡 **approve --lead and decision don't check elsewhere or the item's phase** (plan Decision 8, Decision 9; scripts/item_records.py:178-181, :251, :266-268)

  Every existing item_records writer refuses or skips when st.elsewhere() reports a further copy on another branch, because writing here would fork the records. Neither new writer does. approve --lead also doesn't require reconcile to report phase approve with state active. It would approve while the item is blocked, has open questions, or sits at an earlier phase. Add both checks, and refusal tests for them in SPEC-004 and SPEC-005.

- 🟡 **Plan Decision 1 contradicts ADR-0006 Consequences on when the ADR can take effect** (plan Decision 1; ADR-0006 Consequences paragraph 3)

  The ADR says decide and review aren't built until plan phase 6, "so this ADR can't take effect before then". The plan makes lead mode usable now by telling users to waive review on feature items. That drops the reviewer phase entirely, rather than handing its blocker resolution to the lead (row 5). This may be acceptable, but it is a policy choice the ADR doesn't make. Flag it for explicit approval, or amend the ADR. Also recommend an item-level waiver (README waivers:), not flows.feature.waive, so review isn't waived for every feature.

- 🟡 **Init's existing-item mode drafts specs from docs/design.md, but the trace check reads the plan's spec table** (plan Decision 8 item 3, Decision 10; skills/init/SKILL.md:47; design.md §3.6)

  In existing-item mode, init's source is docs/design.md, then context/PLAN.md. It never reads the doc set's plan file. Init numbers specs SPEC-001.. itself, so tracing by bare id ("| SPEC-NNN |" exists in the plan table) is nearly tautological: any draft numbered up to N traces. ADR row 7 says specs must "trace to a phase of the accepted plan". In --lead mode, make init use the accepted plan (the accepted_files entry with a Specification Breakdown table) as its source and keep its ids. Then strengthen the trace, for example by matching the title or a Plan-phase reference.

- 🟡 **A board answer can be acted on in the same pass that imports it; answers imported before entry are never shown** (plan Decision 11 stop 3; ADR-0005 decision 5; ADR-0006 decision 7)

  Under ADR-0005, /speclane:next imports answers while it processes an item, that is, inside a pass. The plan checks stops after every pass, so a pass that imports and then acts violates "stops and shows you the answer before any phase acts on it". The baseline taken at entry also hides board answers imported earlier that no phase has acted on yet. Specify that board_answers is checked immediately after the import step (before §3c acts), and that a non-empty set at entry is shown and stops the loop (or needs acknowledgement).

- 🟡 **Nothing in the repo records the third tier ("only that phase waits"), so --until can't see it** (plan Decision 9 (--tier ask refused), Decision 11; ADR-0006 decision 5 row 3)

  When the lead hits a change that is yours, it writes a Proposed ADR and stops. But item_state still reports the phase active, and stop 4 only looks at accepted or cited ADRs carrying the Tier: ask marker. A new Proposed ADR is neither. The --until loop would re-run the phase, and only the no-progress stop catches it. Consider having `decision --tier ask --adr ADR-NNNN` append an open question to questions.md (sanitised as ADR-0005 does). finish() already turns that into waiting-on-human, and the ask stays in the log.

- 🟡 **SPEC-002 criterion 1 contradicts Decision 3 on where paths resolve** (plan SPEC-002 acceptance bullet 1 vs Decision 3)

  Decision 3 says path entries are relative to the item folder, so files=a.md resolves to {item}/a.md. The criterion writes files=a.md and says "the item's docs/a.md exists". Use files=docs/a.md, as Key Interfaces does, or change the resolution rule. Decision 3 also needs to say whether `files` entries are resolved and validated too (Decision 4 compares files against accepted_files), and whether that comparison uses entry strings or resolved paths. Glob order for ADR-NNNN matches should be sorted.

- 🟢 **item_records.py main() can't parse `approve --lead <item>` as specified** (scripts/item_records.py:305-311)

  main() rejects any argv[0] outside (write, human, redo, finalize) and resolves argv[1] as the item before it dispatches. With `approve --lead <item>`, argv[1] is '--lead', which fails resolve(). SPEC-004 and SPEC-005 should restructure the dispatch, refuse a bare `approve` without --lead, and update the module docstring's Usage, which by convention lists every command.

- 🟢 **A few acceptance criteria are weakly checkable, and one risk-table promise has no criterion** (SPEC-003, SPEC-006, Risks row "A non-lead project's output changes")

  (a) "/speclane:status ignores unknown keys (check in SPEC-003)" appears in no SPEC-003 criterion; add a test_item_status case. (b) SPEC-006's "never mentions writing accepted_by or approved_by by hand except to forbid it" isn't reliably grep-testable. State the exact forbidding sentence and assert it. (c) Decision 6 says non-lead output differs "only by the lead key", but SPEC-008 adds board_answers to every item, and Decision 6 introduces an actor key. Make the statements agree. (d) SPEC-001's schema check needs tests/check_examples.check() run against an inline config; name that function in the criterion.

- 🟢 **The decide record writer could require --by human and Accepted ADRs** (plan Decision 2, Decision 3; ADR-0006 decision 1; design §3.2 row 4)

  write defaults to checked_by "agent". A decide record carrying accepted_by=human with checked_by agent is incoherent. Require --by human whenever accepted_by is present: still a convention, but consistent. Also refuse accepted_by on a --fail record. Design's decide exit check is "ADRs Accepted", so resolve_accepted or lead_status should refuse an ADR entry whose Status isn't Accepted. Also check that --adr in `decision` resolves.

- 🟢 **Plan the coexistence with parallel lanes: decisions.md in lane worktrees, and approved_by after a hand unblock** (plan Decision 9, Risks; parallel-lanes SPEC-003)

  After parallel lanes merges, workers run in lane worktrees on speclane/<item>/<lane> branches. If any of them calls `decision`, the appends to decisions.md conflict at the lane merge. Say that `decision` runs only from the session worktree, and refuse on a speclane/ branch, as item_state will. Separately, a lead-approved spec that later blocks and is unblocked by hand (status: approved) keeps approved_by: lead. Document that, or have the runbook say to drop the key. The parallel-lanes promise that approved_by survives --write is prose in its SPEC-003, not a test; add a regression test here.

- 🟢 **Init's hand-off rule changes in lead mode; decide's hint could name the acceptance command** (plan Decision 10; skills/init/SKILL.md:194; scripts/item_state.py:72)

  Init says "Don't fix the specs yourself... never an automatic loop." Lead mode allows one fix and a second dispatch, a policy the ADR doesn't state. Mark it as a plan decision, and have the init section state the override explicitly. Also, for types with lead: true, decide's HUMAN_HINT could name `item_records.py write <item> decide --by human accepted_by=human accepted_files=…`. And the runbook should say that adding acceptance to an existing decide record needs `redo decide`, which also deletes later records.

- 🟢 **Line references check out; spec sizes and lanes are fine** (plan Problem Statement, Lanes)

  Verified at 46d9704: item_state.py :43, :46, :67, :73, :166-175 (error texts at :168 and :173), :193 and :311-314; item_records.py :34-35, :46-48, :70-96, :113-145 and :140; next SKILL.md :19, :85-94, :90, :94, :96 and :98; init SKILL.md :5; schema :219-241. execute SKILL.md:201-204 is inside the state script's write block (the status re.sub is at :201). Every spec has at most 4 non-test files and at most about 6 criteria. Lanes A→B→C satisfy rules 1-5 (SPEC-005 and SPEC-008 are last in their lanes; the graph is acyclic; default workers are correct). SPEC-003 is the heaviest (lead_status, ask-tier, plan-table and handoff parsing in one file) but is still within limits.

## Consolidated Action Items

Duplicates across reviewers were merged; every item maps to a row of the plan's "Review resolution" table.

### 🔴 Critical (Must Address)

- next's lead path lacks Write/Edit/Agent and its rules forbid item writes (both reviewers) → Decision 12, SPEC-008
- Inbox copies on unchecked-out branches can't resolve repo ADRs → Decision 16, never-raising lead_status

### 🟡 Warnings (Should Address)

- Waiving review to use lead mode before phase 6 → Decision 1 (feature needs a review record)
- Tautological trace; init drafts from design.md → Decision 8
- Hand-off gate passes unparsed reports; mtime unreliable → Decision 9
- No shared per-spec predicate → lead_approvable()
- Writers skip elsewhere/phase checks → Decisions 10, 11
- Stops after the pass; entry answers hidden → Decision 14
- Third tier has no mechanism → Decision 11 (--tier ask opens a question)
- SPEC-002 path criterion contradicted Decision 3 → fixed

### 🟢 Suggestions

- Full decide command (files, --by human); main() dispatch; skill-dir/arguments mapping; hints; revocation; weak criteria; lane-worktree decisions; design §3.4; risk table → all folded in (plan, Review resolution)

## Open Questions

- Should SPEC-008 (--until finalize) be built while ADR-0006 decision 7 is still labelled Proposed inside an Accepted ADR, or wait until that decision is accepted?
- Does 'trace to a phase of the accepted plan' mean a Specification Breakdown row (the plan's reading) or the delivery phase the item implements (design §2.5)? And which accepted file is init's source in --lead mode: docs/design.md or docs/plan.md?
- Is waiving review on feature items to reach lead mode before plan phase 6 acceptable to you, given the ADR says it can't take effect before then?
- Are you approving Decision 1's departure from ADR-0006 Consequences (making lead mode usable now by waiving review), or should the ADR be amended first?
- In lead mode, should spec and README writes go through an item_records.py writer to avoid the .claude/ approval prompt (design N6), or are permission prompts acceptable during /speclane:next's lead path?
- Should init --lead use the accepted plan file (not docs/design.md) as its source, so that spec ids and titles trace to the plan's Specification Breakdown?

Resolution: the review question on waiving review was settled by following the ADR (Decision 1). The N6 prompt question was settled by decide-and-teach (Decision 12). The trace reading, `--until` (decision 7, Proposed) and the second hand-off dispatch are listed in the plan as decisions for the user.
