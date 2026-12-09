
## 2026-12-09 · lane A

| Spec | What | Why | Paths |
|------|------|-----|-------|
| SPEC-001 | The acceptance command `git diff --quiet main -- flows.json` exits 1 in this checkout. The local `main` ref is stale (release 0.1.3, before flows.json existed), so the command fails whatever this branch does. flows.json is unchanged: `git diff --quiet origin/main -- flows.json` and `git diff --quiet HEAD -- flows.json` both exit 0. I did not update the local main ref. | The local `main` branch is far behind origin/main. Updating it was outside this lane's scope. | flows.json |
| SPEC-003 | When a phase is lead-owned and isn't a spec-shape phase, its `why` is the generic `lead: <phase>`. SPEC-004 then refines the approve row to `lead: run approve --lead <ids>` (active) or `approve by hand: ...` (waiting-on-human). The spec, approve and changed-hand-approval guards key on flows.json check names (`spec-shape`, `all-approved`), not phase names. The one exception is the configured-but-off hint, which names the `decide` phase as the spec says. | The specs leave these texts open. Keying on check names keeps the code driven by data, as ADR-0007 asks. | scripts/item_state.py |
| SPEC-004 | handoff() returns extra keys beyond the interface: `present`, `noted` (ids in Warnings/Notes) and `round`. A spec counts as hand-approved-then-changed by comparing it with the latest committed version that has `status: approved`, as the Interfaces text says. So a body change that was itself committed with status approved is not flagged; uncommitted body edits are. | lead_approvable and the round limit need the extra keys. For the hand-approval check I followed the spec's literal wording. | scripts/item_state.py |
| SPEC-005 | approve --lead checks the named specs (unknown id, not a draft by frontmatter status, then the lead_approvable reasons) before checking that reconcile is at approve/active. That way a refusal names the spec and its reason, instead of the generic phase message that an unapprovable draft would otherwise trigger. Every refusal still exits 1 and changes no file. | Acceptance asks that each refusal name its reason. Any unapprovable draft already makes reconcile report waiting-on-human. | scripts/item_records.py |
| SPEC-006 | In the report written by handoff-record, the `**Round**` and `**Checked**` lines come right after the Date line, before Summary, not at the end. Raw output for unparsable JSON is indented four spaces under `## Unparsed output`. The command also accepts a whole agent message and takes its last fenced json block. | Agent text (summary or raw output) then can't fake an earlier Round, Checked or Clean line for the parser to pick up. | scripts/item_records.py |

## 2026-12-09 · lead note (SPEC-001)

| Spec | What | Why | Paths |
|------|------|-----|-------|
| SPEC-001 | The `git diff --quiet main -- flows.json` criterion depended on the local `main` ref. The ref was stale (0.1.3), so converge graded it untestable and lanes B–D were skipped. The lead fast-forwarded the main checkout to origin/main `cf35115`, and the criterion now exits 0. Converge re-grades it on the next run. | A criterion that names a local branch depends on the environment. Future specs should compare against `origin/main`, or against the merge base recorded when the lane starts. | flows.json |

## 2026-12-09 · lane D

| Spec | What | Why | Paths |
|------|------|-----|-------|
| SPEC-014 | undefer also refuses a legacy (untyped) item once its finalize pass is shown by reports/validation-*.md (the legacy-finalize-report type rule), not only when a phases/finalize.md pass record exists. defer's trailer search also reads HEAD, as well as --branches --remotes. | Legacy items never get a finalize record, so checking only the record would never refuse undefer after finalize passed for them. Reading HEAD covers a detached HEAD and does not change the result in any other case. | scripts/item_records.py |
| SPEC-012 | A spec counts as held by deferred SPEC-X only through deps and earlier lane-mates. heldBy is keyed only by blocked or deferred holders (a draft holder gets no key), and the key is left out when it would be empty. The §7 summary gains a 'Held behind a blocked, draft or deferred spec' line, because §7 had no held line before. | This is how I read the interface text 'keyed by the deferred or blocked spec' and '§7 says held behind a blocked, draft or deferred spec'. | skills/execute/SKILL.md |
