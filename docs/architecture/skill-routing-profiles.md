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
Work Order/claim.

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
