---
adr: 0014
title: Accept claim-bound work-order branches in the agent preflight
status: Accepted
date: 2026-12-08
tags: [preflight, branch-policy, claims, governance, safety-checker, adr]
related_journal: []
supersedes: []
superseded_by: []
---

# ADR-0014: Accept claim-bound work-order branches in the agent preflight

## Status
**Accepted 2026-12-08** - the admission claim `WO-AWIKI-PREFLIGHT-BRANCH-CONTRACT` was accepted on canonical `main` (PR #104, merge `81e3dfe34602a247ccd0415b897e436f7e44a294`) and the reviewed implementation for that work order merged as PR #105 (`da5f6a421bfa30b2a20aff20e65acab64aa3247e`).

## Context

- `scripts/agent-preflight.py::check_branch` was written on 2026-05-29, when the rule was "commit directly to main". It accepts a local `main` checkout, a CI detached checkout on `main`, and a CI `N/merge` ref. Every other checkout reports `FAIL`, the script exits 1, and `scripts/verify-awiki-ready.py` prints `[FAIL] agent preflight`.
- The binding policy moved on: `docs/protocols/cross-agent-work-orders.md` (BINDING 2026-07-18, Rule 5) requires an own worktree and branch merged back through review; `docs/protocols/agent-continuity-gate.md` (BINDING, owner-approved 2026-08-20) makes `main` the merge gate; the Universal Loop Contract (2026-08-24) requires PR, CI, merge; and since 2026-12-05 `main` is protected, so a direct commit is impossible.
- Result: the portable safety check rejected the only permitted path. Agents worked around it by documenting the exception (WO-ISSUE-74, PR #75).
- Constraints found during review: existing outcomes must not weaken; no environment variable may select the claims file or the reader (`scripts/hooks/check_agent_claim.py` resolves its durable source through an environment override and loads a derived cache); claim releases are hand edits with many spellings and there is no release writer (the CLI's claim surface is `claim`, which writes a row, and `claims`, which reads); the tolerant parser `conductor.state.parse_claims` keeps the first cells of a row with extra cells, so it cannot tell a malformed row from a whole one.

## Decision

`check_branch` accepts an attached non-`main` checkout only when the checkout's own `COLLAB.md` holds a LIVE claim row whose branch cell equals the current branch.

- LIVE is an allowlist. The chunk cell must match `^[A-Za-z0-9][A-Za-z0-9._-]*$` (a bare task id) and the holder cell must be neither empty nor `unknown`. A row released in its chunk cell under any spelling or status glyph, and a free-text row, is not LIVE.
- The claims file is `REPO_ROOT/COLLAB.md` only, with `REPO_ROOT` derived from the script's own location. No environment variable selects it. The claim hook module is never imported.
- The reader is `conductor.state.parse_claims_strict`, the parser the canonical strict reader already uses. It is loaded by putting the script-derived repo root first on `sys.path` for the import only, so `PYTHONPATH` cannot select another package. The module's origin is verified after the import, so a cached or decoy module is refused.
- The lookup never raises. An absent file, unreadable bytes, a loader failure and any unexpected exception inside the lookup are `FAIL` verdicts with their own detail. A structurally malformed claims table (a row or header width mismatch anywhere in it) is a `FAIL` that names the line, never a grant. The branch cell is compared with equality only.
- Echoed cells, including the branch name, go through one sanitiser: a non-printable character is shown as its `U+XXXX` escape (never silently dropped) and text past 80 characters is cut and marked `...`. When several LIVE rows name the branch, the first LIVE row in file order is named and the count of the remaining LIVE rows is appended.
- `main`, CI detached `main`, CI `N/merge` and every preserved `FAIL` case keep their exact outcomes and wording.

## Alternatives Considered

### Option A: accept every attached non-main branch
- **Pros:** one-line change; no dependency on the claims table.
- **Cons:** grants unclaimed, abandoned and long-merged branches; turns a safety check into a formality.
- Rejected: it weakens the checker.

### Option B: treat a row as released when its chunk contains `DONE` or a release keyword
- **Pros:** matches how the table looks today.
- **Cons:** releases have many spellings (`DONE`, `MERGED`, "claim released at handoff", a status glyph); a substring test rejects a live id that contains `DONE` and grants branches whose rows were released another way.
- Rejected in review: unsound in both directions.

### Option C: reuse the claim hook's durable-claims helper or honor `AWIKI_DURABLE_CLAIMS_FILE`
- **Pros:** a single code path; parity by shared code.
- **Cons:** imports an environment-overridable source and the derived TTL cache, which adds an environment path to a safety verdict.
- Rejected in review: it is the env-var acceptance this change forbids.

### Option E: read the table with the tolerant parser
- **Pros:** it was already the hook's parser; tolerant of legacy damage.
- **Cons:** it keeps the first cells of a row that has extra cells, so a malformed row naming the branch returned OK.
- Rejected in review: a fail-open case in a safety verdict.

### Option D (chosen): bare-id allowlist over the checkout's own `COLLAB.md`, read strictly
- **Pros:** fail-closed for every unknown release spelling; no environment input; parity with the hook whenever both run from the same checkout.
- **Cons:** a free-text task id (valid for the writer) does not satisfy the check; one more read of `COLLAB.md` per preflight run.

## Consequences

### Positive
- Preflight agrees with the binding publication policy; an agent on a legitimate work-order branch gets `OK` and a detail naming the claim and holder.
- An agent on an unclaimed branch gets an explicit instruction: expected main or a work-order branch bound to a live COLLAB claim.
- Nothing raises, and no environment variable can change how the claims file or the reader is resolved (pinned by tests).

### Negative / Trade-offs
- A free-text task id is a valid durable claim but does not satisfy this check. That is deliberate fail-closed behaviour and the FAIL detail says so.
- A hand-edited released row that still carries a bare id counts as LIVE. The check is a verdict, not the authority; the writer and the reviewed PR diff are.
- The LIVE test is stricter than the claim hook's, which treats every row as live. The hook is unchanged and remains the enforcement.
- One malformed row anywhere in the claims table fails the lookup for every branch until the table is repaired. The detail names the line, and the canonical table parses strictly today.

### Risks
- `OK` could be read as "the work is active". All three other live rows at the time of writing name branches that are already merged. The detail names the claim so a reader can judge; row hygiene is a separate task.
- CI still trusts `GITHUB_ACTIONS` and `GITHUB_REF_NAME` for detached checkouts. Pre-existing and unchanged.

## Revisit Conditions
- A canonical release helper or release writer lands: switch the LIVE test to it.
- The claim hook stops resolving its durable source through an environment override: parity by shared code may be reconsidered.
- CI stops trusting `GITHUB_ACTIONS` / `GITHUB_REF_NAME`.
- The sibling main-only surfaces are retired: `scripts/hooks/check_bash_no_branch.py` and the documents that still state "commit directly to main" (see the Non-goals list of the work order).

## References
- `docs/work-orders/WO-AWIKI-PREFLIGHT-BRANCH-CONTRACT.md` (contract, test plan T1-T32, review trail)
- PR #104 (claim-only admission), A-Wiki issue #102
- `tests/test_agent_preflight_branch_contract.py`
- `docs/protocols/cross-agent-work-orders.md`, `docs/protocols/agent-continuity-gate.md`
