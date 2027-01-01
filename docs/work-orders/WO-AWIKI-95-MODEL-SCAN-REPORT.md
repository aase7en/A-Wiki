# WO-AWIKI-95-MODEL-SCAN-REPORT: Correct model scan report execution counts

Status: implementation verified locally — Draft PR, CI and independent review pending
Lane/files: scripts/agents/agent_model_scan.py; tests/test_agent_model_scan.py; this WO; COLLAB.md exact own claim row only
Branch: fix/issue-95-agent-model-scan-report
Model tier: deterministic-executor for narrow regression, independent review before merge

## Goal + Acceptance criteria
- Issue #95 reports a dry-run with "Applied: 2" despite no automatic changes.
- Separate eligible/would-apply decisions from successful writes; missing/unchanged targets count neither as writes nor write logs.
- Preserve decision.action and same-cost/tier-up rules; retain no-op behavior.
- Focused pytest on exact source/test must pass; CI and independent review before merge.

## Reference pattern
- Existing scanner and focused test fixtures at main c454f8122a406da44a767604643b32c9cfbed275.
- Keep the established decision model; add explicit execution_status only for reporting.

## Steps
1. Check canonical issue, active owner scopes, existing open PRs and origin refs. Publish only this claim and WO on the named branch before touching source.
2. Reproduce exact draft regression on synthetic paths (no live scout or config).
3. Apply the validated two-file patch; run focused pytest, privacy, preflight, diff check and inspect exact changes.
4. Push the scoped source/test commit and checkpoint, open Draft PR. Independent exact-head review and hosted CI are separate requirements. No self-merge.

## Forbidden
- No actual model/provider swap, workflow dispatch, credentials, external data, private paths, real model calls or production.
- No unrelated file, foreign claim, main push, merge or deployment.

## Verify commands
- python -m pytest -q tests/test_agent_model_scan.py
- python scripts/check-privacy.py --json
- python scripts/agent-preflight.py
- git diff --check

## Checkpoint log (append-only)
- 2027-01-01 Sunboi: owner authorized publishing clean work. Base c454f812 verified; all open PR file sets and active claims checked, no source/test overlap. Isolated exact public-only draft test via pytest 9.2.0/Python 3.12: RED 6 failed/14 passed (baseline source + candidate tests); GREEN 20 passed (candidate source + candidate tests). No actual scanner/provider/config run. Conductor gate GO, claim generation 1 locally acquired; publish claim and verify remote before source.
- 2027-01-01 Sunboi: remote claim published and read back at 561abf6159e3d282ec8018bdc5ae22f6e7f44bda (generation 1). Applied exact previously assessed two-file candidate; actual focused pytest 20/20 on named branch; privacy 0 findings; preflight exit 0 (optional empty private drive and expected isolated-worktree/handoff warnings); git diff --check clean. No real scanner execution. Candidate source SHA256 92a389b856cf26c93c171324398dde9efe4d60ff805c6cbe9ae0d50e65d68f91; test SHA256 597a84eff400bfefca0bca3706919f88bc07a7f1213af67153a3a04a4c50b069. Next independent exact-head reviewer and hosted CI; retain claim until review/merge disposition.
