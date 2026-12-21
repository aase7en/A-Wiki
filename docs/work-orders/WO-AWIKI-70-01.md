# WO-AWIKI-70-01 — reject duplicate handoff chunk IDs (#70)

Status: READY for standard entry admission only — source admission not yet verified.
Owner: codex (the sole implementation writer after successful admission; reviewer must be independent).
Implementation branch: codex/issue-70-check-handoff.
Checkpoint HEAD: `2f65a4780520516445ee37aef49e6ec121a427a5` (canonical claim merge #123 and verified execution branch tip at this check).
Original proposal baseline: `4991d6c5db5443b21e1471548869834e3291781f`.
Tests and evidence: post-main Core verification and py38-smoke succeeded at the checkpoint. The independent disposable Windows checker test below remains the implementation evidence, not an entry/admission result.
Blocker: standard entry, branch and existing canonical claim/identity reconciliation are still required. Do not start source edits on an ambiguous or NO-GO result.
Next safe action: once this checkpoint is reviewed and accepted, verify exact current main and branch, reconcile the existing claim without adding a duplicate row, and run the normal preflight and documented entry checks. If admitted, route only the two listed files to Codex on the bound branch; open a review PR, not a merge.

## Scope

- `scripts/check-handoff.py`
- `tests/test_check_handoff.py`

No other source or test paths. Do not amend #102, #121, or Registry #76. This is an isolated fix to handoff metadata validation, not a change to the claim model, admission guards, or broader governance.

## Evidence

Candidate patch SHA-256: `cdf6acad64fdd1e95099e70751c13bab9f6c61593bd7338bd510ef1fe5f6f01d`.
Independent Windows disposable test: original checker 2 failed / 6 passed; candidate 8 passed. Verified no changes to shared checkout from that test. GitHub comparison from the tested base to the current baseline changes only administrative documents and COLLAB, not the target files. Revalidate exact blobs and patch digest before applying.

## Readiness and rollback

Before source edits: confirm the proposed branch and approval of this claim on canonical main, independent exact-head review, required CI, and normal entry admission. One writer and separate reviewer. Implementation PR only after these conditions. If identity or Git head moved, scope overlaps, a check fails, or evidence cannot be verified, stop without writing. If an accepted implementation needs rollback, use a reviewed revert of that change and reverify the handoff check. Do not activate another workflow or push implementation under this proposal.
