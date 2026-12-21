# WO-AWIKI-70-01 — reject duplicate handoff chunk IDs (#70)

Status: BLOCKED — proposed claim only. No source admission.
Proposed owner: codex.
Proposed implementation branch: codex/issue-70-check-handoff.
Canonical baseline: 4991d6c5db5443b21e1471548869834e3291781f.

## Scope

- `scripts/check-handoff.py`
- `tests/test_check_handoff.py`

No other source or test paths. Do not amend #102, #121, or Registry #76. This is an isolated fix to handoff metadata validation, not a change to the claim model, admission guards, or broader governance.

## Evidence

Candidate patch SHA-256: `cdf6acad64fdd1e95099e70751c13bab9f6c61593bd7338bd510ef1fe5f6f01d`.
Independent Windows disposable test: original checker 2 failed / 6 passed; candidate 8 passed. Verified no changes to shared checkout from that test. GitHub comparison from the tested base to the current baseline changes only administrative documents and COLLAB, not the target files. Revalidate exact blobs and patch digest before applying.

## Readiness and rollback

Before source edits: confirm the proposed branch and approval of this claim on canonical main, independent exact-head review, required CI, and normal entry admission. One writer and separate reviewer. Implementation PR only after these conditions. If identity or Git head moved, scope overlaps, a check fails, or evidence cannot be verified, stop without writing. If an accepted implementation needs rollback, use a reviewed revert of that change and reverify the handoff check. Do not activate another workflow or push implementation under this proposal.
