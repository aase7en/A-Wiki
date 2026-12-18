# WO-AWIKI-SKILLECO-PARSER-01 — canonical frontmatter block-scalar parser repair (Issue #76)

Status: DONE — merged and post-merge verified
Owner: codex
Claimed: 2026-12-18 Asia/Bangkok
Closed: 2026-12-18 Asia/Bangkok
Branch: codex/skill-diet-parser-20261218
Closeout branch: codex/skill-diet-parser-closeout-20261218
Base: origin/main@a199f283727b25641aad5a0ad0426601c4c057c1
Merged: PR #114 -> f5a3231fd1197d7dd3afe58a7d5c16b8b2e7af73 (2026-12-18)
Final PR head: 1a15e3c6af685eebaf8ff8517e5793bdeb0f39a1
Parent: Issue #76 (SKILL-ECO), inherited from WO-AWIKI-SKILLECO-DIET-01 Phase D follow-up

## Goal

Fix the canonical SKILL.md frontmatter parser so YAML literal (`|`) and folded (`>`) block-scalar descriptions resolve to text instead of leaking scalar indicator headers (`>-`, `|-`, `>`). This is the parser root-cause slice for the six Phase D registry descriptions that currently contain raw indicators.

## Acceptance criteria

1. `scripts/skills_registry/scan.py::parse_frontmatter` resolves YAML literal and folded block scalars, including strip/clip/keep chomping and explicit indentation indicators.
2. Nested mapping keys are not leaked into the top-level frontmatter dictionary.
3. Existing scalar, quoted string, inline-list, comment, BOM, and direct-script behavior remains compatible.
4. RED tests fail on the current parser and pass after the parser change.
5. Focused and related registry/scan tests pass; privacy and diff checks pass.
6. No registry data or generated surface is mutated in this slice; the existing six indicator rows require a separately claimed regeneration once overlapping claims and PRs clear.

## Allowed scope

- `scripts/skills_registry/scan.py`
- `tests/test_skills_registry.py`
- `docs/work-orders/WO-AWIKI-SKILLECO-PARSER-01.md`

## Forbidden

- `skills-registry.json`, `scripts/skills_registry/__init__.py`, `scripts/wiki/build-capability-map.py`, generated skill surfaces, capability-map output, routing code, `COLLAB.md` manual edits, or any other owner's scope.
- Physical deletion, deprecation/alias changes, external installs, secrets, paid models, force-push, or bypassing claim gates.
- Claiming completion of Phase D registry/data regeneration from this parser-only slice.

## Reference pattern

- Prepared Phase D parser candidate held in the private work directory (not committed; SHA-256 `47188BF6AD1695695C1186271201F6694217F0066FBA3FF9C479387B1A33B307`) for the parser semantics and regression cases only.
- Canonical structured `parse_frontmatter` callers: `scripts/skills_registry/scan.py`, `scripts/new-skill.py`, `scripts/regen-skill-surfaces.py` (via draft build).

## Steps

1. Add failing parser tests for folded and literal block scalars, chomping/indentation indicators, nested-key isolation, and colon text.
2. Run focused tests and record the RED result.
3. Implement the minimal stdlib parser repair in `scripts/skills_registry/scan.py`.
4. Run focused/related tests and an independent parser parity check over tracked SKILL.md files.
5. Run privacy/diff checks, exact-head review, hosted CI, merge, and post-merge verification; update this WO and Issue #76.

## Verify commands

```text
python -m pytest tests/test_skills_registry.py -q
python -m pytest tests/test_skills_registry.py tests/test_scan_exclusions.py tests/test_registry_health.py tests/test_skill_registry_ports.py tests/test_new_skill.py -q
python scripts/check-privacy.py
git diff --check
```

## Checkpoint log

- 2026-12-18 codex: Claim published at `884ff4a3`; no source mutation before claim.
- 2026-12-18 codex: RED — `TestFrontmatterBlockScalars` 6 failed before implementation (raw `>`, `>-`, `|-`, `|2-`, `>-2`, and `|+` headers leaked into descriptions).
- 2026-12-18 codex: GREEN — parser tests 6 passed; related registry/scan suite 119 passed. Independent PyYAML 6.0.3 parity over 1,254 tracked `SKILL.md` files checked 87 block-scalar descriptions with 0 mismatches. All six affected source files resolve to real descriptions; registry rows remain untouched by this parser-only slice.
- 2026-12-18 codex: `regen-skill-surfaces.py --validate` PASS; `--check` PASS (14 surfaces); `verify-skill-surfaces.py --json` `ok: true` (250/203/47/23); `check-privacy.py` PASS; `git diff --check` PASS.
- Next safe action: commit and push the parser, tests, and this WO; open a draft PR with `## Loop-Evidence` referencing Issue #76; verify exact-head review/CI; merge; post-merge verify; then release the durable claim row.
- 2026-12-18 codex: PR #114 exact-head Core CI caught a machine-specific local patch path in this WO reference; replaced it with a public-safe private-work-directory description. No source or behavior changed; re-running security, privacy, parser parity, and surface checks on the corrected head.
- 2026-12-18 codex: Independent PyYAML parity found a valid-YAML edge mismatch in the first parser candidate: whitespace-only block-scalar lines indented beyond the content indent were discarded. Added a failing regression test (RED: 1 failed), then fixed raw-line preservation and dedent ordering. GREEN: parser tests 7 passed; related registry/scan suite 120 passed; expanded synthetic PyYAML parity 860 valid cases plus all 87 tracked block-scalar description files, 0 mismatches.

### 2026-12-18 — merge, post-main verification, and closeout

- PR #114 merged into `main` as
  `f5a3231fd1197d7dd3afe58a7d5c16b8b2e7af73` at 2026-12-18T10:06:09Z
  from final PR head `1a15e3c6af685eebaf8ff8517e5793bdeb0f39a1`.
- Hosted PR CI on the exact final head passed `Core verification`,
  `py38-smoke`, and `loop-contract`. The repository's hosted Codex review
  completed on the same exact head with no findings; an additional
  fresh-context review recorded scope, parser semantics, and synthetic
  PyYAML parity checks with no blocking findings.
- Post-main `A-Wiki Core CI` run `50272618497` on `f5a3231f` completed
  `SUCCESS`.
- Post-merge verification on clean `main@f5a3231f`:
  - `pytest tests/test_skills_registry.py::TestFrontmatterBlockScalars -q`:
    7 passed.
  - Related registry/scan suite: 120 passed.
  - Independent PyYAML 6.0.3 parity over 1,254 tracked `SKILL.md` files:
    87 block-scalar description files checked, 0 mismatches; the six
    affected source descriptions resolve to real text rather than indicator
    headers.
  - `regen-skill-surfaces.py --validate`: PASS; `--check`: PASS
    (14 surfaces); `verify-skill-surfaces.py --json`: `ok: true`
    (250 total / 203 canonical / 47 deprecated / 23 triggered).
  - Security pattern scan: 0 new findings (51 baseline findings);
    `check-privacy.py` PASS; `git diff --check` PASS.
- Phase D persistence remains gated: this parser-only slice intentionally
  does not mutate `skills-registry.json` or generated capability-map output.
  Active overlapping durable claims (`WO-AWIKI-102-CLAIM-PUBLICATION` on
  `COLLAB.md`; `WO-AWIKI-SKILLECO-16` on `skills-registry.json`) and open
  overlapping PRs #110/#111 prevent a competing registry/capability-map
  repair; no named deprecation/alias batch has operator approval.
- Claim status: `WO-AWIKI-SKILLECO-PARSER-01` marked DONE and released in
  this closeout commit. Issue #76 remains open for separately approved,
  non-overlapping Phase D follow-up.
