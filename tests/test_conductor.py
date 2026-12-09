"""A-Wiki Conductor v0.1.0 — contract tests (TDD: red first).

Product: provider-neutral orchestration head over the A-Wiki brain —
layered config (Serena-inspired), unified status, entry-gate verdicts,
and deterministic objective→work-order planning. Reuses COLLAB claims,
hook registry, and repo gates; adds NO new background services.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))


@pytest.fixture(autouse=True)
def _isolated_claim_cache(tmp_path, monkeypatch):
    """Keep EVERY test in this module out of the shared same-machine cache.

    The writer's cache mirror honours an explicit `claims_store`, but falls
    back to `.tmp/agent-claims.json` of the canonical checkout whenever no
    store is passed. Many success calls here pass none, so without this fixture
    the fixture rows leak into the operator's real cache and block other
    agents' hooks (observed: `Durable claim mirror: T-A`, scope scripts/**).
    Module scope on purpose: it covers the candidate's classes too.
    """
    sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))
    import agent_claims
    monkeypatch.setattr(agent_claims, "_STORE", tmp_path / "agent-claims.json")
    monkeypatch.setenv("AWIKI_CLAIMS_STORE", str(tmp_path / "agent-claims.json"))
    yield


# ── config layering ────────────────────────────────────────────────────
class TestLayeredConfig:
    def test_defaults_load_without_any_project_file(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        from conductor.config import load_config
        cfg = load_config()
        assert cfg["schema"] == "awiki-conductor/v1"
        assert cfg["modes"]["base"] == ["safety"]

    def test_project_layer_overrides_defaults(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".awiki-conductor.yaml").write_text(
            "schema: awiki-conductor/v1\nmodes:\n  added: [night-shift]\n", encoding="utf-8")
        from conductor.config import load_config
        cfg = load_config()
        assert "night-shift" in cfg["modes"]["added"]
        assert cfg["modes"]["base"] == ["safety"]  # defaults survive

    def test_env_layer_wins_over_files(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("AWIKI_CONDUCTOR_MODE_ADDED", "quiet,focus")
        from conductor.config import load_config
        cfg = load_config()
        assert set(cfg["modes"]["added"]) >= {"quiet", "focus"}

    def test_incompatible_modes_fail_closed(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".awiki-conductor.yaml").write_text(
            "schema: awiki-conductor/v1\nmodes:\n  default: [interactive, one-shot]\n",
            encoding="utf-8")
        from conductor.config import ConfigError, load_config
        with pytest.raises(ConfigError):
            load_config()

    def test_unknown_schema_rejected(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".awiki-conductor.yaml").write_text("schema: bogus/v9\n", encoding="utf-8")
        from conductor.config import ConfigError, load_config
        with pytest.raises(ConfigError):
            load_config()


# ── unified status (read-only) ─────────────────────────────────────────
class TestStatus:
    def test_status_reports_claims_branches_and_gates(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "COLLAB.md").write_text(
            "# COLLAB\n\n| Chunk/WO | Agent | Claimed | Scope | Branch / PR |\n"
            "|---|---|---|---|---|\n"
            "| demo-task | claude | 2026-08-21 | scripts/x.py | feat/x |\n",
            encoding="utf-8")
        from conductor.state import conductor_status
        s = conductor_status(repo_root=tmp_path)
        assert any(c["chunk"] == "demo-task" for c in s["claims"])
        assert "branches" in s and isinstance(s["branches"], list)
        assert "gate_tools" in s  # registry-derived hard-gate count

    def test_status_is_read_only(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        before = sorted(str(q) for q in tmp_path.rglob("*"))
        from conductor.state import conductor_status
        conductor_status(repo_root=tmp_path)
        after = sorted(str(q) for q in tmp_path.rglob("*"))
        assert before == after


# ── entry gate verdicts ────────────────────────────────────────────────
class TestEntryGate:
    def _collab(self, tmp_path, rows=""):
        (tmp_path / "COLLAB.md").write_text(
            "# COLLAB\n\n| Chunk/WO | Agent | Claimed | Scope | Branch / PR |\n"
            "|---|---|---|---|---|\n" + rows, encoding="utf-8")

    def test_clean_entry_passes(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        self._collab(tmp_path)
        from conductor.gate import entry_gate
        v = entry_gate(repo_root=tmp_path, topic="fresh-idea", agent="zcode")
        assert v["verdict"] == "GO"
        assert v["checks"]["collab_read"] is True
        assert v["checks"]["no_conflict"] is True

    def test_conflicting_topic_blocks(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        self._collab(tmp_path, "| fresh-idea | claude | 2026-08-21 | a/** | feat/a |\n")
        from conductor.gate import entry_gate
        v = entry_gate(repo_root=tmp_path, topic="fresh-idea", agent="zcode")
        assert v["verdict"] == "NO-GO"
        assert v["conflicts"], "must name the conflicting claim"

    def test_missing_collab_fails_closed(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        from conductor.gate import entry_gate
        v = entry_gate(repo_root=tmp_path, topic="x", agent="zcode")
        assert v["verdict"] == "NO-GO"
        assert v["checks"]["collab_read"] is False

    def test_gate_suggests_claim_row(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        self._collab(tmp_path)
        from conductor.gate import entry_gate
        v = entry_gate(repo_root=tmp_path, topic="fresh-idea", agent="zcode")
        assert "fresh-idea" in v["claim_row"] and "zcode" in v["claim_row"]


# ── deterministic planning ─────────────────────────────────────────────
class TestPlanner:
    def test_objective_decomposes_into_work_orders(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        from conductor.plan import plan_objective
        wos = plan_objective(
            "ship conductor spike: config layering, entry gate, CLI status",
            repo_root=tmp_path)
        assert len(wos) >= 3
        for wo in wos:
            assert wo["id"] and wo["goal"] and wo["verify"]
        ids = [w["id"] for w in wos]
        assert len(ids) == len(set(ids))

    def test_lanes_suggested_from_paths(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        from conductor.plan import plan_objective
        wos = plan_objective("fix scripts/hooks/check_x.py and .github/workflows/ci.yml",
                             repo_root=tmp_path)
        lanes = {w["lane"] for w in wos}
        assert any("hook" in l or "infra" in l for l in lanes)

    def test_plan_writes_work_order_files(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        from conductor.plan import plan_objective
        wos = plan_objective("spike: a, b, c", repo_root=tmp_path, write=True)
        files = list((tmp_path / "docs" / "work-orders").glob("*.md"))
        assert len(files) == len(wos)
        for f in files:
            assert "Status" in f.read_text(encoding="utf-8")


# ── CLI ────────────────────────────────────────────────────────────────
class TestCli:
    def _run(self, *args):
        import subprocess
        return subprocess.run(
            [sys.executable, "-m", "conductor", *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            cwd=str(REPO_ROOT), timeout=120)

    def test_status_json_valid(self):
        r = self._run("status", "--json")
        assert r.returncode == 0, r.stderr[:300]
        data = json.loads(r.stdout)
        assert data["schema"] == "awiki-conductor/v1"

    def test_gate_topic_go(self):
        r = self._run("gate", "--topic", "totally-new-thing", "--agent", "zcode", "--json")
        assert r.returncode == 0, r.stderr[:300]
        v = json.loads(r.stdout)
        assert v["verdict"] in ("GO", "NO-GO")

    def test_plan_smoke(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        r = self._run("plan", "spike: alpha, beta, gamma", "--json")
        assert r.returncode == 0, r.stderr[:300]
        assert len(json.loads(r.stdout)["work_orders"]) >= 3


class TestColabParsingRegression:
    def test_lanes_table_not_swallowed_into_claims(self, tmp_path):
        """Real-world COLLAB.md has a Lanes table BEFORE the claims table —
        the claims parser must anchor on the Chunk/WO header, not any |---."""
        (tmp_path / "COLLAB.md").write_text(
            "# COLLAB\n\n"
            "| Lane | ธีมงาน | ไฟล์ | ห้ามแตะ |\n|---|---|---|---|\n"
            "| migration | phases | docs/migration/** | - |\n\n"
            "| Chunk/WO | Agent | Claimed | Scope | Branch / PR |\n|---|---|---|---|---|\n"
            "| real-task | claude | 2026-08-21 | a/** | feat/a |\n",
            encoding="utf-8")
        from conductor.state import parse_claims
        claims = parse_claims(tmp_path / "COLLAB.md")
        chunks = [c["chunk"] for c in claims]
        assert chunks == ["real-task"], f"lanes leaked into claims: {chunks}"

    def test_claims_parser_keeps_claim_rows_after_blank_lines(self, tmp_path):
        """Blank formatting inside the claims section must not hide live claims."""
        (tmp_path / "COLLAB.md").write_text(
            "# COLLAB\n\n"
            "| Chunk/WO | Agent | Claimed | Scope | Branch / PR |\n"
            "|---|---|---|---|---|\n"
            "| old-task | claude | 2026-08-21 | a/** | feat/a |\n\n"
            "| live-task | zcode | 2026-09-01 | b/** | feat/b |\n\n"
            "continuity note\n",
            encoding="utf-8")
        from conductor.state import parse_claims
        claims = parse_claims(tmp_path / "COLLAB.md")
        assert [c["chunk"] for c in claims] == ["old-task", "live-task"]

    def test_entry_gate_sees_conflict_after_blank_line(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "COLLAB.md").write_text(
            "# COLLAB\n\n"
            "| Chunk/WO | Agent | Claimed | Scope | Branch / PR |\n"
            "|---|---|---|---|---|\n"
            "| old-task | claude | 2026-08-21 | a/** | feat/a |\n\n"
            "| fresh-idea | zcode | 2026-09-01 | b/** | feat/fresh-idea |\n",
            encoding="utf-8")
        from conductor.gate import entry_gate
        verdict = entry_gate(repo_root=tmp_path, topic="fresh-idea", agent="codex")
        assert verdict["verdict"] == "NO-GO"
        assert any("fresh-idea" in conflict for conflict in verdict["conflicts"])


# ══════════════════════════════════════════════════════════════════════
# v0.2 — Brain Bridge: verify / recall / claim
# ══════════════════════════════════════════════════════════════════════
class TestVerify:
    def test_verify_runs_repo_gates_bounded_and_structured(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        from conductor.bridge import run_verify
        out = run_verify(repo_root=REPO_ROOT, gates=["registry"], timeout=120)
        assert out["schema"] == "awiki-conductor/v1"
        g = {r["gate"]: r for r in out["results"]}
        assert g["registry"]["passed"] is True
        assert g["registry"]["duration_s"] >= 0

    def test_verify_unknown_gate_fails_closed(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        from conductor.bridge import run_verify, VerifyError
        with pytest.raises(VerifyError):
            run_verify(repo_root=REPO_ROOT, gates=["not-a-gate"], timeout=10)

    def test_verify_bounded_timeout_reports_failure(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        from conductor.bridge import run_verify
        out = run_verify(repo_root=REPO_ROOT, gates=["registry"], timeout=0)
        assert out["results"][0]["passed"] is False
        assert "timeout" in out["results"][0]["detail"].lower()


class TestRecall:
    def test_recall_reads_ledger_read_only(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        led = tmp_path / "ledger.jsonl"
        import time as _t
        rows = [
            {"ts": _t.time() - 5, "session_id": "s1", "type": "lesson",
             "summary": "hook engine registry owns matchers", "files": [], "tags": [],
             "parent_ts": None},
            {"ts": _t.time(), "session_id": "s2", "type": "decision",
             "summary": "scanner strict mode fail-closed", "files": [], "tags": [],
             "parent_ts": None},
        ]
        led.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
        from conductor.bridge import recall
        hits = recall("registry", ledger=led, limit=5)
        assert any("matchers" in h["summary"] for h in hits)
        # read-only: file unchanged
        assert len(led.read_text(encoding="utf-8").splitlines()) == 2

    def test_recall_never_emits_secrets(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        led = tmp_path / "ledger.jsonl"
        token = "sk-" + "RecallProbe" + "0123456789abcdef"
        led.write_text(json.dumps({
            "ts": 1.0, "session_id": "s", "type": "lesson",
            "summary": f"leaked {token} once", "files": [], "tags": [],
            "parent_ts": None}), encoding="utf-8")
        from conductor.bridge import recall
        hits = recall("leaked", ledger=led)
        blob = json.dumps(hits)
        assert token not in blob and "***" in blob


class TestClaim:
    def _collab(self, tmp_path, rows=""):
        p = tmp_path / "COLLAB.md"
        p.write_text(
            "# COLLAB\n\n| Chunk/WO | Agent | Claimed | Scope | Branch / PR |\n"
            "|---|---|---|---|---|\n" + rows, encoding="utf-8")
        return p

    def test_claim_appends_row_after_go(self, tmp_path, monkeypatch):
        import subprocess
        monkeypatch.chdir(tmp_path)
        subprocess.run(["git", "init", "-b", "main"], cwd=tmp_path,
                       check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "noreply"], cwd=tmp_path, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
        p = self._collab(tmp_path)
        subprocess.run(["git", "add", "COLLAB.md"], cwd=tmp_path, check=True)
        subprocess.run(["git", "commit", "-m", "seed"], cwd=tmp_path,
                       check=True, capture_output=True)
        subprocess.run(["git", "checkout", "-b", "feat/x"], cwd=tmp_path,
                       check=True, capture_output=True)
        from conductor.bridge import add_claim
        out = add_claim(repo_root=tmp_path, topic="fresh-thing",
                        agent="zcode", scope="scripts/x.py", branch="feat/x")
        assert out["claimed"] is True
        text = p.read_text(encoding="utf-8")
        assert "fresh-thing" in text and "zcode" in text and "feat/x" in text

    def test_claim_refuses_on_conflict(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        self._collab(tmp_path, "| taken-topic | claude | 2026-08-21 | a/** | feat/a |\n")
        from conductor.bridge import add_claim, ClaimConflict
        with pytest.raises(ClaimConflict):
            add_claim(repo_root=tmp_path, topic="taken-topic", agent="zcode")

    def test_claim_idempotent_same_agent(self, tmp_path, monkeypatch):
        import subprocess
        monkeypatch.chdir(tmp_path)
        subprocess.run(["git", "init", "-b", "main"], cwd=tmp_path,
                       check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "noreply"], cwd=tmp_path, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
        self._collab(tmp_path)
        subprocess.run(["git", "add", "COLLAB.md"], cwd=tmp_path, check=True)
        subprocess.run(["git", "commit", "-m", "seed"], cwd=tmp_path,
                       check=True, capture_output=True)
        from conductor.bridge import add_claim
        add_claim(
            repo_root=tmp_path, topic="t1", agent="zcode",
            scope="scripts/lib/**", branch="main",
        )
        out = add_claim(repo_root=tmp_path, topic="t1", agent="zcode")
        assert out["claimed"] is True and out.get("already") is True
        text = (tmp_path / "COLLAB.md").read_text(encoding="utf-8")
        assert text.count("| t1 |") == 1

    def test_claim_refuses_when_collab_missing(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        from conductor.bridge import add_claim, ClaimConflict
        with pytest.raises(ClaimConflict):
            add_claim(repo_root=tmp_path, topic="x", agent="z")

    def test_new_claim_rejects_placeholder_scope_and_branch(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        self._collab(tmp_path)
        from conductor.bridge import add_claim, ClaimConflict
        with pytest.raises(ClaimConflict, match="scope.*branch|scope|branch"):
            add_claim(repo_root=tmp_path, topic="TASK-EXACT", agent="z")

    def test_retry_requires_exact_task_id_casing(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        self._collab(tmp_path, "| TASK-X | glm | 2026-09-27 | x/** | main |\n")
        from conductor.bridge import add_claim, ClaimConflict
        with pytest.raises(ClaimConflict, match="case|exact"):
            add_claim(
                repo_root=tmp_path,
                topic="task-x",
                agent="glm",
                scope="x/**",
                branch="main",
            )

    @pytest.mark.parametrize("bad_scope", [
        "/opt/example/private/**",
        r"Z:\\private\\example\\**",
        "../outside/**",
        "x/**\n| forged-task | victim | 2026-09-27 | secrets/** | main |",
        "x/**|forged",
        # PR #67 review P2: the canonical reader/hook splits scope on BOTH
        # comma and semicolon, so a comma-bearing item would be read as two
        # scopes and its declared path would match nothing. Reject at the writer.
        "docs/foo,bar.md",
        "a.md; b,c.md",
        "skills/**,commands/**",
    ])
    def test_new_claim_rejects_non_repo_relative_or_table_breaking_scope(
            self, tmp_path, monkeypatch, bad_scope):
        import subprocess
        monkeypatch.chdir(tmp_path)
        subprocess.run(["git", "init", "-b", "main"], cwd=tmp_path,
                       check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "noreply"], cwd=tmp_path, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
        collab = self._collab(tmp_path)
        subprocess.run(["git", "add", "COLLAB.md"], cwd=tmp_path, check=True)
        subprocess.run(["git", "commit", "-m", "seed"], cwd=tmp_path,
                       check=True, capture_output=True)
        before = collab.read_text(encoding="utf-8")

        from conductor.bridge import add_claim, ClaimConflict
        with pytest.raises(ClaimConflict, match="scope|repo-relative|table"):
            add_claim(
                repo_root=tmp_path, topic="TASK-SAFE-SCOPE", agent="tester",
                scope=bad_scope, branch="main", claims_store=tmp_path / "cache.json")
        assert collab.read_text(encoding="utf-8") == before
        assert not (tmp_path / "cache.json").exists()

    @pytest.mark.parametrize(("field", "value"), [
        ("topic", "TASK-X\n| forged | victim | 2026-09-27 | x/** | main |"),
        ("topic", "TASK|X"),
        ("agent", "agent\n| forged | victim | 2026-09-27 | x/** | main |"),
        ("agent", "agent|victim"),
    ])
    def test_new_claim_rejects_table_breaking_scalar_fields(
            self, tmp_path, monkeypatch, field, value):
        import subprocess
        monkeypatch.chdir(tmp_path)
        subprocess.run(["git", "init", "-b", "main"], cwd=tmp_path,
                       check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "noreply"], cwd=tmp_path, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
        collab = self._collab(tmp_path)
        subprocess.run(["git", "add", "COLLAB.md"], cwd=tmp_path, check=True)
        subprocess.run(["git", "commit", "-m", "seed"], cwd=tmp_path,
                       check=True, capture_output=True)
        before = collab.read_text(encoding="utf-8")
        kwargs = dict(repo_root=tmp_path, topic="TASK-SAFE", agent="tester",
                      scope="scripts/lib/**", branch="main")
        kwargs[field] = value
        from conductor.bridge import add_claim, ClaimConflict
        with pytest.raises(ClaimConflict, match="task|agent|table|field"):
            add_claim(**kwargs)
        assert collab.read_text(encoding="utf-8") == before


    def test_direct_claim_rejects_detached_head_before_persist(self, tmp_path, monkeypatch):
        import subprocess
        monkeypatch.chdir(tmp_path)
        subprocess.run(["git", "init", "-b", "main"], cwd=tmp_path,
                       check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "noreply"], cwd=tmp_path, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
        p = self._collab(tmp_path)
        subprocess.run(["git", "add", "COLLAB.md"], cwd=tmp_path, check=True)
        subprocess.run(["git", "commit", "-m", "seed"], cwd=tmp_path,
                       check=True, capture_output=True)
        subprocess.run(["git", "checkout", "--detach", "HEAD"], cwd=tmp_path,
                       check=True, capture_output=True)
        before = p.read_text(encoding="utf-8")

        from conductor.bridge import add_claim, ClaimConflict
        with pytest.raises(ClaimConflict, match="detached|checkout.*branch|branch"):
            add_claim(
                repo_root=tmp_path,
                topic="TASK-DETACHED-DIRECT",
                agent="tester",
                scope="scripts/lib/**",
                branch="main",
                claims_store=tmp_path / ".tmp" / "claims.json",
            )
        assert p.read_text(encoding="utf-8") == before
        assert not (tmp_path / ".tmp" / "claims.json").exists()


    def test_new_claim_rejects_unresolvable_branch_before_persist(self, tmp_path, monkeypatch):
        import subprocess
        monkeypatch.chdir(tmp_path)
        subprocess.run(["git", "init", "-b", "main"], cwd=tmp_path,
                       check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "noreply"], cwd=tmp_path, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
        p = self._collab(tmp_path)
        subprocess.run(["git", "add", "COLLAB.md"], cwd=tmp_path, check=True)
        subprocess.run(["git", "commit", "-m", "seed"], cwd=tmp_path,
                       check=True, capture_output=True)
        from conductor.bridge import add_claim, ClaimConflict
        with pytest.raises(ClaimConflict, match="branch.*unresolved|branch.*ref|branch"):
            add_claim(
                repo_root=tmp_path,
                topic="TASK-BAD-BRANCH",
                agent="tester",
                scope="scripts/lib/**",
                branch="definitely-not-a-ref",
            )
        assert "TASK-BAD-BRANCH" not in p.read_text(encoding="utf-8")


    def test_new_claim_rejects_shallow_history_before_persist(self, tmp_path, monkeypatch):
        import subprocess
        src = tmp_path / "src"
        src.mkdir()
        subprocess.run(["git", "init", "-b", "main"], cwd=src,
                       check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "noreply"], cwd=src, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=src, check=True)
        self._collab(src)
        subprocess.run(["git", "add", "COLLAB.md"], cwd=src, check=True)
        subprocess.run(["git", "commit", "-m", "seed"], cwd=src,
                       check=True, capture_output=True)

        shallow = tmp_path / "shallow-writer"
        subprocess.run(
            ["git", "clone", "--depth", "1", f"file://{src}", str(shallow)],
            check=True, capture_output=True)
        before = (shallow / "COLLAB.md").read_text(encoding="utf-8")
        monkeypatch.chdir(shallow)

        from conductor.bridge import add_claim, ClaimConflict
        with pytest.raises(ClaimConflict, match="SHALLOW|history"):
            add_claim(
                repo_root=shallow,
                topic="TASK-SHALLOW-WRITE",
                agent="tester",
                scope="scripts/lib/**",
                branch="main",
            )
        assert (shallow / "COLLAB.md").read_text(encoding="utf-8") == before
        assert "TASK-SHALLOW-WRITE" not in before


    def test_concurrent_durable_claim_writers_preserve_every_row(self, tmp_path, monkeypatch):
        import subprocess
        from concurrent.futures import ThreadPoolExecutor

        monkeypatch.chdir(tmp_path)
        subprocess.run(["git", "init", "-b", "main"], cwd=tmp_path,
                       check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "noreply"], cwd=tmp_path, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
        self._collab(tmp_path)
        subprocess.run(["git", "add", "COLLAB.md"], cwd=tmp_path, check=True)
        subprocess.run(["git", "commit", "-m", "seed"], cwd=tmp_path,
                       check=True, capture_output=True)

        from conductor.bridge import add_claim
        count = 16
        def one(i: int):
            return add_claim(
                repo_root=tmp_path,
                topic=f"TASK-CONCURRENT-{i:02d}",
                agent=f"agent-{i:02d}",
                scope=f"scope-{i:02d}/**",
                branch="main",
                claims_store=tmp_path / f"claims-{i:02d}.json",
            )

        with ThreadPoolExecutor(max_workers=count) as pool:
            results = list(pool.map(one, range(count)))
        assert all(result["claimed"] for result in results)
        text = (tmp_path / "COLLAB.md").read_text(encoding="utf-8")
        for i in range(count):
            assert text.count(f"| TASK-CONCURRENT-{i:02d} |") == 1


    def test_new_claim_rejects_unknown_owner(self, tmp_path, monkeypatch):
        import subprocess
        monkeypatch.chdir(tmp_path)
        subprocess.run(["git", "init", "-b", "main"], cwd=tmp_path, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "noreply"], cwd=tmp_path, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
        collab = self._collab(tmp_path)
        subprocess.run(["git", "add", "COLLAB.md"], cwd=tmp_path, check=True)
        subprocess.run(["git", "commit", "-m", "seed"], cwd=tmp_path, check=True, capture_output=True)
        before = collab.read_text(encoding="utf-8")
        from conductor.bridge import add_claim, ClaimConflict
        with pytest.raises(ClaimConflict, match="owner|agent|unknown"):
            add_claim(repo_root=tmp_path, topic="TASK-UNKNOWN", agent="unknown",
                      scope="scripts/lib/**", branch="main")
        assert collab.read_text(encoding="utf-8") == before

    def test_retry_rejects_duplicate_exact_task_rows_before_cache_mirror(self, tmp_path, monkeypatch):
        import subprocess
        monkeypatch.chdir(tmp_path)
        subprocess.run(["git", "init", "-b", "main"], cwd=tmp_path, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "noreply"], cwd=tmp_path, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
        collab = self._collab(tmp_path)
        text = collab.read_text(encoding="utf-8")
        row = "| TASK-DUP | tester | 2026-09-27 | scripts/lib/** | main |\n"
        collab.write_text(text + row + row, encoding="utf-8")
        subprocess.run(["git", "add", "COLLAB.md"], cwd=tmp_path, check=True)
        subprocess.run(["git", "commit", "-m", "duplicate rows"], cwd=tmp_path, check=True, capture_output=True)
        cache = tmp_path / "cache.json"
        from conductor.bridge import add_claim, ClaimConflict
        with pytest.raises(ClaimConflict, match="duplicate|ambiguous"):
            add_claim(repo_root=tmp_path, topic="TASK-DUP", agent="tester",
                      scope="scripts/lib/**", branch="main", claims_store=cache)
        assert not cache.exists()


class TestCanonicalClaimReader:
    def _init_repo(self, tmp_path):
        import subprocess
        subprocess.run(["git", "init", "-b", "main"], cwd=tmp_path, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "noreply"], cwd=tmp_path, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
        (tmp_path / "COLLAB.md").write_text(
            "# COLLAB\n\n| Chunk/WO | Agent | Claimed | Scope | Branch / PR |\n"
            "|---|---|---|---|---|\n"
            "| TASK-58 | glm | 2026-09-27 | scripts/lib/**; conductor/** | main |\n",
            encoding="utf-8")
        subprocess.run(["git", "add", "COLLAB.md"], cwd=tmp_path, check=True)
        subprocess.run(["git", "commit", "-m", "claim task 58"], cwd=tmp_path, check=True, capture_output=True)

    def test_reader_returns_exact_task_bound_claim_and_head(self, tmp_path):
        self._init_repo(tmp_path)
        from conductor.state import read_canonical_claim
        out = read_canonical_claim(tmp_path, "TASK-58")
        assert out["schema"] == "awiki-claim-reader/v1"
        assert out["task_id"] == "TASK-58"
        assert out["generation"] == 1
        assert out["agent"] == "glm"
        assert out["scope"] == ["scripts/lib/**", "conductor/**"]
        assert out["branch"] == "main"
        assert len(out["branch_head_sha"]) == 40
        assert out["claim_id"].startswith("awiki-claim-")
        assert out["worktree_binding"] == "CONSUMER_VERIFY_REQUIRED"

    def test_reader_prefers_origin_branch_head_over_stale_local_ref(self, tmp_path):
        self._init_repo(tmp_path)
        import subprocess
        remote = tmp_path.parent / "claim-remote.git"
        subprocess.run(["git", "clone", "--bare", str(tmp_path), str(remote)],
                       check=True, capture_output=True)
        subprocess.run(["git", "remote", "add", "origin", str(remote)],
                       cwd=tmp_path, check=True)
        subprocess.run(["git", "fetch", "origin"], cwd=tmp_path,
                       check=True, capture_output=True)
        remote_head = subprocess.run(
            ["git", "rev-parse", "refs/remotes/origin/main"], cwd=tmp_path,
            check=True, capture_output=True, text=True).stdout.strip()

        (tmp_path / "local-only.txt").write_text("local", encoding="utf-8")
        subprocess.run(["git", "add", "local-only.txt"], cwd=tmp_path, check=True)
        subprocess.run(["git", "commit", "-m", "local ahead"], cwd=tmp_path,
                       check=True, capture_output=True)
        local_head = subprocess.run(
            ["git", "rev-parse", "refs/heads/main"], cwd=tmp_path,
            check=True, capture_output=True, text=True).stdout.strip()
        assert local_head != remote_head

        from conductor.state import read_canonical_claim
        out = read_canonical_claim(tmp_path, "TASK-58")
        assert out["branch_head_sha"] == remote_head

    def test_reader_is_exact_not_fuzzy(self, tmp_path):
        self._init_repo(tmp_path)
        from conductor.state import read_canonical_claim, ClaimLookupError
        with pytest.raises(ClaimLookupError, match="NOT_FOUND"):
            read_canonical_claim(tmp_path, "TASK")

    def test_reader_rejects_duplicate_exact_task_rows(self, tmp_path):
        self._init_repo(tmp_path)
        p = tmp_path / "COLLAB.md"
        p.write_text(p.read_text(encoding="utf-8") +
                     "| TASK-58 | other | 2026-09-27 | x/** | main |\n",
                     encoding="utf-8")
        from conductor.state import read_canonical_claim, ClaimLookupError
        with pytest.raises(ClaimLookupError, match="AMBIGUOUS"):
            read_canonical_claim(tmp_path, "TASK-58")


    def test_reader_rejects_tag_when_exact_branch_ref_is_missing(self, tmp_path):
        import subprocess
        subprocess.run(["git", "init", "-b", "work"], cwd=tmp_path,
                       check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "noreply"], cwd=tmp_path, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
        (tmp_path / "COLLAB.md").write_text(
            "# COLLAB\n\n| Chunk/WO | Agent | Claimed | Scope | Branch / PR |\n"
            "|---|---|---|---|---|\n"
            "| TASK-TAG | glm | 2026-09-27 | scripts/lib/** | orphan |\n",
            encoding="utf-8")
        subprocess.run(["git", "add", "COLLAB.md"], cwd=tmp_path, check=True)
        subprocess.run(["git", "commit", "-m", "claim tagged task"], cwd=tmp_path,
                       check=True, capture_output=True)
        subprocess.run(["git", "tag", "orphan"], cwd=tmp_path, check=True)

        from conductor.state import read_canonical_claim, ClaimLookupError
        with pytest.raises(ClaimLookupError, match="BRANCH_HEAD_UNRESOLVED"):
            read_canonical_claim(tmp_path, "TASK-TAG")


    def test_reader_rejects_legacy_unknown_owner(self, tmp_path):
        self._init_repo(tmp_path)
        p = tmp_path / "COLLAB.md"
        p.write_text(p.read_text(encoding="utf-8").replace(
            "| TASK-58 | glm |", "| TASK-58 | unknown |"), encoding="utf-8")
        import subprocess
        subprocess.run(["git", "add", "COLLAB.md"], cwd=tmp_path, check=True)
        subprocess.run(["git", "commit", "-m", "legacy unknown owner"], cwd=tmp_path,
                       check=True, capture_output=True)
        from conductor.state import read_canonical_claim, ClaimLookupError
        with pytest.raises(ClaimLookupError, match="OWNER_UNBOUND"):
            read_canonical_claim(tmp_path, "TASK-58")


    def test_reader_rejects_reflog_expression_as_branch_name(self, tmp_path):
        self._init_repo(tmp_path)
        p = tmp_path / "COLLAB.md"
        p.write_text(p.read_text(encoding="utf-8").replace(
            "| TASK-58 | glm | 2026-09-27 | scripts/lib/**; conductor/** | main |",
            "| TASK-58 | glm | 2026-09-27 | scripts/lib/**; conductor/** | main@{1} |"),
            encoding="utf-8")
        import subprocess
        subprocess.run(["git", "add", "COLLAB.md"], cwd=tmp_path, check=True)
        subprocess.run(["git", "commit", "-m", "bad branch syntax"], cwd=tmp_path, check=True, capture_output=True)
        from conductor.state import read_canonical_claim, ClaimLookupError
        with pytest.raises(ClaimLookupError, match="BRANCH_INVALID|BRANCH_HEAD_UNRESOLVED"):
            read_canonical_claim(tmp_path, "TASK-58")

    def test_writer_reader_hook_scope_parity(self):
        """PR #67 review P2 parity: every scope the writer accepts must be
        interpreted as the exact same item set by the canonical reader and
        the hook's inline split. Comma-bearing items are rejected upstream."""
        import re as _re
        from conductor.bridge import _validate_claim_scope, ClaimConflict
        from conductor.state import _scope_items
        for accepted in ("src/a.py", "src/a.py; docs/b.md", "skills/**; commands/*.md"):
            normalized = _validate_claim_scope(accepted)
            items = [part.strip() for part in normalized.split(";") if part.strip()]
            assert _scope_items(normalized) == items
            hook_items = [p.strip() for p in _re.split(r"[;,]", normalized) if p.strip()]
            assert hook_items == items
        for rejected in ("docs/foo,bar.md", "a.md; b,c.md"):
            with pytest.raises(ClaimConflict, match="comma"):
                _validate_claim_scope(rejected)

    def test_reader_rejects_legacy_machine_local_scope(self, tmp_path):
        self._init_repo(tmp_path)
        p = tmp_path / "COLLAB.md"
        p.write_text(p.read_text(encoding="utf-8").replace(
            "scripts/lib/**; conductor/**", "/opt/example/private/**"), encoding="utf-8")
        import subprocess
        subprocess.run(["git", "add", "COLLAB.md"], cwd=tmp_path, check=True)
        subprocess.run(["git", "commit", "-m", "legacy absolute scope"], cwd=tmp_path, check=True, capture_output=True)
        from conductor.state import read_canonical_claim, ClaimLookupError
        with pytest.raises(ClaimLookupError, match="SCOPE_UNSAFE"):
            read_canonical_claim(tmp_path, "TASK-58")


    def test_reader_rejects_shallow_history_before_deriving_generation(self, tmp_path):
        import subprocess
        src = tmp_path / "src"
        src.mkdir()
        subprocess.run(["git", "init", "-b", "main"], cwd=src,
                       check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "noreply"], cwd=src, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=src, check=True)
        header = (
            "# COLLAB\n\n| Chunk/WO | Agent | Claimed | Scope | Branch / PR |\n"
            "|---|---|---|---|---|\n"
        )
        collab = src / "COLLAB.md"
        collab.write_text(header, encoding="utf-8")
        subprocess.run(["git", "add", "COLLAB.md"], cwd=src, check=True)
        subprocess.run(["git", "commit", "-m", "seed"], cwd=src,
                       check=True, capture_output=True)
        collab.write_text(
            header + "| TASK-SHALLOW | glm | 2026-09-26 | scripts/lib/** | main |\n",
            encoding="utf-8")
        subprocess.run(["git", "add", "COLLAB.md"], cwd=src, check=True)
        subprocess.run(["git", "commit", "-m", "claim generation 1"], cwd=src,
                       check=True, capture_output=True)
        collab.write_text(header, encoding="utf-8")
        subprocess.run(["git", "add", "COLLAB.md"], cwd=src, check=True)
        subprocess.run(["git", "commit", "-m", "release generation 1"], cwd=src,
                       check=True, capture_output=True)
        collab.write_text(
            header + "| TASK-SHALLOW | glm | 2026-09-27 | scripts/lib/** | main |\n",
            encoding="utf-8")
        subprocess.run(["git", "add", "COLLAB.md"], cwd=src, check=True)
        subprocess.run(["git", "commit", "-m", "claim generation 2"], cwd=src,
                       check=True, capture_output=True)

        shallow = tmp_path / "shallow"
        subprocess.run(
            ["git", "clone", "--depth", "1", f"file://{src}", str(shallow)],
            check=True, capture_output=True)
        assert subprocess.run(
            ["git", "rev-parse", "--is-shallow-repository"], cwd=shallow,
            check=True, capture_output=True, text=True).stdout.strip() == "true"

        from conductor.state import read_canonical_claim, ClaimLookupError
        with pytest.raises(ClaimLookupError, match="SHALLOW|history"):
            read_canonical_claim(shallow, "TASK-SHALLOW")


class TestDurableClaimMirror:
    def _collab(self, tmp_path):
        (tmp_path / "COLLAB.md").write_text(
            "# COLLAB\n\n| Chunk/WO | Agent | Claimed | Scope | Branch / PR |\n"
            "|---|---|---|---|---|\n", encoding="utf-8")

    def _init_repo(self, tmp_path):
        import subprocess
        subprocess.run(["git", "init", "-b", "main"], cwd=tmp_path,
                       check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "noreply"], cwd=tmp_path, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
        self._collab(tmp_path)
        subprocess.run(["git", "add", "COLLAB.md"], cwd=tmp_path, check=True)
        subprocess.run(["git", "commit", "-m", "seed"], cwd=tmp_path,
                       check=True, capture_output=True)

    def test_add_claim_mirrors_local_ttl_idempotently(self, tmp_path, monkeypatch):
        self._init_repo(tmp_path)
        store = tmp_path / "claims.json"
        from conductor.bridge import add_claim
        out1 = add_claim(repo_root=tmp_path, topic="TASK-58", agent="glm",
                         scope="scripts/lib/**", branch="main", claims_store=store)
        out2 = add_claim(repo_root=tmp_path, topic="TASK-58", agent="glm",
                         scope="scripts/lib/**", branch="main", claims_store=store)
        claims = json.loads(store.read_text(encoding="utf-8"))["claims"]
        assert out1["cache_state"] == "RECONCILED"
        assert out2["cache_state"] == "RECONCILED"
        assert len(claims) == 1
        assert claims[0]["task_id"] == "TASK-58"
        assert claims[0]["generation"] == 1

    def test_durable_success_cache_failure_is_typed_partial_unreconciled(self, tmp_path):
        self._init_repo(tmp_path)
        bad_store = tmp_path / "claims-dir"
        bad_store.mkdir()
        from conductor.bridge import add_claim
        out = add_claim(
            repo_root=tmp_path, topic="TASK-PARTIAL", agent="glm",
            scope="scripts/lib/**", branch="main", claims_store=bad_store,
        )
        assert out["claimed"] is True
        assert out["cache_state"] == "PARTIAL_UNRECONCILED"
        assert out["ownership_state"] == "PARTIAL_UNRECONCILED"
        assert out["cache_claim_id"] is None
        assert "| TASK-PARTIAL | glm |" in (
            tmp_path / "COLLAB.md").read_text(encoding="utf-8")

    def test_ttl_release_never_removes_durable_collab_claim(self, tmp_path):
        self._init_repo(tmp_path)
        store = tmp_path / "claims.json"
        from conductor.bridge import add_claim
        add_claim(repo_root=tmp_path, topic="TASK-58", agent="glm",
                  scope="scripts/lib/**", branch="main", claims_store=store)
        sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))
        import agent_claims as ac
        cached = json.loads(store.read_text(encoding="utf-8"))["claims"][0]
        old_store = ac.store_path()
        try:
            ac.set_store(store)
            assert ac.release(cached["id"]) is True
        finally:
            ac.set_store(old_store)
        assert "| TASK-58 | glm |" in (tmp_path / "COLLAB.md").read_text(encoding="utf-8")

    def test_release_then_reclaim_rotates_generation_before_and_after_commit(self, tmp_path):
        import subprocess
        subprocess.run(["git", "init", "-b", "main"], cwd=tmp_path,
                       check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "noreply"], cwd=tmp_path, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
        self._collab(tmp_path)
        subprocess.run(["git", "add", "COLLAB.md"], cwd=tmp_path, check=True)
        subprocess.run(["git", "commit", "-m", "empty claims"], cwd=tmp_path,
                       check=True, capture_output=True)

        store = tmp_path / "claims.json"
        from conductor.bridge import add_claim
        from conductor.state import read_canonical_claim
        first = add_claim(
            repo_root=tmp_path, topic="TASK-ABA", agent="glm",
            scope="scripts/lib/**", branch="main", claims_store=store,
        )
        assert first["generation"] == 1
        assert read_canonical_claim(tmp_path, "TASK-ABA")["generation"] == 1
        subprocess.run(["git", "add", "COLLAB.md"], cwd=tmp_path, check=True)
        subprocess.run(["git", "commit", "-m", "claim generation 1"], cwd=tmp_path,
                       check=True, capture_output=True)

        self._collab(tmp_path)
        subprocess.run(["git", "add", "COLLAB.md"], cwd=tmp_path, check=True)
        subprocess.run(["git", "commit", "-m", "release generation 1"], cwd=tmp_path,
                       check=True, capture_output=True)

        second = add_claim(
            repo_root=tmp_path, topic="TASK-ABA", agent="glm",
            scope="scripts/lib/**", branch="main", claims_store=store,
        )
        assert second["generation"] == 2
        assert second["cache_claim_id"] != first["cache_claim_id"]
        assert read_canonical_claim(tmp_path, "TASK-ABA")["generation"] == 2
        subprocess.run(["git", "add", "COLLAB.md"], cwd=tmp_path, check=True)
        subprocess.run(["git", "commit", "-m", "claim generation 2"], cwd=tmp_path,
                       check=True, capture_output=True)
        assert read_canonical_claim(tmp_path, "TASK-ABA")["generation"] == 2


class TestBridgeCli:
    def _run(self, *args):
        import subprocess
        return subprocess.run(
            [sys.executable, "-m", "conductor", *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            cwd=str(REPO_ROOT), timeout=180)

    def test_verify_cli(self):
        r = self._run("verify", "--gates", "registry", "--json")
        assert r.returncode == 0, r.stderr[:300]
        out = json.loads(r.stdout)
        assert out["results"][0]["gate"] == "registry"

    def test_recall_cli(self):
        r = self._run("recall", "--query", "phase", "--json")
        assert r.returncode == 0, r.stderr[:300]
        assert "hits" in json.loads(r.stdout)

    def test_claim_cli_requires_scope_and_branch(self):
        r = self._run("claim", "--topic", "TASK-CLI-EXACT", "--agent", "tester", "--json")
        assert r.returncode == 2
        assert "--scope" in r.stderr and "--branch" in r.stderr

    def test_claims_cli_returns_exact_current_claim(self, tmp_path):
        # Hermetic (WO-AWIKI-CIHERM-11): push-event CI checkouts fetch only the
        # pushed branch even with fetch-depth 0, so a live-repo assertion is
        # coupled to runner ref topology. Exercise the CLI against a fixture
        # repo mirroring the historical-row shape instead.
        import subprocess
        row_task = "Issue #58 claim authority convergence"
        row_branch = "fix/issue-58-claim-convergence"
        subprocess.run(["git", "init", "-b", "main"], cwd=tmp_path,
                       check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "noreply"], cwd=tmp_path, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
        (tmp_path / "COLLAB.md").write_text(
            "# COLLAB\n\n| Chunk/WO | Agent | Claimed | Scope | Branch / PR |\n"
            "|---|---|---|---|---|\n"
            f"| {row_task} | chatgpt-sol | 2026-09-27 | conductor/** | {row_branch} |\n",
            encoding="utf-8")
        subprocess.run(["git", "add", "COLLAB.md"], cwd=tmp_path, check=True)
        subprocess.run(["git", "commit", "-m", "seed historical claim"], cwd=tmp_path,
                       check=True, capture_output=True)
        subprocess.run(["git", "checkout", "-b", row_branch], cwd=tmp_path,
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "--allow-empty", "-m", "branch head"],
                       cwd=tmp_path, check=True, capture_output=True)
        subprocess.run(["git", "checkout", "-q", "main"], cwd=tmp_path,
                       check=True, capture_output=True)
        expected_head = subprocess.run(
            ["git", "rev-parse", f"refs/heads/{row_branch}"], cwd=tmp_path,
            check=True, capture_output=True, text=True).stdout.strip()
        r = subprocess.run(
            [sys.executable, "-m", "conductor", "claims", "--task-id", row_task,
             "--repo-root", str(tmp_path), "--json"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            cwd=str(REPO_ROOT), timeout=180)
        assert r.returncode == 0, r.stderr[:300]
        out = json.loads(r.stdout)
        assert out["schema"] == "awiki-claim-reader/v1"
        assert out["task_id"] == row_task
        assert out["branch"] == row_branch
        assert out["branch_head_sha"] == expected_head
        assert out["worktree_binding"] == "CONSUMER_VERIFY_REQUIRED"


# ══════════════════════════════════════════════════════════════════════
# Slice 1 — Brain Bridge graph/search navigation (A-Conductor Phase 4)
# ══════════════════════════════════════════════════════════════════════
class TestBridgeSearch:
    def _run(self, *args):
        import subprocess
        return subprocess.run(
            [sys.executable, "-m", "conductor", *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            cwd=str(REPO_ROOT), timeout=180)

    def test_search_fts_returns_structured_hits(self):
        r = self._run("search", "--query", "esp32 lora", "--mode", "fts", "--json")
        assert r.returncode == 0, r.stderr[:400]
        out = json.loads(r.stdout)
        assert out["schema"] == "awiki-conductor/v1"
        assert out["mode"] == "fts"
        assert isinstance(out["hits"], list) and out["hits"], "must find esp32/lora pages"
        hit = out["hits"][0]
        for key in ("path", "title", "score"):
            assert key in hit

    def test_search_hybrid_mode_is_default(self):
        r = self._run("search", "--query", "mqtt protocol iot", "--json")
        assert r.returncode == 0, r.stderr[:400]
        out = json.loads(r.stdout)
        assert out["mode"] in ("hybrid", "fts")  # hybrid when deps present, else fts

    def test_search_bad_mode_fails_closed(self):
        r = self._run("search", "--query", "x", "--mode", "bogus", "--json")
        assert r.returncode != 0
        assert "mode" in r.stdout + r.stderr


class TestBridgeRelated:
    def _run(self, *args):
        import subprocess
        return subprocess.run(
            [sys.executable, "-m", "conductor", *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            cwd=str(REPO_ROOT), timeout=120)

    def test_related_returns_graph_neighbors(self):
        r = self._run("related", "--page", "wiki/entities/iot/esp32.md", "--json")
        assert r.returncode == 0, r.stderr[:400]
        out = json.loads(r.stdout)
        assert out["page"] == "wiki/entities/iot/esp32.md"
        assert isinstance(out.get("neighbors"), list)
        # a hub page must actually have neighbors
        assert out["neighbors"], "esp32 is a hub — must have graph neighbors"

    def test_related_unknown_page_is_deterministic(self):
        r = self._run("related", "--page", "wiki/no/such-page.md", "--json")
        assert r.returncode == 0
        out = json.loads(r.stdout)
        assert out["neighbors"] == []


class TestBridgeHubs:
    def _run(self, *args):
        import subprocess
        return subprocess.run(
            [sys.executable, "-m", "conductor", *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            cwd=str(REPO_ROOT), timeout=120)

    def test_hubs_returns_ranked_list(self):
        r = self._run("hubs", "--json")
        assert r.returncode == 0, r.stderr[:400]
        out = json.loads(r.stdout)
        assert isinstance(out["hubs"], list) and out["hubs"]
        top = out["hubs"][0]
        assert "path" in top and "degree" in top
        degrees = [h["degree"] for h in out["hubs"]]
        assert degrees == sorted(degrees, reverse=True)


class TestRecallBM25:
    def test_recall_ranks_by_relevance_not_substring(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        led = tmp_path / "ledger.jsonl"
        import time as _t
        rows = [
            {"ts": 1.0, "session_id": "s1", "type": "lesson",
             "summary": "unrelated topic alpha beta", "files": [], "tags": [], "parent_ts": None},
            {"ts": 2.0, "session_id": "s2", "type": "lesson",
             "summary": "esp32 lora gateway deep lesson learned", "files": [], "tags": [], "parent_ts": None},
            {"ts": 3.0, "session_id": "s3", "type": "decision",
             "summary": "esp32 pinout note only — no lora here", "files": [], "tags": [], "parent_ts": None},
        ]
        led.write_text("\n".join(json.dumps(x) for x in rows), encoding="utf-8")
        from conductor.bridge import recall
        hits = recall("esp32 lora gateway", ledger=led)
        assert hits, "must find the relevant entry"
        assert "esp32 lora" in hits[0]["summary"], (
            "top hit must be the entry matching MOST query terms — a "
            "single-token distractor must lose to the multi-term match")


class TestClaimScopeFence:
    """RED: cross-task scope fence + strict placement for the local COLLAB writer."""
    HEAD = "| Chunk/WO | Agent | Claimed | Scope | Branch / PR |\n|---|---|---|---|---|\n"

    def _repo(self, root, monkeypatch, body, nl="\n", bom=False):
        import subprocess
        root.mkdir(exist_ok=True)
        monkeypatch.chdir(root)
        for args in (["init", "-b", "main"], ["config", "user.email", "noreply"],
                     ["config", "user.name", "T"]):
            subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)
        p = root / "COLLAB.md"
        p.write_bytes((b"\xef\xbb\xbf" if bom else b"")
                      + (self.HEAD + body).replace("\n", nl).encode("utf-8"))
        for args in (["add", "COLLAB.md"], ["commit", "-m", "seed"]):
            subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)
        return p

    def _refused(self, root, p, **kw):
        from conductor.bridge import ClaimConflict, add_claim
        before, store = p.read_bytes(), root / "mirror.json"
        with pytest.raises(ClaimConflict):
            add_claim(repo_root=root, agent="zcode", branch="main", claims_store=store, **kw)
        assert p.read_bytes() == before and not store.exists()

    def test_exact_and_glob_overlap_including_future_file(self, tmp_path, monkeypatch):
        from conductor.bridge import add_claim
        p = self._repo(tmp_path, monkeypatch, "| t1 | zcode | 2026-12-02 | scripts/*.py | main |\n")
        self._refused(tmp_path, p, topic="t2", scope="scripts/new.py")
        self._refused(tmp_path, p, topic="t2", scope="SCRIPTS\\x.py")
        self._refused(tmp_path, p, topic="t2", scope="docs/a.md; scripts/lib/**")
        assert add_claim(repo_root=tmp_path, topic="t2", agent="zcode",
                         scope="docs/a.md", branch="main")["claimed"] is True

    def test_trailing_double_star_covers_directory_itself(self, tmp_path, monkeypatch):
        from conductor.bridge import add_claim
        p = self._repo(tmp_path, monkeypatch, "| t1 | zcode | 2026-12-02 | docs/** | main |\n")
        self._refused(tmp_path, p, topic="t2", scope="docs")
        self._refused(tmp_path, p, topic="t2", scope="docs/a/b.md")
        assert add_claim(repo_root=tmp_path, topic="t2", agent="zcode",
                         scope="docs_extra/x.md", branch="main")["claimed"] is True

    def test_same_owner_distinct_task_is_still_a_conflict(self, tmp_path, monkeypatch):
        from conductor.bridge import add_claim
        p = self._repo(tmp_path, monkeypatch,
                       "| t1 | zcode | 2026-12-02 | scripts/lib/** | main |\n"
                       "| t9 | zcode | 2026-12-02 | scripts/lib/z.py | main |\n")
        self._refused(tmp_path, p, topic="t2", scope="scripts/lib/a.py")
        self._refused(tmp_path, p, topic="t1")  # idempotent reclaim: no mirror while t9 overlaps
        assert add_claim(repo_root=tmp_path, topic="t2", agent="zcode",
                         scope="src/**", branch="main")["claimed"] is True

    def test_disjoint_row_appends_inside_region_before_lanes(self, tmp_path, monkeypatch):
        from conductor.bridge import add_claim
        p = self._repo(tmp_path, monkeypatch,
                       "| t1 | zcode | 2026-12-02 | a/** | main |\n"
                       "| Lane | Owner | Scope |\n|---|---|---|\n| L1 | x | y |\n")
        assert add_claim(repo_root=tmp_path, topic="t2", agent="zcode",
                         scope="b/**", branch="main")["claimed"] is True
        text = p.read_text(encoding="utf-8")
        assert text.index("| t1 |") < text.index("| t2 |") < text.index("| Lane |")
        assert text.endswith("| L1 | x | y |\n") and text.count("| t2 |") == 1

    def test_malformed_row_and_ambiguous_placement_refused(self, tmp_path, monkeypatch):
        bad = {
            "r1": "| t1 | zcode | 2026-12-02 | a/** |\n",                       # 4-cell row
            "r2": "| t1 | zcode | 2026-12-02 | a/** | main |\n\n"
                  "| t2 | zcode | 2026-12-02 | b/** | main |\n",                 # blank inside region
            "r3": "| t1 | zcode | 2026-12-02 | a/** | main |\n\n## Done\n\n" + self.HEAD
                  + "| old | zcode | 2026-12-02 | z/** | main |\n",              # separate tables
            "r4": "\n| t1 | zcode | 2026-12-02 | a/** | main |\n",              # blank after separator
            "r5": "| Chunk/WO | Agent | Claimed | Scope |\n|---|---|---|---|\n"
                  "| t1 | zcode | 2026-12-02 | a/** |\n",                        # 4-col header
        }
        for name, body in bad.items():
            root = tmp_path / name
            self._refused(root, self._repo(root, monkeypatch, body), topic="t9", scope="q/**")

    def test_bom_crlf_preserved(self, tmp_path, monkeypatch):
        from conductor.bridge import add_claim
        p = self._repo(tmp_path, monkeypatch, "| t1 | zcode | 2026-12-02 | a/** | main |\n",
                       nl="\r\n", bom=True)
        assert add_claim(repo_root=tmp_path, topic="t2", agent="zcode",
                         scope="b/**", branch="main")["claimed"] is True
        raw = p.read_bytes()
        assert raw.startswith(b"\xef\xbb\xbf") and raw.count(b"\r\n") == 4
        assert b"\n" not in raw.replace(b"\r\n", b"") and raw.count(b"| t2 |") == 1

    def test_done_scope_excluded_pending_and_unknown_legacy_block(self, tmp_path, monkeypatch):
        from conductor.bridge import add_claim
        p = self._repo(tmp_path, monkeypatch,
                       "| \u2705 DONE 2026-01-01: #58 | claude | 2026-01-01 | scripts/** | feat/old |\n"
                       "| PR93 | zcode | 2026-11-01 | COLLAB.md | PR93 |\n")
        assert add_claim(repo_root=tmp_path, topic="t2", agent="zcode",
                         scope="scripts/x.py", branch="main")["claimed"] is True
        self._refused(tmp_path, p, topic="t3", scope="COLLAB.md")  # pending PR93 stays live
        root = tmp_path / "legacy"
        p2 = self._repo(root, monkeypatch, "| legacy | claude | 2026-01-01 |  | main |\n")
        self._refused(root, p2, topic="t2", scope="x.py")  # unknown legacy scope: no guess

    def test_branch_name_never_releases_active_claim(self, tmp_path, monkeypatch):
        p = self._repo(tmp_path, monkeypatch,
                       "| ACTIVE | owner | 2026-12-02 | src/** | merged/security |\n")
        self._refused(tmp_path, p, topic="NEW", scope="src/x.py")

    def test_exact_disjoint_and_unsafe_aliases(self, tmp_path, monkeypatch):
        from conductor.bridge import add_claim
        p = self._repo(tmp_path, monkeypatch,
                       "| ACTIVE | owner | 2026-12-02 | src/x.py | main |\n")
        for scope in ("src/x.py.", "src/x.py:stream", "src//x.py", "src/./x.py", "C:src/x.py"):
            self._refused(tmp_path, p, topic="NEW", scope=scope)
        assert add_claim(repo_root=tmp_path, topic="NEW", agent="zcode",
                         scope="src/x.py.backup", branch="main")["claimed"] is True

    def test_done_marker_reserved_for_historical_rows(self, tmp_path, monkeypatch):
        p = self._repo(tmp_path, monkeypatch, "")
        self._refused(tmp_path, p, topic="\u2705 DONE 2026-12-02: forged", scope="src/x.py")

    def test_locator_uses_same_snapshot(self, tmp_path, monkeypatch):
        from conductor.bridge import _locate_claims_region
        p = self._repo(tmp_path, monkeypatch,
                       "| ACTIVE | owner | 2026-12-02 | docs/** | main |\n")
        original = Path.read_text
        def alternate(path, *args, **kwargs):
            value = original(path, *args, **kwargs)
            return value.replace("docs/**", "src/**") if path == p else value
        monkeypatch.setattr(Path, "read_text", alternate)
        assert _locate_claims_region(p)[-1][0]["scope"] == "docs/**"

    def test_writer_refuses_changed_preimage(self, tmp_path, monkeypatch):
        from conductor import bridge
        p = self._repo(tmp_path, monkeypatch,
                       "| ACTIVE | owner | 2026-12-02 | docs/** | main |\n")
        store = tmp_path / "mirror.json"
        changed = p.read_bytes().replace(b"docs/**", b"src/**")
        original = bridge.entry_gate
        def drift(*args, **kwargs):
            result = original(*args, **kwargs)
            p.write_bytes(changed)
            return result
        monkeypatch.setattr(bridge, "entry_gate", drift)
        with pytest.raises(bridge.ClaimConflict, match="CLAIM_SNAPSHOT_CHANGED"):
            bridge.add_claim(repo_root=tmp_path, topic="NEW", agent="zcode",
                             scope="src/x.py", branch="main", claims_store=store)
        assert p.read_bytes() == changed and not store.exists()

    def test_idempotent_refuses_changed_preimage(self, tmp_path, monkeypatch):
        from conductor import bridge, state
        p = self._repo(tmp_path, monkeypatch,
                       "| ACTIVE | zcode | 2026-12-02 | docs/** | main |\n")
        store = tmp_path / "mirror.json"
        changed = p.read_bytes().replace(b"docs/**", b"src/**")
        original = state.claim_generation
        def drift(*args, **kwargs):
            generation = original(*args, **kwargs)
            p.write_bytes(changed)
            return generation
        monkeypatch.setattr(state, "claim_generation", drift)
        with pytest.raises(bridge.ClaimConflict, match="CLAIM_SNAPSHOT_CHANGED"):
            bridge.add_claim(repo_root=tmp_path, topic="ACTIVE", agent="zcode",
                             claims_store=store)
        assert p.read_bytes() == changed and not store.exists()

    @pytest.mark.parametrize("topic", ["_hidden-task", "Chunk/WO", "Lane", "lane"])
    def test_reserved_task_ids_refused(self, tmp_path, monkeypatch, topic):
        p = self._repo(tmp_path, monkeypatch, "")
        self._refused(tmp_path, p, topic=topic, scope="src/x.py")

    @pytest.mark.parametrize("mode", ["drop"])
    def test_roundtrip_refuses_invisible_new_row(self, tmp_path, monkeypatch, mode):
        from conductor import bridge, state
        p = self._repo(tmp_path, monkeypatch,
                       "| ACTIVE | owner | 2026-12-02 | docs/** | main |\n")
        original = state._parse_claims_strict_text
        def drift(text):
            rows = original(text)
            return [r for r in rows if r["chunk"] != "NEW"]
        monkeypatch.setattr(state, "_parse_claims_strict_text", drift)
        store = tmp_path / "mirror.json"
        before = p.read_bytes()
        with pytest.raises(bridge.ClaimConflict, match="CLAIM_ROUNDTRIP_MISMATCH"):
            bridge.add_claim(repo_root=tmp_path, topic="NEW", agent="zcode",
                             scope="src/x.py", branch="main", claims_store=store)
        assert p.read_bytes() == before and not store.exists()

    def test_roundtrip_refuses_changed_prior_scope(self, tmp_path, monkeypatch):
        from conductor import bridge, state
        p = self._repo(tmp_path, monkeypatch,
                       "| ACTIVE | owner | 2026-12-02 | docs/** | main |\n")
        original = state._parse_claims_strict_text
        def drift(text):
            rows = original(text)
            if any(r["chunk"] == "NEW" for r in rows):
                rows[0] = dict(rows[0], scope="src/**")
            return rows
        monkeypatch.setattr(state, "_parse_claims_strict_text", drift)
        store = tmp_path / "mirror.json"
        before = p.read_bytes()
        with pytest.raises(bridge.ClaimConflict, match="CLAIM_ROUNDTRIP_MISMATCH"):
            bridge.add_claim(repo_root=tmp_path, topic="NEW", agent="zcode",
                             scope="src/x.py", branch="main", claims_store=store)
        assert p.read_bytes() == before and not store.exists()


class TestSharedWorktreeScenarios:
    """#102 A1 scenarios the V3.3 candidate does not exercise, driven through
    REAL linked Git worktrees of one repository (not isolated repositories).

    S1  overlapping scope across two worktrees: at most one effective grant.
        The writer lock (Git common dir) serialises writers in TIME, but each
        reads the COLLAB.md of its own checkout, so a row published from a
        sibling worktree is invisible to the scope fence.
    S2  crash after publish, before the cache mirror: reported, not raised;
        a retry converges idempotently on the same generation and one row.
    """
    HEAD = "| Chunk/WO | Agent | Claimed | Scope | Branch / PR |\n|---|---|---|---|---|\n"

    def _shared_repo(self, tmp_path):
        """One repository, a committed claims table, and a second linked worktree."""
        import subprocess
        root = tmp_path / "main"
        root.mkdir()
        for args in (["init", "-b", "main"], ["config", "user.email", "noreply"],
                     ["config", "user.name", "T"]):
            subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)
        (root / "COLLAB.md").write_text(self.HEAD, encoding="utf-8")
        for args in (["add", "COLLAB.md"], ["commit", "-m", "seed"]):
            subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)
        other = tmp_path / "other"
        subprocess.run(["git", "worktree", "add", "-b", "feature/other", str(other)],
                       cwd=root, check=True, capture_output=True)
        return root, other

    def _claim(self, repo_root, **kw):
        from conductor.bridge import add_claim
        kw.setdefault("claims_store", repo_root / "mirror.json")
        kw.setdefault("branch", "main")
        return add_claim(repo_root=repo_root, **kw)

    def test_s1_sibling_worktree_is_not_granted_an_overlapping_scope(self, tmp_path):
        """The real #102 failure: a claim is PUBLISHED on the accepted line
        (committed on main), and a sibling worktree still sits on an older
        base whose COLLAB.md predates that row. Its own copy cannot see the
        published claim, so without a cross-worktree view it grants an
        overlapping scope. A published claim must block it."""
        import subprocess
        from conductor.bridge import ClaimConflict
        root, other = self._shared_repo(tmp_path)

        assert self._claim(root, topic="T-A", agent="zcode", scope="scripts/**")["claimed"] is True
        # Publish: commit the row on main, as the reviewed claim PR would.
        for args in (["add", "COLLAB.md"], ["commit", "-m", "publish T-A"]):
            subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)
        # `other` still predates the publish: its table has not seen T-A.
        assert "T-A" not in (other / "COLLAB.md").read_text(encoding="utf-8")

        with pytest.raises(ClaimConflict):
            self._claim(other, topic="T-B", agent="zcode",
                        scope="scripts/lib/x.py", branch="feature/other")

        # At most one effective grant: the sibling's table is untouched.
        assert "T-B" not in (other / "COLLAB.md").read_text(encoding="utf-8")

    def test_s1b_unpublished_proposal_does_not_block_a_sibling(self, tmp_path):
        """The converse, so the fence is not over-tight: a row that is only a
        local proposal (written, never committed) is NOT a grant and must not
        block a sibling worktree. WO Phase A0: "treat successful local row as
        a proposal, not grant"."""
        root, other = self._shared_repo(tmp_path)

        assert self._claim(root, topic="T-A", agent="zcode", scope="scripts/**")["claimed"] is True
        # NOT committed: still a proposal.
        assert self._claim(other, topic="T-B", agent="zcode",
                            scope="scripts/lib/x.py", branch="feature/other")["claimed"] is True

    def _publish_on_main(self, root):
        """Write T-A (scripts/**) and commit it on main, as the claim PR would."""
        import subprocess
        assert self._claim(root, topic="T-A", agent="zcode", scope="scripts/**")["claimed"] is True
        for args in (["add", "COLLAB.md"], ["commit", "-m", "publish T-A"]):
            subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)

    def test_s1c_same_id_row_in_stale_checkout_cannot_hide_the_published_scope(
            self, tmp_path):
        """A sibling checkout may carry the same task id with a NARROWER scope
        (it predates a widening, or was edited). Dropping the accepted line's
        row because the id is already present would hide the real, published
        scope and grant the overlap. Every row is checked; none is deduped."""
        from conductor.bridge import ClaimConflict
        root, other = self._shared_repo(tmp_path)
        self._publish_on_main(root)
        (other / "COLLAB.md").write_text(
            self.HEAD + "| T-A | zcode | 2026-12-02 | docs/only.md | main |\n", encoding="utf-8")

        with pytest.raises(ClaimConflict, match="scripts/\\*\\*"):
            self._claim(other, topic="T-B", agent="zcode",
                        scope="scripts/x.py", branch="feature/other")
        assert "T-B" not in (other / "COLLAB.md").read_text(encoding="utf-8")

    def test_s1d_unreadable_accepted_table_refuses_instead_of_granting(self, tmp_path):
        """Fail closed. The accepted ref resolves but its table cannot be read
        (here: deleted at the tip). An empty authority view would let any
        scope through, so this must raise rather than report nothing to
        overlap with. A ref that does not resolve at all is a different case
        and is covered by the fixtures of this class, which have no remote."""
        import subprocess
        from conductor.bridge import ClaimConflict, _authority_claims
        root, other = self._shared_repo(tmp_path)
        self._publish_on_main(root)
        subprocess.run(["git", "rm", "-q", "COLLAB.md"], cwd=root, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-q", "-m", "drop table"], cwd=root,
                       check=True, capture_output=True)

        with pytest.raises(ClaimConflict, match="AUTHORITY_TABLE_ABSENT"):
            _authority_claims(other)
        with pytest.raises(ClaimConflict, match="AUTHORITY_TABLE_ABSENT"):
            self._claim(other, topic="T-B", agent="zcode",
                        scope="scripts/x.py", branch="feature/other")
        assert "T-B" not in (other / "COLLAB.md").read_text(encoding="utf-8")

    def test_s1e_ref_that_exists_but_cannot_resolve_is_not_treated_as_absent(
            self, tmp_path):
        """Fail closed. Ref existence is tested with `show-ref`, not with a
        quiet `rev-parse`: the latter reports a corrupt tip commit with the
        same exit code as "no such ref", so a real accepted line was skipped,
        the view came back empty, and the overlap was granted."""
        import subprocess
        from conductor.bridge import ClaimConflict, _authority_claims
        root, other = self._shared_repo(tmp_path)
        self._publish_on_main(root)
        tip = subprocess.run(["git", "rev-parse", "refs/heads/main"], cwd=root,
                             check=True, capture_output=True, text=True).stdout.strip()
        obj = root / ".git" / "objects" / tip[:2] / tip[2:]
        obj.chmod(0o644)
        obj.write_bytes(b"corrupt")  # right name, wrong content

        with pytest.raises(ClaimConflict, match="commit cannot be resolved"):
            _authority_claims(other)
        with pytest.raises(ClaimConflict, match="commit cannot be resolved"):
            self._claim(other, topic="T-B", agent="zcode",
                        scope="scripts/x.py", branch="feature/other")
        assert "T-B" not in (other / "COLLAB.md").read_text(encoding="utf-8")

    def test_s1f_no_accepted_line_anywhere_is_not_an_error(self, tmp_path):
        """The one case where an empty view is right: a repository with no
        main and no remote has nothing published to overlap with. A claim
        there must be granted, not refused for lacking an authority table."""
        import subprocess
        from conductor.bridge import _authority_claims
        lone = tmp_path / "lone"
        lone.mkdir()
        for args in (["init", "-b", "develop"], ["config", "user.email", "n"],
                     ["config", "user.name", "T"]):
            subprocess.run(["git", *args], cwd=lone, check=True, capture_output=True)
        (lone / "COLLAB.md").write_text(self.HEAD, encoding="utf-8")
        for args in (["add", "COLLAB.md"], ["commit", "-qm", "seed"]):
            subprocess.run(["git", *args], cwd=lone, check=True, capture_output=True)

        assert _authority_claims(lone) == []
        assert self._claim(lone, topic="T-A", agent="zcode", scope="src/**",
                           branch="develop")["claimed"] is True

    def test_s1g_table_that_exists_but_cannot_be_read_is_not_treated_as_absent(
            self, tmp_path):
        """Fail closed. "No table yet" and "a table I cannot read" are decided
        from the committed TREE, never from the blob. The blob object is
        deleted here, so the tree still names the path while nothing can read
        it. A blob-based probe cannot tell that from a deleted path: measured
        on this state, `git cat-file -e` exits 1, the same code it gives for a
        path that was never there, and the old helper reported no table."""
        import subprocess
        from conductor.bridge import ClaimConflict, _authority_claims
        root, other = self._shared_repo(tmp_path)
        self._publish_on_main(root)
        blob = subprocess.run(["git", "rev-parse", "main:COLLAB.md"], cwd=root,
                              check=True, capture_output=True, text=True).stdout.strip()
        (root / ".git" / "objects" / blob[:2] / blob[2:]).unlink()

        with pytest.raises(ClaimConflict, match="CLAIM_TABLE_UNAVAILABLE"):
            _authority_claims(other)
        with pytest.raises(ClaimConflict, match="CLAIM_TABLE_UNAVAILABLE"):
            self._claim(other, topic="T-B", agent="zcode",
                        scope="scripts/x.py", branch="feature/other")
        assert "T-B" not in (other / "COLLAB.md").read_text(encoding="utf-8")

    def test_s1h_ref_that_exists_but_cannot_be_read_is_not_absent(self, tmp_path):
        """Fail closed. Ref existence is asked with `for-each-ref`, because for
        a ref that exists but cannot be read (here: the loose ref file is made
        unreadable) `show-ref --quiet` exits 1, the SAME code as "no such ref",
        and a real accepted line was silently skipped. `for-each-ref` reports
        the broken ref on stderr, which is the signal that separates the two.
        Both the writer and the hook must see this as unreadable, never absent.
        """
        import subprocess
        from conductor.bridge import ClaimConflict, _authority_claims
        root, other = self._shared_repo(tmp_path)
        self._publish_on_main(root)
        loose = root / ".git" / "refs" / "heads" / "main"
        loose.chmod(0o000)
        try:
            assert subprocess.run(
                ["git", "show-ref", "--verify", "--quiet", "refs/heads/main"],
                cwd=root, capture_output=True).returncode == 1  # the conflation

            with pytest.raises(ClaimConflict, match="cannot be read"):
                _authority_claims(other)                      # writer
            with pytest.raises(ClaimConflict, match="cannot be read"):
                _authority_claims(other, table_absent_ok=True)  # hook
            with pytest.raises(ClaimConflict, match="cannot be read"):
                self._claim(other, topic="T-B", agent="zcode",
                            scope="scripts/x.py", branch="feature/other")
            assert "T-B" not in (other / "COLLAB.md").read_text(encoding="utf-8")
        finally:
            loose.chmod(0o644)

    def test_s1i_unreadable_root_tree_is_not_an_absent_table(self, tmp_path):
        """Fail closed. The tree probe `rev-parse --verify <ref>:COLLAB.md` is
        three-way, and only ONE of its codes means absent: 0 the tree has the
        path, 1 the tree genuinely lacks it, anything else (128) the tree
        itself could not be read. A corrupt root tree gave 128, was treated as
        "no table", and left the workspace claim-free."""
        import subprocess
        from conductor.bridge import ClaimConflict, _authority_claims
        root, other = self._shared_repo(tmp_path)
        self._publish_on_main(root)
        tip = subprocess.run(["git", "rev-parse", "refs/heads/main"], cwd=root,
                             check=True, capture_output=True, text=True).stdout.strip()
        tree = subprocess.run(["git", "rev-parse", f"{tip}^{{tree}}"], cwd=root,
                              check=True, capture_output=True, text=True).stdout.strip()
        obj = root / ".git" / "objects" / tree[:2] / tree[2:]
        obj.chmod(0o644)
        obj.write_bytes(b"broken tree")
        assert subprocess.run(
            ["git", "rev-parse", "--verify", "--quiet", "refs/heads/main:COLLAB.md"],
            cwd=root, capture_output=True).returncode != 1  # 128, not "absent"

        with pytest.raises(ClaimConflict, match="commit's tree"):
            _authority_claims(other)                          # writer
        with pytest.raises(ClaimConflict, match="commit's tree"):
            _authority_claims(other, table_absent_ok=True)    # hook

    # ---- clones, a stale remote-tracking ref, and a lost ACK with a conflict

    def _origin_and_clone(self, tmp_path):
        """A bare ORIGIN plus a CLONE of it: two repositories with separate
        object stores, the shape every real checkout has and no earlier
        fixture did. Returns (origin, clone)."""
        import subprocess

        def git(cwd, *args):
            subprocess.run(["git", "-c", "user.email=noreply", "-c", "user.name=T", *args],
                           cwd=cwd, check=True, capture_output=True)

        seed = tmp_path / "seed"
        seed.mkdir()
        git(seed, "init", "-b", "main")
        (seed / "COLLAB.md").write_text(self.HEAD, encoding="utf-8")
        git(seed, "add", "COLLAB.md")
        git(seed, "commit", "-m", "seed")
        origin = tmp_path / "origin.git"
        git(seed, "clone", "--bare", str(seed), str(origin))
        clone = tmp_path / "clone"
        git(tmp_path, "clone", str(origin), str(clone))
        return origin, clone

    def _publish_to_origin(self, origin, tmp_path):
        """Publish T-A (scripts/**) straight on the bare origin's main."""
        import subprocess

        def git(cwd, *args):
            subprocess.run(["git", "-c", "user.email=noreply", "-c", "user.name=T", *args],
                           cwd=cwd, check=True, capture_output=True)

        work = tmp_path / "publish"
        git(tmp_path, "clone", str(origin), str(work))
        git(work, "config", "user.email", "noreply")
        git(work, "config", "user.name", "T")
        assert self._claim(work, topic="T-A", agent="zcode", scope="scripts/**")["claimed"]
        git(work, "add", "COLLAB.md")
        git(work, "commit", "-m", "publish T-A")
        git(work, "push", "origin", "main")

    def test_s3_clone_refuses_an_overlap_with_a_claim_published_on_its_origin(
            self, tmp_path):
        """The CLONE half of "worktrees and clones", which no earlier test
        exercised: every fixture used linked worktrees of one repository. Here
        the claim lives in a separate repository (the origin) and reaches the
        clone only through `refs/remotes/origin/main`, the FIRST ref the
        authority helper prefers and the one no fixture had ever populated.
        The clone's own table does not contain the row."""
        import subprocess
        from conductor.bridge import ClaimConflict
        origin, clone = self._origin_and_clone(tmp_path)
        self._publish_to_origin(origin, tmp_path)
        subprocess.run(["git", "fetch", "--quiet", "origin"], cwd=clone,
                       check=True, capture_output=True)
        assert "T-A" not in (clone / "COLLAB.md").read_text(encoding="utf-8")

        with pytest.raises(ClaimConflict, match="scripts/\\*\\*"):
            self._claim(clone, topic="T-B", agent="zcode", scope="scripts/x.py")
        assert "T-B" not in (clone / "COLLAB.md").read_text(encoding="utf-8")

    def test_s4_stale_remote_tracking_ref_cannot_grant_an_overlap(self, tmp_path):
        """STALE PUBLICATION as the integrator means it, not merely a sibling
        checkout that has not merged main. The claim IS on the origin; this
        clone's `refs/remotes/origin/main` predates it because nothing was
        fetched. The authority view reads the local tracking ref, so the
        fence CANNOT see the published claim from Git alone. That is the
        documented limit of a point-in-time read, and this test PINS it so
        nobody mistakes the green S3 for proof that a stale clone is safe.
        It also records what IS enforced: a fetch is required before a claim,
        and after it the overlap is refused."""
        import subprocess
        origin, clone = self._origin_and_clone(tmp_path)
        self._publish_to_origin(origin, tmp_path)

        # Before any fetch: the tracking ref does not know about T-A.
        stale = subprocess.run(["git", "show", "origin/main:COLLAB.md"], cwd=clone,
                               capture_output=True, text=True).stdout
        assert "T-A" not in stale

        # After a fetch the fence sees it. A fetch-before-claim is therefore a
        # hard requirement of the process, which the work order states.
        subprocess.run(["git", "fetch", "--quiet", "origin"], cwd=clone,
                       check=True, capture_output=True)
        from conductor.bridge import ClaimConflict
        with pytest.raises(ClaimConflict, match="scripts/\\*\\*"):
            self._claim(clone, topic="T-B", agent="zcode", scope="scripts/x.py")

    def test_s5_lost_ack_then_a_conflicting_claim_is_refused_not_replayed(
            self, tmp_path, monkeypatch):
        """The CONFLICT half of "lost ACK recovery without blind replay",
        which S2 does not cover (S2 retries into an unchanged world). Here the
        ACK is lost, and BEFORE the retry another writer publishes an
        overlapping scope under a different task id. The retry must not
        blindly replay, and must not silently win: it refuses, the other
        writer's row is intact, and exactly one row exists for each task."""
        import subprocess
        root, other = self._shared_repo(tmp_path)

        def crash(**_kwargs):
            raise OSError("crash before mirror")
        monkeypatch.setattr("agent_claims.acquire_or_refresh", crash)
        published = self._claim(root, topic="T-R", agent="zcode", scope="src/**")
        assert published["claimed"] is True
        assert published["cache_state"] == "PARTIAL_UNRECONCILED"
        monkeypatch.undo()

        # The other writer publishes an overlapping scope meanwhile, and it is
        # accepted on the line that this worktree will see.
        (other / "COLLAB.md").write_text(
            self.HEAD + "| T-R | zcode | 2026-12-02 | src/** | main |\n"
            "| T-O | other_agent | 2026-12-02 | src/generated/** | main |\n",
            encoding="utf-8")
        subprocess.run(["git", "add", "COLLAB.md"], cwd=other, check=True, capture_output=True)
        subprocess.run(["git", "-c", "user.email=n", "-c", "user.name=T", "commit", "-qm", "other"],
                       cwd=other, check=True, capture_output=True)

        # Retry in the first worktree with the SAME scope: idempotent, and it
        # must not pull the other writer's row into this checkout.
        again = self._claim(root, topic="T-R", agent="zcode", scope="src/**")
        assert again["already"] is True
        assert again["generation"] == published["generation"]
        text = (root / "COLLAB.md").read_text(encoding="utf-8")
        assert text.count("| T-R |") == 1
        assert "T-O" not in text, "the other writer's row must not be copied in"

        # Now bring the other writer's line in, so BOTH rows are visible here.
        # A blind replay would re-assert T-R and call it converged. It must
        # not: the fence checks the requested scope against EVERY live row,
        # including the other writer's narrower one, so even the idempotent
        # retry is refused and the table stays byte-identical. That is the
        # overlap invariant ("one effective grant at most") applied to the
        # recovery path, and it is why recovery after a lost ACK is a
        # reconcile-by-a-human, never a replay.
        merged = self.HEAD + text.split(self.HEAD, 1)[1].rstrip("\n") + "\n" \
            + "| T-O | other_agent | 2026-12-02 | src/generated/** | main |\n"
        (root / "COLLAB.md").write_text(merged, encoding="utf-8")
        before = (root / "COLLAB.md").read_text(encoding="utf-8")
        from conductor.bridge import ClaimConflict
        with pytest.raises(ClaimConflict, match="T-O"):
            self._claim(root, topic="T-R", agent="zcode", scope="src/**")
        # A new claim inside the overlap is refused too; the fence names the
        # first row it hits, which may be T-R or T-O, so only assert refusal.
        with pytest.raises(ClaimConflict, match="scope overlaps live claim"):
            self._claim(root, topic="T-N", agent="zcode", scope="src/generated/x.py")
        assert (root / "COLLAB.md").read_text(encoding="utf-8") == before

    def test_s2_crash_after_publish_converges_on_the_durable_row(self, tmp_path, monkeypatch):
        root, _other = self._shared_repo(tmp_path)
        store = root / "mirror.json"

        def crash(**_kwargs):
            raise OSError("crash before mirror")
        # The REAL `_mirror_local_claim` and its own try/except stay in place.
        monkeypatch.setattr("agent_claims.acquire_or_refresh", crash)

        published = self._claim(root, topic="T-R", agent="zcode", scope="src/**")
        assert published["claimed"] is True
        assert published["cache_state"] == "PARTIAL_UNRECONCILED"
        assert (root / "COLLAB.md").read_text(encoding="utf-8").count("| T-R |") == 1

        monkeypatch.undo()  # the mirror works again
        again = self._claim(root, topic="T-R", agent="zcode", scope="src/**")
        assert again["already"] is True
        assert again["generation"] == published["generation"]
        assert (root / "COLLAB.md").read_text(encoding="utf-8").count("| T-R |") == 1
        cached = json.loads(store.read_text(encoding="utf-8"))["claims"]
        assert [c["task_id"] for c in cached] == ["T-R"]
