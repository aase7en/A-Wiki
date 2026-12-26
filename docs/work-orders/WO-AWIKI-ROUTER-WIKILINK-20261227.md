# WO-AWIKI-ROUTER-WIKILINK-20261227
Status: CLAIMED — docs-only isolated branch; durable Git claim must be published before source mutation.
Owner: Codex Cloud Router (single bounded writer).
Lane/files: wiki/entities/ai-tools/a-wiki-skill-architecture.md; .wiki-graph.json; this work order; its own COLLAB.md claim row only.
Branch: docs/router-wikilink-20261227
Base: c454f8122a406da44a767604643b32c9cfbed275
Model tier: deterministic-executor, Codex subscription; no paid provider.

## Goal + acceptance
- Correct the existing unresolved `[[a-router]]` in wiki/entities/ai-tools/a-wiki-skill-architecture.md to the existing canonical wiki/A-ROUTER.md.
- Reproduce graph baseline: 577 nodes / 1851 edges / 41 broken. Regenerate only .wiki-graph.json using existing local generator; expected 577 / 1851 / 40. Prove exactly this edge becomes resolved, no unrelated node/link changes. If generator reveals a different baseline or extra required generated surfaces, stop and record exact mismatch before changing any extra file.
- Do not edit wiki/A-ROUTER.md; other open PRs touch this target. No overlapping registry, Rabies, conductor or handoff work.
- No source/runtime/security/clinical/personal-data/secret changes. No install, external service calls, direct main mutation, merge or deployment.

## Reference pattern
Use canonical supported wikilink or appropriately relative Markdown link to existing target. Preserve the source paragraph and only change that link. Inspect existing resolver rules rather than guessing.

## Steps
1. Verify exact main base and durable current branch claim/owner, one writer.
2. Compute existing graph baseline using isolated scratch output (no production artifacts).
3. Change only the broken source link. Regenerate existing .wiki-graph.json.
4. Verify exact graph delta and ordinary docs checks. Append actual checkpoint with commands/results and artifact hashes. Stop if out-of-scope generated changes needed.
5. Handoff isolated branch for independent exact-head review; no merge. Rollback by reverting own branch commit only.

## Verify commands
- python scripts/build-wiki-graph.py --output <isolated scratch> --quiet (baseline comparison)
- python scripts/build-wiki-graph.py --quiet (only after authorized single link edit)
- python scripts/gen-index.py --check --no-chain
- python scripts/check-privacy.py
- git diff --check; exact changed path and graph stats/edges review.
- Hosted CI may be gated by existing billing; report actual local checks only.

## Checkpoint log
- 2026-12-27: Supervisor verified remote base, disjoint open PR scopes and full-history checkout; conductor generation 1 local claim issued. Publish claim first before source mutation. Actual implementation/test NOT_RUN.
- [2026-12-27] Claim generation 1 durable branch head 8650160be784c47317a6ab9b31b7a97690d08ace, exact owner Codex Cloud Router, clean full-history worktree. Attempted Codex subscription CLI in bounded scope; it failed to initialize app-server (read-only filesystem) before any mutation. Supervisor then performed deterministic fallback on the same isolated claim (no concurrent actor): local graph regeneration reproduced 577 nodes/1851 edges/41 broken, identical node and edge arrays. Corrected [[a-router]] to [[A-ROUTER]], regenerated graph: 577/1851/40, identical nodes, exactly one edge replacement from unresolved a-router to wiki/A-ROUTER.md. Verified gen-index --check --no-chain exit 0, check-privacy exit 0, git diff --check exit 0. Graph blob 00ed9a1c6d7baf237b80c6204e288b2b64a66e89; source blob 724c8da3caa498dafef77666772c0e7b56bb0355. No target/runtime changes or hidden data. Next: exact-head draft PR and independent review; hosted CI status not claimed. Do not merge.
