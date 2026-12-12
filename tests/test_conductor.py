"""A-Wiki Conductor v0.1.0 — contract tests (TDD: red first).

Product: provider-neutral orchestration head over the A-Wiki brain —
layered config (Serena-inspired), unified status, entry-gate verdicts,
and deterministic objective→work-order planning. Reuses COLLAB claims,
hook registry, and repo gates; adds NO new background services.
"""
from __future__ import annotations

import json
import os
import subprocess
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
    Autouse over this whole module on purpose: it covers the candidate's
    classes too.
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
        }
        # A claims table of four columns (`Chunk/WO | Agent | Claimed |
        # Scope`), the shape templates/work-orders/COLLAB.md installs, is
        # not malformed: K17 evaluates it.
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


def _run_git(cwd, *args, check=True):
    """Run git in a fixture repository with a fixture identity."""
    return subprocess.run(
        ["git", "-c", "user.email=noreply", "-c", "user.name=T", *args],
        cwd=str(cwd), check=check, capture_output=True, text=True)


def _crash_before_mirror(**_kwargs):
    raise OSError("crash before mirror")


def _clone_with_a_published_tracking_ref(path, shape="packed", row=None):
    """A real clone whose claims table carries one row only on `origin/main`.

    `row` is the published row, with its header unless it continues one; the
    default is `T-A` (scripts/**) by zcode. `packed`: `git clone` packs the
    tracking ref at a tip WITHOUT the row, and a later fetch writes a newer
    loose ref beside it; git then serves the packed tip. `loose`: the
    tracking ref was never packed, so the listing does not have it at all
    and it reads as absent. In both shapes the fetched tip is the loose file
    `.git/refs/remotes/origin/main`. `path` must not exist yet. One
    definition for the reader and writer tests in this module and for the
    hook twins in tests/test_check_agent_claim_strict.py."""
    head = TestSharedWorktreeScenarios.HEAD
    origin, seed = path / "origin.git", path / "seed"
    path.mkdir()
    _run_git(path, "init", "-b", "main", str(seed))
    (seed / "COLLAB.md").write_text(head, encoding="utf-8")
    for args in (["add", "COLLAB.md"], ["commit", "-qm", "empty table"]):
        _run_git(seed, *args)
    _run_git(path, "clone", "--quiet", "--bare", str(seed), str(origin))
    clone = path / "clone"
    if shape == "loose":
        clone.mkdir()
        _run_git(clone, "init", "-b", "main")
        (clone / "README.md").write_text("x\n", encoding="utf-8")
        for args in (["add", "README.md"], ["commit", "-qm", "init"]):
            _run_git(clone, *args)
        _run_git(clone, "remote", "add", "origin", str(origin))
    else:
        _run_git(path, "clone", "--quiet", str(origin), str(clone))
        _run_git(clone, "pack-refs", "--all")
    publish = path / "publish"
    _run_git(path, "clone", "--quiet", str(origin), str(publish))
    (publish / "COLLAB.md").write_text(
        row if row is not None else
        head + "| T-A | zcode | 2026-12-02 | scripts/** | main |\n", encoding="utf-8")
    for args in (["add", "COLLAB.md"], ["commit", "-qm", "publish T-A"],
                 ["push", "--quiet", "origin", "main"]):
        _run_git(publish, *args)
    _run_git(clone, "fetch", "--quiet", "origin")
    return clone


def _link_put_on_the_way(clone, place, away):
    """K18, in a clone made by `_clone_with_a_published_tracking_ref`: a
    symbolic link where git creates none, at `place` under `.git` (a
    directory on the way to the tracking ref, or the `packed-refs` file),
    pointed at `away`, a directory that must not exist yet and holds a store
    without the fetched tip. One definition for K18 and for its hook twin in
    tests/test_check_agent_claim_strict.py."""
    import shutil
    git = clone / ".git"
    away.mkdir()
    if place == "packed-refs":
        shutil.copy(git / "packed-refs", away / "packed-refs")
        (git / "refs" / "remotes" / "origin" / "main").unlink()
        (git / "packed-refs").unlink()
        (git / "packed-refs").symlink_to(away / "packed-refs")
    else:
        shutil.rmtree(git / place)
        (git / place).symlink_to(away, target_is_directory=True)


def _older_interpreter() -> str | None:
    """An interpreter installed on this machine that is older than the one
    running the tests, or None. The project declares Python 3.9 as its
    oldest (`pyproject.toml`), and a harness starts its hooks with whatever
    `python3` comes first. The suites cannot run under such an interpreter
    here (it has no test framework), so the writer and the hook are started
    under it instead. One definition for K28 and for its hook twin in
    tests/test_check_agent_claim_strict.py."""
    import shutil
    found: list[tuple[tuple[int, ...], str]] = []
    for name in ("/usr/bin/python3", "python3.8", "python3.9", "python3.10", "python3.11"):
        path = shutil.which(name)
        if path is None:
            continue
        try:
            asked = subprocess.run([path, "-c", "import sys; print(*sys.version_info[:3])"],
                                   capture_output=True, text=True, timeout=30)
            version = tuple(int(part) for part in asked.stdout.split())
        except (OSError, ValueError):
            continue
        if len(version) == 3 and version < sys.version_info[:3]:
            found.append((version, path))
    return min(found)[1] if found else None


_WRITER_UNDER_ONE_INTERPRETER = """
import json, sys
from conductor.bridge import ClaimConflict, add_claim
repo, store = sys.argv[1], sys.argv[2]
answer = {}
try:
    answer["published"] = add_claim(repo_root=repo, topic="T-A", agent="zcode",
                                    scope="scripts/**", branch="main",
                                    claims_store=store)["claimed"]
except Exception as exc:
    answer["published_error"] = type(exc).__name__ + ": " + str(exc)[:160]
try:
    add_claim(repo_root=repo, topic="T-B", agent="other_agent", scope="scripts/x.py",
              branch="main", claims_store=store)
    answer["overlapping"] = "claimed"
except ClaimConflict:
    answer["overlapping"] = "refused"
except Exception as exc:
    answer["overlapping_error"] = type(exc).__name__ + ": " + str(exc)[:160]
print(json.dumps(answer))
"""


def _started_without_bypasses(args: list[str], **kwargs) -> subprocess.CompletedProcess:
    """Run a command with no bypass variable in its environment."""
    env = {name: value for name, value in os.environ.items()
           if name not in ("HOOK_SKIP", "AWIKI_CLAIM_GATE", "AWIKI_DURABLE_CLAIMS_FILE")}
    return subprocess.run(args, env=env, **kwargs)


class TestSharedWorktreeScenarios:
    """#102 A1 scenarios the V3.3 candidate does not exercise, driven through
    REAL linked Git worktrees of one repository, and through real clones of a
    bare origin (S3, S4, S1k, S1m). They are never isolated synthetic tables.

    S1  overlapping scope across two worktrees: at most one effective grant.
        The writer lock (Git common dir) serialises writers in TIME, but each
        reads the COLLAB.md of its own checkout, so a row published from a
        sibling worktree is invisible to the scope fence.
    S2  crash after publish, before the cache mirror: reported, not raised;
        a retry converges idempotently on the same generation and one row.
    """
    HEAD = "| Chunk/WO | Agent | Claimed | Scope | Branch / PR |\n|---|---|---|---|---|\n"

    def _lone_repo(self, path, branch="develop"):
        """A stand-alone repository with a committed, empty claims table."""
        path.mkdir()
        _run_git(path, "init", "-b", branch)
        (path / "COLLAB.md").write_text(self.HEAD, encoding="utf-8")
        _run_git(path, "add", "COLLAB.md")
        _run_git(path, "commit", "-qm", "seed")
        return path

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

    def test_s1d_a_table_deleted_at_the_accepted_tip_refuses_instead_of_granting(self, tmp_path):
        """Fail closed. The accepted ref resolves, and its tip carries no
        table at all: it was deleted there. An empty authority view would let
        any scope through, so the writer must refuse rather than report
        nothing to overlap with. The edit hook may not deny a repository that
        has no table yet, and stays claim-free here (S1f). A ref that is
        merely absent is not this case: `origin/main` is absent in the
        fixtures of this class, which have no remote."""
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
        """Fail closed. A ref that exists is resolved to a commit and TYPED
        before anything is read from it. A quiet `rev-parse` is not enough:
        it answers for the ref, not for what the ref points at, so a corrupt
        tip commit looked like "no such ref", a real accepted line was
        skipped, the view came back empty, and the overlap was granted."""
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
        """Fail closed. The ref iterator does not list a ref it cannot read,
        which is the same silence it gives a ref that does not exist. What
        separates the two is the ref's own path on disk: here the loose ref
        file exists and is unreadable, so the ref is present but cannot be
        read. (Before this was decided from git's stderr text, which only an
        English-speaking git prints.) Both the writer and the hook must see
        this as unreadable, never absent.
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
        """Fail closed. "No table" is concluded only from a tree that can be
        LISTED. Here the accepted commit's root tree is corrupt, so nothing
        can be read from that commit: no listing, and therefore no absence.
        The probe this reader used, `rev-parse --verify <ref>:COLLAB.md`,
        could not tell this from a deleted path (it exits 128 here and 1 for
        a path that was never there), and the workspace was left claim-free."""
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
        with pytest.raises(ClaimConflict, match="commit's tree"):
            self._claim(other, topic="T-B", agent="zcode",
                        scope="scripts/x.py", branch="feature/other")
        assert "T-B" not in (other / "COLLAB.md").read_text(encoding="utf-8")

    # ---- round 5: the rest of the "cannot be read" family. Every test here
    # was a claim-free view, or a refusal of a healthy repository, before it.

    def test_s1j_a_namespace_that_extends_the_name_is_not_the_ref(self, tmp_path):
        """The reader was over-tight, not open, here. `for-each-ref <ref>`
        takes a match PATTERN, so a branch `main/fix-x` is listed when
        `refs/heads/main` is asked for. A repository with no `main` at all
        was then told its ref existed but could not be resolved: every claim
        refused and every gated edit denied. Only a listed name equal to the
        asked-for ref is that ref."""
        from conductor.bridge import _authority_claims
        lone = self._lone_repo(tmp_path / "lone")
        _run_git(lone, "branch", "main/fix-x")

        assert _authority_claims(lone) == []
        assert self._claim(lone, topic="T-A", agent="zcode", scope="src/**",
                           branch="develop")["claimed"] is True

    def test_s1k_a_namespace_under_the_tracking_name_is_not_the_tracking_ref(
            self, tmp_path):
        """The same mistake on the preferred authority ref, in a clone: the
        origin's only branch is `main/feature-x`, so the clone holds
        `refs/remotes/origin/main/feature-x` and `refs/remotes/origin/main`
        is a directory, not a ref."""
        from conductor.bridge import _authority_claims
        seed = self._lone_repo(tmp_path / "seed", branch="main/feature-x")
        origin = tmp_path / "origin.git"
        _run_git(seed, "clone", "--quiet", "--bare", str(seed), str(origin))
        clone = tmp_path / "clone"
        _run_git(tmp_path, "clone", "--quiet", str(origin), str(clone))

        assert _authority_claims(clone) == []
        assert self._claim(clone, topic="T-A", agent="zcode", scope="src/**",
                           branch="main/feature-x")["claimed"] is True

    def test_s1l_a_ref_that_points_nowhere_is_not_absent(self, tmp_path):
        """Fail closed. A symbolic ref whose target does not exist is not
        listed by the ref iterator and prints no warning there either, so it
        read as "no such ref". It is a ref that exists and cannot be read:
        git says so itself (`warning: ignoring dangling symref`) and the
        symref file is on disk. The row published on that line must not
        vanish with it."""
        from conductor.bridge import ClaimConflict, _authority_claims
        root, other = self._shared_repo(tmp_path)
        self._publish_on_main(root)
        _run_git(root, "symbolic-ref", "refs/heads/main", "refs/heads/nope")

        with pytest.raises(ClaimConflict, match="cannot be read"):
            _authority_claims(other)                          # writer
        with pytest.raises(ClaimConflict, match="cannot be read"):
            _authority_claims(other, table_absent_ok=True)    # hook
        with pytest.raises(ClaimConflict, match="cannot be read"):
            self._claim(other, topic="T-B", agent="zcode",
                        scope="scripts/x.py", branch="feature/other")
        assert "T-B" not in (other / "COLLAB.md").read_text(encoding="utf-8")

    def test_s1m_a_tracking_ref_that_points_nowhere_is_not_absent(self, tmp_path):
        """S1l on the PREFERRED authority ref of a clone. Skipping it does not
        leave an empty view here: the reader falls back to the clone's local
        main, which predates the published row, so the claim is silently
        replaced by an older table that lacks it."""
        from conductor.bridge import ClaimConflict, _authority_claims
        origin, clone = self._origin_and_clone(tmp_path)
        self._publish_to_origin(origin, tmp_path)
        _run_git(clone, "fetch", "--quiet", "origin")
        assert [c["chunk"] for c in _authority_claims(clone)] == ["T-A"]
        _run_git(clone, "symbolic-ref", "refs/remotes/origin/main",
                 "refs/remotes/origin/nope")

        with pytest.raises(ClaimConflict, match="cannot be read"):
            _authority_claims(clone)
        with pytest.raises(ClaimConflict, match="cannot be read"):
            _authority_claims(clone, table_absent_ok=True)

    def test_s1n_a_broken_ref_with_a_longer_name_does_not_condemn_the_shorter_one(
            self, tmp_path):
        """The converse of S1h, so the fence is not over-tight. A stray file
        inside `refs/heads/main/` makes git warn about a broken ref named
        `refs/heads/main/keep`. That warning used to be read as "main exists
        but cannot be read". It says nothing about `main`, which does not
        exist: nothing about a ref may be decided from git's prose."""
        from conductor.bridge import _authority_claims
        lone = self._lone_repo(tmp_path / "lone")
        _run_git(lone, "branch", "main/fix-x")
        (lone / ".git" / "refs" / "heads" / "main" / "keep").write_text(
            "not a ref\n", encoding="utf-8")

        assert _authority_claims(lone) == []
        assert self._claim(lone, topic="T-A", agent="zcode", scope="src/**",
                           branch="develop")["claimed"] is True

    def test_s1o_an_inherited_git_dir_cannot_redirect_the_authority(
            self, tmp_path, monkeypatch):
        """Git resolves the repository from GIT_DIR before it looks at the
        directory it was started in. An inherited GIT_DIR (a parent process, a
        git hook) that names an empty repository made the reader "inside a
        repository" that has no refs at all: a claim-free view of a checkout
        that has a published claim. The authority read describes the
        repository at the given root and nothing else."""
        from conductor.bridge import _authority_claims
        root, other = self._shared_repo(tmp_path)
        self._publish_on_main(root)
        elsewhere = tmp_path / "elsewhere.git"
        _run_git(tmp_path, "init", "--bare", str(elsewhere))
        monkeypatch.setenv("GIT_DIR", str(elsewhere))

        assert [c["chunk"] for c in _authority_claims(other)] == ["T-A"]
        assert [c["chunk"] for c in _authority_claims(other, table_absent_ok=True)] == ["T-A"]

    def test_s1p_a_replace_ref_cannot_rewrite_the_accepted_table(self, tmp_path):
        """A replace ref makes every git command serve another object in
        place of the accepted commit. With one in place the reader was shown
        a table that never had the row, and reported no claims. The accepted
        line is what is committed, so replace refs are not honoured here."""
        from conductor.bridge import _authority_claims
        root, other = self._shared_repo(tmp_path)
        self._publish_on_main(root)
        tip = _run_git(root, "rev-parse", "refs/heads/main").stdout.strip()
        _run_git(root, "checkout", "-q", "--orphan", "replacement")
        _run_git(root, "rm", "-q", "-rf", ".")
        (root / "COLLAB.md").write_text(self.HEAD, encoding="utf-8")
        _run_git(root, "add", "COLLAB.md")
        _run_git(root, "commit", "-qm", "a table without the row")
        replacement = _run_git(root, "rev-parse", "HEAD").stdout.strip()
        _run_git(root, "checkout", "-q", "main")
        _run_git(root, "update-ref", f"refs/replace/{tip}", replacement)

        assert [c["chunk"] for c in _authority_claims(other)] == ["T-A"]

    def test_s1q_a_root_tree_that_cannot_be_read_is_not_an_absent_table(
            self, tmp_path):
        """Fail closed. S1i broke the tree's bytes; here the tree object is
        gone. Both make `rev-parse --verify --quiet <ref>:COLLAB.md` exit 1,
        the code this reader took for "the tree has no such path", so the
        hook saw no table at all. A path is absent only when the tree can be
        LISTED and does not contain it."""
        from conductor.bridge import ClaimConflict, _authority_claims
        root, other = self._shared_repo(tmp_path)
        self._publish_on_main(root)
        tip = _run_git(root, "rev-parse", "refs/heads/main").stdout.strip()
        tree = _run_git(root, "rev-parse", f"{tip}^{{tree}}").stdout.strip()
        (root / ".git" / "objects" / tree[:2] / tree[2:]).unlink()

        with pytest.raises(ClaimConflict, match="commit's tree"):
            _authority_claims(other)                          # writer
        with pytest.raises(ClaimConflict, match="commit's tree"):
            _authority_claims(other, table_absent_ok=True)    # hook
        with pytest.raises(ClaimConflict, match="commit's tree"):
            self._claim(other, topic="T-B", agent="zcode",
                        scope="scripts/x.py", branch="feature/other")
        assert "T-B" not in (other / "COLLAB.md").read_text(encoding="utf-8")

    def test_s1r_a_table_that_is_a_directory_is_not_read_as_a_table(self, tmp_path):
        """Fail closed on a type. `git show <ref>:COLLAB.md` exits 0 for a
        directory too and prints a listing of its names, which was then
        parsed as the table and, holding no row, read as "no claims"."""
        from conductor.bridge import ClaimConflict, _authority_claims
        lone = tmp_path / "lone"
        lone.mkdir()
        _run_git(lone, "init", "-b", "main")
        (lone / "COLLAB.md").mkdir()
        (lone / "COLLAB.md" / "inner.md").write_text(self.HEAD, encoding="utf-8")
        _run_git(lone, "add", "-A")
        _run_git(lone, "commit", "-qm", "table is a directory")

        with pytest.raises(ClaimConflict, match="not a regular file"):
            _authority_claims(lone)                          # writer
        with pytest.raises(ClaimConflict, match="not a regular file"):
            _authority_claims(lone, table_absent_ok=True)    # hook

    def test_s1s_a_table_that_is_a_symlink_is_not_followed(self, tmp_path):
        """Fail closed on a type. For a symlink `git show` prints the link's
        TARGET, one line of text with no row in it, which read as "no
        claims". The accepted table is a regular file or it is not a table."""
        from conductor.bridge import ClaimConflict, _authority_claims
        lone = tmp_path / "lone"
        lone.mkdir()
        _run_git(lone, "init", "-b", "main")
        (lone / "docs").mkdir()
        (lone / "docs" / "COLLAB.md").write_text(
            self.HEAD + "| T-A | zcode | 2026-12-02 | scripts/** | main |\n",
            encoding="utf-8")
        _run_git(lone, "add", "-A")
        _run_git(lone, "commit", "-qm", "seed")
        target = subprocess.run(["git", "hash-object", "-w", "--stdin"], cwd=lone,
                                input="docs/COLLAB.md", capture_output=True,
                                text=True, check=True).stdout.strip()
        _run_git(lone, "update-index", "--add", "--cacheinfo",
                 f"120000,{target},COLLAB.md")
        _run_git(lone, "commit", "-qm", "table is a symlink")

        with pytest.raises(ClaimConflict, match="not a regular file"):
            _authority_claims(lone)                          # writer
        with pytest.raises(ClaimConflict, match="not a regular file"):
            _authority_claims(lone, table_absent_ok=True)    # hook

    def _repo_with_committed_table(self, path, table):
        path.mkdir()
        _run_git(path, "init", "-b", "main")
        (path / "COLLAB.md").write_text(table, encoding="utf-8")
        _run_git(path, "add", "COLLAB.md")
        _run_git(path, "commit", "-qm", "table")
        return path

    def test_s1t_conflict_markers_in_the_accepted_table_are_not_skipped(
            self, tmp_path):
        """Fail closed on content. A conflict marker is not a table row, so
        it ended the table for the strict reader, and every row after it was
        dropped without a word: a claim committed behind a marker did not
        exist. A committed table that still carries markers is not a table
        anyone can evaluate."""
        from conductor.bridge import ClaimConflict, _authority_claims
        table = (self.HEAD + "<<<<<<< HEAD\n"
                 "| T-A | zcode | 2026-12-02 | scripts/** | main |\n"
                 "=======\n>>>>>>> other\n")
        lone = self._repo_with_committed_table(tmp_path / "lone", table)

        with pytest.raises(ClaimConflict, match="conflict marker"):
            _authority_claims(lone)                          # writer
        with pytest.raises(ClaimConflict, match="conflict marker"):
            _authority_claims(lone, table_absent_ok=True)    # hook

    def test_s1u_claim_rows_outside_a_recognised_table_are_not_dropped(
            self, tmp_path):
        """Fail closed on content. The claims table is found by the exact
        spelling of its header and ends at the first line that is not a
        table row. One edited header cell, or one stray line inside the
        table, and the reader returns the rows it still recognises and says
        nothing about the rest: a published claim stops existing. A row
        shaped like a claim that the reader did not count makes the table
        unevaluable. The stray line sits AFTER retired rows on purpose: a
        check that only compares counts is fooled when the rows still
        counted outnumber the ones that were dropped."""
        from conductor.bridge import ClaimConflict, _authority_claims
        header = "| Chunk/WO | Agent | Claimed | Scope | Branch / PR |\n|---|---|---|---|---|\n"
        retired = "| \u2705 DONE 2026-01-01: T-OLD | zcode | 2026-01-01 | docs/** | main |\n"
        row = "| T-A | zcode | 2026-12-02 | scripts/** | main |\n"
        damaged = {
            "edited_header": "| Chunk / WO | Agent | Claimed | Scope | Branch / PR |\n"
                             "|---|---|---|---|---|\n" + row,
            "stray_line_inside": header + retired * 6 + "=======\n" + row,
        }
        for name, table in damaged.items():
            lone = self._repo_with_committed_table(tmp_path / name, table)

            with pytest.raises(ClaimConflict, match="outside a recognised claims table"):
                _authority_claims(lone)                      # writer
            with pytest.raises(ClaimConflict, match="outside a recognised claims table"):
                _authority_claims(lone, table_absent_ok=True)  # hook

    def test_s1v_a_repository_that_cannot_be_resolved_is_not_a_plain_directory(
            self, tmp_path):
        """Fail closed. "Not a Git repository" is how git answers a plain
        directory, and also how it answers a repository whose ref store or
        worktree link it cannot resolve. The reader took the second for the
        first and called the workspace claim-free. A repository marker on the
        path makes a failed probe an error, not an absence."""
        from conductor.bridge import ClaimConflict, _authority_claims
        root, other = self._shared_repo(tmp_path)
        self._publish_on_main(root)
        link = other / ".git"
        saved = link.read_text(encoding="utf-8")
        link.write_text("gitdir: /nonexistent/gitdir\n", encoding="utf-8")
        try:
            with pytest.raises(ClaimConflict, match="cannot be resolved"):
                _authority_claims(other)                      # writer
            with pytest.raises(ClaimConflict, match="cannot be resolved"):
                _authority_claims(other, table_absent_ok=True)  # hook
        finally:
            link.write_text(saved, encoding="utf-8")

        refs = root / ".git" / "refs"
        refs.chmod(0o000)
        try:
            with pytest.raises(ClaimConflict, match="cannot be resolved"):
                _authority_claims(other, table_absent_ok=True)
        finally:
            refs.chmod(0o755)

    def test_s1w_a_ref_that_points_at_a_non_commit_is_not_an_accepted_line(
            self, tmp_path):
        """Fail closed on a type. `rev-parse --verify --quiet <ref>^{commit}`
        and `cat-file -t <ref>^{commit}` both answer "commit" for a blob, so
        a ref that points at a file would pass as an accepted line. Git's own
        writer refuses to put one there, so the ref file is written by hand.
        The object a ref points at is typed, plainly, before anything is read
        from it."""
        from conductor.bridge import ClaimConflict, _authority_claims
        root, other = self._shared_repo(tmp_path)
        self._publish_on_main(root)
        blob = _run_git(root, "rev-parse", "main:COLLAB.md").stdout.strip()
        (root / ".git" / "refs" / "heads" / "main").write_text(blob + "\n", encoding="utf-8")

        with pytest.raises(ClaimConflict, match="commit cannot be resolved"):
            _authority_claims(other)
        with pytest.raises(ClaimConflict, match="commit cannot be resolved"):
            _authority_claims(other, table_absent_ok=True)

    def test_s1x_a_reference_store_that_cannot_be_read_is_not_a_ref_free_repository(
            self, tmp_path):
        """Fail closed. The reference store is the first thing asked for, and
        a store that cannot be read answers with an error, not with an empty
        list. Reading that error as "no such ref" made every claim in the
        repository vanish. The refs are packed first, so that no loose file
        is left to give the right answer for the wrong reason."""
        from conductor.bridge import ClaimConflict, _authority_claims
        table = self.HEAD + "| T-A | zcode | 2026-12-02 | scripts/** | main |\n"
        lone = self._repo_with_committed_table(tmp_path / "lone", table)
        _run_git(lone, "pack-refs", "--all")
        packed = lone / ".git" / "packed-refs"
        packed.write_text(": not a ref\n", encoding="utf-8")

        with pytest.raises(ClaimConflict, match="cannot read the reference store"):
            _authority_claims(lone)                          # writer
        with pytest.raises(ClaimConflict, match="cannot read the reference store"):
            _authority_claims(lone, table_absent_ok=True)    # hook

        # The same store with the damaged file gone: git now lists nothing
        # and reports no error. The commits are still there, so "no ref" is
        # a loss and not an emptiness.
        packed.unlink()
        with pytest.raises(ClaimConflict, match="holds history but lists no reference"):
            _authority_claims(lone)                          # writer
        with pytest.raises(ClaimConflict, match="holds history but lists no reference"):
            _authority_claims(lone, table_absent_ok=True)    # hook

    def test_s1y_a_damaged_reftable_store_is_not_a_ref_free_repository(self, tmp_path):
        """Fail closed. On the reftable backend git answers a damaged store
        with an EMPTY listing: no error and no warning, for a truncated,
        deleted or unreadable table alike (`git refs verify` passes as well).
        The repository still holds its commits, and that is the one fact the
        damage cannot hide. A healthy store in which a ref is merely missing
        is still read as absent."""
        from conductor.bridge import ClaimConflict, _authority_claims
        lone = tmp_path / "lone"
        made = subprocess.run(
            ["git", "init", "-b", "main", "--ref-format=reftable", str(lone)],
            capture_output=True, text=True)
        if made.returncode != 0:
            pytest.skip("this Git has no reftable backend")
        table = self.HEAD + "| T-A | zcode | 2026-12-02 | scripts/** | main |\n"
        (lone / "COLLAB.md").write_text(table, encoding="utf-8")
        _run_git(lone, "add", "COLLAB.md")
        _run_git(lone, "commit", "-qm", "table")
        _run_git(lone, "update-ref", "refs/remotes/origin/main", "main")
        assert [c["chunk"] for c in _authority_claims(lone)] == ["T-A"]

        _run_git(lone, "update-ref", "-d", "refs/remotes/origin/main")
        assert [c["chunk"] for c in _authority_claims(lone)] == ["T-A"]

        for stored in (lone / ".git" / "reftable").glob("*.ref"):
            stored.write_bytes(b"")
        with pytest.raises(ClaimConflict, match="holds history but lists no reference"):
            _authority_claims(lone)                          # writer
        with pytest.raises(ClaimConflict, match="holds history but lists no reference"):
            _authority_claims(lone, table_absent_ok=True)    # hook

    def test_s1z_when_git_cannot_say_where_a_ref_is_stored_it_is_not_absent(
            self, tmp_path, monkeypatch):
        """Fail closed. The path of a ref is a question the reader asks
        before it believes the ref is absent, and an answer that does not
        come is not "the ref does not exist". No state was found in which
        git fails this command by itself, so the answer is replaced here."""
        from conductor import bridge
        lone = self._lone_repo(tmp_path / "lone")    # on `develop`: main is absent
        real_run = subprocess.run

        def refusing(*args, **kwargs):
            done = real_run(*args, **kwargs)
            if "--git-path" in args[0]:
                done.returncode = 128
            return done

        monkeypatch.setattr(subprocess, "run", refusing)
        with pytest.raises(bridge.ClaimConflict, match="cannot ask where the ref is stored"):
            bridge._authority_claims(lone)                     # writer
        with pytest.raises(bridge.ClaimConflict, match="cannot ask where the ref is stored"):
            bridge._authority_claims(lone, table_absent_ok=True)  # hook

    # ---- clones, a stale remote-tracking ref, and a lost ACK with a conflict

    def _origin_and_clone(self, tmp_path):
        """A bare ORIGIN plus a CLONE of it: two repositories with separate
        object stores, the shape every real checkout has and no earlier
        fixture did. Returns (origin, clone)."""
        seed = self._lone_repo(tmp_path / "seed", branch="main")
        origin = tmp_path / "origin.git"
        _run_git(seed, "clone", "--quiet", "--bare", str(seed), str(origin))
        clone = tmp_path / "clone"
        _run_git(tmp_path, "clone", "--quiet", str(origin), str(clone))
        return origin, clone

    def _publish_to_origin(self, origin, tmp_path):
        """Publish T-A (scripts/**) straight on the bare origin's main."""
        work = tmp_path / "publish"
        _run_git(tmp_path, "clone", "--quiet", str(origin), str(work))
        assert self._claim(work, topic="T-A", agent="zcode", scope="scripts/**")["claimed"]
        _run_git(work, "add", "COLLAB.md")
        _run_git(work, "commit", "-m", "publish T-A")
        _run_git(work, "push", "--quiet", "origin", "main")

    def test_s3_clone_refuses_an_overlap_and_allows_a_disjoint_scope(self, tmp_path):
        """The CLONE half of "worktrees and clones", which no earlier test
        exercised: every fixture used linked worktrees of one repository. Here
        the claim lives in a separate repository (the origin) and reaches the
        clone only through `refs/remotes/origin/main`, the FIRST ref the
        authority helper prefers and the one no fixture had ever populated.
        The clone's own table does not contain the row. An overlapping scope
        is refused and a disjoint one is granted, so the fence is exactly as
        wide as the published claim."""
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
        assert self._claim(clone, topic="T-C", agent="zcode",
                           scope="docs/**")["claimed"] is True

    def test_s4_a_stale_tracking_ref_grants_the_overlap_until_fetched(self, tmp_path):
        """A LIMIT, pinned because it must not be mistaken for safety. STALE
        PUBLICATION as the integrator means it: the claim IS on the origin,
        but this clone's `refs/remotes/origin/main` predates it because
        nothing was fetched. The authority view reads the local tracking ref,
        so Git alone cannot show the clone the published claim. Before a
        fetch the view is empty and the writer GRANTS an overlapping scope;
        that is what this test records. After a fetch the view holds the
        claim and the overlap is refused. Nothing in the code enforces that
        fetch: until a mechanical fence exists, fetch-before-claim is a hard
        requirement of the process, not a property of the reader."""
        from conductor.bridge import ClaimConflict, _authority_claims
        origin, clone = self._origin_and_clone(tmp_path)
        self._publish_to_origin(origin, tmp_path)

        assert _authority_claims(clone) == []
        assert self._claim(clone, topic="T-B", agent="zcode",
                           scope="scripts/x.py")["claimed"] is True

        _run_git(clone, "fetch", "--quiet", "origin")
        assert [c["chunk"] for c in _authority_claims(clone)] == ["T-A"]
        with pytest.raises(ClaimConflict, match="scope overlaps live claim"):
            self._claim(clone, topic="T-C", agent="zcode", scope="scripts/x.py")

    def test_s5_lost_ack_then_a_conflicting_claim_is_refused_not_replayed(
            self, tmp_path, monkeypatch):
        """The CONFLICT half of "lost ACK recovery without blind replay",
        which S2 does not cover (S2 retries into an unchanged world). The ACK
        is lost, and BEFORE the retry another writer publishes an overlapping
        scope under its own task id on the ACCEPTED line. The retry carries
        the same task id and the same scope, so it looks idempotent. It is
        not one: the fence checks the requested scope against every live row,
        the other writer's included, so the retry is refused, nothing is
        replayed, and the retrying checkout's table stays byte-identical.
        Recovery after a lost ACK is a reconcile by a human, never a replay."""
        from conductor.bridge import ClaimConflict, _authority_claims
        root, other = self._shared_repo(tmp_path)
        with monkeypatch.context() as crash:
            crash.setattr("agent_claims.acquire_or_refresh", _crash_before_mirror)
            published = self._claim(root, topic="T-R", agent="zcode", scope="src/**")
        assert published["claimed"] is True
        assert published["cache_state"] == "PARTIAL_UNRECONCILED"

        # The other writer publishes T-O on the accepted line while this
        # checkout still holds its own uncommitted T-R row.
        (other / "COLLAB.md").write_text(
            self.HEAD + "| T-O | other_agent | 2026-12-02 | src/generated/** | main |\n",
            encoding="utf-8")
        _run_git(other, "add", "COLLAB.md")
        _run_git(other, "commit", "-qm", "other writer publishes T-O")
        _run_git(root, "update-ref", "refs/heads/main", "refs/heads/feature/other")
        assert [c["chunk"] for c in _authority_claims(root)] == ["T-O"]

        before = (root / "COLLAB.md").read_bytes()
        assert before.count(b"| T-R |") == 1

        with pytest.raises(ClaimConflict, match="scope overlaps live claim 'T-O'"):
            self._claim(root, topic="T-R", agent="zcode", scope="src/**")
        with pytest.raises(ClaimConflict, match="scope overlaps live claim"):
            self._claim(root, topic="T-N", agent="zcode", scope="src/generated/x.py")
        assert (root / "COLLAB.md").read_bytes() == before

    def test_s2_crash_after_publish_converges_on_the_durable_row(self, tmp_path, monkeypatch):
        root, _other = self._shared_repo(tmp_path)
        store = root / "mirror.json"

        # The REAL `_mirror_local_claim` and its own try/except stay in place.
        # The crash is scoped, so this module's cache isolation outlives it.
        with monkeypatch.context() as crash:
            crash.setattr("agent_claims.acquire_or_refresh", _crash_before_mirror)
            published = self._claim(root, topic="T-R", agent="zcode", scope="src/**")
        assert published["claimed"] is True
        assert published["cache_state"] == "PARTIAL_UNRECONCILED"
        assert (root / "COLLAB.md").read_text(encoding="utf-8").count("| T-R |") == 1

        again = self._claim(root, topic="T-R", agent="zcode", scope="src/**")  # mirror works
        assert again["already"] is True
        assert again["generation"] == published["generation"]
        assert (root / "COLLAB.md").read_text(encoding="utf-8").count("| T-R |") == 1
        cached = json.loads(store.read_text(encoding="utf-8"))["claims"]
        assert [c["task_id"] for c in cached] == ["T-R"]

    # ---- identity: an existing row answers only to its own parameters. A
    # re-claim with the same task id is idempotent ONLY when owner, scope and
    # branch are the ones the row was published with.

    def _row_claimed_by_zcode(self, tmp_path):
        root, _other = self._shared_repo(tmp_path)
        assert self._claim(root, topic="T-A", agent="zcode", scope="scripts/**")["claimed"]
        return root

    def _assert_one_row(self, root):
        assert (root / "COLLAB.md").read_text(encoding="utf-8").count("| T-A |") == 1

    def test_m1_a_row_cannot_be_reclaimed_by_another_owner(self, tmp_path):
        from conductor.bridge import ClaimConflict
        root = self._row_claimed_by_zcode(tmp_path)

        with pytest.raises(ClaimConflict, match="'T-A' already claimed by 'zcode'"):
            self._claim(root, topic="T-A", agent="other_agent", scope="scripts/**")
        self._assert_one_row(root)

    def test_m2_a_row_cannot_be_reclaimed_with_another_scope(self, tmp_path):
        from conductor.bridge import ClaimConflict
        root = self._row_claimed_by_zcode(tmp_path)

        with pytest.raises(ClaimConflict, match="'T-A' scope mismatch"):
            self._claim(root, topic="T-A", agent="zcode", scope="docs/**")
        self._assert_one_row(root)

    def test_m3_a_row_cannot_be_reclaimed_on_another_branch(self, tmp_path):
        from conductor.bridge import ClaimConflict
        root = self._row_claimed_by_zcode(tmp_path)

        with pytest.raises(ClaimConflict, match="'T-A' branch mismatch"):
            self._claim(root, topic="T-A", agent="zcode", scope="scripts/**",
                        branch="feature/other")
        self._assert_one_row(root)

    # ---- review round 6, at 77b49d23d. K1-K3 close three states in which a
    # published claim read as absent or an ordinary repository read as broken;
    # K4, K5 and K8 give three refusals of the reader the test they lacked;
    # K6, K9 and K10 pin behaviour that was true and unproven. Every state is
    # proven again through the real hook script in
    # tests/test_check_agent_claim_strict.py, except a git that does not
    # answer (K8), which exists only when git's answer is replaced. K2 and K7
    # are rules of the writer.

    def test_k1_a_ref_directory_that_cannot_be_read_is_not_an_absent_or_stale_ref(
            self, tmp_path):
        """Fail closed. Git's ref iterator walks the loose refs directory by
        directory and skips one it cannot read without a word. With
        `refs/remotes/origin` unreadable the published row is gone from the
        listing: git serves an OLDER packed entry under the same name, or
        lists nothing and the ref reads as absent. Both left the writer and
        the hook a checkout with no claim on `scripts/**`, and the overlap
        was granted. The directories on the way to a ref must be listable
        before anything is concluded from the listing."""
        from conductor.bridge import ClaimConflict, _authority_claims
        for shape in ("packed", "loose"):
            clone = _clone_with_a_published_tracking_ref(tmp_path / shape, shape)
            directory = clone / ".git" / "refs" / "remotes" / "origin"
            directory.chmod(0o000)
            try:
                for view in (dict(), dict(table_absent_ok=True)):   # writer, hook
                    with pytest.raises(ClaimConflict,
                                       match="directory that may hold the ref cannot be read"):
                        _authority_claims(clone, **view)
                if shape == "packed":                 # a checkout that can claim
                    with pytest.raises(ClaimConflict, match="directory that may hold the ref"):
                        self._claim(clone, topic="T-B", agent="zcode", scope="scripts/x.py")
                    assert "T-B" not in (clone / "COLLAB.md").read_text(encoding="utf-8")
            finally:
                directory.chmod(0o755)
            # The row was there all along: only the directory was unreadable.
            assert [c["chunk"] for c in _authority_claims(clone)] == ["T-A"]

    def test_k2_a_task_id_that_is_published_cannot_be_claimed_by_another_owner(
            self, tmp_path):
        """A row is the requester's own only when the OWNER matches. The
        scope fence skipped every row that carried the requested task id,
        whoever had published it: a second agent could write the same id
        over a published claim, on the same scope, and the first owner's
        own re-claim was then refused. The fence takes the owner into
        account, and a published row under that id belongs to its owner."""
        from conductor.bridge import ClaimConflict
        root, other = self._shared_repo(tmp_path)
        self._publish_on_main(root)
        before = (other / "COLLAB.md").read_bytes()

        for scope in ("scripts/lib/x.py", "docs/**"):
            with pytest.raises(ClaimConflict, match="'T-A' already claimed by 'zcode'"):
                self._claim(other, topic="T-A", agent="bob", scope=scope,
                            branch="feature/other")
        assert (other / "COLLAB.md").read_bytes() == before

        # Not tighter than that: the owner is not refused as another owner
        # is. The request is measured against the published row itself
        # (K25). Under another branch it is refused by the row's own rule:
        # it was granted, and a second row with the id was written. In the
        # checkout that holds the row the owner re-claims as before.
        with pytest.raises(ClaimConflict, match="'T-A' branch mismatch: durable='main'"):
            self._claim(other, topic="T-A", agent="ZCode", scope="scripts/**",
                        branch="feature/other")
        assert (other / "COLLAB.md").read_bytes() == before
        assert self._claim(root, topic="T-A", agent="ZCode", scope="scripts/**")["claimed"] is True

    def test_k3_another_spelling_of_the_accepted_branch_is_not_that_branch(
            self, tmp_path):
        """The reader was over-tight here. On a case-insensitive filesystem
        a ref file `refs/heads/Main` is found when `refs/heads/main` is asked
        for by path, so a repository whose accepted branch is spelled with
        another case was told its ref existed and could not be read: every
        claim refused and every gated edit denied. The listing decides, and
        it knows only exact names. Red against the old code only on a
        case-insensitive filesystem, which is what macOS and Windows give; on
        a case-sensitive one the old code passed here too, so this test
        cannot fail there."""
        from conductor.bridge import _authority_claims
        lone = tmp_path / "lone"
        lone.mkdir()
        _run_git(lone, "init", "-b", "Main")
        (lone / "COLLAB.md").write_text(self.HEAD, encoding="utf-8")
        for args in (["add", "COLLAB.md"], ["commit", "-qm", "seed"]):
            _run_git(lone, *args)

        assert _authority_claims(lone) == []
        assert _authority_claims(lone, table_absent_ok=True) == []
        assert self._claim(lone, topic="T-A", agent="zcode", scope="src/**",
                           branch="Main")["claimed"] is True

    def test_k4_a_claims_table_of_another_width_is_not_evaluated(self, tmp_path):
        """Fail closed on the header. The claims table has five columns, or
        four that name the agent, the claim date and the scope (K17), and
        every reader takes the scope from the fourth cell and the branch from
        the fifth. A table with six columns was accepted and read positionally:
        the fourth cell of each row, a status here, became the scope, and the
        published claim matched nothing. A table whose header has another
        width, or four cells that do not name the scope, is not a table this
        code can evaluate."""
        from conductor.bridge import ClaimConflict, _authority_claims
        wide = {
            "six": "| Chunk/WO | Agent | Claimed | Status | Scope | Branch |\n"
                   "|---|---|---|---|---|---|\n"
                   "| T-A | zcode | 2026-12-02 | active | scripts/** | main |\n",
            "four": "| Chunk/WO | Agent | Claimed | Status |\n|---|---|---|---|\n"
                    "| T-A | zcode | 2026-12-02 | scripts/** |\n",
        }
        for name, table in wide.items():
            lone = self._repo_with_committed_table(tmp_path / name, table)

            with pytest.raises(ClaimConflict, match="claims header at line 1 has "):
                _authority_claims(lone)                          # writer
            with pytest.raises(ClaimConflict, match="claims header at line 1 has "):
                _authority_claims(lone, table_absent_ok=True)    # hook

    def test_k5_a_malformed_row_on_the_accepted_line_is_not_read_as_no_claims(
            self, tmp_path):
        """Fail closed on a row. A wrong-width row is unevaluable authority
        wherever it is committed. The tests that came before this one broke
        the row in the checkout only; here the checkout is healthy and the
        damage is on the accepted line, and a claim that overlaps the row
        must still be refused."""
        from conductor.bridge import ClaimConflict, _authority_claims
        table = self.HEAD + "| T-A | zcode | 2026-12-02 | scripts/** |\n"   # four cells
        lone = self._repo_with_committed_table(tmp_path / "lone", table)
        (lone / "COLLAB.md").write_text(self.HEAD, encoding="utf-8")

        with pytest.raises(ClaimConflict,
                           match="CLAIM_TABLE_UNAVAILABLE on refs/heads/main: "
                                 "CLAIM_TABLE_MALFORMED: line 3"):
            _authority_claims(lone)                              # writer
        with pytest.raises(ClaimConflict, match="CLAIM_TABLE_MALFORMED: line 3"):
            _authority_claims(lone, table_absent_ok=True)        # hook
        with pytest.raises(ClaimConflict, match="CLAIM_TABLE_MALFORMED: line 3"):
            self._claim(lone, topic="T-B", agent="zcode", scope="scripts/x.py")
        assert "T-B" not in (lone / "COLLAB.md").read_text(encoding="utf-8")

    def test_k6_a_retired_row_on_the_accepted_line_does_not_block(self, tmp_path):
        """The release rule, read through the accepted line. A row is retired
        by a `_`-prefixed placeholder or by the exact dated DONE marker, and
        nothing else: a claim on the scope of a retired row is granted, and a
        DONE row without a date still blocks. Nothing readable is left in the
        checkout, so the accepted line alone decides."""
        from conductor.bridge import ClaimConflict, _authority_claims
        marker = "\u2705 DONE 2026-01-01: T-OLD"
        retired = {
            "dated_done": f"| {marker} | zcode | 2026-01-01 | scripts/** | main |\n",
            "placeholder": "| _T-OLD | zcode | 2026-01-01 | scripts/** | main |\n",
        }
        for name, row in retired.items():
            lone = self._repo_with_committed_table(tmp_path / name, self.HEAD + row)
            (lone / "COLLAB.md").write_text(self.HEAD, encoding="utf-8")

            assert _authority_claims(lone) == []
            assert self._claim(lone, topic="T-A", agent="zcode",
                               scope="scripts/x.py")["claimed"] is True

        undated = self.HEAD + "| \u2705 DONE: T-OLD | zcode | 2026-01-01 | scripts/** | main |\n"
        lone = self._repo_with_committed_table(tmp_path / "undated", undated)
        (lone / "COLLAB.md").write_text(self.HEAD, encoding="utf-8")
        assert [c["chunk"] for c in _authority_claims(lone)] == ["\u2705 DONE: T-OLD"]
        with pytest.raises(ClaimConflict, match="scope overlaps live claim"):
            self._claim(lone, topic="T-A", agent="zcode", scope="scripts/x.py")

    def test_k7_a_task_id_with_whitespace_cannot_be_published(self, tmp_path):
        """The writer must not publish a row the content check cannot see.
        A claim row is recognised outside the claims table by its shape, and
        the shape has a one-word task id: a row published under an id with a
        space in it would be invisible to that check. A tab is refused too,
        by an older guard; each refusal is asserted by its own message."""
        from conductor.bridge import ClaimConflict
        root, _other = self._shared_repo(tmp_path)

        for topic in ("T A", "T\u00a0A"):
            with pytest.raises(ClaimConflict, match="task id contains whitespace"):
                self._claim(root, topic=topic, agent="zcode", scope="src/**")
        with pytest.raises(ClaimConflict, match="task id contains table/control characters"):
            self._claim(root, topic="T\tA", agent="zcode", scope="src/**")

    def test_k8_a_git_answer_that_cannot_be_used_is_a_labelled_refusal(
            self, tmp_path, monkeypatch):
        """Every refusal of the authority read carries the same label, so a
        caller cannot mistake one for a missing table. Two answers are not
        text at all: output that is not UTF-8, and no answer (git cannot be
        started, or does not answer in time)."""
        from conductor.bridge import ClaimConflict, _authority_claims
        lone = tmp_path / "lone"
        lone.mkdir()
        _run_git(lone, "init", "-b", "main")
        blob = subprocess.run(
            ["git", "hash-object", "-w", "--stdin"], cwd=lone, check=True,
            capture_output=True, input=bytes(self.HEAD, "utf-8")
            + b"| T-A | zcode | 2026-12-02 | scripts/\xff** | main |\n").stdout.decode().strip()
        _run_git(lone, "update-index", "--add", "--cacheinfo", f"100644,{blob},COLLAB.md")
        _run_git(lone, "commit", "-qm", "a table that is not UTF-8")

        with pytest.raises(ClaimConflict, match="^CLAIM_TABLE_UNAVAILABLE: .*UTF-8"):
            _authority_claims(lone)                              # writer
        with pytest.raises(ClaimConflict, match="^CLAIM_TABLE_UNAVAILABLE: .*UTF-8"):
            _authority_claims(lone, table_absent_ok=True)        # hook

        for silence in (OSError("git could not be started"),
                        subprocess.TimeoutExpired(["git", "for-each-ref"], 15)):
            def no_answer(*args, _silence=silence, **kwargs):
                raise _silence
            monkeypatch.setattr(subprocess, "run", no_answer)
            for view in (dict(), dict(table_absent_ok=True)):
                with pytest.raises(ClaimConflict, match="^CLAIM_TABLE_UNAVAILABLE: .*unavailable"):
                    _authority_claims(lone, **view)

    @pytest.mark.parametrize("variable", ["GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY"])
    def test_k9_inherited_git_variables_that_move_the_read_are_not_inherited(
            self, tmp_path, monkeypatch, variable):
        """S1o covers GIT_DIR. These two move the read in the other two ways
        the environment can: GIT_COMMON_DIR names another reference store,
        GIT_OBJECT_DIRECTORY another object store. Inherited, each showed the
        reader a repository with no such commit."""
        from conductor.bridge import _authority_claims
        root, other = self._shared_repo(tmp_path)
        self._publish_on_main(root)
        elsewhere = tmp_path / "elsewhere.git"
        _run_git(tmp_path, "init", "--bare", str(elsewhere))
        monkeypatch.setenv(
            variable, str(elsewhere if variable == "GIT_COMMON_DIR" else tmp_path / "objects"))

        assert [c["chunk"] for c in _authority_claims(other)] == ["T-A"]
        assert [c["chunk"] for c in _authority_claims(other, table_absent_ok=True)] == ["T-A"]

    def test_k10_a_repository_with_no_commit_has_nothing_published(self, tmp_path):
        """The one repository that lists no ref and holds no commit: it is
        new, not damaged, and has nothing published to overlap with."""
        from conductor.bridge import _authority_claims
        lone = tmp_path / "lone"
        lone.mkdir()
        _run_git(lone, "init", "-b", "main")
        (lone / "COLLAB.md").write_text(self.HEAD, encoding="utf-8")

        assert _authority_claims(lone) == []
        assert _authority_claims(lone, table_absent_ok=True) == []

    # ---- review round 7, at 1862cb247. K11 and K12 close two states in which
    # a live row still read as absent: a claim typed with a date cell the
    # content check did not recognise, and a symbolic link at a ref's own
    # path. K13 and K14 are rules of the writer and K15 of the entry gate,
    # for the checkout's own table. K11 and K12 are proven again through the
    # real hook script in tests/test_check_agent_claim_strict.py.

    @pytest.mark.parametrize("date_cell", [
        "today", "2026-12-02T09:30", "2026-12-02 (PR #108)", "12/02/2026", "-", "n/a"])
    def test_k11_a_hidden_row_is_not_read_as_absent_whatever_its_date_cell(
            self, tmp_path, date_cell):
        """Fail closed on the shape of a row, whatever its third cell holds.
        The content check recognised a claim row outside the claims table by
        an ISO date, or an empty third cell. A row typed with `today` (the
        spelling the entry gate itself suggests), a date with a time, or a
        placeholder, and left outside the table by a stray line or by an
        edited header cell, was dropped without a word, and the writer
        granted its scope."""
        from conductor.bridge import ClaimConflict, _authority_claims
        edited = ("| Chunk / WO | Agent | Claimed | Scope | Branch / PR |\n"
                  "|---|---|---|---|---|\n")
        for name, table in (("stray", self.HEAD + "a note typed inside the table\n"),
                            ("edited_header", edited)):
            lone = self._repo_with_committed_table(
                tmp_path / name,
                table + f"| T-A | zcode | {date_cell} | scripts/** | main |\n")
            (lone / "COLLAB.md").write_text(self.HEAD, encoding="utf-8")

            for view in (dict(), dict(table_absent_ok=True)):   # writer, hook
                with pytest.raises(ClaimConflict, match="outside a recognised claims table"):
                    _authority_claims(lone, **view)
            with pytest.raises(ClaimConflict, match="outside a recognised claims table"):
                self._claim(lone, topic="T-B", agent="zcode", scope="scripts/x.py")
            assert "T-B" not in (lone / "COLLAB.md").read_text(encoding="utf-8")

    def test_k11b_nothing_but_a_claim_row_has_the_shape_of_one(self, tmp_path):
        """The other side of K11. The rule is about shape, so it must not
        catch what is not a claim row: a separator row left outside the
        table, or a row of another five-column table whose first cell is
        more than one word. Neither makes the table unevaluable."""
        from conductor.state import claims_table_defects
        # A paragraph, not a blank line: a blank line does not end the table
        # for the strict reader.
        text = (self.HEAD
                + "\nThe table ends at this paragraph.\n"
                + "|---|---|---|---|---|\n"
                + "| Phase A0 (publication) | integrator | 2026-12-07 | COLLAB.md | main |\n")

        assert claims_table_defects(text) == []

    @pytest.mark.parametrize("target", ["../../heads/main", ""])
    def test_k12_a_symbolic_link_at_a_ref_path_is_neither_followed_nor_absent(
            self, tmp_path, target):
        """Fail closed. Git creates no symbolic link at a ref's own path. A
        link put there by hand was followed: to another ref, and the reader
        was served that ref's older commit, which has no published row; or to
        an empty directory, and the ref read as absent. In both shapes the
        writer granted the published scope."""
        from conductor.bridge import ClaimConflict, _authority_claims
        clone = _clone_with_a_published_tracking_ref(tmp_path / "clone", "packed")
        loose = clone / ".git" / "refs" / "remotes" / "origin" / "main"
        assert loose.is_file()                    # the fetched tip, with the row
        loose.unlink()
        if target:
            loose.symlink_to(target)              # the clone's own `main`: the seed commit
        else:
            empty = tmp_path / "empty"
            empty.mkdir()
            loose.symlink_to(empty, target_is_directory=True)

        for view in (dict(), dict(table_absent_ok=True)):       # writer, hook
            with pytest.raises(ClaimConflict, match="symbolic link"):
                _authority_claims(clone, **view)
        with pytest.raises(ClaimConflict, match="symbolic link"):
            self._claim(clone, topic="T-B", agent="zcode", scope="scripts/x.py")
        assert "T-B" not in (clone / "COLLAB.md").read_text(encoding="utf-8")

    def test_k13_a_task_id_that_differs_from_a_published_one_only_in_case_is_refused(
            self, tmp_path):
        """A rule of the writer, extended to the accepted line. An id that
        differs from a row of the checkout only by case was already refused.
        The same row published on the accepted line and absent from the
        checkout was not: a second live claim appeared whose id differed from
        the first only by case."""
        from conductor.bridge import ClaimConflict
        root, other = self._shared_repo(tmp_path)
        self._publish_on_main(root)                              # T-A, by zcode
        before = (other / "COLLAB.md").read_bytes()

        with pytest.raises(ClaimConflict,
                           match="case mismatch: durable='T-A', requested='t-a'"):
            self._claim(other, topic="t-a", agent="bob", scope="docs/**",
                        branch="feature/other")
        assert (other / "COLLAB.md").read_bytes() == before

    @pytest.mark.parametrize("damage", ["a stray line", "a conflict marker"])
    def test_k14_a_row_hidden_in_the_checkout_table_cannot_be_overlapped(
            self, tmp_path, damage):
        """A rule of the writer, for the checkout's own table. The content
        check ran on the accepted line only. With a stray line or a conflict
        marker between the header and a row of the checkout, that row was
        invisible to every reader of the table, and the writer granted a
        claim on its scope and wrote the new row into the damaged file."""
        from conductor.bridge import ClaimConflict
        root, _other = self._shared_repo(tmp_path)
        between = ("a note typed inside the table\n" if damage == "a stray line"
                   else "<<<<<<< HEAD\n")
        (root / "COLLAB.md").write_text(
            self.HEAD + between + "| T-A | zcode | 2026-12-02 | scripts/** | main |\n",
            encoding="utf-8")
        before = (root / "COLLAB.md").read_bytes()

        with pytest.raises(ClaimConflict, match="^CLAIM_TABLE_UNAVAILABLE"):
            self._claim(root, topic="T-B", agent="zcode", scope="scripts/x.py")
        assert (root / "COLLAB.md").read_bytes() == before

    def test_k15_the_entry_gate_does_not_pass_a_topic_over_a_hidden_row(self, tmp_path):
        """The entry gate reads the checkout's table and nothing else. With a
        stray line between the header and a row it saw only the rows before
        the damage, so a topic that collided with the hidden row was passed.
        A table that cannot be evaluated in full is a NO-GO, never a claim
        set that happens to be empty."""
        from conductor.gate import entry_gate
        root, _other = self._shared_repo(tmp_path)
        (root / "COLLAB.md").write_text(
            self.HEAD + "a note typed inside the table\n"
            + "| T-A | zcode | 2026-12-02 | scripts/** | t-a |\n", encoding="utf-8")

        verdict = entry_gate(root, topic="T-A", agent="bob")

        assert verdict["verdict"] == "NO-GO"
        assert verdict["checks"]["collab_read"] is False

    def test_k16_a_retired_row_in_the_checkout_does_not_block_a_claim_on_its_scope(
            self, tmp_path):
        """The release rule of the writer's scope fence, for a row of the
        checkout. The fence kept a rule of its own for a retired row. It
        reads the one definition now, the same the gate and the hook read, so
        a dated DONE row in the checkout still releases its scope to a new
        claim, and a DONE row without a date still holds it."""
        from conductor.bridge import ClaimConflict
        lone = self._repo_with_committed_table(tmp_path / "lone", self.HEAD)
        (lone / "COLLAB.md").write_text(
            self.HEAD + "| \u2705 DONE 2026-01-01: T-OLD | zcode | 2026-01-01 | scripts/** | main |\n",
            encoding="utf-8")

        assert self._claim(lone, topic="T-A", agent="zcode",
                           scope="scripts/x.py")["claimed"] is True

        (lone / "COLLAB.md").write_text(
            self.HEAD + "| \u2705 DONE: T-OLD | zcode | 2026-01-01 | scripts/** | main |\n",
            encoding="utf-8")
        before = (lone / "COLLAB.md").read_bytes()
        with pytest.raises(ClaimConflict, match="scope overlaps live claim"):
            self._claim(lone, topic="T-B", agent="zcode", scope="scripts/x.py")
        assert (lone / "COLLAB.md").read_bytes() == before

    # ---- review round 8, at 18ad7b008. K17: the claims table that the
    # tracked template `templates/work-orders/COLLAB.md` installs has four
    # columns, and refusing it left a repository adopted from the template
    # with no evaluable claim. K18 closes the last place a symbolic link was
    # followed, on the way to a ref. K19 and K20 close what the shape rule
    # cannot see: a hidden row of another width, and a header that was
    # edited. K18, K19 and K20 are proven again through the real hook script
    # in tests/test_check_agent_claim_strict.py.

    FOUR = "| Chunk/WO | Agent | Claimed | Scope (files) |\n|---|---|---|---|\n"

    def test_k17_a_claims_table_of_four_columns_is_evaluated(self, tmp_path):
        """The table the tracked template installs. Its header has four
        cells, and was refused as a table of another width by the writer, by
        the hook's reader and by the entry gate: no claim in it could be
        read, and the scope of a row in it was granted. The scope is the
        fourth cell here as in any claims table. The writer publishes its
        own row with a fifth cell, the branch, and that row is read with it."""
        from conductor.bridge import ClaimConflict, _authority_claims
        from conductor.gate import entry_gate
        typed = "| T-A | zcode | 2026-12-02 | scripts/** |\n"        # no branch recorded
        lone = self._repo_with_committed_table(tmp_path / "lone", self.FOUR + typed)

        assert [(c["chunk"], c["scope"], c["branch"]) for c in _authority_claims(lone)] == [
            ("T-A", "scripts/**", "")]
        assert _authority_claims(lone, table_absent_ok=True) == _authority_claims(lone)
        assert entry_gate(lone, topic="T-C", agent="bob")["checks"]["collab_read"] is True
        with pytest.raises(ClaimConflict, match="scope overlaps live claim"):
            self._claim(lone, topic="T-B", agent="zcode", scope="scripts/x.py")
        assert self._claim(lone, topic="T-B", agent="zcode", scope="docs/**")["claimed"] is True
        published = [line for line in (lone / "COLLAB.md").read_text(encoding="utf-8").splitlines()
                     if line.startswith("| T-B | ")]
        assert len(published) == 1 and published[0].endswith("| docs/** | main |")
        for args in (["add", "COLLAB.md"], ["commit", "-qm", "publish T-B"]):
            _run_git(lone, *args)
        assert [(c["chunk"], c["branch"]) for c in _authority_claims(lone)] == [
            ("T-A", ""), ("T-B", "main")]

        # A row that records no branch binds the claim to the branch asked
        # for, in its place: the checkout must be on that branch, and the
        # result names it.
        other = self._repo_with_committed_table(tmp_path / "other", self.FOUR + typed)
        resumed = self._claim(other, topic="T-A", agent="zcode", scope="scripts/**")
        assert resumed["claimed"] is True and resumed["branch"] == "main"
        with pytest.raises(ClaimConflict, match="records no branch"):
            self._claim(other, topic="T-A", agent="zcode", scope="scripts/**", branch="<branch>")
        # The branch asked for is verified in the row's place, as a new
        # claim's is: it must exist in this repository, and this checkout
        # must be on it.
        _run_git(other, "branch", "feature/exists")
        with pytest.raises(ClaimConflict, match="branch ref unresolved: 'feature/elsewhere'"):
            self._claim(other, topic="T-A", agent="zcode", scope="scripts/**",
                        branch="feature/elsewhere")
        with pytest.raises(ClaimConflict,
                           match="checkout branch mismatch: checkout='main', durable='feature/exists'"):
            self._claim(other, topic="T-A", agent="zcode", scope="scripts/**",
                        branch="feature/exists")
        # The row records no branch still: it is not rewritten.
        assert (other / "COLLAB.md").read_text(encoding="utf-8") == self.FOUR + typed

    @pytest.mark.parametrize("place", ["refs/remotes/origin", "refs/remotes", "packed-refs"])
    def test_k18_a_symbolic_link_on_the_way_to_a_ref_is_not_followed(self, tmp_path, place):
        """Fail closed. K12 covers a link at a ref's own path. Git creates no
        symbolic link under `.git/refs` either, nor at the `packed-refs`
        file, and a link at a directory on the way to the ref was followed.
        Pointed at a store without the fetched tip, it decided what the
        listing showed: the older packed commit was served, which has no
        published row, and the writer granted the published scope."""
        from conductor.bridge import ClaimConflict, _authority_claims
        clone = _clone_with_a_published_tracking_ref(tmp_path / "clone", "packed")
        _link_put_on_the_way(clone, place, tmp_path / "away")

        for view in (dict(), dict(table_absent_ok=True)):       # writer, hook
            with pytest.raises(ClaimConflict, match="symbolic link"):
                _authority_claims(clone, **view)
        with pytest.raises(ClaimConflict, match="symbolic link"):
            self._claim(clone, topic="T-B", agent="zcode", scope="scripts/x.py")
        assert "T-B" not in (clone / "COLLAB.md").read_text(encoding="utf-8")

    # A row the shape rule does not know, and one it knows with an empty
    # owner or scope cell: each is reported, by its place or by its shape.
    HIDDEN_ROWS = {
        "four cells": ("| T-A | zcode | 2026-12-02 | scripts/** |",
                       "resumes at line 4"),
        "six cells": ("| T-A | zcode | 2026-12-02 | scripts/** | main | x |",
                      "resumes at line 4"),
        "no owner": ("| T-A |  | 2026-12-02 | scripts/** | main |",
                     "resumes at line 4|outside a recognised claims table"),
        "no scope": ("| T-A | zcode | 2026-12-02 |  | main |",
                     "resumes at line 4|outside a recognised claims table"),
    }

    @pytest.mark.parametrize("row, reported", HIDDEN_ROWS.values(), ids=HIDDEN_ROWS.keys())
    def test_k19_a_hidden_row_of_any_shape_is_not_read_as_absent(self, tmp_path, row, reported):
        """Fail closed on the place of a row, whatever the row looks like.
        The content check recognised a claim row left outside the claims
        table by its shape: five cells, an owner and a scope. A stray line
        typed before a row of four cells (the shape the tracked template
        has), of six, or with an empty owner or scope cell, left that row
        outside the table where no reader counted it, and it had no shape
        the check knew. Its scope was granted, on the accepted line and in
        the checkout alike."""
        from conductor.bridge import ClaimConflict, _authority_claims
        from conductor.gate import entry_gate
        damaged = self.HEAD + "a note typed inside the table\n" + row + "\n"
        lone = self._repo_with_committed_table(tmp_path / "lone", damaged)
        (lone / "COLLAB.md").write_text(self.HEAD, encoding="utf-8")

        for view in (dict(), dict(table_absent_ok=True)):       # writer, hook
            with pytest.raises(ClaimConflict, match=reported):
                _authority_claims(lone, **view)
        with pytest.raises(ClaimConflict, match=reported):
            self._claim(lone, topic="T-B", agent="zcode", scope="scripts/x.py")
        assert "T-B" not in (lone / "COLLAB.md").read_text(encoding="utf-8")

        root, _other = self._shared_repo(tmp_path)              # the checkout's table
        (root / "COLLAB.md").write_text(damaged, encoding="utf-8")
        before = (root / "COLLAB.md").read_bytes()
        with pytest.raises(ClaimConflict, match="^CLAIM_TABLE_UNAVAILABLE: .*(" + reported + ")"):
            self._claim(root, topic="T-B", agent="zcode", scope="scripts/x.py")
        assert (root / "COLLAB.md").read_bytes() == before
        verdict = entry_gate(root, topic="T-A", agent="bob")
        assert verdict["verdict"] == "NO-GO"
        assert verdict["checks"]["collab_read"] is False

    def test_k20_a_claims_header_that_was_edited_is_not_read_as_no_claims(self, tmp_path):
        """Fail closed on the header itself. The strict reader finds the
        claims table by the exact spelling of its first cell. A space typed
        into that cell leaves every row under it outside the recognised
        table. K11 has it with rows of five cells, which the content check
        knows; with rows of four cells, under the template's header, the
        table read as having no claim at all."""
        from conductor.bridge import ClaimConflict, _authority_claims
        from conductor.gate import entry_gate
        edited = ("| Chunk / WO | Agent | Claimed | Scope (files) |\n|---|---|---|---|\n"
                  "| T-A | zcode | 2026-12-02 | scripts/** |\n")
        lone = self._repo_with_committed_table(tmp_path / "lone", edited)
        (lone / "COLLAB.md").write_text(self.HEAD, encoding="utf-8")

        for view in (dict(), dict(table_absent_ok=True)):       # writer, hook
            with pytest.raises(ClaimConflict, match="not spelled `Chunk/WO`"):
                _authority_claims(lone, **view)
        with pytest.raises(ClaimConflict, match="not spelled `Chunk/WO`"):
            self._claim(lone, topic="T-B", agent="zcode", scope="scripts/x.py")
        assert "T-B" not in (lone / "COLLAB.md").read_text(encoding="utf-8")

        root, _other = self._shared_repo(tmp_path)              # the checkout's table
        (root / "COLLAB.md").write_text(edited, encoding="utf-8")
        before = (root / "COLLAB.md").read_bytes()
        with pytest.raises(ClaimConflict,
                           match="^CLAIM_TABLE_UNAVAILABLE: .*not spelled `Chunk/WO`"):
            self._claim(root, topic="T-B", agent="zcode", scope="scripts/x.py")
        assert (root / "COLLAB.md").read_bytes() == before
        verdict = entry_gate(root, topic="T-A", agent="bob")
        assert verdict["verdict"] == "NO-GO"
        assert verdict["checks"]["collab_read"] is False

    def test_k21_the_branch_checks_of_the_writer_ask_the_checkout_repository(
            self, tmp_path, monkeypatch):
        """A rule of the writer. The authority read inherits none of the git
        variables that can move a read to another repository (S1o, K9). The
        two checks that bind a claim to its branch did: with `GIT_DIR`
        inherited from a process that pointed it at another repository, the
        branch asked for was resolved there, and a claim was written in this
        checkout for a branch this repository does not have."""
        from conductor.bridge import ClaimConflict
        lone = self._repo_with_committed_table(tmp_path / "lone", self.HEAD)   # on `main` only
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()
        _run_git(elsewhere, "init", "-b", "feature/other")
        (elsewhere / "README.md").write_text("x\n", encoding="utf-8")
        for args in (["add", "README.md"], ["commit", "-qm", "init"]):
            _run_git(elsewhere, *args)
        monkeypatch.setenv("GIT_DIR", str(elsewhere / ".git"))

        with pytest.raises(ClaimConflict, match="branch ref unresolved: 'feature/other'"):
            self._claim(lone, topic="T-A", agent="zcode", scope="scripts/**",
                        branch="feature/other")
        assert "T-A" not in (lone / "COLLAB.md").read_text(encoding="utf-8")
        # The branch this checkout is on is found as usual.
        assert self._claim(lone, topic="T-A", agent="zcode", scope="scripts/**")["claimed"] is True

    # ---- round 10, measured by the author at e6cb9f417 on the reading notes
    # two reviewers left. K22 to K24 are rules of the writer that the hook
    # reads as well; K25 and K26 are rules of the writer and of the entry
    # gate. The states of K22 to K24 are proven again through the real hook
    # script in tests/test_check_agent_claim_strict.py.

    @pytest.mark.parametrize("composed, decomposed", [
        ("caf\u00e9", "cafe\u0301"),
        ("\uac00", "\u1100\u1161"),     # a Hangul syllable, one character or two
    ])
    def test_k22_a_path_typed_in_another_unicode_form_is_inside_the_scope(
            self, tmp_path, composed, decomposed):
        """A name can be typed composed or decomposed, and both name one
        file on macOS. The writer's rule compared a scope with a path as
        typed, so the two forms were two names: beside a live claim on the
        composed spelling of a directory, a claim on the decomposed spelling
        of the same files was granted. The forms are unified before the
        comparison, here and in the hook, which reads this rule."""
        import unicodedata
        from conductor.bridge import ClaimConflict, _scope_pattern
        assert composed != decomposed
        assert unicodedata.normalize("NFC", composed) == unicodedata.normalize("NFC", decomposed)
        assert _scope_pattern(f"docs/{decomposed}/x.md") == _scope_pattern(f"docs/{composed}/x.md")
        for live, asked, name in ((composed, decomposed, "live-composed"),
                                  (decomposed, composed, "live-decomposed")):
            lone = self._repo_with_committed_table(
                tmp_path / name,
                self.HEAD + f"| T-A | zcode | 2026-12-02 | docs/{live}/** | main |\n")
            with pytest.raises(ClaimConflict, match="scope overlaps live claim 'T-A'"):
                self._claim(lone, topic="T-B", agent="other_agent", scope=f"docs/{asked}/x.md")
            assert "T-B" not in (lone / "COLLAB.md").read_text(encoding="utf-8")
            assert self._claim(lone, topic="T-B", agent="other_agent",
                               scope="docs/other/**")["claimed"] is True

    def test_k23_a_scope_written_as_markdown_is_not_a_claim(self, tmp_path):
        """A scope cell is a path as the repository spells it. Written as
        Markdown, in backticks or in quotes, it matched no file: the claim
        looked published and protected nothing, and a claim on the files it
        meant was granted beside it. The writer refuses to publish such a
        scope, and refuses beside a live claim that carries one: the two
        cannot be proven apart."""
        from conductor.bridge import ClaimConflict
        lone = self._repo_with_committed_table(
            tmp_path / "lone", self.HEAD + "| T-A | zcode | 2026-12-02 | `scripts/**` | main |\n")
        with pytest.raises(ClaimConflict, match="cannot prove disjoint"):
            self._claim(lone, topic="T-B", agent="other_agent", scope="scripts/x.py")
        assert "T-B" not in (lone / "COLLAB.md").read_text(encoding="utf-8")

        fresh = self._repo_with_committed_table(tmp_path / "fresh", self.HEAD)
        for scope in ("`scripts/**`", "scripts/`x`.py", "'scripts/**'", '"scripts/**"',
                      "_scripts/**_", "<code>scripts/**</code>"):
            # Refused before anything is read, in the words of the rule. The
            # scope fence refuses such a scope again, in its own words.
            with pytest.raises(ClaimConflict,
                               match="^a scope item is a path, not Markdown and not a quoted string: "):
                self._claim(fresh, topic="T-B", agent="zcode", scope=scope)
        assert "T-B" not in (fresh / "COLLAB.md").read_text(encoding="utf-8")
        # The same for a row typed by hand under a wrapper of underscores:
        # the writer's rule refuses it beside a live claim, as the hook does.
        wrapped = self._repo_with_committed_table(
            tmp_path / "wrapped", self.HEAD + "| T-A | zcode | 2026-12-02 | _scripts/**_ | main |\n")
        with pytest.raises(ClaimConflict, match="not Markdown.*cannot prove disjoint"):
            self._claim(wrapped, topic="T-B", agent="other_agent", scope="docs/**")
        assert "T-B" not in (wrapped / "COLLAB.md").read_text(encoding="utf-8")

    def test_k24_a_scope_that_passes_through_a_symbolic_link_is_not_a_claim(self, tmp_path):
        """A directory of this repository is often named through a symbolic
        link (`.codex/hooks` is one). A scope spelled that way matched
        nothing: the hook compares the path of an edit as the filesystem
        resolves it. The claim protected nothing, and a claim on the
        directory the link leads to was granted beside it. Such a scope
        cannot be compared. The writer refuses to publish it and refuses
        beside a live claim that carries one, and says which link it is."""
        from conductor.bridge import ClaimConflict
        lone = self._repo_with_committed_table(
            tmp_path / "lone", self.HEAD + "| T-A | zcode | 2026-12-02 | link/** | main |\n")
        (lone / "real").mkdir()
        (lone / "link").symlink_to("real")
        with pytest.raises(ClaimConflict, match="cannot prove disjoint") as refused:
            self._claim(lone, topic="T-B", agent="other_agent", scope="real/**")
        assert "symbolic link" in str(refused.value) and "link" in str(refused.value)
        assert "T-B" not in (lone / "COLLAB.md").read_text(encoding="utf-8")

        fresh = self._repo_with_committed_table(tmp_path / "fresh", self.HEAD)
        (fresh / "real").mkdir()
        (fresh / "link").symlink_to("real")
        (fresh / "plain").mkdir()
        with pytest.raises(ClaimConflict, match="cannot be checked safely") as refused:
            self._claim(fresh, topic="T-B", agent="zcode", scope="docs/**; link/**")
        assert "symbolic link" in str(refused.value), refused.value
        # A path that is not a link, and one whose directory does not exist yet, are scopes as any other.
        assert self._claim(fresh, topic="T-B", agent="zcode",
                           scope="plain/**; real/**; new-directory/**")["claimed"] is True

    def test_k25_the_requesters_own_row_is_not_written_again_in_a_stale_checkout(self, tmp_path):
        """A rule of the writer, as M2 and M3. The scope and the branch of a
        row are compared with the rows of the checkout's table. The
        requester's own row was published on the accepted line and this
        checkout's table predates it: the writer found no row of that id,
        took the request for a new claim, and wrote a second row with the
        id, under another scope and on another branch. Nothing is written
        now: the checkout is brought up to date first."""
        import subprocess
        from conductor.bridge import ClaimConflict
        root, other = self._shared_repo(tmp_path)
        assert self._claim(root, topic="T-A", agent="zcode", scope="scripts/**")["claimed"] is True
        for args in (["add", "COLLAB.md"], ["commit", "-m", "publish T-A"]):
            subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)
        published = (root / "COLLAB.md").read_bytes()
        before = (other / "COLLAB.md").read_bytes()
        assert "T-A" not in (other / "COLLAB.md").read_text(encoding="utf-8")

        # Another scope under the id: refused by the row's own rule (M2),
        # which was not reached, for the checkout holds no row to compare.
        with pytest.raises(ClaimConflict, match="'T-A' scope mismatch"):
            self._claim(other, topic="T-A", agent="zcode", scope="docs/**", branch="feature/other")
        assert (other / "COLLAB.md").read_bytes() == before

        # The row's own scope and branch, in a checkout whose table predates
        # the row: nothing is written until the checkout holds it.
        seed = before
        (root / "COLLAB.md").write_bytes(seed)
        with pytest.raises(ClaimConflict, match="'T-A' is published on the accepted line"):
            self._claim(root, topic="T-A", agent="zcode", scope="scripts/**")
        assert (root / "COLLAB.md").read_bytes() == seed
        (root / "COLLAB.md").write_bytes(published)
        assert self._claim(root, topic="T-A", agent="zcode", scope="scripts/**")["claimed"] is True

        # Once the checkout holds the row, the request is refused by the rule
        # it breaks, as M2 says.
        subprocess.run(["git", "merge", "-q", "main"], cwd=other, check=True, capture_output=True)
        with pytest.raises(ClaimConflict, match="'T-A' scope mismatch"):
            self._claim(other, topic="T-A", agent="zcode", scope="docs/**", branch="feature/other")

    def test_k26_the_other_git_processes_of_the_writer_and_the_gate_ask_this_repository(
            self, tmp_path, monkeypatch):
        """A rule of the writer and of the entry gate, as K21. The gate lists
        the branches of the repository, the writer counts the generations of
        a claim in its history, and the writer's lock is taken in its Git
        common directory. Each asked git with the environment it inherited:
        with `GIT_DIR` pointed at another repository, the branch list, the
        generation and the lock followed it there."""
        from conductor import bridge, state
        from conductor.gate import entry_gate
        lone = self._repo_with_committed_table(tmp_path / "lone", self.HEAD)
        for n in range(3):
            (lone / "COLLAB.md").write_text(
                self.HEAD + f"| T-A | zcode | 2026-12-02 | scripts{n}/** | main |\n",
                encoding="utf-8")
            _run_git(lone, "commit", "-qam", "row")
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()
        _run_git(elsewhere, "init", "-b", "t-new-topic")
        (elsewhere / "README.md").write_text("x\n", encoding="utf-8")
        for args in (["add", "README.md"], ["commit", "-qm", "init"]):
            _run_git(elsewhere, *args)
        monkeypatch.setenv("GIT_DIR", str(elsewhere / ".git"))

        assert state.list_branches(lone) == ["main"]
        assert state.claim_generation(lone, "T-A") == 3
        verdict = entry_gate(lone, topic="t-new-topic", agent="bob")
        assert verdict["verdict"] == "GO", verdict
        with bridge._claim_write_lock(lone):
            assert (lone / ".git" / "awiki-claim-writer.lock").exists()
        assert not (elsewhere / ".git" / "awiki-claim-writer.lock").exists()
        # One environment for every git process that reads the claims,
        # defined once.
        assert bridge._authority_git_env is state.git_environment

    @pytest.mark.parametrize("spelled, other", [
        ("Stra\u00dfe", "STRASSE"),
        ("\u017ftra\u00dfe", "strasse"),
        ("\ufb01le", "FILE"),
    ])
    def test_k27_the_case_of_a_path_is_taken_as_the_filesystem_takes_it(
            self, tmp_path, spelled, other):
        """The filesystem of macOS does not distinguish `STRASSE` from
        `Straße`. The writer's rule compared a scope with a path in lower
        case, which keeps the two apart, so beside a live claim on one
        spelling of a directory a claim on the same files under the other
        was granted, and the hook matched no scope for it. The case is
        taken as the filesystem takes it now, in one place for the writer
        and the hook."""
        from conductor.bridge import ClaimConflict, _scope_pattern
        assert _scope_pattern(f"docs/{spelled}/x.md") == _scope_pattern(f"docs/{other}/x.md")
        for live, asked, name in ((spelled, other, "live-spelled"),
                                  (other, spelled, "live-other")):
            lone = self._repo_with_committed_table(
                tmp_path / name,
                self.HEAD + f"| T-A | zcode | 2026-12-02 | docs/{live}/** | main |\n")
            with pytest.raises(ClaimConflict, match="scope overlaps live claim 'T-A'"):
                self._claim(lone, topic="T-B", agent="other_agent", scope=f"docs/{asked}/**")
            assert "T-B" not in (lone / "COLLAB.md").read_text(encoding="utf-8")

    def test_k28_the_writer_answers_under_an_older_interpreter(self, tmp_path):
        """Under the system Python 3.9 the writer failed closed on every
        request: the authority read indexed the parents of a path with a
        slice, which that interpreter has no answer for (security round 18,
        P2). It publishes, and refuses an overlapping scope, under the oldest
        interpreter on this machine."""
        python = _older_interpreter()
        if python is None:
            pytest.skip("no interpreter older than this one is installed")
        lone = self._repo_with_committed_table(tmp_path / "lone", self.HEAD)
        run = _started_without_bypasses(
            [python, "-c", _WRITER_UNDER_ONE_INTERPRETER,
             str(lone), str(tmp_path / "store.json")],
            cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=180)
        assert "Traceback" not in run.stderr, run.stderr[-600:]
        answer = json.loads(run.stdout.strip().splitlines()[-1])
        assert answer.get("published") is True, answer
        assert answer.get("overlapping") == "refused", answer

    def test_k29_a_backslash_in_a_scope_item_is_a_separator_on_every_platform(self):
        """One reading for a scope item, whatever platform it is typed on: a
        backslash separates directories, so a table typed on Windows names
        the same files elsewhere. The hook read a path as it was spelled,
        and a file its own claim named with a backslash was granted beside
        that claim (security round 18, P2). The hook's half of the rule is
        tested in tests/test_check_agent_claim_strict.py."""
        from conductor.bridge import _scope_pattern
        assert _scope_pattern("a\\x.py") == _scope_pattern("a/x.py") == "a/x.py"
        assert _scope_pattern("*\\x.py") == "*/x.py"
        assert _scope_pattern("scripts\\lib\\**") == "scripts/lib/**"

    @pytest.mark.skipif(getattr(os, "geteuid", lambda: 1)() == 0,
                        reason="root may walk any directory")
    def test_k30_the_writer_refuses_beside_a_live_claim_whose_scope_item_cannot_be_walked(
            self, tmp_path):
        """A live claim whose scope names a path that cannot be walked cannot
        be proven apart from any claim asked for. The walk raised out of the
        writer: `PermissionError` for an item under a directory that cannot
        be read, `OSError` for a name too long for the filesystem (security
        round 18, P3, the writer's half; standards round 19, P3). The writer
        refuses with the item and the cause named. The hook's half of the
        rule is tested in tests/test_check_agent_claim_strict.py."""
        from conductor.bridge import ClaimConflict
        lone = self._repo_with_committed_table(
            tmp_path / "lone",
            self.HEAD + "| T-A | zcode | 2026-12-02 | lock/x.py; src/** | main |\n")
        locked = lone / "lock"
        locked.mkdir()
        (locked / "x.py").write_text("x\n", encoding="utf-8")
        locked.chmod(0o000)
        try:
            with pytest.raises(ClaimConflict, match="cannot be compared with a path") as refused:
                self._claim(lone, topic="T-B", agent="other_agent", scope="docs/**")
            assert "lock/x.py" in str(refused.value), refused.value
        finally:
            locked.chmod(0o700)
        assert "T-B" not in (lone / "COLLAB.md").read_text(encoding="utf-8")

        # The same for a name too long for any filesystem.
        too_long = self._repo_with_committed_table(
            tmp_path / "long",
            self.HEAD + "| T-A | zcode | 2026-12-02 | " + "a" * 300 + "/x.py; src/** | main |\n")
        with pytest.raises(ClaimConflict, match="cannot be compared with a path"):
            self._claim(too_long, topic="T-B", agent="other_agent", scope="docs/**")
        assert "T-B" not in (too_long / "COLLAB.md").read_text(encoding="utf-8")
