# WO-AWIKI-SKILLECO-DIET-01 — model-native skill routing profiles (Issue #76)

## Current Phase D handoff (proposed)

Status: BLOCKED — waiting for the claim-only PR #117 and accepted canonical readback. Not READY for source changes.
Owner: codex (proposed recipient only)
Branch: codex/skill-diet-phase-d-registry-76
Scope: `skills-registry.json` only, after admission.
Evidence: #117 reconciled against `84a4e584ebe8ba3d510a217c4791fb031ed0ef0b`; this document changes no canonical claim, source file, execution permission, tests, or policy.
Next safe action: after independently reviewed claim publication and required CI, verify the exact task, branch, scope and owner from canonical main, resolve other Registry overlaps, and verify documented entry admission before marking READY. If entry still reports NO-GO, keep this continuation BLOCKED and use the separately reviewed maintenance lane.

## Previous completed phase (unchanged record)

Status: DONE — merged and post-merge verified
Owner: codex
Claimed: 2026-12-17 Asia/Bangkok
Closed: 2026-12-18 Asia/Bangkok
Branch: codex/skill-diet-20261217
Closeout branch: codex/skill-diet-closeout-20261218
Base: origin/main@7fd0297d34c2793970a4b677a14c3de3ecc56084
Merged: PR #112 -> cf93784011f210941ce51b762b5604b1eccf2f25 (2026-12-17)
Final PR head: 18371b4934ac9a91afc2997759d6df4e1b6a1f28
Exact source candidate: d12e7d7f88c7269ea9e3ea41be6a9b1779c7e390
Parent: Issue #76 (SKILL-ECO), comments 7776164749 and 7776236914
Authority: `skills-registry.json`, `scripts/skills_registry/routing.py`, existing hooks/MCP.
This is not a second router, registry, claim system, or scheduler.

## Goal

Make capable-model reasoning the default while retaining targeted on-demand skill
discovery, specialist workflows, and non-optional safety/governance guards. Add a
small reversible policy layer over the canonical `routing.route()` matcher rather
than duplicating match logic. Measure the policy before claiming token savings.

## Required outcome

1. Four explicit profiles: `native-minimal`, `balanced-on-demand`,
   `guided-when-proven`, and `manual-specialist`.
2. Deterministic precedence: `explicit > project > task > model > agent >
   global env > default`. Invalid explicit values raise
   `ProfileConfigurationError`; invalid environment values fail closed to
   `native-minimal` with a bounded warning. A non-positive `limit` returns no
   candidates (`LIMIT_ZERO`).
3. `native-minimal` returns zero optional skills and never invokes the generic
   `a-flow` fallback.
4. `balanced-on-demand` permits explicit candidates and description-based
   suggestions, but not the generic full-workflow fallback.
5. `guided-when-proven` preserves current routing behavior for compatibility.
6. `manual-specialist` only surfaces user-specialist/manual skills when the
   specialist profile is explicitly selected.
7. Selection exposes profile, reason, auto-body-load eligibility, and bounded
   skip reasons without dumping skill inventories.
8. Integrate the policy into the existing Claude prompt hook, MCP `skill_route`,
   compact skill-card CLI, and profile CLI. Hard hooks remain outside this toggle.
9. Add an offline matched A/B/C fixture with at least 12 Thai/English cases and
   actual local latency/candidate-size data. Do not invent provider token,
   billing, or model-quality measurements.
10. Regenerate/check canonical skill surfaces without editing them by hand, run
    targeted and related tests, privacy/secret checks, exact-head CI, and
    post-merge runtime verification.

## Allowed scope

- NEW `scripts/skills_registry/routing_profiles.py`
- NEW `scripts/skill-diet-benchmark.py`
- NEW `tests/test_skill_routing_profiles.py`
- NEW `tests/test_skill_diet_benchmark.py`
- NEW `tests/fixtures/skill_diet_benchmark.json`
- NEW `docs/architecture/skill-routing-profiles.md`
- `scripts/skills_registry/skill_cards.py`
- `scripts/skill-cards.py`
- `scripts/hooks/check_a_route.py`
- `scripts/lib/neural_spine_mcp.py`
- `tests/test_skill_cards.py`
- `tests/test_a_route_hook.py`
- `tests/test_a_focus_mcp.py`
- `tests/test_neural_spine_mcp.py`
- `tests/test_user_journey_e2e.py`
- `scripts/skills_registry/generators/gen_kilo_runtime.py`
- `tests/test_kilo_surface.py`
- this Work Order and the one `COLLAB.md` claim row

## Forbidden

- `skills-registry.json`, `scripts/skills_registry/routing.py`, generated skill
  surfaces, global/account plugin settings, hooks registry/dispatcher, secrets,
  external installs, paid provider calls, destructive deletion, or force-push.
- Editing another owner's active scope. Existing PR #110/#111 registry work must
  merge or release before any canonical registry/generated-surface change.
- Treating a skill catalog count as provider context/billing evidence.

## Verification

```text
python -m pytest tests/test_skill_routing_profiles.py tests/test_skill_diet_benchmark.py tests/test_skill_cards.py tests/test_a_route_hook.py tests/test_a_focus_mcp.py tests/test_neural_spine_mcp.py -q
python scripts/skill-diet-benchmark.py --json
python scripts/regen-skill-surfaces.py --validate
python scripts/regen-skill-surfaces.py --check
python scripts/verify-skill-surfaces.py --json
python scripts/check-privacy.py
git diff --check
```

## Phase A evidence — 2026-12-17

- Primary local checkout was clean on `main@7fd0297d`, exactly equal to a
  freshly fetched `origin/main`.
- Work was isolated in an owner-only Codex worktree; machine-specific paths are
  intentionally omitted from this public record.
- GitHub authority read live: Issue #76 open; PR #110 open/clean; PR #111
  open/blocked with unrelated Core failure; Issue #102 claim-publication active.
- Registry: 250 entries, 203 canonical (191 auto, 12 manual), 47 deprecated.
- Existing SKILLECO-16 and TOKNIT-15 durable rows remain active although their
  source heads are ancestors of `main`; they were not modified or impersonated.
- Preflight: branch/reachability/clean/hooks-registry pass. `.codex/hooks` is a
  Git symlink placeholder checked out as a 16-byte text file under
  `core.symlinks=false`; preflight therefore reports missing child hook paths.
  The target `.claude/hooks/*` files exist. No tracked repo fix is made here.
- SundayMCP was not exposed as a tool in this session. Direct local PowerShell,
  Git, GitHub CLI, and repository scripts were used; no RDC was used.
- Full inventory, path-gap list, runtime harness inventory, and the 33-entry
  shortlist matrix live in `docs/architecture/skill-routing-profiles.md`.
- Registry detail: 23 canonical entries have positive `triggers`, 180 have
  none, and 2 have `negative_triggers`; 0/250 entries have an `owner` field
  (per-skill ownership is UNKNOWN; work ownership is tracked in `COLLAB.md`).
- Git tree: 1,254 tracked `SKILL.md` paths (767 under
  `skills/_upstream/ecc/**`, 487 elsewhere); 238 match a registry `path`
  directly and 1,016 do not. Path integrity: 238 entries resolve to tracked
  `SKILL.md`, 4 to tracked agent markdown, and 8 to no tracked file
  (`skills/ecosystem/tdd-workflow/SKILL.md`, three `~/.claude/skills/...`,
  four `~/.codex/skills/.system/...`) — recorded as `INVENTORY_GAP`, not
  deleted.
- Read-only local harness inventory: Codex user skills 2 entries / 1 symlink;
  Agents user skills 289 / 0; Claude user skills 1 symlink; Kilo user skills
  12 / 1. macOS runtime inventory was not reachable in this session: UNKNOWN.
- External existence check: Superpowers and pStack were not found in the
  repository, inspected user skill directories, or inspected Codex plugin
  cache; a cached external `engineering-suite-grill-me` exists outside this
  workstream's authority. The canonical equivalent is `grill-with-docs`; no
  installation was invented and no global/account plugin was edited.
- Shortlist outcome: the earlier Issue #76 list (33 candidates, 2 protected:
  `awiki-brain-improvement-gate`, `domain-modeling`) was re-evaluated at this
  SHA. No approved duplicate set exists, so this PR performs no
  deprecation/alias batch and no registry mutation; matrix dispositions are
  recommendations only.
- Known baseline failure (out of scope):
  `tests/test_render_kilo_config.py::test_render_expands_skills_paths_from_generated`
  fails on this Windows checkout because `_expand_skills_paths` in
  `scripts/lib/render_kilo_config.py` emits mixed path separators. Both files
  are unmodified by this PR (verified against `origin/main`); not fixed here.

## Checkpoints

### 2026-12-17 — claim publication

- Durable claim generation 1, cache state RECONCILED.
- No source mutation yet.
- Next safe action: commit and push this Work Order plus its conductor claim row,
  then create RED tests for the profile policy layer.
### 2026-12-17 — Phase B/C policy + benchmark checkpoint

- Candidate commit: `e7d25531` on `codex/skill-diet-20261217`.
- RED evidence: 14 expected policy/benchmark failures, 1 fixture contract pass.
- GREEN evidence: 121 focused/related tests PASS across profile policy, benchmark,
  skill cards, Claude route hook, MCP skill_route, and neural-spine MCP.
- Migrated user-journey fallback assertion PASS on the default-vs-guided behavior.
- Offline benchmark: 14 matched cases; native-minimal 0 candidates / 28 JSON bytes;
  balanced-on-demand 8 candidates / 1,625 bytes / 6 auto-load hints;
  guided-when-proven 12 candidates / 2,357 bytes / 6 auto-load hints.
- Provider tokens/billing and model-answer quality remain UNAVAILABLE/NOT_MEASURED.
- `py_compile`, sample CLI profile output, and `git diff --check` PASS.
- Canonical `routing.py`, `skills-registry.json`, generated surfaces, and hooks
  registry were not modified.
- Next safe action: run canonical surface validators and the broader related
  regression matrix against exact candidate `e7d25531`.
### 2026-12-17 — Windows CRLF parity amendment

- Canonical `--check` exposed pre-existing CRLF/LF drift in `.kilo/kilo.jsonc`
  on this Windows checkout; registry and generated JSON paths are otherwise equal.
- Scope expanded only to the existing pure Kilo runtime renderer and its test.
- Claim scope was published before the source/test change.
- Next safe action: add the failing full-CRLF render regression, then make the
  renderer preserve the source file's dominant line ending.
### 2026-12-17 — canonical verification checkpoint

- Scope amendment published as `e045691a`; renderer/test fix committed as
  `51476a2e` after the full-CRLF regression failed as expected.
- `python scripts/regen-skill-surfaces.py --validate`: PASS.
- `python scripts/regen-skill-surfaces.py --check`: PASS, 14 surfaces match.
- `python scripts/verify-skill-surfaces.py --json`: PASS, 250 total / 203
  canonical / 47 deprecated / 203 visible / 23 triggered.
- `tests/test_kilo_surface.py`: 19 PASS on Windows, including full CRLF equality
  and portable atomic file-mode preservation.
- Broader related run: 406 passed, 1 skipped, 1 unrelated failure in
  `tests/test_hook_policy.py` because the tracked `.codex/hooks` symlink is
  materialised as a text placeholder under Windows `core.symlinks=false`.
  `.claude/hooks/*` exists and the GitHub Linux path remains authoritative.
- `python scripts/check-privacy.py`: PASS.
- `git diff --check`: PASS.
- Exact source candidate before this checkpoint commit: `51476a2e`.
- Next safe action: publish this checkpoint and freeze the resulting exact branch
  head for draft-PR review and CI.

### 2026-12-17 — manual-skill auto-load hardening

- Follow-up review finding on `5875147c`: a manual-invocation skill surfaced by an
  explicit trigger could still receive `auto_load_candidate=True`.
- `scripts/skills_registry/routing_profiles.py` now requires `invocation == "auto"`
  before setting `auto_load_candidate`; explicit invocation remains a suggestion,
  never automatic body loading for manual specialists.
- Added `test_manual_skill_never_receives_auto_load_flag_even_with_explicit_trigger`
  and documented the contract in `docs/architecture/skill-routing-profiles.md`.
- Verification on the working tree: `tests/test_skill_routing_profiles.py` 13 PASS;
  canonical `--validate` / `--check` PASS (14 surfaces); `verify-skill-surfaces`
  PASS (250 total, 203 canonical, 47 deprecated, 23 triggered); privacy scan and
  `git diff --check` PASS.
- Next safe action: commit and push this hardening, then run the full targeted
  regression matrix and freeze the resulting exact SHA for independent review and
  hosted CI.

### 2026-12-17 — profile precedence, explain contract, and catalog hardening

- `resolve_profile_state()` applies the precedence `explicit > project > task >
  model > agent > global env > default`, fails closed to `native-minimal` with a
  bounded `warning` on invalid environment values, and raises
  `ProfileConfigurationError` on invalid explicit values.
- `select_skills()` matches against the full canonical pool (or a manual-only
  pool for `manual-specialist`) so lower-ranked eligible candidates are not
  starved by `routing.route()` top-N truncation; a non-positive `limit` yields
  `LIMIT_ZERO`.
- MCP `skill_route` gains `explain: true` (profile, profile_source, decision,
  full_skill_bodies_loaded, bounded skipped reasons, hard_guard_boundary, and an
  optional warning) while the default response remains a bare candidate list.
  `skill_cards.build_cards()` catalog mode honors and validates profiles.
- Verification on exact source candidate
  `f8ad1c956fc281f9c9923ca9a088e03ca90520d6` (this checkpoint commit adds only
  this Work Order evidence): focused profile/cards/MCP suite 115 PASS; 8-file
  related matrix 196 PASS, 1 skipped; benchmark aggregate unchanged
  (native-minimal 0 candidates / 28 JSON bytes; balanced-on-demand 8 / 1,625
  bytes / 6 auto-load; guided-when-proven 12 / 2,357 bytes / 6 auto-load;
  provider tokens, billing, and model quality UNAVAILABLE/NOT_MEASURED);
  `regen-skill-surfaces.py --validate` PASS; `--check` PASS (14 surfaces);
  `verify-skill-surfaces.py --json` PASS (250 total / 203 canonical / 47
  deprecated / 23 triggered); `check-privacy.py` PASS; `git diff --check` PASS.
- Next safe action: push this checkpoint, update PR #112 with exact-SHA
  evidence, and obtain independent exact-SHA review plus hosted CI.

### 2026-12-17 — final policy hardening checkpoint

- Source candidate: `841f648560683277da3e2278eef1bb792a552a29`
  (`fix(skilleco): harden profile fail-closed and specialist catalog`); this
  checkpoint commit adds only this Work Order evidence.
- Adversarial fresh-subprocess review found and fixed four contract gaps with
  RED→GREEN coverage:
  - public `resolve_profile()` raised on invalid environment values instead of
    failing closed to `native-minimal` (invalid explicit values still raise
    `ProfileConfigurationError`); precedence docstring now matches explicit >
    project > task > model > agent > global env > default;
  - non-positive `limit` did not always produce `LIMIT_ZERO` for
    `native-minimal` or empty text; it is now checked first for every profile;
  - invalid-environment warnings included unbounded raw input; raw values are
    now truncated to 61 characters plus `...`;
  - `manual-specialist` catalog mode returned zero cards with default
    `core_names`; it now falls back to canonical manual-invocation cards and the
    architecture doc records the contract.
- Exact candidate verification:
  - `python -m pytest tests/test_skill_routing_profiles.py -q`: 24 passed.
  - `python -m pytest tests/test_skill_routing_profiles.py tests/test_skill_cards.py -q`:
    69 passed.
  - 8-file related matrix (profiles, benchmark, cards, Claude route hook,
    MCP `skill_route`, neural-spine MCP, user-journey E2E, Kilo surface):
    204 passed, 1 skipped.
  - Broader related matrix (route fallback, tiers, registry, A/B routing,
    registry health, Kilo discovery, hooks): 161 passed, 1 skipped; 3
    pre-existing Windows cp874 thread-exception warnings in `test_hooks.py`.
  - `python -m py_compile` on all 7 modified scripts: PASS.
  - `python scripts/skill-diet-benchmark.py --json`: exit 0; 14 matched cases;
    provider/model `NOT_INVOKED`; provider tokens/billing `UNAVAILABLE`;
    model quality `NOT_MEASURED`; local latency `MEASURED`; `native-minimal`
    0 candidates / 28 aggregate bytes / 0 auto-load / 14 disabled;
    `balanced-on-demand` 8 candidates / 1,625 bytes / 6 auto-load / 7
    no-match; `guided-when-proven` 12 candidates / 2,357 bytes / 6 auto-load /
    3 no-match.
  - `python scripts/skill-cards.py --profile manual-specialist --json` returns
    8 bounded manual cards (default cap 8, maximum catalog cap 10).
  - `python scripts/regen-skill-surfaces.py --validate`: PASS.
  - `python scripts/regen-skill-surfaces.py --check`: PASS (14 surfaces match).
  - `python scripts/verify-skill-surfaces.py --json`: PASS (250 total / 203
    canonical / 47 deprecated / 23 triggered).
  - `python scripts/check-privacy.py`: PASS; `git diff --check`: PASS.
- Independent external exact-SHA review is UNAVAILABLE: the configured
  `OPENROUTER_API_KEY` returned HTTP 401 for free models, and the only other
  valid credential is paid-tier and was deliberately not used. No paid model
  call or paid fallback was made. Compensating verification was adversarial
  self-review plus fresh-subprocess edge checks covering precedence, invalid
  explicit/environment handling, `LIMIT_ZERO`, no generic route call under
  `native-minimal`, balanced/guided fallback boundaries, manual isolation, MCP
  bare/explain contracts, empty text, and cards modes (`EDGE_CASES_OK`).
- Next safe action: push this checkpoint and run hosted exact-head CI; merge only
  after required checks pass, then perform post-merge runtime verification.


### 2026-12-17 — independent-review gaps closed

- Source candidate: `901a3964897daacf8d27b11f72b31cb068b70448`
  (`fix(skilleco): close profile precedence and fail-closed review gaps`); this
  checkpoint commit adds only this Work Order evidence.
- Independent exact-SHA review of `c01c1dcdb9d7641f6f09e341a437ab464eaf1e14`
  returned `CHANGES_REQUIRED`. All five findings now have RED→GREEN coverage:
  1. P1 — scoped profile overrides ignored by CLI/MCP. RED reproduction with
     `AWIKI_PROJECT=AWIKI` and
     `AWIKI_SKILL_PROFILE_PROJECT_AWIKI=native-minimal` returned the balanced
     default and an auto-load candidate. GREEN: the shared resolver inherits
     ambient project/task/model/agent context when the matching argument is
     omitted, explicit dimensions still take precedence, and the hook preserves
     Claude identity while honoring an ambient agent override. Covered by
     `test_ambient_context_applies_when_dimension_arguments_are_omitted`,
     `test_cli_honors_ambient_project_profile`,
     `test_cli_explicit_profile_overrides_ambient_context`, `test_uses_ambient_project_profile_when_context_omitted`,
     `test_explicit_profile_overrides_ambient_context`,
     `test_ambient_project_override_silences_suggestions`, and agent-override hook
     tests. Direct CLI smoke returned `profile_source=project`,
     `profile=native-minimal`, and no cards.
  2. P1 — blank explicit/environment profiles failed open. RED: explicit
     `profile=""` fell through to balanced, blank `AWIKI_SKILL_PROFILE`
     silently defaulted, and MCP rejected blank/invalid profiles only after its
     empty-text early return. GREEN: omitted and supplied values are distinct;
     blank explicit values raise `ProfileConfigurationError`, present blank
     environment values fail closed to `native-minimal`, and MCP validates the
     profile before any consumer short-circuit. Covered by
     `test_blank_explicit_profile_is_invalid_not_omitted`,
     `test_present_blank_environment_profile_fails_closed`,
     `test_blank_explicit_profile_is_rejected`,
     `test_invalid_profile_is_validated_before_empty_text_return`, and
     `test_blank_ambient_profile_fails_closed`.
  3. P2 — catalog mode violated `LIMIT_ZERO` precedence. RED:
     `skill-cards.py --profile native-minimal --limit 0 --json` returned
     `OPTIONAL_SKILLS_DISABLED`. GREEN: catalog mode checks the zero cap before
     profile disablement and returns `policy_decision=LIMIT_ZERO`. Covered by
     `test_catalog_limit_zero_precedes_native_minimal` and direct CLI smoke.
  4. P2 — invalid-profile warnings leaked raw values and exceeded the declared
     bound. RED: a synthetic private-path marker appeared in the warning and 64
     control characters produced a 381-character warning. GREEN: errors and
     warnings omit supplied values and warnings are bounded after formatting to
     `WARNING_MAX_CHARS=240`. Covered by
     `test_invalid_explicit_profile_error_omits_raw_value`,
     `test_invalid_environment_warning_omits_raw_value_and_is_bounded`, and
     `test_invalid_environment_warning_is_truncated_after_formatting`.
  5. P3 — hard-guard regression test was tautological. GREEN: replaced the
     constant-only assertion with a real subprocess regression that runs
     `scripts/hooks/check_agent_claim.py` under `native-minimal` and verifies
     exit code 2 with `CLAIM COLLISION` (`test_native_minimal_does_not_disable_real_claim_hook`).
- Exact candidate verification:
  - focused profiles/cards/MCP/hook suite: 147 passed.
  - 8-file related matrix (profiles, benchmark, cards, Claude route hook, MCP
    `skill_route`, neural-spine MCP, user-journey E2E, Kilo surface): 231
    passed, 1 skipped in 172.07s.
  - `python scripts/skill-diet-benchmark.py --json`: PASS; 14 matched cases;
    provider/model `NOT_INVOKED`; provider tokens/billing `UNAVAILABLE`; model
    quality `NOT_MEASURED`; local latency `MEASURED`; `native-minimal`
    0 candidates / 28 aggregate bytes / 0 auto-load / 14 disabled;
    `balanced-on-demand` 8 / 1,625 / 6 auto-load / 7 no-match;
    `guided-when-proven` 12 / 2,357 / 6 auto-load / 3 no-match.
  - `python scripts/regen-skill-surfaces.py --validate`: PASS.
  - `python scripts/regen-skill-surfaces.py --check`: PASS (14 surfaces match).
  - `python scripts/verify-skill-surfaces.py --json`: PASS (250 total / 203
    canonical / 47 deprecated / 23 triggered).
  - `python scripts/check-privacy.py`: PASS.
  - `python -m py_compile` on all 4 modified scripts: PASS.
  - `git diff --check`: PASS.
- Status remains `CLAIMED / PHASE_E_VERIFICATION`; merge and post-merge
  verification have not occurred.
- Next safe action: push this candidate, update PR #112 with the exact SHAs and
  evidence, then wait for hosted CI and fresh-context review on the new head.


### 2026-12-17 — MCP explicit-null profile boundary

- Fresh-context exact-SHA review of
  `5afc4a8187eccabfe7b9ce214af291b560baed5a` returned `CHANGES_REQUIRED` for
  one P2: a supplied JSON `profile: null` was treated as omission, so a matching
  request fell through to `balanced-on-demand` with `auto_load_candidate=true`.
- RED: added MCP regressions for supplied `null` with matching text, empty text,
  and `limit=0`; `python -m pytest tests/test_a_focus_mcp.py -q` produced 3
  failures and 41 passes because the handler did not raise.
- GREEN:
  - `routing_profiles.validate_supplied_profile()` validates explicitly supplied
    values without equating `None` to omission, and `_validate_profile()` rejects
    non-string values without echoing them.
  - MCP `tool_skill_route()` validates a present `profile` key before selection;
    omitting the key still inherits ambient context or the balanced default.
  - Added regressions covering `null` with matching text, empty text, and
    `limit=0`, plus non-string values `0`, `False`, `[]`, and `{}`.
  - Updated `docs/architecture/skill-routing-profiles.md` with the JSON-boundary
    contract.
- Exact source candidate: `d12e7d7f88c7269ea9e3ea41be6a9b1779c7e390`
  (`fix(skilleco): reject supplied null MCP profiles`); this checkpoint commit
  adds only this Work Order evidence.
- Exact candidate verification:
  - `python -m pytest tests/test_a_focus_mcp.py tests/test_skill_routing_profiles.py -q`:
    82 passed.
  - focused profiles/cards/MCP/hook suite: 154 passed.
  - 8-file related matrix: 238 passed, 1 skipped in 188.24s.
  - `python scripts/skill-diet-benchmark.py --json`: PASS.
  - `python scripts/regen-skill-surfaces.py --validate`: PASS;
    `--check`: PASS (14 surfaces match).
  - `python scripts/verify-skill-surfaces.py --json`: PASS (250 total / 203
    canonical / 47 deprecated / 23 triggered).
  - `python scripts/check-privacy.py`: PASS.
  - `python -m py_compile` on modified scripts: PASS; `git diff --check`: PASS.
- Status remains `CLAIMED / PHASE_E_VERIFICATION`; hosted CI and a fresh
  independent review are required on the new final head.
- Next safe action: push this candidate and checkpoint, update PR #112, wait for
  hosted CI, and rerun fresh-context independent review on the final head.

### 2026-12-18 — merge, post-main verification, and closeout

- PR #112 merged into `main` as
  `cf93784011f210941ce51b762b5604b1eccf2f25` at 2026-12-17T18:47:11Z
  from final PR head `18371b4934ac9a91afc2997759d6df4e1b6a1f28`.
  The exact implementation source candidate remains
  `d12e7d7f88c7269ea9e3ea41be6a9b1779c7e390`.
- Independent fresh-context, read-only review on the exact final PR head
  returned `VERDICT: APPROVE` after direct MCP/ambient-context probes and
  review of policy, integration, and regression coverage.
- Hosted CI on the final PR head passed `Core verification`, `py38-smoke`,
  and `loop-contract`.
- Post-main `A-Wiki Core CI` run `50130187896` on `cf937840` completed
  `SUCCESS`.
- Post-merge verification on clean `main@cf937840`:
  - `python scripts/skill-cards.py --json`: exit 0; `balanced-on-demand`,
    source `default`, `DISCOVER_ONLY`, 8 cards.
  - `python scripts/skill-cards.py --profile manual-specialist --json`:
    exit 0; `manual-specialist`, source `explicit`, `DISCOVER_ONLY`, 8 cards.
  - `python scripts/skill-diet-benchmark.py`: PASS; 14 matched cases;
    `native-minimal` 0 candidates / 28 bytes / 0 auto-load / 0 no-match;
    `balanced-on-demand` 8 / 1,625 / 6 / 7;
    `guided-when-proven` 12 / 2,357 / 6 / 3; provider tokens/billing/model
    quality `UNAVAILABLE/NOT_MEASURED`.
  - `python scripts/verify-skill-surfaces.py --json`: `ok: true`; 250 total /
    203 canonical / 47 deprecated / 23 triggered.
  - `python scripts/regen-skill-surfaces.py --validate`: PASS;
    `--check`: PASS (14 surfaces match).
  - `python scripts/check-privacy.py`: PASS.
  - `git diff --check 7fd0297d..cf937840`: PASS.
  - Targeted six-file profiles/benchmark/cards/hook/MCP suite: 181 passed.
- Local environment note: the system temp volume was full on the Windows
  checkout, causing pytest `tmp_path` fixture setup `OSError` before test
  execution. Redirecting `TEMP`/`TMP` to a scratch directory on another local
  volume produced the clean 181-pass run. This was an environment allocation
  failure, not a code regression; hosted CI remained green.
- Phase D disposition: no registry deprecation/alias batch was executed in
  this Work Order. Issue #76's 31-candidate quarantine proposal explicitly
  requires operator approval and was not approved; historical active claims
  `WO-AWIKI-SKILLECO-16` and `WO-AWIKI-TOKNIT-15` plus open PR #110
  (`dynamic-model-router`) and PR #111 (bounded engineering consultations)
  overlap the registry/generated-surface scope. No approved duplicate set was
  available, and the Work Order forbade registry/generated-surface mutation
  while those owners remained active. This remains follow-up work under
  Issue #76, not silently performed or claimed complete.
- `skills-registry.json`, `scripts/skills_registry/routing.py`, generated
  surfaces, hooks registry/dispatcher, AGENTS.md/CLAUDE.md, secrets, and
  vendored sources were not modified.
- Claim status: `WO-AWIKI-SKILLECO-DIET-01` marked DONE and released in this
  closeout commit; Issue #76 remains open for separately approved follow-up.
