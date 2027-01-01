# WO-AWIKI-96-CATALOG-IDENTITY: Preserve exact advertised free variant IDs
Status: Draft review
Lane/files: scripts/update-model-roster.sh; tests/test_model_roster_catalog_identity.py; this work order; exact COLLAB.md claim row.
Branch: fix/issue-96-catalog-identity
Issue: #96 (source-only remediation)
Model tier: primary review

## Brain Gate
- Gain: eliminate fabricated catalog variant IDs and avoid newly activating unverified static tier defaults when the catalog is sparse.
- Shape and weight: narrow existing generator guard with regression tests; no dependency or new runtime surface.
- Safety: synthetic catalog inputs only; no secrets, network provider calls, live routing or roster writes.
- Verify: regression tests, related existing tests, Bash syntax, privacy and preflight checks.

## Acceptance criteria
- Only exact advertised IDs ending in `:free` and satisfying the existing free-price predicate enter ranked candidates; never append a suffix to a base ID.
- If filtering leaves zero variants or an incomplete tier set (no Tier1, no reasoning Tier2, fewer than two distinct Tier3 IDs), the Python generator fails before output. Its existing shell failure branch preserves the previous roster.
- Keep ranking logic and existing unconditional Tier3 fallback2 / pinned candidate behavior unchanged. This is not a proof of entitlement, current provider availability, shell safety, or universal billing safety. Do not adopt a live generated roster.
- Synthetic tests must fail on the pinned base and pass on the candidate. No invocation of the live shell updater, provider, or real configuration.
- Draft PR only; merge/production and any actual model routing change are separate decisions.

## Steps and rollback
1. Establish exact issue, base, disjoint claim, branch and source/test scope.
2. Run regression tests against the original generator; preserve RED evidence.
3. Apply minimal identity/fail-closed guard; run GREEN and related tests; independent review.
4. Publish source-only draft, verify exact branch and CI. Keep claim until accepted/reconciled. Revert only this isolated patch if rejected; never modify main or actual roster.

## Verify commands
- `bash -n scripts/update-model-roster.sh`
- `python -m pytest -q tests/test_model_roster_catalog_identity.py tests/test_model_intel_and_skillopt.py tests/test_provider_registry.py`
- `python scripts/check-privacy.py`, `python scripts/agent-preflight.py --skip-remote`, `git diff --check`.

## Checkpoint log
- 2027-01-01: Owner approved isolated source/test Draft. Base `c454f8122a406da44a767604643b32c9cfbed275`; exact claim generation 1 remotely confirmed `30a06635dff082d1493352a915ede910eda2595c`. Nine open PR paths and seven shared COLLAB changes checked; exact row/path disjoint (future merge may require shared-file reconciliation).
- Root cause: prior generator adds `:free` to bare zero-priced model IDs without verifying the advertised variant. Review of first candidate found that stricter selection could newly trigger legacy static fallbacks when sparse. Revised candidate refuses incomplete tier sets before output.
- Actual isolated Python 3.12 / pytest: new tests baseline 6 failed, 2 passed; candidate plus related tests 30 passed. Bash syntax passed. No provider, live updater, actual model/config change or credential access.
- Independent reviewer reconstructed and hashed exact source and test, approved with zero new blocking issues. The sparse fallback issue is closed; pre-existing unconditional paid defaults, malformed-ID and duplicate-ranking limitations remain outside this scope. Privacy check and isolated preflight passed (optional private data layer absent; no live setup).
