# Skill Routing Profiles (Issue #76)

Status: implemented behind the existing router and consumers on
`codex/skill-diet-20261217` (WO-AWIKI-SKILLECO-DIET-01).

## Why

A large skill catalog is not proof that every metadata record or body is injected
into a model prompt. It is also not a good reason to force capable models through
the same generic workflow on every objective. The policy therefore separates:

- **deterministic safety/governance guards** — hooks and scripts that remain
  mandatory and outside every optional-skill profile;
- **the canonical skill matcher** — `skills_registry.routing.route()`, unchanged;
- **optional discovery policy** — a small wrapper that decides whether canonical
  candidates are eligible for a particular agent/model/task/project context.

`routing_profiles.py` is not a second matcher. It calls the canonical matcher and
never loads a `SKILL.md` body.

## Profiles

| Profile | Optional candidates | Generic `a-flow` fallback | Manual specialists | Body-load hint |
|---|---:|---:|---:|---:|
| `native-minimal` | 0 | no | no | no |
| `balanced-on-demand` | up to 3 | no | no | explicit trigger only |
| `guided-when-proven` | up to 3 | yes | yes | explicit trigger only |
| `manual-specialist` | up to 3 | no | only | no |

`balanced-on-demand` is the repository default. It lets the model reason
natively, injects only relevant canonical candidates, and does not force a
seven-phase workflow merely because a prompt looks like an objective.
`guided-when-proven` is the compatibility profile for proven weaker-model or
workflow-specific guidance.

The repository default intentionally remains `balanced-on-demand`: Issue #76
frames native/minimal as a strong-model default *candidate*, not an absolute
mandate, and existing consumers and tests still expect targeted optional
discovery. `native-minimal` is one explicit flag or environment override away,
and every profile keeps hard guards active.

## Resolution precedence

Highest priority first:

1. explicit API/CLI/MCP `profile`
2. `AWIKI_SKILL_PROFILE_PROJECT_<SLUG>`
3. `AWIKI_SKILL_PROFILE_TASK_<SLUG>`
4. `AWIKI_SKILL_PROFILE_MODEL_<SLUG>`
5. `AWIKI_SKILL_PROFILE_AGENT_<SLUG>`
6. global `AWIKI_SKILL_PROFILE`
7. default `balanced-on-demand`

When an `agent`, `model`, `task`, or `project` argument is omitted, the
resolver reads the matching ambient `AWIKI_AGENT`, `AWIKI_MODEL`,
`AWIKI_TASK`, or `AWIKI_PROJECT` value from the same environment mapping.
Explicitly supplied dimensions take precedence over ambient context, so the
hook, CLI, MCP tool, and cards share one precedence path. Slugs are
case-insensitive and strip punctuation: `codex-cli` becomes `CODEXCLI`.

Explicitly supplied invalid or blank `profile` values raise
`ProfileConfigurationError` (a `ValueError`); omitting the profile is distinct
from supplying an empty string. At the MCP JSON boundary, a supplied non-string
value (including JSON `null`) is also rejected; omit the key to inherit ambient
context or the default. A present environment variable is validated
even when its value is blank, including `AWIKI_SKILL_PROFILE` and scoped
`AWIKI_SKILL_PROFILE_*` keys. Invalid environment values fail closed to
`native-minimal`, emit `INVALID_PROFILE_NATIVE_MINIMAL`, include a warning in
the result, and disable optional discovery without disabling hard hooks.
Warnings and errors never echo the raw supplied value and warnings are bounded
to 240 characters. A zero or negative `limit` returns no candidates with
policy decision `LIMIT_ZERO` and never silently clamps to one, including when
the resolved profile is `native-minimal`.

Examples:

```text
AWIKI_SKILL_PROFILE=native-minimal
AWIKI_SKILL_PROFILE_AGENT_CODEX=native-minimal
AWIKI_SKILL_PROFILE_MODEL_STRONGMODEL=balanced-on-demand
AWIKI_SKILL_PROFILE_TASK_ARCHITECTURE=guided-when-proven
AWIKI_SKILL_PROFILE_PROJECT_AWIKI=balanced-on-demand
```

## Consumers

- Claude `UserPromptSubmit`: `scripts/hooks/check_a_route.py`
- MCP tool: `neural_spine_mcp.skill_route` with optional `profile`, `agent`,
  `model`, `task`, `project`, `limit`, and `explain` arguments. Its default
  response remains a bare candidate list for backward compatibility. With
  `explain: true` it returns `source`, `profile`, `profile_source`, `decision`,
  `full_skill_bodies_loaded`, `candidates`, bounded `skipped` reasons, and the
  `hard_guard_boundary` (plus `warning` for an invalid environment override).
- compact cards: `scripts/skill-cards.py --query ... --profile ...`. Catalog mode
  (no query) honors and validates the profile too: `native-minimal` returns zero
  cards, `manual-specialist` lists only manual-invocation cards (falling back to
  canonical manual cards when the default core list has no manual entries), and
  invalid environment overrides return the fail-closed warning.
- offline benchmark: `scripts/skill-diet-benchmark.py --json`

Every selection can expose `profile`, `profile_source`, `reason`,
`auto_load_candidate`, a bounded body pointer, and bounded skip reasons. A
candidate remains a suggestion, never permission to execute a skill or bypass a
Work Order/claim. Skills declared with `invocation: manual` never receive
`auto_load_candidate`, even when an explicit trigger surfaces them under
`guided-when-proven`; they still require explicit invocation.

## Matching pool and starvation control

`routing_profiles.select_skills()` is a policy filter over the canonical
`routing.route()` matcher. In `balanced-on-demand` and `guided-when-proven`, it
passes the full canonical pool to the canonical matcher with a raw limit at
least as large as the pool, then applies profile eligibility and the caller's
requested output cap. This prevents a relevant lower-ranked candidate from being
starved by a premature top-N truncation inside `routing.route()`.

For `manual-specialist`, the canonical matcher receives a registry view
containing only manual-invocation skills. That prevents an auto-skill trigger hit
from suppressing description-based manual specialist discovery. `native-minimal`
does not call the matcher at all, so the generic `a-flow` spine fallback cannot
leak through.

## Hard guard boundary

These profiles do not disable Iron Laws, claim checks, privacy/secret scans,
provenance checks, test-before-code gates, verification hooks, or ownership.
They only decide whether optional skill metadata is surfaced. A skill body or
profile cannot override a typed hard-hook failure.

## Benchmark

`tests/fixtures/skill_diet_benchmark.json` contains 14 matched Thai/English
cases covering trivial QA, planning, bug root cause, architecture, repo recovery,
privacy-sensitive work, specialist work, verification, and negative/no-skill
input. The same real registry and canonical matcher are held constant while the
three policy profiles change.

The fixture records actual local latency and candidate payload size. It explicitly
marks provider tokens, cache tokens, billing, and model-answer quality as
**unavailable/not measured** because no model/provider is invoked. Catalog counts
must never be presented as provider context savings.

Current aggregate on `main@7fd0297d` + this patch:

| Profile | Candidates / 14 | Candidate JSON bytes | Auto-load hints | No-match cases |
|---|---:|---:|---:|---:|
| `native-minimal` | 0 | 28 | 0 | 0 (all disabled) |
| `balanced-on-demand` | 8 | 1,625 | 6 | 7 |
| `guided-when-proven` | 12 | 2,357 | 6 | 3 |

No provider or model was invoked. These are offline policy-layer and local
routing measurements, not an A/B benchmark of hosted-model correctness. Provider
tokens, cache tokens, billing, hosted latency, and model-answer quality are
**UNAVAILABLE/NOT_MEASURED**; no token, cost, or quality savings are inferred.

## Rollback

The new module and consumers are additive. Revert the WO commit to restore direct
`routing.route()` calls. No registry row, generated surface, external service, or
account-level plugin setting is changed by this policy layer.

## Phase A recovery evidence (2026-12-17)

Exact authority at review time: `origin/main@7fd0297d`,
`skills-registry.json` blob `ac2186aa29d086dc1d6bd7616e27f420be4f42f1`.
The policy PR does not change that base registry or its generated surfaces.

Read-only inventory (GitHub `origin/main`, the owner worktree, and the inspected
Windows local harness homes):

- **Registry:** 250 entries = 203 canonical (191 `auto` / 12 `manual`) + 47
  deprecated. Of 203 canonical entries, 23 have positive `triggers` and 180 have
  none; 2 canonical entries have `negative_triggers`. No entry has an `owner`
  field (0/250), so per-skill ownership is **UNKNOWN**; work ownership is tracked
  in `COLLAB.md` instead.
- **Git tree:** 1,254 tracked paths end in `/SKILL.md`, including 767 under
  `skills/_upstream/ecc/**` and 487 elsewhere (`.kilo`, `agent-skills`, `.agents`,
  and `skills`). Of the 1,254 paths, 238 match a registry `path` directly and
  1,016 do not (767 vendored upstream plus 249 other harness/vendored/unregistered
  paths). These are source/catalog counts, **not** runtime-loaded or
  provider-billed context.
- **Registry path integrity:** 238 entries point to tracked `SKILL.md` files and
  4 point to tracked agent markdown files (`code-reviewer`, `security-auditor`,
  `test-engineer`, `web-performance-auditor`). Eight entries point to no tracked
  file: one repository path (`skills/ecosystem/tdd-workflow/SKILL.md`), three
  `~/.claude/skills/...` paths, and four `~/.codex/skills/.system/...` paths.
  These are recorded as `INVENTORY_GAP`; this policy-only PR does not delete or
  rewrite them.
- **Runtime discovery/config inventory (Windows host, read-only):** user Codex
  skills directory: 2 entries, 1 symlink; user Agents skills directory: 289
  entries, 0 symlinks; user Claude skills directory: 1 symlink; user Kilo skills
  directory: 12 entries, 1 symlink. Repo-tracked harness surfaces include 47
  `SKILL.md` paths under `.kilo/skills`, 1 under `.agents/skills`, and 11 under
  `agent-skills`. The macOS runtime inventory was not reachable in this session:
  **UNKNOWN**.
- **Agent-specific discovery/routing surfaces:** Claude uses the
  `UserPromptSubmit` hook `scripts/hooks/check_a_route.py`; MCP-aware harnesses
  use the shared `awiki` `skill_route` tool in
  `scripts/lib/neural_spine_mcp.py`; harnesses without hooks use the model-read
  `wiki/A-ROUTER.md`; Kilo consumes generated `skills.paths` from
  `scripts/skills_registry/generated/kilo.skills-paths.json` through
  `gen_kilo_runtime.py`. `.codex/hooks` is a tracked symlink to `.claude/hooks`
  that materializes as a text placeholder on Windows `core.symlinks=false`.
  No account-level plugin was changed.
- **Hard dependencies:** `skills-registry.json` and the canonical
  `scripts/skills_registry/routing.py` matcher feed
  `routing_profiles.py`, which feeds the hook/MCP/cards/benchmark consumers.
  Deterministic governor hooks remain in `scripts/hooks/registry.py` and
  `scripts/hooks_runner.py`, outside every profile. The policy layer never reads
  a `SKILL.md` body.
- **Unavailable runtime telemetry:** actual invocation counts, per-session
  context-injection lengths, provider tokens/cache, hosted latency, billing, and
  model quality are **UNKNOWN/UNAVAILABLE** because no provider telemetry was
  available. The table's reference counts are bounded repository cross-reference
  proxies, and last-touch dates are Git metadata; neither proves runtime use.
- **External skill existence check:** Superpowers and pStack were not found in
  the repository, the inspected user Codex/Agents/Claude skill directories, or
  the inspected Codex plugin cache; no installation was invented. A cached
  external `engineering-suite-grill-me` plugin exists outside this workstream's
  authority. The repository canonical equivalent is `grill-with-docs`;
  `grill-me` and `grilling` remain deprecated aliases. No global/account plugin
  was edited.
- **Shortlist outcome:** the earlier Issue #76 shortlist (33 candidates, 2
  protected) was re-evaluated. No approved duplicate set exists at this SHA, so
  no deprecation/alias batch is executed and the dispositions below are
  recommendations, not registry mutations.

### Live shortlist matrix

The two protected entries are `awiki-brain-improvement-gate` and
`domain-modeling`. **Registry status/invocation/path** is the live registry
snapshot; **Recommended disposition** is not applied in this policy-only PR.
**Refs** is a bounded `git grep -l -F <name>` cross-reference count excluding
`skills-registry.json`, work orders, generated surfaces, the imported `.kilo`
mirror, `skills/_upstream`, and the skill's own path. **Last touch** is the last
Git commit date on `origin/main` for that path. Neither is runtime activation
evidence.


| Skill | Registry status / invocation | Path | Refs | Last touch | Recommended disposition (not applied) | Confidence / rationale | Rollback |
|---|---|---|---:|---|---|---|---|
| ai-regression-testing | canonical / auto | `skills/ecosystem/ai-regression-testing/SKILL.md` | 3 | 2026-05-24 | AUTO_ON_DEMAND | HIGH: referenced testing workflow | No file mutation |
| awiki-brain-improvement-gate | canonical / auto | `skills/claude-code/awiki-brain-improvement-gate/SKILL.md` | 2 | 2026-05-30 | KEEP_CORE | HIGH: required brain-change gate | No file mutation |
| awiki-creator-layer | canonical / auto | `skills/claude-code/awiki-creator-layer/SKILL.md` | 4 | 2026-05-30 | AUTO_ON_DEMAND | MEDIUM: cross-linked creator workflow | No file mutation |
| claude-api | canonical / auto | `skills/anthropic-skills/claude-api/SKILL.md` | 12 | 2026-06-09 | AUTO_ON_DEMAND | HIGH: referenced API guidance | No file mutation |
| crosspost | canonical / auto | `skills/ecosystem/crosspost/SKILL.md` | 8 | 2026-05-24 | AUTO_ON_DEMAND | HIGH: actively cross-linked content workflow | No file mutation |
| hook-suggest | canonical / auto | `skills/claude-code/hook-suggest/SKILL.md` | 6 | 2026-05-24 | AUTO_ON_DEMAND | MEDIUM: optional automation guidance | No file mutation |
| scrape-web | canonical / auto | `skills/wiki/scrape-web/SKILL.md` | 0 | 2026-06-29 | KEEP_ON_DEMAND | MEDIUM: zero refs is not deletion evidence | No file mutation |
| search-first | canonical / auto | `skills/ecosystem/search-first/SKILL.md` | 10 | 2026-05-24 | AUTO_ON_DEMAND | HIGH: broad cross-reference coverage | No file mutation |
| vite-patterns | canonical / auto | `skills/ecosystem/vite-patterns/SKILL.md` | 2 | 2026-05-24 | AUTO_ON_DEMAND | MEDIUM: specialist frontend guidance | No file mutation |
| clickhouse-io | canonical / auto | `skills/ecosystem/clickhouse-io/SKILL.md` | 6 | 2026-05-24 | AUTO_ON_DEMAND | HIGH: referenced data workflow | No file mutation |
| postgres-patterns | canonical / auto | `skills/ecosystem/postgres-patterns/SKILL.md` | 9 | 2026-05-24 | AUTO_ON_DEMAND | HIGH: referenced backend workflow | No file mutation |
| redis-patterns | canonical / auto | `skills/ecosystem/redis-patterns/SKILL.md` | 3 | 2026-05-24 | AUTO_ON_DEMAND | MEDIUM: referenced backend workflow | No file mutation |
| brand-guidelines | canonical / auto | `skills/anthropic-skills/brand-guidelines/SKILL.md` | 10 | 2026-06-09 | AUTO_ON_DEMAND | MEDIUM: optional design guidance | No file mutation |
| design-first-ui-prompting | canonical / auto | `skills/_upstream/mengto/agent-skills/ui/design-first-ui-prompting/SKILL.md` | 2 | 2026-07-26 | AUTO_ON_DEMAND | MEDIUM: specialist UI workflow | No file mutation |
| ask-matt | canonical / auto | `skills/mattpocock/ask-matt/SKILL.md` | 1 | 2026-07-05 | AUTO_ON_DEMAND | HIGH: referenced Matt Pocock entry point | No file mutation |
| codebase-design | canonical / auto | `skills/mattpocock/codebase-design/SKILL.md` | 9 | 2026-07-05 | AUTO_ON_DEMAND | HIGH: referenced design workflow | No file mutation |
| domain-modeling | canonical / auto | `skills/mattpocock/domain-modeling/SKILL.md` | 13 | 2026-07-05 | KEEP_CORE | HIGH: protected architecture/domain workflow | No file mutation |
| git-guardrails-claude-code | canonical / auto | `skills/mattpocock/git-guardrails-claude-code/SKILL.md` | 1 | 2026-07-05 | KEEP_CORE | HIGH: deterministic safety overlap; never weaken | No file mutation |
| improve-codebase-architecture | canonical / auto | `skills/mattpocock/improve-codebase-architecture/SKILL.md` | 4 | 2026-07-05 | AUTO_ON_DEMAND | HIGH: referenced architecture workflow | No file mutation |
| migrate-to-shoehorn | canonical / auto | `skills/mattpocock/migrate-to-shoehorn/SKILL.md` | 1 | 2026-07-05 | AUTO_ON_DEMAND | LOW: narrow migration specialist | No file mutation |
| resolving-merge-conflicts | canonical / auto | `skills/mattpocock/resolving-merge-conflicts/SKILL.md` | 1 | 2026-07-05 | AUTO_ON_DEMAND | MEDIUM: specialist recovery workflow | No file mutation |
| scaffold-exercises | canonical / auto | `skills/mattpocock/scaffold-exercises/SKILL.md` | 1 | 2026-07-05 | AUTO_ON_DEMAND | LOW: narrow education workflow | No file mutation |
| setup-matt-pocock-skills | canonical / auto | `skills/mattpocock/setup-matt-pocock-skills/SKILL.md` | 6 | 2026-07-05 | AUTO_ON_DEMAND | HIGH: referenced installation workflow, not auto-run | No file mutation |
| to-prd | canonical / auto | `skills/mattpocock/to-prd/SKILL.md` | 3 | 2026-07-05 | AUTO_ON_DEMAND | HIGH: referenced product workflow | No file mutation |
| blender-motion-state-inspection | canonical / auto | `skills/ecosystem/blender-motion-state-inspection/SKILL.md` | 1 | 2026-05-24 | MANUAL_SPECIALIST | HIGH: specialist visual tooling | No file mutation |
| motion-advanced | canonical / auto | `skills/ecosystem/motion-advanced/SKILL.md` | 7 | 2026-05-24 | AUTO_ON_DEMAND | MEDIUM: specialist motion workflow | No file mutation |
| slack-gif-creator | canonical / auto | `skills/anthropic-skills/slack-gif-creator/SKILL.md` | 3 | 2026-06-09 | MANUAL_SPECIALIST | HIGH: explicit media generation workflow | No file mutation |
| writing-great-skills | canonical / auto | `skills/mattpocock/writing-great-skills/SKILL.md` | 3 | 2026-07-05 | AUTO_ON_DEMAND | HIGH: referenced skill-authoring workflow | No file mutation |
| thai-address | canonical / auto | `skills/claude-thai/thai-address/SKILL.md` | 3 | 2026-05-24 | MANUAL_SPECIALIST | HIGH: owner-specific Thai domain | No file mutation |
| thai-customer-service | canonical / auto | `skills/claude-thai/thai-customer-service/SKILL.md` | 4 | 2026-05-24 | MANUAL_SPECIALIST | HIGH: owner-specific Thai domain | No file mutation |
| thai-id-validate | canonical / auto | `skills/claude-thai/thai-id-validate/SKILL.md` | 5 | 2026-05-24 | MANUAL_SPECIALIST | HIGH: owner-specific Thai domain | No file mutation |
| ito-basket-compare | canonical / auto | `skills/_upstream/ecc/skills/ito-basket-compare/SKILL.md` | 2 | 2026-05-28 | MANUAL_SPECIALIST | HIGH: trading/domain workflow | No file mutation |
| ito-market-intelligence | canonical / auto | `skills/_upstream/ecc/skills/ito-market-intelligence/SKILL.md` | 2 | 2026-05-28 | MANUAL_SPECIALIST | HIGH: trading/domain workflow | No file mutation |

## Staged integration decision

- This PR is policy-layer only: no registry row, generated surface, vendored
  source, global/account plugin, or skill body was deprecated, removed, or
  rewritten.
- The matrix dispositions are recommendations. No approved duplicate set exists
  at this SHA, and the only deprecated aliases already present (GrillMe ->
  `grill-with-docs`) were not duplicated or expanded.
- Canonical registry/generated-surface integration remains blocked by open PR
  #110/#111 and the historical active COLLAB rows `WO-AWIKI-SKILLECO-16` and
  `WO-AWIKI-TOKNIT-15`; this workstream did not bypass those ownership gates.
- The policy layer changes runtime eligibility and removes generic workflow
  forcing without destroying specialist or owner-specific knowledge. All 12
  existing manual specialists and the broader canonical catalog remain
  discoverable under the appropriate explicit profile.
- Physical deletion is not justified by zero grep references alone. It requires
  a separate reviewed and explicitly authorized scope, zero hard references,
  completeness/restore proof, Windows/macOS checks, and measured quality/cost
  evidence. Never delete vendored third-party source wholesale on registry
  evidence alone.
