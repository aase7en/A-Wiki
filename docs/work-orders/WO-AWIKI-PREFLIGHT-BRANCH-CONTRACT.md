# WO-AWIKI-PREFLIGHT-BRANCH-CONTRACT

Status: claimed(GLM (Kilo)) / ADMISSION PROPOSED - claim-only PR. The checker is not mutated until Phase A is accepted on canonical `main` and read back (A6).
Issue lineage: A-Wiki #102 (Master Goal V2). This WO clears the P1 prerequisite before the #102 A0 claim-only publication. Directive record: A-Wiki-Conductor #790, issuecomment 7484249338.
Base: `80f3ad2fe7d526593fa940f19b8f828d2da143a1` (canonical `main`, re-pinned by live `git ls-remote`)
Branch: `fix/preflight-branch-contract`
Durable claim: `WO-AWIKI-PREFLIGHT-BRANCH-CONTRACT` row in `COLLAB.md`, written by the primary writer (`python -m conductor claim`), generation 1
Risk: R2 - additive checker contract with RED/GREEN tests. The checker is a safety instrument, so the final gate is an independent exact-SHA review.
Model tier: `mid` for implementation (deterministic-executor: Reference pattern + Forbidden + Verify below); `primary-only` for the independent review.

## Lane-files (exact scope - 6 paths, no extras)

| # | Path | On base | This WO |
|---|---|---|---|
| 1 | `scripts/agent-preflight.py` | existing | edit `check_branch` and one checklist line |
| 2 | `tests/test_agent_preflight_branch_contract.py` | NEW | create (all new tests live here) |
| 3 | `tests/test_agent_preflight.py` | existing | compatibility run; edit only if an assertion encodes the superseded main-only assumption |
| 4 | `docs/work-orders/WO-AWIKI-PREFLIGHT-BRANCH-CONTRACT.md` | NEW | this file; checkpoint updates only |
| 5 | `decisions/0014-preflight-work-order-branch-contract.md` | NEW | create (ADR) |
| 6 | `COLLAB.md` | existing | this claim's own row only |

`scripts/agent-preflight.py` is owned by no lane in `COLLAB.md` and is not a hotspot; it is bound only by this claim. Additive-first (Rule 8): every new test goes to path 2.

## Goal + Acceptance criteria

Goal: make `scripts/agent-preflight.py` enforce the binding publication policy (work-order branch + protected PR) instead of the retired main-only policy, without weakening any existing safety outcome.

- [ ] Phase A accepted: claim-only PR merged through the normal gates; strict readback (A6) passes.
- [ ] An attached checkout on a work-order branch that is bound to a live COLLAB claim reports `[OK] git branch`. Every other attached non-main branch still reports `[FAIL]`.
- [ ] Existing outcomes keep their meaning: local `main` OK; CI detached `main` OK; CI `N/merge` OK; any other CI ref FAIL; local detached HEAD FAIL.
- [ ] T1-T13 pass. T1 and T7 are shown RED on the base before the change.
- [ ] Existing `tests/test_agent_preflight.py` and `tests/test_verify_awiki_ready.py` stay green.
- [ ] Independent exact-head review APPROVE, and `Core verification`, `py38-smoke`, `loop-contract` green at the same 40-char SHA; authorized merge; post-main CI run recorded.

## Root cause and authority

`check_branch()` was written on 2026-05-29 (`baaa8602f`, with `a30011adf` "enforce main-only stop policy") when the rule was "commit directly to main". It was never updated when that rule was replaced:

| Date | Authority that supersedes main-only |
|---|---|
| 2026-07-18 | `docs/protocols/cross-agent-work-orders.md` (BINDING): Rule 5 own worktree + branch merged back; Rule 1 claim before mutation |
| 2026-08-20 | `docs/protocols/agent-continuity-gate.md` (BINDING, owner-approved), section 3: `main` is always the human/merge gate |
| 2026-08-24 | AGENTS.md Universal Loop Contract: PR -> CI -> merge for every agent |
| 2026-12-05 | `main` branch protection: PR required, strict, no admin bypass |

AGENTS.md Core Rule 6 and the Commit / PR rules now require a work-order branch + protected PR. Since 2026-12-05 a direct commit to `main` is impossible, so the checker rejects the only permitted path. The conflict was known and tolerated: WO-ISSUE-74 and PR #75 both record "preflight: branch check FAIL because it expects main".

Reproduced on the exact base (clean isolated worktree, `python scripts/agent-preflight.py --skip-remote`): the only `[FAIL]` line is `[FAIL] git branch - fix/preflight-branch-contract`. Every other check is `[OK]` or `[WARN]`; the WARN lines name optional local layers and are omitted here. `scripts/verify-awiki-ready.py` turns that exit code into `[FAIL] agent preflight`.

This WO is the scope admission the checker change needs. The checker source is outside the #102 claim scope and may only be changed under this claim, after Phase A is accepted.

## Brain Gate

- Gain: preflight stops contradicting the binding publication policy; agents on legitimate work-order branches get a truthful verdict.
- Shape: edit to an existing script, one new test file, one ADR. No new hook, store, or config.
- Weight: one function gains one branch-bound lookup through the existing parser (`conductor.state.parse_claims`); nothing new loads per session.
- Safety: reads only the checkout's own `COLLAB.md`; no private path, secret, or raw data; nothing new is persisted.
- Verify: commands in the Verify section; the CI readiness smoke runs the real preflight.

## Contract (what `check_branch()` must decide)

| Checkout state | Verdict |
|---|---|
| attached, branch `main` | `[OK]` (unchanged) |
| attached, branch `B`, and the checkout's `COLLAB.md` has a claim row whose `branch` cell equals `B` exactly and whose chunk cell carries no release (`DONE`) marker | `[OK] git branch - work-order branch B (claim <chunk>, holder <agent>)` |
| attached, any other branch: no row, row released, row bound to another branch, or case mismatch | `[FAIL] git branch - B; expected main or a work-order branch bound to a live COLLAB claim` |
| `COLLAB.md` exists but cannot be read or parsed | `[FAIL]` (fail closed; the detail names the durable-claims condition; never a grant) |
| detached HEAD | unchanged: CI env truth (`main` or `N/merge`) OK, other CI refs FAIL, local detached FAIL |

Rules that bind the implementation:

1. The durable source is the file the claim hook reads: `COLLAB.md` of the checked-out tree at its Git top-level, parsed with `conductor.state.parse_claims`. Resolve the `conductor` package from the script's own location so the check and `scripts/hooks/check_agent_claim.py` can never read different trees.
2. No environment variable is added as a way to accept a local branch.
3. The release marker is the `DONE` marker in the chunk cell (the convention recorded in the #551 reader audit: marker in chunk, not branch). If a later WO lands one canonical release helper, switching this lookup to it is a follow-up, not this scope.
4. The mobile checklist line becomes: "Confirm the checkout is on main or on a work-order branch bound to a live COLLAB claim."
5. A short comment block in the source states the authority table above, so the next reader does not re-derive it.

Non-goals: CI acceptance still trusts `GITHUB_ACTIONS` / `GITHUB_REF_NAME` (pre-existing; hardening is a separate WO). `scripts/hooks/check_bash_no_branch.py` and the documents that still state main-only (`docs/protocols/brain-improvement-gate.md` step 3 of "Adopting External Instructions", `docs/protocols/antigravity-playbook.md`, `docs/runbooks/gap-closure-plan.md`, the `check_bash_no_branch` row of the hook table in `CLAUDE.md`) are the same conflict class and need their own admitted WO. `AGENTS.md` and `CLAUDE.md` are not edited here (Iron Law #5).

## Test plan (T1-T13, all in path 2)

| # | Case | On base | After the change |
|---|---|---|---|
| T1 | attached non-main branch + live claim row with that exact `branch` | FAIL | OK, detail names branch and claim |
| T2 | attached non-main branch, no row | FAIL | FAIL, new message |
| T3 | row matches the branch but the chunk is released (DONE marker) | FAIL | FAIL |
| T4 | row is bound to another branch | FAIL | FAIL |
| T5 | row branch differs only by letter case | FAIL | FAIL |
| T6 | `COLLAB.md` present but unreadable | FAIL | FAIL, fail closed with a distinct detail |
| T7 | mobile checklist states the claim contract | fails (says main-only) | passes |
| T8 | attached `main` | OK | OK |
| T9 | CI detached, `GITHUB_REF_NAME=main` | OK | OK |
| T10 | CI detached, `GITHUB_REF_NAME=11/merge` | OK | OK |
| T11 | CI detached, other ref | FAIL | FAIL |
| T12 | local detached HEAD | FAIL | FAIL |
| T13 | real temporary Git repo, real `git` (no mocked `run_git`): `checkout -b`, row present | FAIL | OK |

T1 and T7 are the RED proof. T2-T6 and T8-T12 pin behaviour that must not change.

## Reference pattern

- `tests/test_agent_preflight.py`: monkeypatch style for `run_git`, `REPO_ROOT`, and env (see `test_check_branch_accepts_ci_detached_head_on_main` and the `test_instruction_drift_*` cases).
- `docs/work-orders/WO-ISSUE-74-CLAIM-STRICT.md`: WO shape and evidence style for a contract change.
- `conductor/state.py::parse_claims`: the only parser to use.

## Steps

### Phase A - admission (this claim-only PR; no checker mutation)

- A1 Isolated full-history worktree on `fix/preflight-branch-contract` at the base; re-pin by `git ls-remote`.
- A2 One claim row through the primary writer. The derived cache is isolated under the worktree's ignored `.tmp/` (the cache is not authority). Commit the row alone, first.
- A3 This work order, as the second commit. The diff against `main` is exactly two paths and `COLLAB.md` is +1/-0.
- A4 Draft PR with Loop-Evidence. RED-0 is recorded verbatim: on this branch the current checker still reports FAIL. That is the defect under repair, not a waiver.
- A5 Independent exact-head review, CI on the same SHA, authorized merge.
- A6 Strict readback: fresh fetch; merged `main` SHA and post-main CI run recorded; `python -m conductor claims --task-id WO-AWIKI-PREFLIGHT-BRANCH-CONTRACT --json` returns the holder, the branch, the 6 scope items and generation 1. Pass -> Status READY.

### Phase B - implementation (only after A6 passes)

- B1 Integrate the accepted `main` into this branch (`git merge --ff-only origin/main`).
- B2 RED: create path 2 with T1-T13 and commit it with T1 and T7 failing; record the output.
- B3 GREEN: edit path 1 to the Contract; record the output.
- B4 ADR 0014. It carries no `scope:` frontmatter unless marked `plan-frozen: true`, so the CI stale-spec gate is not tripped.
- B5 Local verification (Verify commands), then PR -> independent exact-head review -> CI -> authorized merge -> post-main readback.
- B6 Live evidence on a fresh claim-bound worktree: `python scripts/agent-preflight.py --skip-remote` exits 0 and prints `[OK] git branch - work-order branch ...`.

### Phase C - closeout

- Release this claim's own row in the chunk's own commit. Status done.

## Forbidden

- No `HOOK_SKIP`, `AWIKI_CLAIM_GATE=0`, `PRE_COMMIT_SKIP_AWIKI`, or any other bypass. No spoofed `GITHUB_*` values.
- No hand-typed or duplicate COLLAB row. No edit or release of another agent's row.
- No path outside the 6. No `AGENTS.md`, `CLAUDE.md`, hook config, or workflow edit.
- No weakening: do not accept local detached HEAD, other CI refs, or unclaimed branches; do not add env-var acceptance.
- No checker edit before A6 passes. A needed extra path means stop + scope reconciliation, never a quiet expansion.

## Verify commands

```bash
python -m pytest tests/test_agent_preflight_branch_contract.py -q        # RED before the fix, GREEN after
python -m pytest tests/test_agent_preflight.py tests/test_verify_awiki_ready.py -q   # compatibility
python scripts/agent-preflight.py --skip-remote                          # exit 0 on a claim-bound branch after the fix
python scripts/check-privacy.py
python scripts/security/scan_repo.py --ci --baseline scripts/security/baseline.txt
git diff --check
```

Windows evidence packet (run by the operator on a full-history Windows checkout; `VERIFIED` only when actually run):

```powershell
python scripts/agent-preflight.py --skip-remote        # on a work-order branch with its live claim row
python -m pytest tests/test_agent_preflight_branch_contract.py -q
```

Expected: `[OK] git branch - work-order branch <branch> ...` and all tests passing.

## Checkpoint log (append-only)

- [2026-12-07] GLM (Kilo): WP0 done. Live `git ls-remote`: `main` = base, this branch absent. Worktree at base, full history, clean. RED-0 reproduced: the single FAIL is `[FAIL] git branch - fix/preflight-branch-contract`. Baseline `python -m pytest tests/test_agent_preflight.py tests/test_conductor.py tests/test_claim_strict.py tests/test_agent_claims.py tests/test_agent_claims_hook.py tests/test_check_agent_claim_hook.py -q` = 191 passed. A2 done: the writer returned `claimed: true`, generation 1, RECONCILED (isolated derived cache). Row commit `015214e3f2d8bb1f18072aed0c119a88fb13d358` (+1/-0, tracked pre-commit gate passed). Focused suites re-run with the row committed = 191 passed. A3: this file. Next: A3 checks and the A4 draft PR, then stop for A5 (independent review + merge authorization).
- [2026-12-07] GLM (Kilo): A3 and A4 done. Verification script PASS: exactly two changed paths; `COLLAB.md` +1/-0; removing the added row reproduces the base bytes; strict parser 25 -> 26 rows with all prior rows identical; strict reader returns generation 1 with 6 scope items. `python scripts/check-privacy.py` PASS. Security scan: 6457 tracked files, 51 baselined findings, 0 new. Local Loop Contract PASS. Tracked pre-commit gate PASS on both commits. Branch pushed; draft PR #104 opened at head `e2fec32180352fede6a85e13bcd14924e5ee73c7` (this checkpoint entry is the commit after that head). Status: stopped at A5 by design - waiting for the independent exact-head review, CI on the same SHA, and operator merge authorization. No checker edit has been made.

Push note: the Delegation Gate (`scripts/hooks/check_delegation_gate.py`) only allows `git push` when the latest commit is a `session(...)` / `chunk(...)` checkpoint. This branch therefore pushes as a `chunk(...)` per-sub-step checkpoint (see `docs/protocols/cross-agent-plan-handoff.md`). The private, gitignored session files are never staged to make a push pass.
