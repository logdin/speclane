# ADR-0007: The phase library and flows ship as one declarative file in the plugin

- **Status:** Accepted (2026-12-08)
- **Date:** 2026-12-08
- **Amends:** [ADR-0002](0002-built-in-phases-configurable-flows.md), on *how* the built-in library is written down. ADR-0002's decision on *who* may change it stands: the plugin owns phases and flows, and a project only waives phases and sets `run`.
- **Related:** [ADR-0001](0001-types-are-profiles-over-one-phase-library.md), [ADR-0004](0004-bug-done-means-fails-before-passes-after.md), [ADR-0006](0006-lead-owns-delivery-after-doc-set-acceptance.md) (reads `leadable`, decision 7), [Design §3.2, §3.3](../work-item-flows/design.md#32-phase-library)

Line references in Context are to `09450f9`, the head of the parallel-lanes branch (PR logdin/speclane#12) that this change is built on. Line references in Decision are to the files as this change leaves them.

## Context

ADR-0001 makes a type "a profile": an ordered subset of one phase library.
That model is simple. The code that held it did not state it in one place.

What a phase is, and what a type does with it, was spread over eight
structures in `scripts/item_state.py:38-78`:

| Structure | Holds | Keyed by |
|---|---|---|
| `LIBRARY` | kind, actor, output keys, canonical order | phase |
| `PHASES`, `ORDER` | the same, derived | phase |
| `FLOWS` | the phase list | type |
| `SPEC_SHAPE` | spec count | type |
| `SPEC_BY_HUMAN` | who writes specs | type |
| `RUN_DEFAULT` | how far one `/speclane:next` call goes | type |
| `HUMAN_HINT` | what to tell the person | phase |
| `MAX_ATTEMPTS` | the retry limit | global |

To learn what happens at `spec` for a bug, you read four of them, then
`spec_shape_problem` (`item_state.py:230-242`) for the lane rule. Two rules
were special cases in the walk itself:

- `item_state.py:311` overrode the actor for `spec` by type.
- `item_state.py:303-305` let a legacy item pass `finalize` on an old report.

Whether a type was internal (`legacy`) or provisional (`refactor`, `spike`)
was a comment (`item_state.py:59, 61, 62`), plus `typ == 'legacy'` tests at
`:169`, `:262` and `:265`.

The same facts are also copied by hand into three other places:

- `docs/work-item-flows/design.md` §3.2 (the phase table) and §3.3 (the flows table).
- `schema/speclane.schema.json:234-256`, which lists the five types as properties.
- `docs/config.md:120`, which names the types and says what `flows` does.

These copies had started to drift. `docs/config.md:133` said of `flows`:
"No command reads this yet." In 0.2.0, `item_state.py:162-176` reads and
validates it, and `/speclane:next` calls `item_state.py`. That drift appeared
within the release that added the feature.

A comparison point: a small scaffold (workitemflow) declares its types and
stages in one JSON file, with one row per stage and one line per type. People
reading it found that format its clearest feature. That scaffold also lets
projects edit the file freely, which ADR-0002 rejects for good reason. This
ADR takes the format and not the freedom.

## Decision

1. **One file, [`flows.json`](../../flows.json), at the plugin root, holds the library and the flows.**
   It is plugin data, not project config. `item_state.py` loads it at import
   (`scripts/item_state.py:166-177`) and no longer defines the constants above.
   `item_records.py` and `item_status.py` keep reading `st.PHASES`, `st.FLOWS`
   and `st.ORDER`, so their code doesn't change. `PHASES` keeps its shape
   (`kind`, `actor`, `keys`) and gains `check` and `hint`. Two names are new:
   `st.TYPES` (each type's entry) and `st.INTERNAL` (the flow of items with no
   `type`). A broken file stops the scripts with exit 1 and a JSON error, the
   same contract as a config error.

2. **Each phase is one row, and each type is one entry.** A phase row holds
   everything that is about the phase. A type entry holds everything that is
   about the type, including its per-phase overrides:

   ```json
   {
     "maxAttempts": 2,
     "phases": [
       { "name": "intake",          "kind": "record",  "actor": "human", "keys": ["type", "ask", "source"], "hint": "confirm the type" },
       { "name": "diagnose",        "kind": "record",  "actor": "agent", "keys": ["observed", "expected", "root_cause", "confidence", "test_plan"] },
       { "name": "investigate",     "kind": "record",  "actor": "agent", "keys": ["question", "answer", "facts"] },
       { "name": "decide",          "kind": "record",  "actor": "human", "keys": ["files"], "hint": "accept the ADRs and close the questions that block delivery" },
       { "name": "review",          "kind": "record",  "actor": "agent", "keys": ["report"] },
       { "name": "spec",            "kind": "derived", "actor": "agent", "check": "spec-shape", "hint": "run /speclane:init {slug}" },
       { "name": "approve",         "kind": "derived", "actor": "human", "check": "all-approved", "hint": "set status: approved in each draft spec: {ids}" },
       { "name": "execute",         "kind": "derived", "actor": "agent", "check": "all-done" },
       { "name": "finalize",        "kind": "record",  "actor": "agent", "keys": ["verdict", "report"] },
       { "name": "deploy",          "kind": "record",  "actor": "human", "keys": ["sha", "env", "how"], "hint": "deploy, then record sha, env and how" },
       { "name": "verify-deployed", "kind": "record",  "actor": "agent", "keys": ["checks", "result"] },
       { "name": "report",          "kind": "record",  "actor": "agent", "keys": ["path"] }
     ],
     "types": {
       "feature":  { "phases": ["intake", "decide", "review", "spec", "approve", "execute", "finalize", "deploy", "verify-deployed"],
                     "actors": { "spec": "human" }, "leadable": ["review", "spec", "approve"] },
       "bug":      { "phases": ["intake", "diagnose", "spec", "approve", "execute", "finalize", "deploy", "verify-deployed"],
                     "specShape": { "count": 2, "rule": "test-first-lanes" } },
       "refactor": { "phases": ["intake", "decide", "spec", "approve", "execute", "finalize"],
                     "actors": { "spec": "human" }, "leadable": ["spec"], "provisional": true },
       "chore":    { "phases": ["intake", "spec", "approve", "execute"],
                     "specShape": { "count": 1 }, "run": "until-waiting" },
       "spike":    { "phases": ["intake", "investigate", "report"], "provisional": true },
       "legacy":   { "phases": ["spec", "approve", "execute", "finalize"],
                     "actors": { "spec": "human" }, "internal": true, "rules": ["legacy-finalize-report"] }
     }
   }
   ```

   The array order of `phases` is the canonical order (ADR-0002 decision 2).
   The mapping is exact: every value above except `leadable` was in
   `item_state.py:38-78` at `09450f9`.

   | Before (`item_state.py` at `09450f9`) | `flows.json` |
   |---|---|
   | `LIBRARY` order (`:39-52`) | order of `phases[]`; `ORDER` is the names |
   | `LIBRARY` kind, actor, keys | `phases[].kind`, `.actor`, `.keys` (absent on derived rows, read as `[]`) |
   | `FLOWS` (`:56-63`) | `types.<t>.phases` |
   | comments "provisional", "internal" (`:59, 61, 62`) | `types.<t>.provisional`, `types.legacy.internal` |
   | `SPEC_SHAPE` (`:64`) | `types.<t>.specShape.count` |
   | `typ == 'bug'` lane check (`:237-241`) | `types.bug.specShape.rule: "test-first-lanes"` |
   | `SPEC_BY_HUMAN` (`:67`) | `types.<t>.actors.spec: "human"` |
   | `MAX_ATTEMPTS` (`:68`) | `maxAttempts` |
   | `RUN_DEFAULT` (`:69`) | `types.chore.run`; absent means `one-phase` |
   | `HUMAN_HINT` (`:70-76`) | `phases[].hint` |
   | `derived_pass` branches (`:245-255`) | `phases[].check` |
   | legacy finalize case (`:303-305`) | `types.legacy.rules: ["legacy-finalize-report"]` |
   | `LATER` (`:78`) | stays in Python: it is spec-status vocabulary, not phase or type data |

3. **Behaviour stays in code, behind names.** The file holds data. Exit checks
   and type rules are Python functions in three registries in `item_state.py`
   (`:48-60`), and the file refers to them by name:
   - `check` on derived phases: `spec-shape`, `all-approved`, `all-done`. These were the branches of `derived_pass`.
   - `specShape.rule: test-first-lanes`: the bug lane check from `spec_shape_problem` (ADR-0004), now `test_first_lanes` (`:337`).
   - `rules: legacy-finalize-report`: the legacy special case, now one line in the walk (`:401`).

   A name the registry doesn't know is a load error. So adding a check is
   still a plugin change with tests, as ADR-0002 requires.

   **`all-done` today means every spec is `done`.** A planned `deferred` spec
   status will extend this check in place to "every spec is done or deferred".
   The name stays `all-done`, and the file doesn't change: that status is a
   spec outcome the execute phase accepts, as `done` is. This ADR does not add
   the status.

4. **The loader validates the file, and tests run it.** `load_flows`
   (`item_state.py:70`) checks, at every load and in
   `tests/scripts/test_item_state.py` (`FlowsFile`), that:
   - every type's phases exist and follow the canonical order, without repeats (a subsequence, so `execute` can't come before `spec`);
   - `kind` is `record` or `derived`; `actor` is `human` or `agent`; a `derived` phase has a registered `check` and no `keys`, and a `record` phase has `keys` and no `check`;
   - every `check` and `rule` name is registered;
   - exactly one type is `internal` (`legacy`);
   - a type's `actors` and `leadable` name only phases of that type's flow; `run` is `one-phase` or `until-waiting`; `specShape` sits only on a type whose flow has `spec`, and `test-first-lanes` needs `count: 2`;
   - no row or entry carries a field the loader doesn't know.

   Only internal types may be missing from the project schema. The static test in decision 5 checks that.

5. **The copies point at the file, and a static test keeps them honest.**
   - `schema/speclane.schema.json`: `tests/static_test.py` (`test_schema_flows_match_flows_json`) checks that the `flows` properties equal the non-internal types in `flows.json`, in order. The schema stays hand-written; a generator is more machinery than five names need.
   - `design.md` §3.2 and §3.3 keep their rationale columns, and link to `flows.json` as the definition.
   - `docs/config.md`: the "No command reads this yet" line is replaced by what reads `flows` today, and the type list links to `flows.json`.

6. **What a project can change is unchanged.** `.claude/speclane.json`
   `flows.<type>` still takes only `waive` and `run` (`load_config`,
   `item_state.py:246`). Projects can't add or edit `flows.json`. A project
   file with phases or types in it is still an error. The internal type is
   still refused both as a project `flows` key and as an item's written `type`.

7. **`leadable` is how ADR-0006's lead mode plugs in.** It lists the phases a
   lead session may own for a type once a project opts in, as ADR-0006
   decision 2 sets them: `feature` carries `["review", "spec", "approve"]`, and
   `refactor` carries `["spec"]` (a refactor's specs trace to no plan phase,
   so you still approve them). The plugin says what may be led; the project's
   `flows.<type>.lead` says whether it is. The condition that a passing
   `decide` record has `accepted_by: human` stays in code, as a registered
   rule, not in this field. It is data only. No code reads it yet, and the
   loader only checks that it names phases of the type's flow. When ADR-0006 is
   built, its `flows.<type>.lead` project setting and its actor changes read
   this field, so ADR-0006 adds no new shape to `flows.json`.

8. **Two questions from the draft are settled.**
   - **`hint` stays on the phase row**, as `HUMAN_HINT` was keyed by phase. No type needs different wording today. If one does, a per-type override goes in that type's entry next to `actors`.
   - **`/speclane:status` shows `provisional` types with one dim label.** The HTML view, which already shows each item's type, adds a dim `provisional` after it (`scripts/item_status.py:197`). The markdown table has no type column and is unchanged. This is the only visible change in this ADR's build.

## Options considered

| Option | Cost | What it locks in | When we'd regret it |
|---|---|---|---|
| **One plugin-owned `flows.json`, behaviour behind names (chosen)** | A loader, a check registry, a validation test, and a static schema test. About the size of `load_config`. | Phase and type facts in one place. Behaviour stays in tested code. | If a future phase needs per-type behaviour that a named rule can't express. That phase then needs a new rule and a release, the same cost as before. |
| Keep the Python constants; add a generator for the doc tables | A small script | The scattered structures stay. Docs are rebuilt, not hand-copied. | The constants keep spreading with each type, and ADR-0001 already puts the limit at "about five". The reading cost doesn't go away; only the doc drift does. |
| Merge the constants into one Python dict per phase and per type | Moving code | One place to read, still in Python | Close to the chosen option, but the schema test and any non-Python reader (the status HTML, a future board under ADR-0005) need to import Python to see the flows |
| Let projects define phases and flows in their own file | A config language for checks | Reverses ADR-0002 decision 1 | The first custom phase that leaves an item in a state reconcile can't read |

**The deciding reason:** the facts about phases and types are data, and
they were spread across code and three hand-copied documents. A single
declarative file is the source the code, the schema test and the docs can all
rely on. Keeping behaviour in named, registered functions keeps ADR-0002's
guarantee that every exit check is tested. Switch to the Python-dict option
if loading JSON at import turns out to cost anything measurable in
`/speclane:next`'s inbox scan. That cost is unmeasured.

## Consequences

- **One read answers "what does this type do".** A type entry plus the phase rows it names, all in one file.
- **Adding a type that reuses existing phases is a data change** (plus its tests). ADR-0001's limit on the number of types still applies. The file makes the cost of each type visible; it doesn't remove it.
- **Adding a phase is still a plugin release.** It needs a row, often a registered check, a prompt contract and tests, as before. `item_status.py`'s short column names (`SHORT`) still need an entry for a new phase.
- **The status view and a future board can read flows without importing Python.** `item_status.py` keeps using `st.ORDER`. ADR-0005's board, if it ever renders phases, can read the file directly.
- **No behaviour changes.** The file reproduces the old values one for one. The existing tests in `tests/scripts/test_item_state.py`, `test_item_records.py` and `test_item_status.py` pass unchanged; new tests were only added. Rollback is a revert.
- **One more file for `claude plugin validate` to accept.** It's plain JSON at the plugin root, and validation doesn't flag it.

**Revisit when**

- a new rule needs arguments richer than a name (then consider `{ "rule": name, "args": {...} }`);
- a gate between `human` and `agent` is proposed, such as an escalation that is agent-owned unless a condition fires. That would add an `actor` value and a registered condition, not change this file's shape;
- loading the file shows up in the inbox scan's timing.
