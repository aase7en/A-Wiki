# WO-AWIKI-RABIES-SOURCE-20261204

Status: VALIDATED; PR review and merge pending.
Branch: docs/rabies-source-authority-20261204
Owner: ChatGPT
Scope: skills/awiki/a-rabies-report/SKILL.md, this work order, own COLLAB claim row.

## Acceptance
- HIS actual administration; complementary historical HIS and episode-linked screening prior history.
- Hybrid screening and optional interview timestamp; no invented history or use of planned appointments as actual service.
- Existing classification engine, quarter assignment and report schema unchanged.
- No private site source URLs, patient data, or snapshots added to Git.
- Focused tests and privacy review; use PR and CI, never direct main push.

## Checkpoint
2026-12-07: recovered the existing claim, committed and pushed it before modifying the skill (ddd92907). Updated canonical skill to v1.9.3 on this branch. Private site instructions and reporting evidence remain in private workspace. Preflight branch check conflicts with the documented PR workflow; no safety override used. Proceed with focused validation and PR review.

Focused validation: 82 tests passed (classification, report hook, regression) in UTF-8 mode; all 5 regression cases passed; privacy check and git diff --check passed. Initial Windows cp874 decoding failure was resolved by standard PYTHONUTF8=1; no test or clinical code changed. Skill registry path unchanged. No direct main push.

Independent GLM-5.4 review of 69f86d12add8775c8ca9aaa43c7d8c337359ab6f: BLOCK (historical comment and prior-history precedence/episode linkage ambiguity). Repaired: restored historical comment, made actual engine precedence and fallback explicit, prohibited summing partial counts, excluded ambiguous HN-only attribution, clarified audit and manual Word handling. First PR CI 3/3 passed. Exact-SHA re-review and CI required on repair.
