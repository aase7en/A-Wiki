# WO-AWIKI-CLOUD-3A — Offline multi-model collaboration

Owner Codex, branch feat/cloud-collaboration-3a, base 7fd0297d. Initial authorization was offline only. See later phases below.
Scope per COLLAB. Reuse model_policy and existing ownership. No secrets, live calls,
paid fallback, external data, task store, push or deploy. Test first with fixtures.
Accept five mode plans, fail-closed diagnostics, budget checks and synthetic review.
Registry integration blocked on WO-AWIKI-SKILLECO-16 release. Review separately.

## Local handoff
Offline planner and doctor implemented. Ten unittest cases passed after initial
missing-module failure. Registry proposal validated in isolated checkout (14
surfaces, visibility 204/204). No live readiness established. Existing pytest
suites pending runner availability. Keep local claim until integration review.

## Owner-authorized continuation 3B
Codex took over SKILLECO-16 and the registration scope. Synthetic consultations only.
Codex owns independent fixture lanes A (count even integers), B (sum odd integers)
and C (integrate). External models have no file access or ownership. No PAYG.

Registration applied locally. Registry validation, 14 surfaces and 204 shared skills passed.
88 tests and 9 subtests passed. One-off HTTPS pilot, separate from offline CLI.
APEXIE initially 403 with urllib default, 200 with descriptive User-Agent.
Alibaba model listing loop exceeded 5 RPM; stopped. Cache one list per provider
and enforce shared rolling limits on discovery and inference before automation.
All following rows HTTP 200, exact requested model, seconds and input/output tokens.
- Alibaba default 0.86 39/12 pass; APEXIE default 25.93 39/16 pass.
- APEXIE council configured slots 1/2/4: 27.67 57/64, 6.91 61/64,
  13.50 39/64. All failed exact verification (expected 3). No consensus accepted.
- APEXIE lanes A/B slots 1/4: 25.63 46/32 and 18.61 28/43 pass (5,25).
No autonomous execution. Pending review. No publish.

## Phase 4 (user approved continuation, same owner and paths)
Add explicit live synthetic consultations, shared limits, independent council and
fixture lanes A/B. Keep planning offline. No external access to repositories.

APEXIE order 1/2/4 HTTP 200 numeric council passed all three (ms, input/output):
26270 67/76, 15907 67/218, 18139 49/165. Design collection 2/3 HTTP 200:
27936 78/380, 36179 79/1024 incomplete, 63845 62/947. No automatic retry.
Fixed partial design exit reporting and shortened challenger prompt after live run.
Review: minimum 3, fourth raises worker count by 33%, deadline resilience conditional.

## Mission phases 4–10
Codex continues existing scope. Independent PR #110 overlaps generated surfaces;
its automatic cross-provider fallback is ineligible. Regenerate on integration.
Lanes A/B cover synthetic input validation and test design. GPT verifies locally.

## Mission evidence and handoff
Local benchmark on synthetic cases. APEXIE only, nine successful completions,
532 input and 2231 output tokens. No native quota telemetry. Model slots 1,4,2
in configured order, not a permanent assignment. Durations are slowest call,
not end-to-end timings.

| Mode / case | Calls | Seconds | Result |
|---|---:|---:|---|
| direct / integer checks | 0 | unmeasured | local reference, no external cost |
| delegate / algorithm | 1 | 24.17 | ceil(17/4)=5 |
| parallel / tests | 2 | 27.37 | 33 and 0 outside [1,32] |
| council / design | 3 | 30.89 | 3 independent views; minimum 3, fourth adds slack but late failures can still miss |
| swarm / implementation | 2 | 32.38 | 2 accepted and 6 boundary cases |
| delegate / test-generation rounding | 1 | 33.48 | 34+33+33=100, verify final sum and spread <=1 |

First eight calls preceded final inventory/pin hardening. Final engineering
consultation used the pinned host and cached discovery path. Offline regression
98 passed including mock matrix and subprocess quota contention. No inference
savings claim. The local reference is cheaper for these small examples.
Sunday Estate isolated demo typecheck, 737 tests, build and budgets passed.
System Chromium sandbox enabled: 78/79 E2E passed; two expired entries violate
the invitation spec's single-match assumption. No product changes.
Registration and setup validated locally. Launch discovery in a new Cloud session
unverified. Keep live admission operator-controlled. Await PR review before merge.

PR #111 review of e7ae0865 blocked on plan membership, discovery budget and
failed responses allowing later batches. Added operator-attested exact lists,
checkout caps covering inventory and abort on unverified responses. RED→GREEN:
pytest cloud_collaboration/model_policy/provider_registry/council_room/skill_route_fallback
99 passed. No additional live requests. Require independent review of new HEAD.

PR review follow-up: independent pass on the three findings at 9c997bb4.
GitHub P2 portability and discovery failure findings fixed with a dedicated
exclusive SQLite transaction and cooldown on discovery failure. Regression
previously made two discovery attempts, now one. 100 targeted tests passed.
Final CI and exact-head review recorded on PR #111. No native Windows run.

Core CI failed at cc4e168f. Local isolated reproduction: test_skill_tiers
rejected manual invocation reserved for user-specific skills. Changed metadata
to auto in both canonical locations; live calls still require explicit admission.
Expanded skill and collaboration regression: 654 passed.
