# WO-AWIKI-UV-PYTHON-20261231: Python dependency tooling decision
Status: open — documentation candidate
Lane/files: decisions/0015-prefer-uv-for-python-development.md; this WO; COLLAB.md exact claim row only
Branch: docs/uv-python-development-20261231
Model tier: deterministic-executor / independent documentation review

## Goal + Acceptance criteria
- Record a reusable, public-safe decision to prefer uv for new Python tooling, retain pip compatibility and require a measured migration gate for existing projects.
- Preserve Cargo for Rust; no runtime, dependency, CI, tool installation or shared configuration change.
- Cite verified primary docs, distinguish vendor benchmark from project measurements, include rollback and exact acceptance criteria.
- Verify one unique ADR, privacy scan, scope/diff and exact GitHub readback before handoff.

## Reference pattern
- decisions/_template.md; docs/protocols/brain-improvement-gate.md; docs/protocols/agent-continuity-gate.md.

## Steps
1. Recover canonical HEAD, existing claims and active PRs; acquire exact claim via conductor.
2. Push scoped claim/WO on isolated branch before ADR authoring.
3. Write documentation only; verify scoped checks and publish candidate for review.

## Forbidden
- No AGENTS.md, skill registry, dependency or lockfile/CI changes; no real environment migration, credentials, machine paths or customer data. No main push or merge.

## Verify commands
- git diff --check; python scripts/check-privacy.py --help (select supported targeted invocation).
- python -m conductor claims --task-id WO-AWIKI-UV-PYTHON-20261231 --json
- Compare remote candidate scope with base; review exact ADR content and source links.

## Checkpoint log
- 2026-12-31 Sunboi: owner asks commit tooling guidance; base c454f8122a406da44a767604643b32c9cfbed275. Conductor gate GO; active PR paths checked, no ADR-0015 or UV claim/branch conflict. Candidate only; no production action.
- 2026-12-31 Sunboi: full-history claim generation 1 RECONCILED, scoped claim and WO pushed at 31e05dc4a6e42eb02e80eee7e5bfb8acfce8d949. Claim-only privacy scan PASS (0 findings). ADR authored as proposed docs-only decision; no package manager/runtime/CI changed, no benchmark claimed. Candidate awaits exact documentation verification/review.
- 2026-12-31 Sunboi: ADR content checks 11/11 PASS (10 expected policy/limitation markers and unique ADR-0015); repository privacy scanner exit 0, zero findings; git diff --check PASS. Claim reader RECONCILED generation 1; remote claim branch readback exact. No environment migration/benchmark performed; independent documentation review and hosted CI pending.
