"""Tests for scripts/lib/agent_claims.py — mandatory cross-agent work claims.

Why this exists: on 2026-07-27 two agents (Claude and ZCode) independently built
the same intent-router and the same phase state machine, in the same repo, on the
same branch, during the same hours. Neither noticed until both had landed on main.

A-Wiki already had every primitive needed to prevent that — a TaskBoard with TTL
leases, a Blackboard with @mentions, a shared .tmp/. What it lacked was a GATE:
nothing forced an agent to declare what it was about to build. These tests pin
down the gate.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))

import agent_claims as ac  # noqa: E402


@pytest.fixture(autouse=True)
def isolated(tmp_path):
    ac.set_store(tmp_path / "agent-claims.json")
    yield
    ac.set_store(None)


def _reconciled(*, agent: str, scope: list[str], task_id: str = "TASK-CACHE",
                goal: str = "derived cache", generation: int = 1,
                phase: str = "implement"):
    return ac.acquire_or_refresh(
        agent=agent, scope=scope, goal=goal, task_id=task_id,
        generation=generation, phase=phase,
    )


class TestAcquire:
    def test_acquire_returns_a_claim_with_an_id(self):
        c = ac.acquire(agent="claude", scope=["skills/awiki/**"], goal="build a-router")
        assert c["id"] and c["agent"] == "claude" and c["phase"] == "ask"

    def test_acquire_records_scope_and_goal(self):
        c = ac.acquire(agent="zcode", scope=["scripts/lib/**"], goal="a-flow state")
        assert c["scope"] == ["scripts/lib/**"] and c["goal"] == "a-flow state"

    def test_acquire_sets_a_lease_in_the_future(self):
        c = ac.acquire(agent="claude", scope=["a/**"], goal="g")
        assert c["lease_until"] > time.time()

    def test_legacy_direct_acquire_is_typed_partial_unreconciled(self):
        c = ac.acquire(agent="claude", scope=["a/**"], goal="legacy")
        assert c["ownership_state"] == "PARTIAL_UNRECONCILED"
        assert c["authority_role"] == "derived_same_machine_cache"
        assert c.get("task_id") is None

    def test_acquire_requires_agent_scope_and_goal(self):
        for kwargs in ({"agent": "", "scope": ["a"], "goal": "g"},
                       {"agent": "a", "scope": [], "goal": "g"},
                       {"agent": "a", "scope": ["a"], "goal": ""}):
            with pytest.raises(ValueError):
                ac.acquire(**kwargs)

    def test_two_agents_can_hold_non_overlapping_claims(self):
        ac.acquire(agent="claude", scope=["skills/**"], goal="A")
        ac.acquire(agent="zcode", scope=["docs/**"], goal="B")
        assert len(ac.live()) == 2


class TestCollision:
    def test_legacy_unreconciled_cache_is_not_ownership_authority(self):
        ac.acquire(agent="zcode", scope=["skills/awiki/**"], goal="legacy")
        assert ac.collision("skills/awiki/a-router/SKILL.md", agent="claude") is None

    def test_detects_reconciled_foreign_cache_on_the_same_path(self):
        _reconciled(agent="zcode", scope=["skills/awiki/**"], goal="a-flow")
        hit = ac.collision("skills/awiki/a-router/SKILL.md", agent="claude")
        assert hit and hit["agent"] == "zcode" and hit["goal"] == "a-flow"

    def test_my_own_claim_is_never_a_collision(self):
        _reconciled(agent="claude", scope=["skills/awiki/**"], goal="mine")
        assert ac.collision("skills/awiki/x/SKILL.md", agent="claude") is None

    def test_unrelated_path_is_not_a_collision(self):
        _reconciled(agent="zcode", scope=["skills/awiki/**"], goal="a-flow")
        assert ac.collision("docs/readme.md", agent="claude") is None

    def test_exact_file_scope_matches(self):
        _reconciled(agent="zcode", scope=["skills-registry.json"], goal="registry")
        assert ac.collision("skills-registry.json", agent="claude")

    def test_windows_backslash_paths_are_normalised(self):
        """Hooks receive Windows paths; a reconciled cache must still match."""
        _reconciled(agent="zcode", scope=["skills/awiki/**"], goal="a-flow")
        assert ac.collision(r"skills\awiki\a-router\SKILL.md", agent="claude")

    def test_absolute_paths_inside_the_repo_are_matched(self):
        _reconciled(agent="zcode", scope=["skills/awiki/**"], goal="a-flow")
        abs_path = str(REPO_ROOT / "skills" / "awiki" / "a-router" / "SKILL.md")
        assert ac.collision(abs_path, agent="claude")

    def test_expired_claims_do_not_collide(self):
        c = _reconciled(agent="zcode", scope=["skills/**"], goal="stale")
        ac._force_lease(c["id"], time.time() - 1)
        assert ac.collision("skills/x.md", agent="claude") is None


class TestLifecycle:
    def test_release_removes_the_claim(self):
        c = ac.acquire(agent="claude", scope=["a/**"], goal="g")
        assert ac.release(c["id"]) is True
        assert ac.live() == []

    def test_release_is_idempotent(self):
        assert ac.release("nope") is False

    def test_advance_updates_the_phase(self):
        c = ac.acquire(agent="claude", scope=["a/**"], goal="g")
        got = ac.advance(c["id"], "implement")
        assert got["phase"] == "implement"

    def test_advance_rejects_an_unknown_phase(self):
        c = ac.acquire(agent="claude", scope=["a/**"], goal="g")
        with pytest.raises(ValueError):
            ac.advance(c["id"], "deploy")

    def test_heartbeat_extends_the_lease(self):
        c = ac.acquire(agent="claude", scope=["a/**"], goal="g")
        ac._force_lease(c["id"], time.time() + 5)
        before = ac.get(c["id"])["lease_until"]
        after = ac.heartbeat(c["id"])["lease_until"]
        assert after > before

    def test_live_excludes_expired_and_reaps_them(self):
        c = ac.acquire(agent="zcode", scope=["a/**"], goal="stale")
        ac._force_lease(c["id"], time.time() - 1)
        assert ac.live() == []
        assert ac.get(c["id"]) is None, "expired claim should be reaped from the store"

    def test_release_all_for_a_session_clears_only_that_session(self):
        c1 = ac.acquire(agent="claude", scope=["a/**"], goal="g", session_id="s1")
        ac.acquire(agent="zcode", scope=["b/**"], goal="h", session_id="s2")
        n = ac.release_session("s1")
        assert n == 1
        ids = {x["id"] for x in ac.live()}
        assert c1["id"] not in ids and len(ids) == 1


class TestDerivedDurableCache:
    def test_default_store_is_shared_from_git_common_checkout(self, monkeypatch):
        import subprocess
        monkeypatch.delenv("AWIKI_CLAIMS_STORE", raising=False)
        raw = subprocess.run(
            ["git", "rev-parse", "--git-common-dir"], cwd=REPO_ROOT,
            check=True, capture_output=True, text=True).stdout.strip()
        common = Path(raw)
        if not common.is_absolute():
            common = (REPO_ROOT / common).resolve()
        expected_root = common.parent if common.name == ".git" else REPO_ROOT
        assert ac._default_store() == expected_root / ".tmp" / "agent-claims.json"

    def test_acquire_or_refresh_rotates_cache_identity_on_generation_advance(self, tmp_path):
        store = tmp_path / "derived.json"
        first = ac.acquire_or_refresh(
            agent="glm", scope=["scripts/**"], goal="task", task_id="TASK-58",
            generation=1, phase="implement", store=store)
        second = ac.acquire_or_refresh(
            agent="glm", scope=["scripts/**", "conductor/**"], goal="task",
            task_id="TASK-58", generation=2, phase="test", store=store)
        old_store = ac.store_path()
        try:
            ac.set_store(store)
            live = ac.live()
            assert ac.release(first["id"]) is False
            still_live = ac.live()
        finally:
            ac.set_store(old_store)
        assert len(live) == 1
        assert first["id"] != second["id"]
        assert live[0]["generation"] == 2
        assert live[0]["phase"] == "test"
        assert still_live[0]["id"] == second["id"]

    def test_newer_durable_generation_can_transfer_cached_owner(self, tmp_path):
        store = tmp_path / "derived.json"
        first = ac.acquire_or_refresh(
            agent="glm", scope=["scripts/**"], goal="task", task_id="TASK-58",
            generation=1, phase="implement", store=store)
        second = ac.acquire_or_refresh(
            agent="codex", scope=["scripts/**"], goal="takeover", task_id="TASK-58",
            generation=2, phase="implement", store=store)
        assert first["id"] != second["id"]
        old_store = ac.store_path()
        try:
            ac.set_store(store)
            live = ac.live()
        finally:
            ac.set_store(old_store)
        assert len(live) == 1
        assert live[0]["agent"] == "codex"
        assert live[0]["generation"] == 2

    def test_same_or_older_generation_cannot_override_foreign_cached_owner(self, tmp_path):
        store = tmp_path / "derived.json"
        ac.acquire_or_refresh(
            agent="glm", scope=["scripts/**"], goal="task", task_id="TASK-58",
            generation=2, phase="implement", store=store)
        with pytest.raises(ValueError, match="foreign|stale"):
            ac.acquire_or_refresh(
                agent="codex", scope=["scripts/**"], goal="stale", task_id="TASK-58",
                generation=2, phase="implement", store=store)
        with pytest.raises(ValueError, match="stale"):
            ac.acquire_or_refresh(
                agent="codex", scope=["scripts/**"], goal="older", task_id="TASK-58",
                generation=1, phase="implement", store=store)


class TestDurability:
    def test_state_survives_a_reload(self, tmp_path):
        ac.acquire(agent="claude", scope=["a/**"], goal="persist")
        import importlib
        re_ac = importlib.reload(ac)
        re_ac.set_store(tmp_path / "agent-claims.json")
        assert len(re_ac.live()) == 1

    def test_corrupt_store_fails_open_rather_than_wedging_the_repo(self, tmp_path):
        (tmp_path / "agent-claims.json").write_text("{not json", encoding="utf-8")
        assert ac.live() == []
        assert ac.collision("any/path.py", agent="claude") is None

    def test_writes_are_atomic(self, tmp_path):
        """Adopted from ZCode's a_flow_state.py — temp file + os.replace.

        A half-written claim store would be indistinguishable from 'no claims',
        which silently disables the gate for everyone.
        """
        import inspect
        src = inspect.getsource(ac._write)
        assert "os.replace" in src or "Path.replace" in src


class TestDamagedEntries:
    """A derived store is a cache and must never wedge the repository: a store
    that is no JSON is read as empty. One damaged ENTRY wedged it in a
    quieter way: reading the store raised, every consumer saw no claim at
    all, and a live reconciled row behind the damaged entry was hidden
    (security round 20, P2). A damaged entry is passed over now and the rows
    around it are read. Two more readings of a row were wrong: a scope typed
    as one string was iterated character by character, and its `*` covered
    every file (a false deny); and the caller's name was compared with case,
    so the holder's own claim denied the holder (both P3)."""

    def _store(self, tmp_path, claims):
        (tmp_path / "agent-claims.json").write_text(
            json.dumps({"claims": claims}), encoding="utf-8")

    def test_a_damaged_entry_does_not_hide_a_live_reconciled_row(self, tmp_path):
        row = _reconciled(agent="zcode", scope=["src/**"], goal="a-flow")
        self._store(tmp_path, [1, row])
        hit = ac.collision("src/x.py", agent="claude")
        assert hit and hit["agent"] == "zcode", hit
        assert ac.collision("docs/x.md", agent="claude") is None
        assert [c["id"] for c in ac.live()] == [row["id"]]

    def test_a_row_whose_lease_is_not_a_number_is_not_live(self, tmp_path):
        # A lease `float()` can read is live, a number in quotes included;
        # one it cannot read is that of a damaged row.
        row = _reconciled(agent="zcode", scope=["src/**"], goal="a-flow")
        row["lease_until"] = "soon"
        self._store(tmp_path, [row])
        assert ac.live() == []
        assert ac.collision("src/x.py", agent="claude") is None

    def test_a_scope_typed_as_one_string_is_one_item(self, tmp_path):
        row = _reconciled(agent="zcode", scope=["src/**"], goal="a-flow")
        row["scope"] = "src/**"
        self._store(tmp_path, [row])
        assert ac.collision("src/x.py", agent="claude")
        assert ac.collision("README.md", agent="claude") is None

    def test_a_scope_typed_as_a_mapping_is_read_by_its_keys(self, tmp_path):
        # Iteration always read it so; a claim that protected its files by
        # that accident keeps protecting them.
        row = _reconciled(agent="zcode", scope=["src/**"], goal="a-flow")
        row["scope"] = {"src/**": 1}
        self._store(tmp_path, [row])
        assert ac.collision("src/x.py", agent="claude")
        assert ac.collision("README.md", agent="claude") is None

    def test_an_item_of_a_scope_that_is_not_text_is_not_a_pattern(self, tmp_path):
        # The writer refuses such an item; the store is written as a damaged one.
        row = _reconciled(agent="zcode", scope=["src/**"], goal="a-flow")
        row["scope"] = ["src/**", 1]
        self._store(tmp_path, [row])
        assert ac.collision("src/x.py", agent="claude")
        assert ac.collision("README.md", agent="claude") is None

    def test_the_caller_is_recognised_in_any_case(self, tmp_path):
        _reconciled(agent="Reviewer", scope=["src/**"], goal="mine")
        assert ac.collision("src/x.py", agent="reviewer") is None
        assert ac.collision("src/x.py", agent="REVIEWER") is None
        assert ac.collision("src/x.py", agent="zcode")
