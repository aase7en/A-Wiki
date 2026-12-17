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

## Resolution precedence

Highest priority first:

1. explicit API/CLI/MCP `profile`
2. `AWIKI_SKILL_PROFILE_PROJECT_<SLUG>`
3. `AWIKI_SKILL_PROFILE_TASK_<SLUG>`
4. `AWIKI_SKILL_PROFILE_MODEL_<SLUG>`
5. `AWIKI_SKILL_PROFILE_AGENT_<SLUG>`
6. global `AWIKI_SKILL_PROFILE`
7. default `balanced-on-demand`

Slugs are case-insensitive and strip punctuation: `codex-cli` becomes `CODEXCLI`.
Unknown explicit values raise a programmer error. Unknown environment values
fail closed to `native-minimal`, which disables optional discovery but does not
disable hard hooks.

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
  `model`, `task`, and `project` arguments
- compact cards: `scripts/skill-cards.py --query ... --profile ...`
- offline benchmark: `scripts/skill-diet-benchmark.py --json`

Every selection can expose `profile`, `profile_source`, `reason`,
`auto_load_candidate`, a bounded body pointer, and bounded skip reasons. A
candidate remains a suggestion, never permission to execute a skill or bypass a
Work Order/claim. Skills declared with `invocation: manual` never receive
`auto_load_candidate`, even when an explicit trigger surfaces them under
`guided-when-proven`; they still require explicit invocation.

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

These are policy-layer measurements, not an A/B benchmark of answer correctness.

## Rollback

The new module and consumers are additive. Revert the WO commit to restore direct
`routing.route()` calls. No registry row, generated surface, external service, or
account-level plugin setting is changed by this policy layer.

## Phase A recovery evidence (2026-12-17)

Exact authority at review time: `origin/main@7fd0297d`, registry blob
`ac2186aa29d086dc1d6bd7616e27f420be4f42f1`; 250 registry rows, 203 canonical
(191 auto / 12 manual), 47 deprecated, 23 with positive triggers. The registry
count is not a provider-context measurement.

External-harness read-only check:

- Superpowers: not found in the repo, Codex skills, Agents skills, Claude skills,
  or the inspected Codex plugin cache. No installation was invented.
- pStack: likewise not found in those surfaces. No installation was invented.
- GrillMe: an external cached `engineering-suite-grill-me` plugin exists and is
  outside this change's authority. The repo's canonical equivalent is
  `grill-with-docs`; `grill-me` and `grilling` are already deprecated aliases.
- Thai, pharmacy, hospital, ENV, IoT, trading, research, and other owner-specific
  domain skills remain discoverable. No global/account plugin was edited.

### Live shortlist matrix

The previous Issue #76 shortlist was re-evaluated against the current tree. The
two protected entries are `awiki-brain-improvement-gate` and `domain-modeling`.
"Refs" means bounded repository references outside generated surfaces and Work
Orders; it is usage evidence, not proof of runtime invocation.

| Skill | Refs / last touch | Decision | Confidence / rationale | Rollback |
|---|---:|---|---|---|
| ai-regression-testing | 14 / 2026-05-24 | AUTO_ON_DEMAND | HIGH: referenced testing workflow | No file mutation |
| awiki-brain-improvement-gate | 1 / 2026-05-30 | KEEP_CORE | HIGH: required brain-change gate | No file mutation |
| awiki-creator-layer | 3 / 2026-05-30 | AUTO_ON_DEMAND | MEDIUM: cross-linked creator workflow | No file mutation |
| claude-api | 19 / 2026-06-09 | AUTO_ON_DEMAND | HIGH: referenced API guidance | No file mutation |
| crosspost | 36 / 2026-05-24 | AUTO_ON_DEMAND | HIGH: actively cross-linked content workflow | No file mutation |
| hook-suggest | 3 / 2026-05-24 | AUTO_ON_DEMAND | MEDIUM: optional automation guidance | No file mutation |
| scrape-web | 0 / 2026-06-29 | KEEP_ON_DEMAND | MEDIUM: scraped-ref zero is not deletion evidence | Source remains in Git |
| search-first | 46 / 2026-05-24 | AUTO_ON_DEMAND | HIGH: broad cross-reference coverage | No file mutation |
| vite-patterns | 4 / 2026-05-24 | AUTO_ON_DEMAND | MEDIUM: specialist frontend guidance | No file mutation |
| clickhouse-io | 28 / 2026-05-24 | AUTO_ON_DEMAND | HIGH: referenced data workflow | No file mutation |
| postgres-patterns | 42 / 2026-05-24 | AUTO_ON_DEMAND | HIGH: referenced backend workflow | No file mutation |
| redis-patterns | 5 / 2026-05-24 | AUTO_ON_DEMAND | MEDIUM: referenced backend workflow | No file mutation |
| brand-guidelines | 6 / 2026-06-09 | AUTO_ON_DEMAND | MEDIUM: optional design guidance | No file mutation |
| design-first-ui-prompting | 4 / 2026-07-26 | AUTO_ON_DEMAND | MEDIUM: specialist UI workflow | No file mutation |
| ask-matt | 30 / 2026-07-05 | AUTO_ON_DEMAND | HIGH: referenced Matt Pocock entry point | No file mutation |
| codebase-design | 22 / 2026-07-05 | AUTO_ON_DEMAND | HIGH: referenced design workflow | No file mutation |
| domain-modeling | 30 / 2026-07-05 | KEEP_CORE | HIGH: protected architecture/domain workflow | No file mutation |
| git-guardrails-claude-code | 3 / 2026-07-05 | KEEP_CORE | HIGH: deterministic safety overlap; never weaken | No file mutation |
| improve-codebase-architecture | 20 / 2026-07-05 | AUTO_ON_DEMAND | HIGH: referenced architecture workflow | No file mutation |
| migrate-to-shoehorn | 3 / 2026-07-05 | AUTO_ON_DEMAND | LOW: narrow migration specialist | No file mutation |
| resolving-merge-conflicts | 4 / 2026-07-05 | AUTO_ON_DEMAND | MEDIUM: specialist recovery workflow | No file mutation |
| scaffold-exercises | 3 / 2026-07-05 | AUTO_ON_DEMAND | LOW: narrow education workflow | No file mutation |
| setup-matt-pocock-skills | 27 / 2026-07-05 | AUTO_ON_DEMAND | HIGH: referenced installation workflow, not auto-run | No file mutation |
| to-prd | 27 / 2026-07-05 | AUTO_ON_DEMAND | HIGH: referenced product workflow | No file mutation |
| blender-motion-state-inspection | 4 / 2026-05-24 | MANUAL_SPECIALIST | HIGH: specialist visual tooling | No file mutation |
| motion-advanced | 10 / 2026-05-24 | AUTO_ON_DEMAND | MEDIUM: specialist motion workflow | No file mutation |
| slack-gif-creator | 3 / 2026-06-09 | MANUAL_SPECIALIST | HIGH: explicit media generation workflow | No file mutation |
| writing-great-skills | 11 / 2026-07-05 | AUTO_ON_DEMAND | HIGH: referenced skill-authoring workflow | No file mutation |
| thai-address | 2 / 2026-05-24 | MANUAL_SPECIALIST | HIGH: owner-specific Thai domain | No file mutation |
| thai-customer-service | 2 / 2026-05-24 | MANUAL_SPECIALIST | HIGH: owner-specific Thai domain | No file mutation |
| thai-id-validate | 2 / 2026-05-24 | MANUAL_SPECIALIST | HIGH: owner-specific Thai domain | No file mutation |
| ito-basket-compare | 7 / 2026-05-28 | MANUAL_SPECIALIST | HIGH: trading/domain workflow | No file mutation |
| ito-market-intelligence | 7 / 2026-05-28 | MANUAL_SPECIALIST | HIGH: trading/domain workflow | No file mutation |

## Staged integration decision

- No registry, catalog, or vendored source was deleted or deprecated in this PR.
- The policy layer changes runtime eligibility and removes generic workflow forcing
  without destroying specialist or owner-specific knowledge.
- Previously deprecated GrillMe aliases remain aliases to `grill-with-docs`; no
  second canonical entry was created.
- Physical deletion is not justified by zero grep references alone. It requires a
  separate authorized scope, zero hard references, restore proof, Windows/macOS
  checks, and measured quality/cost evidence.
