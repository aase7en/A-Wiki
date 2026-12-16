---
name: dynamic-model-router
description: Dynamic OpenAI-compatible model router using Python 3.9+ stdlib only. Queries live /models endpoints (Apexie primary with strict free_only policy -> Alibaba Token Plan automatic fallback), ranks candidates with family-relative version scoring and optional Artificial Analysis benchmark overlay, and verifies liveness via HTTP 200 /chat/completions probes cached for 30 minutes.
domain: [ai-ops, engineering]
lifecycle_phase: meta
category: delegation
version: 1.0.0
status: canonical
invocation: auto
---

# Dynamic Model Router (`dynamic-model-router`)

Selects a live, verified OpenAI-compatible chat/text model at runtime with **zero hardcoded model winners** and **zero third-party Python dependencies** (Python 3.9+ stdlib only).

## Provider Chain & Failover Policy

1. **Primary — Apexie (`apexie`)**
   - Default policy: `free_only=True` (fail-closed: only models with explicit `is_free: true` and chat/token category are eligible; use `--allow-paid` only when explicitly requested).
   - Env vars: `APEXIE_PACKAGE_BASE_URL` (default `https://api.apexie.online/v1`), `APEXIE_PACKAGE_API_KEY`.
2. **Fallback — Alibaba Token Plan (`alibaba`)**
   - Automatically used when Apexie `/models` fails, yields zero eligible free chat models, or every probed Apexie free candidate fails the HTTP 200 `/chat/completions` liveness check.
   - Env vars: `ALIBABA_TOKEN_PLAN_BASE_URL` (default `https://token-plan.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1`), `ALIBABA_TOKEN_PLAN_API_KEY`.

Non-chat and meta models (`Image`, `Video`, `Audio`, `TTS`, `ASR`, `Embedding`, `Rerank`, `wan*`, `happywan`, `auto`, `decision-model`) are filtered out automatically before ranking.

## Ranking Algorithm

### 1. Family-Relative Version Scoring
Raw version numbers differ across families (for example, GLM v5.x vs Qwen v4.x vs Nemotron v3.x). Each model ID is parsed into `(family, version_tuple, date_revision, params_b, tier)` and normalized **within its own family**:
- Latest version/revision in a family gets `family_version_score = 1.0`.
- Older versions in the same family scale linearly down to `0.0`.
- Single-model families score `1.0` so they are never penalized against families with older legacy entries.

### 2. Task-Aware Composite Score
Supports `--task general|coding|reasoning|fast`:
- `heuristic = 0.38 * family_version_score + 0.44 * tier_task_score + 0.12 * size_score + 0.06 * freshness_score`
- `fast` favors `flash`/`Fast`/lightweight models; `coding` and `reasoning` favor `frontier` (`ultra`/`max`/`pro`/`sol`/`200B+`) and `Coding`/`Reasoning` categories.

### 3. Artificial Analysis Benchmark Overlay (Optional)
Provide empirical benchmarks via `--aa-file <path>`, `ARTIFICIAL_ANALYSIS_FILE`, or live API key `ARTIFICIAL_ANALYSIS_API_KEY` (queries `https://artificialanalysis.ai/api/v2/data/llms/models`):
- Accepts both official Artificial Analysis API v2 JSON (`{"data": [{"slug", "evaluations", "median_output_tokens_per_second", ...}]}`) and flat JSON overlays (`{"model-id": {"intelligence_index", "coding_index", "math_index", "speed_tps", "ttft_s"}}`).
- Matches provider-prefixed IDs (`bedrock/...`, `deepseek-ai/...`, `zai-org/...`, `nvidia/...`) via normalized slug matching.
- Matched models blend `0.55 * heuristic + 0.45 * aa_task_score`; unmatched models retain their `heuristic` score cleanly.

## HTTP 200 Probe + 30-Minute Cache

- Probes `POST {base_url}/chat/completions` (`max_tokens=4`, `temperature=0`) with an explicit `User-Agent: dynamic-model-router/1.0` header.
- Requires **HTTP 200**, valid JSON, no top-level `"error"` object, and non-empty `"choices"`.
- Both `/models` catalogs and positive/negative probe results are atomically cached for **1800 seconds (30 minutes)** at `~/.cache/dynamic-model-router/cache.json` (override via `--cache-file`, `DYNAMIC_MODEL_ROUTER_CACHE`, or `--cache-ttl`).
- **Secret safety:** API keys are never written to cache, stdout, or stderr.

## Quick Usage

Run the bundled stdlib script (`scripts/router.py`):

```bash
# Route best live model (Apexie free_only -> Alibaba fallback) as JSON
python3 scripts/router.py route --task general --json

# Task-specific routing
python3 scripts/router.py route --task coding --json
python3 scripts/router.py route --task fast --json
python3 scripts/router.py route --task reasoning --json

# Overlay Artificial Analysis benchmarks from a local file
python3 scripts/router.py route --task coding --aa-file ./aa-benchmarks.json --json

# Inspect ranked candidates without running chat probes
python3 scripts/router.py list --provider auto --task general --json

# Force fresh /models fetch + fresh HTTP 200 probe (bypass 30-min cache)
python3 scripts/router.py route --refresh --json

# Probe a specific provider + model
python3 scripts/router.py probe --provider alibaba --model qwen4-max --json

# Inspect or clear cache
python3 scripts/router.py cache --show --json
python3 scripts/router.py cache --clear
```

## Python API Usage

```python
from pathlib import Path
from scripts.router import ModelRouter, load_aa_overlay, provider_configs_from_env

apexie, alibaba = provider_configs_from_env(allow_paid=False)
aa_overlay = load_aa_overlay()
router = ModelRouter(apexie=apexie, alibaba=alibaba, aa_overlay=aa_overlay)

decision = router.route(task="coding")
print(decision.provider, decision.model_id, decision.base_url)
```
