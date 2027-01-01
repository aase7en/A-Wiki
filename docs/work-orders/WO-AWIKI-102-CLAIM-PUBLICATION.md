# WO-AWIKI-102-CLAIM-PUBLICATION

## Current residual checkpoint — PAUSED, not merged

Status: PAUSED — unfinished residual implementation. Do not treat as DONE, abandoned history, or READY for source edits.
Owner: unassigned for the residual scope. If this administrative release is accepted, remove only the remaining 11-path Kilo reservation; do not assign it to any other writer by this change.
Recording date: 2026-12-21 Asia/Bangkok.
Canonical review base: `8254e18eca9a3f05f984d4086df3c4a321a48af0`.
Implementation checkpoint: [Draft PR #108](https://github.com/aase7en/A-Wiki/pull/108), branch `fix/claim-publication-102`, head `2e6c8f104542544af0bc4cbb5b1945bf04416082`; 32 branch-only commits at this check. Preserve branch, PR, commits, local recovery, and review evidence intact. Save no local recovery material to GitHub.
Separate accepted scope: #121 records `WO-AWIKI-102-CLOSED-HISTORY` under Codex for `conductor/gate.py` and `tests/test_entry_gate_strict.py` only. That row and work order are unchanged and this does not admit any source writer.
Next safe action: divide unfinished residual work into independently reviewable slices; approve one writer and exact branch and paths before admitting each slice. Reconcile #108/#109 and prior work rather than duplicating it. Keep normal gate, exact-head evidence and protected publication. No blanket handoff or automatic release of another claim.

## R24-D1 governing-root boundary contract — owner-approved draft, not source admission (2027-01-02 ICT)

**Status remains PAUSED / source NOT ADMITTED.** The operator approved preparing this one-document Draft Boundary Contract only. This is a proposed R3 contract for integrator and independent technical review, not an accepted implementation rule, claim transfer, permission expansion, merge approval, or change to current runtime behavior. The residual is unassigned. Preserve `WO-AWIKI-102-CLOSED-HISTORY` and its two Codex-owned paths (`conductor/gate.py`, `tests/test_entry_gate_strict.py`); neither is reserved or editable by this proposal. No source, test, COLLAB, AGENTS, shared continuity, AWC, SRM, configuration, credential or native process change. Keep PR #108 and its branch/head untouched; reconcile #109/#116 and any later overlapping documentation proposal before integration.

### Verified decision and gap

The [owner disposition on PR #108](https://github.com/aase7en/A-Wiki/pull/108#issuecomment-7664330256) requires that an applicable accepted outer claim cannot be bypassed by selecting a nested checkout as the reported cwd. [R24-D1 recovery](https://github.com/aase7en/A-Wiki/pull/108#issuecomment-7687214997) remains BLOCKED / NOT MERGE_READY: the admitted boundary interface is missing; unbounded ancestor discovery is not an acceptable substitute.

At public #108 head `2e6c8f104542544af0bc4cbb5b1945bf04416082`, [the nested test](https://github.com/aase7en/A-Wiki/blob/2e6c8f104542544af0bc4cbb5b1945bf04416082/tests/test_check_agent_claim_strict.py#L1310-L1338) asserts outer-cwd collision exit 2 but nested-cwd exit 0 for the same outer-claimed path. This is static frozen-source evidence of the unresolved contract, not a new native reproduction. At public A-Wiki main `c454f8122a406da44a767604643b32c9cfbed275`, [the strict claim reader](https://github.com/aase7en/A-Wiki/blob/c454f8122a406da44a767604643b32c9cfbed275/conductor/state.py#L267-L315) reads one repository root/task and returns one canonical claim snapshot with CONSUMER_VERIFY_REQUIRED. At public A-Wiki-Conductor main `78bfd92a8cb7ab54bc5937d03091451c6ad4d84b`, [the consumer](https://github.com/aase7en/A-Wiki-Conductor/blob/78bfd92a8cb7ab54bc5937d03091451c6ad4d84b/src/a_conductor/awiki_claim_reader.py#L128-L213) verifies one exact worktree, branch, head and claim binding; neither pinned interface establishes a complete governing-root set. No accepted producer of such a set has been proven. The [#551 D1–D4 disposition](https://github.com/aase7en/A-Wiki-Conductor/issues/551#issuecomment-7564863207) is the existing publication/consumer boundary: accepted protected line canonical, feature/local rows proposals only, strict readback is evidence rather than effect authority.

### Proposed minimal contract (to be accepted or revised by the integrator)

- **Trusted producer and bounded set:** reuse the existing operator/integrator-approved task admission and canonical COLLAB.md + Git publication/readback, not an agent-supplied cwd, CLI argument, generated prompt, environment hint or a filesystem walk as authority. An explicitly admitted binding should declare the finite, complete set of governing repository/worktree roots for the exact task and edit domain. The producer must be authority-bound and positively establish that set's completeness for this admission; an absent entry, an empty result, or a discovered nearest Git root does not prove no outer claim. Use a documented finite maximum, reject missing/malformed/duplicate/conflicting/excess entries rather than silently truncate, and do not fall back to discovery. Exact producer/interface/version and bound are unresolved design choices for integrator acceptance, not invented runtime contracts.
- **Binding and independent verification:** each governing root needs canonical repository identity, exact worktree identity/root, accepted protected remote ref and fresh full head SHA, and scope/claim evidence normalized relative to that root. Bind the complete set to the exact task, actor, admitted execution branch/head and claim ID/generation; where required by canonical readback, bind row digest as evidence. Verify independently against current accepted Git truth before using it; preserve existing strict history, branch, owner, scope and fail-closed checks. An unmerged feature row, local cache, claimed absence, arbitrary parent directory, symlink spelling, local-only main, or stale snapshot cannot supply authority. Do not infer effect-time permission from successful verification.
- **Applicability and containment:** evaluate the intended edit's lexical spelling and resolved landing(s), including symlink/reparse, dot segments, case and Unicode according to the accepted path semantics, relative to every explicitly admitted governing root that contains or governs either identity. Verify containment and exact repository/worktree identity without accepting a lexical path outside scope or a nested cwd as a boundary change. The same applicable outer claim must produce the same collision/refusal from outer, nested and deeper nested cwd; applicable foreign claims deny, including where another admitted root has no local claim. For disjoint, explicitly admitted managed edits and explicitly admitted unmanaged domains, preserve legitimate behavior; unmanaged admission must itself positively establish the domain and lack of applicable managed authority, not be inferred from absence or an unchecked ancestor. No traversal or arbitrary scanning of all ancestors to home, new registry, claim store, override switch, global permission, duplicate routing or changed publication protocol.
- **Fail closed and limits:** missing, partial, malformed, stale, unverifiable or conflicting root-set evidence; mismatching repo/ref/head/owner/scope/generation; ambiguous containment/path identity; unreadable claim authority; or uncertainty about the complete governing set yield a typed denial without raw path, secret or exception payload. Do not silently grant, downgrade to nearest-root truth, retry blind, or relax existing guard/claim policy. The exact typed outcome belongs to the reviewed interface design, not a new enum declared by this draft. The snapshot/check is not a mutation, revocation or effect fence; #551 C1b and accepted upstream atomic authorization remain distinct, HOLD where missing. No live/provider dispatch or automatic claim publication follows from this document.

### Proposed acceptance matrix and handoff (separate scope required)

| Synthetic fixture | Required outcome |
| --- | --- |
| Applicable outer foreign scope; same file requested from A, nested B and deeper C | Same typed collision/refusal for all, including B/C with no local row |
| Lexical/symlink/reparse and resolved aliases, dot segments, case/NFC variants within an admitted root | All applicable governing claims evaluated; no alternate-spelling bypass |
| Independently admitted disjoint edit and explicitly admitted unmanaged domain | Valid old behavior retained, with positive admission evidence rather than absence-as-authority |
| Missing/incomplete/excess/duplicate/conflicting governing set; untrusted producer/cwd; invalid containment | Typed fail-closed denial; no broad scanning or fallback |
| Wrong/stale/changed accepted ref/head, repository, claim/owner/generation/scope; unreadable or malformed authority | Typed refusal, no raw sensitive evidence; no local cache promotion |
| Existing accepted single-worktree protections and prior pinned regressions | Unchanged; preserve #108 proof and all independent review pins; no effect-fence claim |

Future admitted work: resolve exact producer/verifier interface and responsible owners across existing A-Wiki #102 and AWC #551 first. Choose the smallest independently reviewable disjoint source/test slice; explicitly exclude the Codex CLOSED-HISTORY paths. Reconcile prior frozen branch/local candidate and #109/#116 rather than reimplement. Then approved sole writer, exact isolated worktree/branch/HEAD, clean-state and complete canonical claim evidence on the accepted protected line, with scope/authorization reviewed before mutation. Actual RED-first synthetic nested-claim and negative controls on the frozen source, GREEN only for the admitted repair, relevant regression tests/native Windows and macOS path parity where genuinely available (otherwise NOT_RUN), independent exact-SHA R3 review, hosted CI and explicit integrator acceptance/merge/post-main verification. No generic review loops or new authority. Stop if required interface or canonical claim remains unestablished; preserve PAUSED and all prior evidence. The present draft is documentation only.


## Earlier publication and implementation record (unchanged)

Status: PROPOSED / A0 claim-only PR. No source grant until accepted canonical main readback.
Owner: GLM (Kilo). The unpublished claim was handed from chatgpt-a-conductor-integrator to the executor by operator decision D1 (2026-12-07) before first publication; the Windows staged copy stays untouched as the pre-handoff reference.
Branch: fix/claim-publication-102
Base: da5f6a421bfa30b2a20aff20e65acab64aa3247e (re-pinned; the candidate was prepared on 80f3ad2fe7d526593fa940f19b8f828d2da143a1 and reconciled against it)
Authority: A-Wiki COLLAB.md + Git; existing #102 / AWC #790. Preserve all unrelated claims.

## Context and scope

PR #103 published the prior Rabies row (merged as `bb747b81`, post-main Core CI 47751769639 success); PRs #104 and #105 then landed the preflight work-order branch contract on `main`, so a claim-bound work-order branch now passes the preflight. The previous unpublished-row blocker is superseded, not an owner ACK or release. The three other live source scopes are disjoint from the 13 paths below. See #102 comments 7473914346 and 7475599906. Retain historical #58/PR101 and V3.3 candidate; do not reopen or duplicate them. Prior Mac Kilo A0 draft SHA256 30a28126346d5d7adcc1e6da02ac0c5b13dd7bb01627c4423135befe6a340762, integrator corrections below.

A0 scope: new WO and one prospective own COLLAB row only, generated by primary writer. A1 prospective scope, subject to exact accepted claim:
1. `conductor/bridge.py`
2. `conductor/state.py`
3. `conductor/gate.py`
4. `scripts/lib/agent_claims.py`
5. `scripts/hooks/check_agent_claim.py`
6. `tests/test_conductor.py`
7. `tests/test_claim_strict.py`
8. `tests/test_agent_claims_hook.py`
9. `tests/test_agent_claims.py`
10. `tests/test_check_agent_claim_strict.py` (new)
11. `tests/test_entry_gate_strict.py` (new)
12. `docs/work-orders/WO-AWIKI-102-CLAIM-PUBLICATION.md`
13. `COLLAB.md`

## Phase A0 — protected claim publication

- Recover exact current main, full history, owner, current live claims, branch/worktree and related PRs. No overlapping live source or publication effects; no duplicate branch or task. No quiescence inferred merely from an idle process or TTL.
- Use primary writer `python -m conductor claim` in isolated full-history worktree on exact branch, with derived cache isolated for this proposal. Treat successful local row as a proposal, not grant.
- Verify exactly one added row, every original byte/row preserved, exact task/owner/branch/scope and exactly two tracked paths. Publish only through normal reviewed claim/WO PR; no direct main push, force, or override.
- Independent R3 exact-head review and required CI before accepted expected-head merge. Verify post-main CI, strict canonical reader identity/generation/branch/scope on newly accepted main. Reconcile a moved base, never overwrite another publisher. No A1 source mutation before that readback and accepted scoped admission.

## Phase A1 — RED/GREEN and effect contract

Only after A0 acceptance, pin new accepted main (not old A0 base), reconcile exact claim and actual branch/HEAD/effects. Recover V3.3 SHA256 c1dd5050da2e91fb04fef4a83c8c31229743b458a170dd5818302702b89932ec, revalidate applicability and current-base focused tests; historical 53 passes not current evidence. No new task/claim store; local TTL derived only. AWC WorkerLease is distinct. Use admitted GLM5.4 MAX execution-first policy #792; preserve other provider gates.

RED then GREEN for overlapping/disjoint worktrees and clones (overlap never grants both active claims); stale publication and stale edit-hook rejection; malformed/ambiguous history; lost ACK/conflict recovery without blind replay; branch/owner/scope/generation mismatch; Windows alias/reparse/case and Mac parity; release/reacquire; crash after publish before cache; revoke/effect ordering with #551/#709. A point-in-time read or successful Git push is not an atomic effect fence. Existing source paths only, tests first, no external/production effects until applicable gate. Verify targeted and related suites, adversarial E2E where required, exact-head independent R3 and hosted CI. A1 separate protected PR, post-main verification and canonical own-claim closeout. No self-acceptance.

## Checkpoint

2026-12-07: actual Kilo GLM5.4 MAX generated six-phase A0 draft; integrator retained exact scope and invariants, removed contradictory old-base and overlapping-grant conditions, consolidated A0 into one two-file proposal. No live source mutation. Publication/review/CI/strict readback remain pending. Update this checkpoint with real evidence before advancement.

2026-12-08: Kilo GLM-5.4 MAX recovered the exact Windows-staged WO bytes on this machine (SHA256 9258a75b1415686ad1984a726a0376934ac869c59a458ad55a8e58b6905e3f63) and applied only the D1 owner hand-off, two heading repairs (U+2014 restored where the staged copy carried U+003F), the re-pinned base line and this checkpoint line. The COLLAB row is regenerated by the primary writer with holder GLM (Kilo). No source mutation. Review, CI and strict readback remain pending. Update this checkpoint with real evidence before advancement.

2026-12-08: A0 published as a claim-only PR on `fix/claim-publication-102` at the re-pinned base. The primary writer returned claimed true, generation 1, 13 scope items, RECONCILED in an isolated derived cache (not authority). The row commit holds the one added COLLAB line alone; this work order follows in the next commit. Verification before publication: exactly one added row with every original line preserved byte for byte, strict parser 26 to 27 rows, preflight OK on this claim-bound branch. Independent exact-head review, CI and the strict canonical readback remain pending; no A1 source mutation before that readback.
