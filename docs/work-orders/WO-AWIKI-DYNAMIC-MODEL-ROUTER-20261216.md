# WO-AWIKI-DYNAMIC-MODEL-ROUTER-20261216: Add `dynamic-model-router` skill
Status: in_progress
Lane/files: `skills/delegation/dynamic-model-router/**`, `tests/test_dynamic_model_router.py`, `skills-registry.json`, generated surfaces (`wiki/SKILL-INDEX.md`, `wiki/A-ROUTER.md`, `.kilo/kilo.jsonc`), `COLLAB.md`, `docs/work-orders/WO-AWIKI-DYNAMIC-MODEL-ROUTER-20261216.md`
Branch: feat/dynamic-model-router-skill
Model tier: primary-only

## Goal + Acceptance criteria
- Add `skills/delegation/dynamic-model-router/` with `SKILL.md` and Python 3.9+ stdlib-only `scripts/router.py`.
- Primary provider Apexie (`free_only=True` fail-closed default) -> automatic failover to Alibaba Token Plan.
- Live `/models` discovery + family-relative version scoring + optional Artificial Analysis benchmark overlay + HTTP 200 `/chat/completions` probe with 30-minute atomic JSON cache (never storing API keys).
- Unit + E2E tests in `tests/test_dynamic_model_router.py` (RED -> GREEN) pass under both `unittest` and `pytest`.
- Registered in `skills-registry.json`, surfaces regenerated via `python3 scripts/regen-skill-surfaces.py`, and CI gates pass (`--validate`, `--check`, `verify-skill-surfaces.py`, `check-privacy.py`, `check_pr_loop.py`).

## Reference pattern
- `skills/delegation/delegate-subagent/SKILL.md`
- `docs/protocols/skill-frontmatter-schema.md`
- `scripts/regen-skill-surfaces.py`

## Steps
1. Write failing TDD tests in `tests/test_dynamic_model_router.py` (RED verified).
2. Implement Python 3.9+ stdlib-only `scripts/router.py` and `SKILL.md`.
3. Register `dynamic-model-router` in `skills-registry.json` and run `scripts/regen-skill-surfaces.py`.
4. Verify unit/E2E tests, live smoke probe, surface checks, privacy check, and PR loop gate.
5. Open PR with `## Loop-Evidence`.

## Forbidden
- Do not add third-party Python dependencies to `router.py`.
- Do not hardcode API keys, secrets, or machine-specific paths.
- Do not touch unrelated active claim scopes (`conductor/**`, `scripts/format-cost.py`, etc.).

## Verify commands
- `python3 -m unittest tests/test_dynamic_model_router.py -v`
- `pytest tests/test_dynamic_model_router.py -v`
- `python3 scripts/regen-skill-surfaces.py --validate && python3 scripts/regen-skill-surfaces.py --check && python3 scripts/verify-skill-surfaces.py`
- `python3 scripts/check-privacy.py`
- `python3 scripts/health/wiki_health.py --json --baseline scripts/health/wiki-health-baseline.txt`

## Checkpoint log (append-only)
- [2026-12-16] Antigravity: RED tests written & verified failing (11/11); implemented stdlib-only `router.py` + `SKILL.md`; registered in `skills-registry.json`; GREEN verified (11/11 unittest + 11/11 pytest).
- [2026-12-16] Antigravity: Fixed `invocation: auto` per `test_skill_tiers.py`, updated `wiki/context/wiki-capability-map.md`, regenerated all 14 skill surfaces (`--validate`, `--check`, `verify-skill-surfaces.py`, `check-privacy.py` all PASS), verified `pytest tests/test_dynamic_model_router.py tests/test_skill_tiers.py` (18/18 PASS) and live Apexie failover smoke test (HTTP 200 + cache hit). Ready for PR.
