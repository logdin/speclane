# ADR-0002: The phase library is built in; a project configures flows only by waiving phases and setting parameters

- **Status:** Accepted (2026-12-07)
- **Date:** 2026-12-07
- **Amended by:** [ADR-0006](0006-lead-owns-delivery-after-doc-set-acceptance.md), decision 3: a per-type `lead` setting
- **Amended by:** [ADR-0007](0007-flows-file.md): the library and flows are written down in the plugin's `flows.json`; who may change them is unchanged
- **Related:** [ADR-0001](0001-types-are-profiles-over-one-phase-library.md), [PRD R3, N2](../work-item-flows/prd.md#requirements), [Design §3.2, §5](../work-item-flows/design.md#32-phase-library)

## Context

The aim is a "custom Jira workflow for agents" that does not take a team to run (PRD G4). Jira gets heavy because users can edit arbitrary transition graphs, permissions and custom fields.

An agent phase is more than a status. It is also a prompt contract: what the agent reads, what it writes, and what check must pass before the item moves on. A phase written in config would carry a prompt and a check that speclane's tests never run.

## Decision

1. **The plugin ships the phase library** (Design §3.2). Each phase defines its kind (`record`, or `derived` from the spec files), its actor, the output keys its record must carry, and its exit check. Adding a phase is a plugin change with tests.
2. **The library has one canonical order.** A flow is a subset of it, so a flow can't put `execute` before `spec`.
3. **A project can change three things per type** in `.claude/speclane.json`:
   - **waive** a phase, with a reason;
   - set a phase's **parameters**, such as the converge mode or the reviewer routes;
   - set a phase's **actor** where the library allows a choice, such as `approve: auto` for `chore`.
4. **An output a phase normally produces is required unless waived with a reason.** This applies inside a phase too: a feature's decide phase may waive the ADR, but it records why.
5. **Build the overrides only when they are needed.** The first release of flows (plan phase 2) builds `waive` and `run` (`until-waiting`) only. Parameter and actor overrides are allowed by this decision, but are built when a project needs one. The actor override waits for Q7 (`approve: auto` for chores).

## Options considered

| Option | Cost | What it locks in | When we'd regret it |
|---|---|---|---|
| **Built-in library; config waives phases and sets parameters (chosen)** | Config schema for three kinds of override | Phases and their order stay under test | A team needs a phase the plugin lacks and must wait for a release |
| Flows fully defined in config, including new phases | A config language for prompts and checks | Users run state machines the tests never saw | The first time a custom phase leaves an item in a state reconcile can't read |
| Built-in only, no overrides | Least code | One process for every team | A team that wants chores reviewed, or bugs without a deploy step, forks the plugin |

**The deciding reason:** the exit checks are what make a flow better than ad-hoc prompting, and only built-in phases have tested checks. Switch to configurable phases if several projects need the same missing phase. Add it to the library first.

## Consequences

- **Config stays short.** A project's override is a few lines per type (Design §5).
- **Waivers leave a record.** Each waived phase shows on the board with its reason, so skipped steps are visible.
- **New phases need a plugin release.** That cost is deliberate.

**Revisit when**
- two or more projects ask for the same phase that isn't in the library;
- waivers with reasons turn into boilerplate that nobody reads.
