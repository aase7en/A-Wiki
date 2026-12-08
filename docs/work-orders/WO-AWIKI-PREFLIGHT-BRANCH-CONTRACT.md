# WO-AWIKI-PREFLIGHT-BRANCH-CONTRACT

Status: DONE - PR #104 (admission) merged as `81e3dfe34602a247ccd0415b897e436f7e44a294`; PR #105 (implementation) merged as `da5f6a421bfa30b2a20aff20e65acab64aa3247e` (2026-12-08); claim row released by the Phase C commit. Nothing outside the 6 admitted paths has changed.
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
| 3 | `tests/test_agent_preflight.py` | existing | compatibility run; edit only assertions, comments, or `REPO_ROOT` monkeypatches that encode the superseded main-only assumption |
| 4 | `docs/work-orders/WO-AWIKI-PREFLIGHT-BRANCH-CONTRACT.md` | NEW | this file; checkpoint updates and reviewer-mandated contract amendments only |
| 5 | `decisions/0014-preflight-work-order-branch-contract.md` | NEW | create (ADR) |
| 6 | `COLLAB.md` | existing | this claim's own row only |

`scripts/agent-preflight.py` is owned by no lane in `COLLAB.md` and is not a hotspot; it is bound only by this claim. Additive-first (Rule 8): every new test goes to path 2.

## Goal + Acceptance criteria

Goal: make `scripts/agent-preflight.py` enforce the binding publication policy (work-order branch + protected PR) instead of the retired main-only policy, without weakening any existing safety outcome.

- [x] Phase A accepted: claim-only PR merged through the normal gates; strict readback (A6) passes.
- [x] An attached checkout on a work-order branch that is bound to a live COLLAB claim reports `[OK] git branch`. Every other attached non-main branch still reports `[FAIL]`.
- [x] Existing outcomes keep their meaning: local `main` OK; CI detached `main` OK; CI `N/merge` OK; any other CI ref FAIL; local detached HEAD FAIL.
- [x] T1-T32 pass with the classes recorded in the Test plan. No environment variable can change how the claims file or the claims reader is resolved (rules 1 and 2); the pre-existing CI env trust for detached HEADs is unchanged.
- [x] Existing `tests/test_agent_preflight.py` and `tests/test_verify_awiki_ready.py` stay green.
- [x] Independent exact-head review APPROVE, and `Core verification`, `py38-smoke`, `loop-contract` green at the same 40-char SHA; authorized merge; post-main CI run recorded.

## Root cause and authority

`check_branch()` arrived on 2026-05-29 in `baaa8602f` ("add portable agent preflight") already testing `branch == "main"`, on the same day as `a30011adf` ("enforce main-only stop policy", which added the hook-config path audit to the preflight and made the stop hook refuse non-main). Both were written when the rule was "commit directly to main". `check_branch` was never updated when that rule was replaced:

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
- Weight: one function gains one branch-bound lookup through the existing strict parser (`conductor.state.parse_claims_strict`); nothing new loads per session.
- Safety: reads only the checkout's own `COLLAB.md`; no private path, secret, or raw data; nothing new is persisted.
- Verify: commands in the Verify section; the CI readiness smoke runs the real preflight.

## Contract (what `check_branch()` must decide)

| Checkout state | Verdict |
|---|---|
| attached, branch `main` | `[OK]` (unchanged; decided first, the claim lookup is never consulted) |
| attached, branch `B`, and the checkout's `COLLAB.md` has a LIVE claim row whose `branch` cell equals `B` exactly | `[OK] git branch - work-order branch B (claim <chunk>, holder <agent>)` |
| attached, branch `B`, no LIVE row names `B` | `[FAIL] git branch - B; expected main or a work-order branch bound to a live COLLAB claim` |
| attached, branch `B`, `COLLAB.md` absent | the FAIL above, plus `; COLLAB.md not found` |
| attached, branch `B`, `COLLAB.md` present but unreadable or not valid UTF-8 | the FAIL above, plus `; durable claims unreadable` |
| attached, branch `B`, the claims reader cannot be loaded | the FAIL above, plus `; durable claims reader unavailable` |
| attached, branch `B`, the claims table is structurally malformed (a row or header width mismatch anywhere in it) | the FAIL above, plus `; durable claims malformed (line N: expected W cells, got M)`; for a header mismatch only `(line N)`. Never a grant, even when the malformed row names `B` |
| rows name `B` but none is LIVE | the FAIL above, plus ` (N row(s) name this branch but none is a live claim: released, free-text, or no named holder)` |
| detached HEAD, or the current branch cannot be determined | unchanged: CI env truth (`main` or `N/merge`) OK, other CI refs FAIL, local detached FAIL. The claim lookup is never reached and an empty branch string never matches any row. |

LIVE is an allowlist, never a denylist or a substring test. A row is LIVE only if its chunk cell, after the parser's whitespace strip, matches `^[A-Za-z0-9][A-Za-z0-9._-]*$` (a bare task id built from ASCII letters, digits, dot, underscore and hyphen) and its holder cell is not empty and not `unknown`. Every other row is not live, whatever its release spelling (`DONE`, `MERGED`, `claim released at handoff`, `AWAITING REVIEW`, a leading status glyph or emoji) and whether or not its branch still exists.

Why an allowlist: releases are hand edits with many historical spellings and there is no release writer, so a `DONE` substring test would both grant long-merged branches and reject a live id that happens to contain `DONE`. The CLI's claim surface is `claim`, which writes a row, and `claims`, which reads; there is no release writer. The primary writer accepts free-text task ids (`_validate_claim_scalar` in `conductor/bridge.py` rejects only empty, `|`, CR/LF and control characters). Such a row stays a valid durable claim but does not satisfy this check. That is deliberate fail-closed behaviour, and the FAIL detail says so.

Rules that bind the implementation:

1. Claims file: `REPO_ROOT / "COLLAB.md"`, where `REPO_ROOT` is the root `run_git` already uses (derived from the script's own `__file__`). `AWIKI_DURABLE_CLAIMS_FILE`, `AWIKI_CLAIMS_STORE` and every other environment variable are ignored. `scripts/hooks/check_agent_claim.py` is never imported: its durable source is environment-overridable and it loads the derived cache. Parity with the hook holds when both run from the same checkout, not by sharing code.
2. Reader: `conductor.state.parse_claims_strict`, the parser the canonical strict reader uses (no second parser is introduced and the canonical authority does not change), loaded by inserting the script-derived repo root at `sys.path[0]` immediately before the import. A bare `import conductor.state` fails under `python scripts/agent-preflight.py` (the repo root is not on `sys.path`) and would let `PYTHONPATH` select a different package. The import root follows `__file__` at call time, never a patched module name or an environment variable. After the import the loader verifies that the module's `__file__` is `<root>/conductor/state.py`; anything else (a cached or decoy module) is a reader-unavailable FAIL. One small loader seam is exposed so the failure path is testable without uninstalling the package. Tests patch that seam with `raising=False`: on the base the old module has no seam and ignores the patch, so T8, T15 and T23 behave as their class says before the change.
3. The lookup never raises. Absent, unreadable, undecodable and loader failures are verdicts (table above), and so is any unexpected exception inside the lookup. A structurally malformed claims table is a FAIL with `durable claims malformed (line N)`, never a grant. The tolerant parser is not used: it keeps the first cells of a row that has extra cells, so a malformed row naming the branch returned OK (found by the integrator's exact-head review of PR #105, comment 7510419319).
4. No environment variable is added as a way to accept a local branch. The branch cell is compared with `==` only (never a prefix or substring match).
5. Echoed cells: every cell the new verdicts print, including the branch name, goes through one sanitiser: a non-printable character becomes its `<U+XXXX>` escape (no character is removed silently), and anything past 80 characters is cut and marked with `...`. When several LIVE rows name the branch, the verdict is OK and the detail names the first LIVE row in file order followed by ` (+N more)` where N counts the remaining LIVE rows.
6. Checklist: the mobile checklist line becomes "Confirm the checkout is on main or on a work-order branch bound to a live COLLAB claim." T7 asserts the operative substring, not the whole line.
7. A short comment block in the source states the authority table and the LIVE rule, so the next reader does not re-derive it. The two existing comment blocks in `tests/test_agent_preflight.py` that say the CI refs "must satisfy the main-only policy" are refreshed to say "must satisfy the branch contract".

Trust assumptions (what OK does and does not mean):

- OK means a LIVE row (bare task id, named holder) in this checkout's `COLLAB.md` names this branch. It does not mean the work is active, reviewed or published. At the base, all three other live rows name branches already merged into `origin/main`; row hygiene is outside this WO.
- The working-tree file is read, so an uncommitted or hand-typed row counts, exactly as it does for the claim hook. This check is a safety verdict, not the authority; the writer and the reviewed PR diff are.
- The claims region is what the strict parser accepts: the table whose header line starts with `|` and contains `chunk/wo` (case-insensitive), with every row the same width as its header. One malformed row anywhere in that table fails the lookup for every branch, with the line number in the detail. A UTF-8 BOM and CRLF line endings are accepted. The canonical table at the base parses strictly (26 rows at `81e3dfe34602a247ccd0415b897e436f7e44a294`).
- The attached-branch rows also apply to a CI checkout that happens to be attached (push or dispatch events). There a claim-bound branch turns FAIL into OK. That is intended.
- The LIVE test is stricter than the claim hook's, which treats every row as live. The hook is unchanged and remains the enforcement.
- OK on a detached CI HEAD still trusts `GITHUB_ACTIONS` / `GITHUB_REF_NAME`. Pre-existing and unchanged.

Non-goals (each needs its own admitted WO): hardening the CI env trust. `scripts/hooks/check_bash_no_branch.py` (hard PreToolUse, blocks every branch and worktree creation). The surfaces that still state main-only or the solo-wiki policy: `README.md` ("solo wiki ... commit directly to main. No branches, no pull requests"), `Home.md`, `agent-skills/awiki-brain-prompt.md`, `skills/engineering-lifecycle/ship/git-workflow-and-versioning/SKILL.md`, `docs/architecture.md`, `docs/protocols/brain-improvement-gate.md` (step 3 of "Adopting External Instructions" says Core Rule #6 is main-only), `docs/protocols/antigravity-playbook.md`, `docs/runbooks/gap-closure-plan.md`, `docs/runbooks/upstream-refresh.md`, `docs/runbooks/shopee-sale-handoff-checklist.md`, `docs/runbooks/a-wiki-platform-hardening-plan.md`, and the `check_bash_no_branch` row of the hook table in `CLAUDE.md`. `AGENTS.md` and `CLAUDE.md` are not edited here (Iron Law #5).

## Test plan (all in path 2)

Classes: RED = the verdict flips from FAIL on the base to OK (or the text flips), true RED proof. A tightening repair may instead flip OK to FAIL against the previous implementation; T28, T29 and T31 are that kind. MSG = the FAIL verdict is preserved but the new wording or detail is asserted, so it fails on the base by wording only. PIN = green on base and after (pure preservation).

| # | Case | Required result | Class |
|---|---|---|---|
| T1 | attached non-main branch + LIVE bare-id row with that exact `branch` | OK, detail names branch and claim | RED |
| T2 | attached non-main branch, no row | FAIL, new expectation text | MSG |
| T3 | row names the branch but is released with `DONE` | FAIL | MSG |
| T4 | row is bound to another branch | FAIL | MSG |
| T5 | row branch differs only by letter case | FAIL | MSG |
| T6 | `COLLAB.md` present but not valid UTF-8 (bytes, not chmod) | FAIL, detail `durable claims unreadable` | MSG |
| T7 | mobile checklist contains `work-order branch bound to a live COLLAB claim` | present | RED |
| T8 | attached `main`, a LIVE row that also names `main`, and the loader seam forced to raise | still OK with detail `main` (decided first; the lookup is never consulted) | PIN |
| T9 | CI detached, `GITHUB_REF_NAME=main` | OK | PIN |
| T10 | CI detached, `GITHUB_REF_NAME=11/merge` | OK | PIN |
| T11 | CI detached, other ref | FAIL | PIN |
| T12 | local detached HEAD, also with a row whose branch cell is empty | FAIL | PIN |
| T13 | real temporary Git repo, real `git` (no mocked `run_git`): `checkout -b`, LIVE row present | OK | RED |
| T14 | `AWIKI_DURABLE_CLAIMS_FILE` and `AWIKI_CLAIMS_STORE` both point at an existing granting file: rerun T1 and T2 | verdicts and details identical with and without the overrides; T2's case stays FAIL | PIN |
| T15 | loader seam raises | FAIL, detail `durable claims reader unavailable`, no exception | MSG |
| T16 | row released as `MERGED` (with the status glyph) names the branch | FAIL | MSG |
| T17 | glyph-led row without `DONE` (waiting-for-review wording) names the branch | FAIL | MSG |
| T18 | LIVE bare id containing `DONE` as a substring | OK | RED |
| T19 | two LIVE rows name the branch, with a released row placed first | OK, detail names the first LIVE row in file order plus ` (+1 more)`; the released row is not echoed | RED |
| T20 | free-text live row (not a bare id) names the branch | FAIL, detail says no live claim | MSG |
| T21 | `COLLAB.md` absent | FAIL, detail `COLLAB.md not found` | MSG |
| T22 | LIVE row whose branch cell is padded with whitespace and whose holder cell is longer than 80 chars with an embedded `\x07` (a control character that does not end a line; `\x0b`, `\x0c`, `\x1c`-`\x1e`, `\x85` and `\u2028` would split the row) | OK; the echoed holder text is capped at 80 characters and ends with `...`; the bare-id chunk is echoed whole | RED |
| T23 | `PYTHONPATH` points at a directory holding a decoy `conductor/state.py` whose parser returns a granting row; rerun T2 | still FAIL (the checkout's own reader decides) | PIN |
| T24 | rows whose branch cells merely contain this branch (`<branch>-2`, `prefix-<branch>`) | FAIL with no count suffix (exact match only) | MSG |
| T25 | `COLLAB.md` absent while `AWIKI_DURABLE_CLAIMS_FILE` and `AWIKI_CLAIMS_STORE` both point at an existing granting file | FAIL, detail `COLLAB.md not found` | MSG |
| T26 | a decoy `conductor.state` is already cached in `sys.modules` | FAIL, detail `durable claims reader unavailable` | MSG |
| T27 | current branch is the claimed branch plus an invisible `<U+200B>`, while a LIVE row names the plain branch | FAIL, detail `<branch><U+200B>; expected main ...` (shown escaped) | MSG |
| T28 | LIVE row naming the branch carries an extra sixth cell | FAIL, detail `durable claims malformed (line 7: expected 5 cells, got 6)` | RED |
| T29 | a valid LIVE row names the branch, and an unrelated row elsewhere in the table has four cells | FAIL, detail `durable claims malformed (line 8: expected 5 cells, got 4)` | RED |
| T30 | `COLLAB.md` with a UTF-8 BOM and CRLF line endings, LIVE row present | OK | PIN |
| T31 | LIVE row naming the branch has an empty holder, or `unknown` in any letter case | FAIL, detail names the missing holder | RED |
| T32 | a second claims header of another width appears inside the table | FAIL, detail `durable claims malformed (line 8)` with no cell counts | RED |

T24-T26 were added by the R3 review of the implementation and T27 by its second round. T28-T31 were added after the integrator's exact-head review found that the tolerant parser granted OK on a malformed row. A mutation check runs in-memory wrong implementations of the verdict function against the tests: `in` matching is killed by T24, echoing the first row that merely names the branch by T19, an environment fallback when the file is absent by T25, a missing reader-origin check by T26, the tolerant parser by T28 and T29, and an ignored holder cell by T31.

RED proof to record on the base: T1, T7, T13, T18, T19, T22. The MSG tests are expected to fail on the base by wording only; record that honestly rather than counting them as verdict proof.

## Reference pattern

- `tests/test_agent_preflight.py`: module loading and monkeypatch style for `run_git` and `REPO_ROOT`; `test_check_branch_accepts_ci_detached_head_on_main` for the CI cases.
- `tests/test_claim_strict.py`: the `repo` fixture builds a real Git repository with subprocess `git` (`git init -b main`); that is the pattern reused for T13. `tests/test_conductor.py` shows the claim CLI driven against a temporary repository.
- `docs/work-orders/WO-ISSUE-74-CLAIM-STRICT.md`: WO shape and evidence style for a contract change.
- `conductor/state.py::parse_claims`: the only parser to use.

## Steps

Chunk ids in commit subjects map to steps like this: `WP1-A` = A2 + A3 (the row commit is `015214e3f`; the following commit's subject names the cumulative two-file candidate), `WP1-B` = A4, `WP1-C` = A5 including review repair rounds, `WP1-D` = A6, `WP2-B` to `WP2-E` = Phase B steps B2 to B5, `WP2-F` = review repair rounds of the implementation PR, `WP2-G` = its authorized merge and readback, `WP3` = Phase C.

### Phase A - admission (this claim-only PR; no checker mutation)

- A1 Isolated full-history worktree on `fix/preflight-branch-contract` at the base; re-pin by `git ls-remote`.
- A2 One claim row through the primary writer. The derived cache is isolated under the worktree's ignored `.tmp/` (the cache is not authority). Commit the row alone, first.
- A3 This work order. The diff against `main` is exactly two paths and `COLLAB.md` is +1/-0.
- A4 Draft PR with Loop-Evidence. RED-0 is recorded verbatim: on this branch the current checker still reports FAIL. That is the defect under repair, not a waiver.
- A5 Independent exact-head review by a reviewer other than the author. Findings are repaired on this branch and re-reviewed at the new head. CI must be green on the reviewed SHA. Merge only on APPROVE and with the operator's authorization on record.
- A6 Strict readback: fresh fetch; merged `main` SHA and post-main CI run recorded; `python -m conductor claims --task-id WO-AWIKI-PREFLIGHT-BRANCH-CONTRACT --json` returns the holder, the branch, the 6 scope items and generation 1. Pass -> Status READY.

### Phase B - implementation (only after A6 passes)

- B1 Integrate the accepted `main` into this branch (`git merge --ff-only origin/main`).
- B2 RED: create path 2 with T1-T23 (T24-T26 were added by the review) and commit it; record the output, separating RED, MSG and PIN classes.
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
- No weakening: do not accept local detached HEAD, other CI refs, or unclaimed branches; do not add env-var acceptance; do not read the claims file through any environment-selected path; do not import the claim hook.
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
- [2026-12-07] GLM (Kilo): A5 round 1 at head `0db0e72c4c5cfd88f44fda2eb7c4aa6d09d54521`. The operator designated a fresh-context Kilo reviewer as the R3 review and authorized the merge on APPROVE with green CI on the same SHA. Two independent reviewers ran. Standards/spec: APPROVE, P3 only. Security: CHANGES_REQUIRED, 2 x P2 and 5 x P3. Both confirmed the two-file diff, the single appended row, the strict reader result and RED-0. Every finding was in this work order's Phase B contract, none in the COLLAB row, and all are repaired in this commit: LIVE is now a bare-id allowlist instead of a `DONE` substring test (P2); the claims file is resolved only from the script-derived root, environment overrides are ignored and the hook module is never imported (P2); the loader mechanism, empty-branch-cell rule, unreadable-file verdicts, trust assumptions, detail sanitising, multi-row precedence, chunk map and the wider path-3 clause are specified (P3); the test plan is T1-T22 with RED/MSG/PIN classes (P3); the non-goal list names the other main-only surfaces (P3). `COLLAB.md` is unchanged in this commit. Next: re-review at the new head, CI on the same SHA, then the authorized merge and A6.
- [2026-12-07] GLM (Kilo): A5 round 2 at head `84aef5b5c0f636f8fa554b1a1f92064c59f80fc5`. Standards/spec reviewer: CHANGES_REQUIRED, 1 x P2 and 3 x P3; all six of its round-1 P3 findings are resolved or partly resolved. Security reviewer: not run in this round, provider rate limit; its round-2 pass is still required before the merge. Findings and repairs in this commit (work order only; `COLLAB.md` untouched): T22 contradicted the LIVE allowlist by putting a control character in the chunk cell, so the payload moved to the holder cell and the control character is pinned to one that does not end a line (P2); the loader seam is patched with `raising=False` so T8, T15 and T23 keep their class on the base (P3); the acceptance bullet is scoped to claims resolution, the CI env trust for detached HEADs is named as unchanged, and T23 pins the `PYTHONPATH` shadow case (P3); T8 now also pins that `main` is decided before any lookup (P3). Plan is T1-T23. Next: round-3 re-review by both reviewers at the new head.
- [2026-12-08] GLM (Kilo): A5 round 3 and A6 done. Correction to the round-1 entry above: the security review reported 2 x P2 and 6 x P3 (not 5), and it verified the row structurally and RED-0 by code reading; RED-0 and the strict reader result were reproduced by execution only by the standards reviewer. Round 2 (standards reviewer only; the security pass was blocked by a provider rate limit): CHANGES_REQUIRED, 1 x P2 and 3 x P3, repaired in `4b8eef2735484eac2d0569833c94c40536321c38`. Round 3 at that head: both reviewers APPROVE (security 2 x P3 advisory, standards 1 x P3 advisory). Advisory items that bind Phase B: T23 must prepend the decoy directory to `sys.path` and evict cached `conductor` modules so the pin cannot pass vacuously; T14 is an invariance test (verdict and detail identical with and without the environment overrides). CI at that head: Core verification PASS (run 47873247511), py38-smoke PASS, loop-contract PASS (run 47873247309). PR #104 was marked ready and merged with the operator's authorization: merge commit `81e3dfe34602a247ccd0415b897e436f7e44a294` on canonical `main`, parents `80f3ad2fe7d526593fa940f19b8f828d2da143a1` and the reviewed head. A6 readback on fetched canonical `main`: this branch fast-forwarded to `81e3dfe34`; the strict reader returns generation 1, holder `GLM (Kilo)`, 6 scope items and branch head `4b8eef2735484eac2d0569833c94c40536321c38`; the CLI reader agrees; strict parse 26 rows; removing the claim row reproduces the previous base COLLAB bytes exactly. Post-main Core CI on the merge commit: run 47874854100 success. Status READY. Lesson for Phase B: the tracked `post-merge` hook re-links the operator's global skill symlinks into whichever checkout runs `git merge`. The fast-forward fired it; the links were restored from the primary checkout in the same session. From now on `main` is integrated in this temporary worktree with the hook disabled for that one command, and every commit still goes through the tracked pre-commit gate.
- [2026-12-08] GLM (Kilo): Phase B implemented on this branch. B1: branch fast-forwarded to accepted `main`. B2 RED `1b9036b02`: `python -m pytest tests/test_agent_preflight_branch_contract.py -q` on the unchanged checker = 16 failed, 7 passed. RED class (verdict flips): T1, T7, T13, T18, T19, T22. MSG class (wording only): T2-T6, T15-T17, T20, T21. PIN class: T8-T12, T14, T23. B3 GREEN `4ca33bfe9`: the same file 23 passed; with `tests/test_agent_preflight.py` and `tests/test_verify_awiki_ready.py` = 43 passed. Rule 7: the two comment blocks in `tests/test_agent_preflight.py` are refreshed. B4 ADR 0014 `b63ab5159`. B5 local verification: focused suites (contract, preflight, readiness, conductor, claim_strict, agent_claims, agent_claims_hook, check_agent_claim_hook, hook_engine) = 358 passed. Full suite = 4052 passed, 23 skipped, 2 failed for reasons outside this change: `tests/test_ingest_source.py::TestBinaryRefusal::test_r85_cli_dry_run_refuses_binary_without_markitdown` (MarkItDown is installed on this machine, so the dry run succeeds) and `tests/test_lean_session_start.py::TestRunSteps::test_lean_mode_announces_itself_once` (two stale fixture entries in the shared derived claims cache; the same file passes 15/15 with that cache isolated). `python scripts/check-privacy.py` PASS. Security scan: 6458 tracked files, 51 baselined, 0 new. Hook registry OK. Skill surfaces: no drift. Wiki health: 0 hard errors. Stale-spec gate OK with the ADR. `git diff --check` clean. B6 live evidence: `python scripts/agent-preflight.py --skip-remote` on this claim-bound branch prints `[OK] git branch - work-order branch fix/preflight-branch-contract (claim WO-AWIKI-PREFLIGHT-BRANCH-CONTRACT, holder GLM (Kilo))` and no FAIL line. Observation for the roadmap, outside this scope: tests that mirror durable claims write into the canonical repo-root `.tmp/agent-claims.json` when run from a linked worktree, and an interrupted run leaves fixture entries there until the lease expires. Next: the implementation PR, independent exact-head review, CI on the same SHA, authorized merge, post-main readback, then Phase C.
- [2026-12-08] GLM (Kilo): implementation PR #105 opened at head `b69c7921cd66c798047b5359967b0a757673bcb7`; CI green there (Core verification, py38-smoke, loop-contract). R3 round 1 on that head. Security (fresh context): APPROVE, 5 x P3 advisory. Standards: not run, provider rate limit; still required. Advisory findings and what this commit does with each: (1) raise paths outside the try blocks, not reachable with the in-repo parser -> the whole lookup is now inside the try blocks and non-string cells are ignored, so "never raises" holds for any parser; (2) reader origin not checked after the import -> the loader now verifies the module's `__file__` is `<root>/conductor/state.py` and treats anything else as reader-unavailable, pinned by new T26; (3) three stale LIVE rows grant OK on already-merged branches and LIVE reads only the chunk cell -> disclosed here and in ADR 0014, row hygiene stays a roadmap item, the code comment now says "released in its chunk cell"; (4) the branch name was echoed raw -> pre-existing behaviour, now passed through the same sanitiser wherever the new verdicts print it; (5) test gaps -> T24 (substring branch cells), T25 (absent file plus existing granting overrides) and T26 added, T19 now places a released row first, T14 points both overrides at an existing file. Mutation check with in-memory wrong implementations: `in` matching killed by T24, first-naming-row echo by T19, environment fallback by T25, missing origin check by T26; the real implementation passes all 26 (T7 skipped in the check's runner, passes under pytest). Contract tests plus the existing preflight and readiness tests = 46 passed. Accepted residual: an import-time bare `import conductor.state` under a real `PYTHONPATH` decoy is only observable in a fresh interpreter, which no in-process test starts; `scripts/verify-awiki-ready.py` runs the preflight as a subprocess, where such a variant would fail at startup. Final verification on the hardened tree: focused suites 361 passed; full suite 4055 passed, 23 skipped, 2 failed (the same two environment-only tests as above); `python scripts/agent-preflight.py --skip-remote` OK on this claim-bound branch; `python scripts/check-privacy.py` PASS; security scan 6459 tracked files, 51 baselined, 0 new; stale-spec gate OK; `git diff --check` clean. Next: commit WP2-F, push, CI on the same SHA, re-review by both reviewers, then route merge acceptance to the integrator (no self-merge).
- [2026-12-08] GLM (Kilo): WP2-F committed as `2c26db6f429bd2b6588995c582eccb0fcf11a7c8` and pushed. CI at that head: loop-contract PASS (run 47988951596), py38-smoke PASS, Core verification PASS (run 47988951625, 5m41s). Baseline comparison of the two local full-suite failures, run on a temporary detached checkout of unmodified `main` `81e3dfe34602a247ccd0415b897e436f7e44a294`: `test_r85_cli_dry_run_refuses_binary_without_markitdown` fails identically there (MarkItDown is installed on this machine); `test_lean_mode_announces_itself_once` passes with an empty derived claims cache and fails identically (same message, 4 newlines) when `agent_claims` was imported earlier in the process and the cache holds live entries. Neither failure comes from this change. R3 round 2 at that head: security APPROVE (3 x P3 advisory; round-1 items 1, 2 and 4 resolved, 3 and 5 partly, as disclosed); standards CHANGES_REQUIRED (1 x P2: PR body stale for the new head; 2 x P3). Repairs in this commit: the sanitiser shows a non-printable character as its `<U+XXXX>` escape instead of dropping it and marks a cut with `...`, so a look-alike branch no longer prints like the claimed one (new T27); the reader-origin check compares the exact file `<root>/conductor/state.py`; T14 points the store override at a valid granting JSON file; the claim-surface wording is corrected here and in ADR 0014; the PR body is updated separately (no commit). Contract tests 27 passed; with the existing preflight and readiness tests 47 passed. Next: CI on the new head, round-3 re-review by both reviewers, then MERGE_READY routing to the integrator.
- [2026-12-08] GLM (Kilo): integrator exact-head review of PR #105 at `2df8a867f0620c8c639e7f64357d5cda849f7537` (PR comment 7510419319): CHANGES_REQUIRED. P2: the tolerant parser keeps the first cells of a row with extra cells, so a malformed row naming the branch returned OK, contradicting rule 3 as it was then written. The review asked for the smallest safe step: reconcile this contract to reject structurally malformed claim tables with the existing strict parser, test the malformed row as RED, then independent review, CI, and return. Bounded amendment made in this commit at that request, inside the admitted paths, with no second parser and no change to the canonical authority, the claim hook or the writer: rule 2 now selects `conductor.state.parse_claims_strict`; rule 3 makes a malformed table a FAIL that names the line; LIVE also requires a named holder (the review noted a blank holder as a secondary limitation). RED proof against the previous implementation `2df8a867f`: T28, T29 and T31 (three holder variants) fail with `OK` where FAIL is required; T30 passes there and stays a PIN. GREEN at this commit: contract tests 33 passed; with the existing preflight and readiness tests 53 passed. The mutation check now has six wrong implementations, each killed by its test. The three advisory items from the Kilo reviews are closed in the same commit: the false claim-surface parenthetical is removed, the sanitiser sentence says that no character is removed silently, and T25 points the store override at a valid granting JSON file. The canonical table parses strictly (26 rows), so the live verdict on this branch is unchanged. The V3.3 candidate was received on this machine and hash-verified (`c1dd5050da2e91fb04fef4a83c8c31229743b458a170dd5818302702b89932ec`); it is reserved for the #102 A1 admission. Next: focused suites and gates, CI on the new head, independent exact-head review by both reviewers, then back to the integrator.
- [2026-12-08] GLM (Kilo): round 4 at `ccd4242f4f928e728f3c437fbe77c1ccd1b21961`. Security: APPROVE; the integrator's P2 reproduced as CLOSED (previous head OK on the extra-cell row, this head FAIL naming the line; handing the tolerant parser back to the verdict logic returns OK, so the parser switch is what closes it). Standards: CHANGES_REQUIRED with 1 x P2 (PR body stale for the new head) and 4 x P3. This commit closes the documentation items: the Brain Gate line and ADR references now match the strict parser and the T1-T32 plan, the Lane-files row states that reviewer-mandated contract amendments are allowed in this file, the class definition covers tightening repairs that flip OK to FAIL, and the malformed detail now carries the parser's cell counts (digits only) with T32 pinning the header-mismatch form. The PR body is rewritten separately. Contract tests 34 passed; with the existing preflight and readiness tests 54 passed. Roadmap observations from the review, outside this scope: `conductor/state.py` splits rows on Unicode line separators such as U+2028, so a cell ending in one can cut a row in both parsers (pre-existing, shared with the canonical strict reader); the holder rule is a two-spelling denylist, not an allowlist. Next: CI on the new head, round-5 confirmation by both reviewers, then MERGE_READY back to the integrator.
- [2026-12-08] GLM (Kilo): round 5 at `bd43033fa4dbbd291519f5a562c15e0a1445099a`: both Kilo reviewers APPROVE; CI green there (Core verification run 48021785040, loop-contract run 48021785036). The integrator's independent exact-head re-review returned APPROVE for that SHA (PR comment at 12:52Z; the P2 closed independently with 5 of 5 probes through the real checker and strict parser). WP2-G readback: PR #105 merged into canonical `main` as `da5f6a421bfa30b2a20aff20e65acab64aa3247e` (parents `81e3dfe34602a247ccd0415b897e436f7e44a294` and the reviewed head); post-main Core CI run 48092145440 success on that exact SHA; this branch fast-forwarded to it with the `post-merge` hook disabled for that one command, so no global skill link moved. Strict and CLI readers on merged `main`: generation 1, holder `GLM (Kilo)`, 6 scope items, branch head `bd43033fa4dbbd291519f5a562c15e0a1445099a`; strict rows 26; `COLLAB.md` on `main` unchanged since the admission. Live preflight on this clean claim-bound branch prints `[OK] git branch - work-order branch fix/preflight-branch-contract (claim WO-AWIKI-PREFLIGHT-BRANCH-CONTRACT, holder GLM (Kilo))`. This commit closes the two advisory items parked for WP2-G: ADR 0014's References line cites T1-T32, and the Reference-pattern section names the fixture that really builds a Git repository. Next: Phase C releases this claim's row in its own commit, then the #102 A0 claim-only PR starts on the new `main`.
- [2026-12-08] GLM (Kilo): Phase C. This claim's own row is released in this commit: a DONE marker with both merge commits is written into the chunk cell; the holder, date, scope and branch cells are unchanged, and no other row is touched. From this commit on, the preflight on `fix/preflight-branch-contract` reports FAIL on the branch check by design, because a released row is not LIVE. The follow-up PR that carries the WP2-G readback and this release goes through independent exact-head review and CI and is routed to the integrator; no self-merge. Status DONE.

Push note: the Delegation Gate (`scripts/hooks/check_delegation_gate.py`) only allows `git push` when the latest commit is a `session(...)`, `chunk(...)` or `step(...)` checkpoint. This branch therefore pushes as `chunk(...)` per-sub-step checkpoints (see `docs/protocols/cross-agent-plan-handoff.md`). The private, gitignored session files are never staged to make a push pass.
