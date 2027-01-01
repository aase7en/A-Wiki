# COLLAB — Multi-agent coordination (มาตรฐาน A-Wiki cross-agent-work-orders)

> Agent ทุกตัว (Claude/Codex/Cursor/Antigravity/ZCode/Hermes/Kilo/...) อ่านไฟล์นี้
> ก่อนเริ่มงานใน repo นี้ · Protocol เต็ม: A-Wiki `docs/protocols/cross-agent-work-orders.md`

## Lanes (ปรับตาม repo — ตัวอย่าง 2 เลน เพิ่มได้ตามจำนวน agent)

| Lane | ธีมงาน | ไฟล์ที่เป็นเจ้าของ | ห้ามแตะ |
|---|---|---|---|
| migration | A-Wiki vNext migration (phases, work orders, review flow) | `docs/migration/**`, `refactor/*` branches | ไฟล์ของเลนอื่น |
| hook-engine | hooks/registry/runner/provider adapters | `scripts/hooks/**`, `scripts/hooks_runner.py`, `scripts/cline-hooks/**`, `.claude/settings.json`, `.codex/hooks.json`, `.gemini/settings.json` | ไฟล์ของเลนอื่น |
| governance | protocols/claims/COLLAB/continuity | `COLLAB.md`, `docs/protocols/**`, `AGENTS.md` (แก้ต่อเมื่อมีสิทธิ์ตาม Iron Law #5) | ไฟล์ของเลนอื่น |
| wiki-knowledge | wiki pages + generated surfaces | `wiki/**`, `.wiki-graph.json`, `brain-map.canvas` | `scripts/**`, `docs/migration/**` |
| infra-CI | workflows, security/health scanners, baselines | `.github/workflows/**`, `scripts/security/**`, `scripts/health/**` | ไฟล์ของเลนอื่น |

**Hotspot files (แก้ทีละ agent ตามที่ระบุ):** `AGENTS.md` · `skills-registry.json` · `.claude/settings.json` · `.github/workflows/ci-core.yml` · `scripts/security/baseline.txt` — แก้ได้เฉพาะผู้ถือ claim ที่ระบุไฟล์เหล่านี้ใน scope

## In-progress claims (Rule 1 — claim ก่อนทำ, ปลดใน commit ของ chunk เอง)

| Chunk/WO | Agent | Claimed | Scope (files) | Branch / PR |
|---|---|---|---|---|
| ✅ **DONE 2026-09-04: G6FA592 gh-pages-sync evidence closure** — blob `f25656b3` identical (main = origin/gh-pages = origin/main = worktree = live site); deploy `e2ad9c63` 2026-07-17, workflow `pages-deploy.yml` run `29948330150` last success; duplicate `deploy-awiki-live.yml` already retired `8ff7d8fd` 2026-08-17 (nothing to delete); session-memory TODOs closed. Evidence-only — no tracked-file mutation beyond this row. | GLM/ZCode | 2026-09-04 | done | main |
| ✅ **DONE 2026-09-04: TD6088B wiki conflict-marker corruption fix** — resolved nested stash-conflict blocks in 6 nested CLAUDE.md (-10 lines each, clean date line kept); new guard `tests/test_no_conflict_markers.py` (RED→GREEN); full-tree `git grep '^<<<<<<< '` clean. Origin traced to c343542c era broken auto-commit. | GLM/ZCode | 2026-09-04 | done | main |
| ✅ **DONE 2026-12-02: Issue #58 claim authority convergence** — historical PR #67 merged as `4c817f2d`; administrative closeout under PR #101 review/merge gate; original scope retained in Git history; authorization/evidence #58 comments 7339158627, 7339276965 | chatgpt-sol | 2026-09-27 | done | fix/issue-58-claim-convergence |
| ✅ DONE 2026-11-11: WO-AWIKI-76-01 Compact Skill Cards — merged PR #77 as `f17ec316`; independent review + CI PASS; claim released | ChatGPT A-Conductor | 2026-11-09 | NEW scripts/skills_registry/skill_cards.py; NEW scripts/skill-cards.py; NEW tests/test_skill_cards.py; NEW docs/work-orders/WO-AWIKI-76-01-skill-cards.md; COLLAB.md claim row only | feat/76-compact-skill-cards |
| ✅ DONE 2026-11-11: WO-AWIKI-PIPE-01 — merged PR #79 as `fe1484fa`; review BLOCK→repair×2→APPROVE; post-main CI success; claim released | GLM (Kilo) | 2026-11-11 | NEW conductor/pipeline.py; conductor/cli.py pipeline wiring; NEW tests/test_conductor_pipeline.py; NEW docs/work-orders/WO-AWIKI-PIPE-01-conductor-pipeline-status.md; COLLAB.md claim row + WO-AWIKI-76-01 done marker | feat/conductor-pipeline-status |
| ✅ DONE 2026-11-12: WO-AWIKI-DEFUDDLE-01 — merged PR #80 as `7d5304dd`; review reproduce-and-verify + metric correction cycle; post-main CI success; claim released | GLM (Kilo) | 2026-11-11 | NEW tests/fixtures/defuddle/*.html (3 fixtures); NEW docs/work-orders/WO-AWIKI-DEFUDDLE-01-defuddle-evaluation.md; COLLAB.md claim row + WO-AWIKI-PIPE-01 done marker | feat/defuddle-evaluation |
| ✅ DONE 2026-11-12: WO-AWIKI-DEFUDDLE-02 — merged PR #81 as `0ab8790b`; review BLOCK(3×P2)→repair→APPROVE; CI 3/3; claim released | GLM (Kilo) | 2026-11-12 | scripts/wiki/scrape-advanced.py (additive defuddle tier+adapter only); NEW tests/test_scrape_defuddle.py; NEW docs/work-orders/WO-AWIKI-DEFUDDLE-02-defuddle-integration.md; COLLAB.md claim row + WO-AWIKI-DEFUDDLE-01 done marker | feat/defuddle-integration |
| ✅ DONE 2026-11-12: WO-AWIKI-INGEST-03 — merged PR #82 as `95074b38`; dual-engine review (GLM 4 findings + Terra 2 findings) all repaired; post-main CI success; claim released | GLM (Kilo) | 2026-11-12 | scripts/wiki/ingest-source.py additive hash+source_url+dedup+dry-run; tests/test_ingest_source.py additive class; NEW docs/work-orders/WO-AWIKI-INGEST-03-hash-dedup-dryrun.md; COLLAB.md claim row | feat/ingest-hash-dedup |
| ✅ DONE 2026-11-13: WO-AWIKI-INGEST-04 — merged PR #83 as `29dc5852`; terra 4-round review to APPROVE; post-main CI success; claim released | GLM (Kilo) | 2026-11-13 | scripts/wiki/scrape-advanced.py additive sidecar-original-html when defuddle wins; tests/test_scrape_defuddle.py additive class; NEW docs/work-orders/WO-AWIKI-INGEST-04-extraction-sidecar.md; COLLAB.md claim row + WO-AWIKI-INGEST-03 done marker | feat/defuddle-sidecar |
| ✅ DONE 2026-11-13: WO-AWIKI-SCRAPE-05 — merged PR #84 as `debe6653`; terra 4-round review (BLOCK×3→APPROVE) incl. pollution purge; CI 3/3; claim released | GLM (Kilo) | 2026-11-13 | scripts/wiki/scrape-advanced.py fix dead save-raw flag via path-override semantics; tests/test_scrape_advanced.py additive class; NEW docs/work-orders/WO-AWIKI-SCRAPE-05-save-raw-flag.md; COLLAB.md claim row + WO-AWIKI-INGEST-04 done marker | feat/save-raw-fix |
| ✅ DONE 2026-11-13: WO-AWIKI-TITLE-06 — merged PR #85 as `05931fbf`; terra 6-round review to APPROVE; CI 3/3; post-main CI success; claim released | GLM (Kilo) | 2026-11-13 | ingest-source binary refuse-hard + filename-stem title; tests; WO doc; SCRAPE-05 done marker | feat/markitdown-refuse |
| ✅ DONE 2026-11-13: WO-AWIKI-HYGIENE-07 — merged PR #86 as `efa80a72`; terra 7-round review to APPROVE; CI 3/3; post-main CI success; claim released | GLM (Kilo) | 2026-11-13 | test-pollution fixes: skills_service byte-restore; user_journey regen guard; hygiene guard test; WO doc; TITLE-06 done marker | feat/suite-hygiene |
| ✅ DONE 2026-11-13: WO-AWIKI-KILOSURF-08 — merged PR #87 as `efdce5c5`; terra 8-round review to APPROVE; CI 3/3; post-main CI success; claim released | GLM (Kilo) | 2026-11-13 | kilo runtime surface: regen syncs .kilo/kilo.jsonc skills.paths from registry; generator + RED test; WO doc; HYGIENE-07 done marker | feat/kilo-runtime-surface |
| ✅ DONE 2026-11-13: WO-AWIKI-KILOTPL-09 — merged PR #88 as `abff292a`; terra 5-round review to APPROVE; CI 3/3; post-main CI success; runbook executed (Mac render verified, Windows pulled via safe backup); claim released | GLM (Kilo) | 2026-11-13 | kilo template de-hardcode: __SKILLS_PATHS__ token rendered from generated kilo.skills-paths.json; render fail-loud without generated; tests; WO doc; KILOSURF-08 done marker | feat/kilo-template-registry |
| ✅ DONE 2026-11-14: WO-DRIVE-LAYOUT-20260930 — merged PR #68 as `9a90a821`; rebased; GLM dual-engine review BLOCK→repairs→APPROVE; CI 3/3; privacy leak in stale claim row purged; claim released | GPT-5.6-Sol → GLM (Kilo) triage | 2026-11-14 | drive layout scrubbed to <HOSPITAL> placeholders; scripts/hooks/tests aligned; see WO-DRIVE-LAYOUT-20260930.md | chore/drive-layout-cleanup-20260930 |
| ✅ DONE 2026-11-14: AER-20260910 — merged PR #59 as `423bfdef`; rebased; GLM review BLOCK(row-format)→fix→APPROVE; CI 3/3; claim released | GPT-5.6-Sol → GLM (Kilo) triage | 2026-11-14 | docs plan/research/WO evidence-native phases; DRIVE-LAYOUT done marker; KILOTPL-09 disclosure | docs/agent-evidence-roadmap-20260910 |
| ✅ DONE 2026-11-14: A-2.5DAnimation skill registration — merged PR #69 as `b4e6fe75`; rebased; GLM review APPROVE (INFO-only); CI 3/3; claim released | GPT-6 → GLM (Kilo) triage | 2026-11-14 | A-2.5DAnimation skill v0.5.0 + commands doc; tier auto; claim released | docs/a-25d-animation-skill-20261028 |
| ✅ DONE 2026-11-14: A-SECURITY-CLOUDFLARE-UPSTREAM-20260921 — merged PR #65 as `790ad612`; rebased; GLM review APPROVE (2×P2 repaired: dup rows collapsed, surfaces regenerated); CI 3/3; post-main CI success 43651589634; claim released | GPT-5.6-Sol → GLM (Kilo) triage | 2026-11-14 | a-security skill (Cloudflare upstream, pinned c1c8a8c1) + refresh script + commands doc; tier auto | feat/a-security-cloudflare-upstream |
| ✅ DONE 2026-11-15: SKILLECO-10 — merged PR #92 as `a11b8773`; GLM review BLOCK(regen+tests)→repairs→APPROVE; PR CI 3/3 (run 43705645499); post-main Core failed on pre-existing env-coupled test → fixed by WO-AWIKI-CIHERM-11; claim released | GLM (Kilo) | 2026-11-15 | register adapted caveman+ponytail skills; extend token-optimization triggers; commands docs; WO doc; tests | feat/skill-eco-auto-on-demand |
| ✅ DONE 2026-11-16: CIHERM-11 — merged PR #94 as `2c1a5139`; GLM reviewer APPROVE (foreground re-review, empirically proved ref-independence); CI 3/3; post-main Core success 43812966860; claim released | GLM (Kilo) | 2026-11-16 | hermetic claims CLI test via --repo-root; decouple from runner ref topology; WO doc; SKILLECO-10 done marker | fix/ci-hermetic-claims-test |
| ✅ DONE 2026-11-16: CIHERM-12 — merged PR #97 as `7f2cac5a`; GLM reviewer APPROVE (empirical fresh-clone proof); CI 3/3; post-main Core success 43893195182; claim released | GLM (Kilo) | 2026-11-16 | fresh-clone FTS self-build fixture (tests/conftest.py session autouse _ensure_wiki_index); WO doc; CIHERM-11 done marker | fix/fresh-clone-fts-index |
| ✅ DONE 2026-11-17: SKILLECO-14 — merged PR #98 as `a840da92`; GLM reviewer APPROVE (all claims independently reproduced); CI 3/3; post-main Core success 44012051877; quarantine-evidence round delivered to #76 (issuecomment-6937913752); claim released | GLM (Kilo) | 2026-11-17 | A/B token fixtures (12 pairs thai/english × verbose/compact); shared tokenizer_cost lib; token-ab-measure.py UNKNOWN-billing disclosure; 6 contract tests; scoped gitignore negations | feat/token-ab-fixtures |
| ✅ DONE 2026-12-21: WO-AWIKI-TOKNIT-15 — implementation already merged in PR #99 as `ea7cd3f1`; canonical claim closeout only | GLM (Kilo) | 2026-11-17 | done | fix/format-cost-p3-nits |
| ✅ DONE 2026-12-21: WO-AWIKI-SKILLECO-16 — negative-trigger implementation already merged by PR #100 as `5ea103b7`; release residual routing/test/WO claim only after Registry moved separately in #117 | GLM (Kilo) | 2026-11-17 | done | feat/negative-triggers |
| WO-AWIKI-SKILLECO-DIET-01 | codex | 2026-12-21 | skills-registry.json | codex/skill-diet-phase-d-registry-76 |
| WO-AWIKI-RABIES-SOURCE-20261204 | ChatGPT | 2026-12-04 | skills/awiki/a-rabies-report/SKILL.md; docs/work-orders/WO-AWIKI-RABIES-SOURCE-20261204.md | docs/rabies-source-authority-20261204 |
| ✅ DONE 2026-12-08: WO-AWIKI-PREFLIGHT-BRANCH-CONTRACT — merged PR #104 as `81e3dfe34` (admission) and PR #105 as `da5f6a42` (implementation); independent exact-head review + CI PASS; post-main CI success; claim released | GLM (Kilo) | 2026-12-07 | scripts/agent-preflight.py; tests/test_agent_preflight_branch_contract.py; tests/test_agent_preflight.py; docs/work-orders/WO-AWIKI-PREFLIGHT-BRANCH-CONTRACT.md; decisions/0014-preflight-work-order-branch-contract.md; COLLAB.md | fix/preflight-branch-contract |
| WO-AWIKI-102-CLOSED-HISTORY | codex | 2026-12-21 | conductor/gate.py; tests/test_entry_gate_strict.py | codex/claim-closed-history-102 |
| WO-AWIKI-70-01 | codex | 2026-12-21 | scripts/check-handoff.py; tests/test_check_handoff.py | codex/issue-70-check-handoff |
| ✅ DONE 2026-12-18: WO-AWIKI-SKILLECO-DIET-01 — model-native routing profiles merged PR #112 as `cf937840` (final head `18371b49`, source candidate `d12e7d7f`); independent exact-head review APPROVE; hosted PR CI SUCCESS; post-main CI `50130187896` SUCCESS; post-merge cards/benchmark/surfaces/privacy/diff checks + 181 focused tests PASS; Phase D registry deprecation deferred pending operator approval and overlapping claim/PR clearance; claim released | codex | 2026-12-17 | done | codex/skill-diet-20261217; closeout codex/skill-diet-closeout-20261218 |
| ✅ DONE 2026-12-18: WO-AWIKI-SKILLECO-PARSER-01 — YAML block-scalar parser repair merged PR #114 as `f5a3231f` (final head `1a15e3c6`); exact-head Codex review completed with no findings; hosted PR CI SUCCESS; post-main CI `50272618497` SUCCESS; parser/parity/surfaces/security/privacy/diff checks PASS; Phase D registry repair remains gated by overlapping claims/PRs; claim released | codex | 2026-12-18 | done | codex/skill-diet-parser-20261218; closeout codex/skill-diet-parser-closeout-20261218 |
| ✅ DONE 2026-12-26: WO-AWIKI-DASHBOARD-MOTION-20261226 — merged PR #125 as `4fd26ec49eac07fe450e2c3bb1871b3d612d269f` (final head `39a8d3f3a4bc65bc2e2f509e8fc122b6d42d13b0`); independent exact-head documentation review PASS; PR CI SUCCESS (51893187130, 51893187134); post-main CI 51917562149 SUCCESS; claim released | Sunboi | 2026-12-26 | done | docs/interactive-dashboard-motion-20261226; closeout docs/interactive-dashboard-motion-closeout-20261226 |
| ✅ DONE 2026-12-26: WO-AWIKI-DASHBOARD-MOTION-INDEX-20261226 — merged PR #125 as `4fd26ec49eac07fe450e2c3bb1871b3d612d269f` (final head `39a8d3f3a4bc65bc2e2f509e8fc122b6d42d13b0`); independent exact-head documentation review PASS; PR CI SUCCESS (51893187130, 51893187134); post-main CI 51917562149 SUCCESS; claim released | Sunboi | 2026-12-26 | done | docs/interactive-dashboard-motion-20261226; closeout docs/interactive-dashboard-motion-closeout-20261226 |
| WO-AWIKI-96-CATALOG-IDENTITY | Sunboi | 2027-01-01 | scripts/update-model-roster.sh; NEW tests/test_model_roster_catalog_identity.py; NEW docs/work-orders/WO-AWIKI-96-CATALOG-IDENTITY.md; COLLAB.md exact claim row | fix/issue-96-catalog-identity |


Issue #54 ReviewBus release 2026-09-07: accepted head `905ee476d8622eb9e1426f03a5cdad6fda286ba7` merged via PR #56 as `967e063cb9dc2e5b43b48a00deb575235f125a94`; post-main Core CI `34133420008` SUCCESS. Q25/GLM1 implementation claim is released; durable evidence remains in `docs/work-orders/WO-REVIEW-BUS-ADDRESSED-BLOCKER-20260907.md`, Issue #54, PR #56 and Git history.

Target-repo primary repair release 2026-09-03: GPT trust-boundary repair is frozen for independent exact-SHA rereview; focused 73/73, related rerun 112/112, broad 203/203, privacy/stale/secret/wiki-health gates pass. No active GPT repair claim remains.

RFR continuity release 2026-09-01: M1-M8 are merge/post-merge verified and R-FR-001..011 is complete. No active R-FR claim remains. Historical MERGED/DONE/HOLD rows were removed from the active claim table; durable evidence remains in `docs/work-orders/WO-RFR-20260824.md` and Git history.

**Night-shift log 2026-08-21 (ต่อเนื่อง):** PR #20 **A-Wiki Conductor v0.1.0 MERGED** (user-delegated self-review; `python -m conductor status|gate|plan` ใช้ได้จริง; Serena MIT credited) · Phase 6/#17/#18/#19 ปิดหมด

**Night-shift log 2026-08-20:** main ถูกซ่อม (revert `59ebdede` ของ auto-commit เสีย `c343542c` — เจ้าของ commit มาจาก MacBook ของเจ้าของ repo เอง) · ทุก PR ผ่าน CI · stop-auto-commit ติด gate 2 ชั้นแล้ว (noise ล้วนไม่ push + scan ไม่ผ่านไม่ push) — เหตุการณ์แบบนี้ไม่ควรเกิดซ้ำ

> ก่อนสร้าง branch/เริ่มงานใหม่: อ่านตารางนี้ + `git branch -a` ก่อนเสมอ — ชื่องานใกล้เคียง = ห้ามเริ่ม ให้ claim ต่อจากของเดิม (Rule 7)

## กติกา 8 ข้อ (ย่อ — ฉบับเต็มในไฟล์ protocol)

1. Claim before mutation via `python -m conductor claim ...` as the primary COLLAB row writer; if it succeeds, do not add a duplicate row manually. Commit+push the claim before touching the claimed scope; never touch another live claim scope.
2. `git pull --ff-only` + build/test ผ่าน ก่อน push ทุกครั้ง
3. Hotspot files แก้ได้ทีละ agent ตามตารางข้างบน
4. ไฟล์เดียวกันห้ามทำพร้อมกัน — ดูตาราง claim ก่อน
5. **ห้าม `git reset --hard` / `git checkout -- .` / `git clean` ใน shared tree** — ใช้ stash/revert; agent ที่ต้อง reset บ่อย → agent อื่นแยก git worktree + branch แล้ว merge กลับ; ห้ามลบ branch/worktree ของกัน
6. ทุก chunk มี work order ใน `docs/work-orders/` + append Checkpoint ทุกครั้งที่หยุด/ส่งต่อ
7. Scope ผูกกับ chunk ไม่ผูกกับ agent — ใครถือ claim คนนั้นทำ (กลไกสลับมือข้าม 5-hr limit)
8. Additive-first: ของใหม่ = ไฟล์ใหม่; ไฟล์ร่วมแก้โดยผู้ถือ WO เท่านั้น

## Pause → Resume (ติด limit / สลับ agent)

หยุด: commit งานค้าง (build พัง → branch `wip/<id>`) → checkpoint + `⏸ paused` + อัปเดต claim → push
Receive: fetch origin -> read `BRAIN-ENTRY.md` -> `COLLAB.md` -> the SAME WO/checkpoint -> branch/PR. If direct invocation is unavailable, human relays only the WO-ID pointer; receiver resumes the assigned READY lane and does not ask the human to relay detailed results.
