"""RED-first contract for Issue #76 model-native skill routing profiles."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest


REPO_ROOT = Path(__file__).resolve().parents[1]


def _registry():
    return SimpleNamespace(skills=[
        {
            "name": "a-debug", "status": "canonical", "invocation": "auto",
            "description": "Debug failures from evidence", "domain": ["debug"],
            "triggers": ["debug"], "path": "skills/awiki/a-debug/SKILL.md",
            "invocation_hint": "/A-Debug", "a_phase": "debug",
        },
        {
            "name": "a-flow", "status": "canonical", "invocation": "auto",
            "description": "Master workflow", "domain": ["engineering"],
            "triggers": ["workflow"], "path": "skills/awiki/a-flow/SKILL.md",
            "invocation_hint": "/A-Flow", "a_phase": "any",
        },
        {
            "name": "thai-invoice", "status": "canonical", "invocation": "manual",
            "description": "Thai invoice generator", "domain": ["thai", "business"],
            "triggers": [], "path": "skills/claude-thai/thai-invoice/SKILL.md",
            "invocation_hint": "/thai-invoice", "a_phase": "implement",
        },
    ])


def test_profile_names_are_explicit():
    from skills_registry import routing_profiles as rp

    assert set(rp.PROFILES) == {
        "native-minimal", "balanced-on-demand",
        "guided-when-proven", "manual-specialist",
    }
    assert rp.DEFAULT_PROFILE == "balanced-on-demand"


def test_native_minimal_returns_zero_optional_skills_even_for_a_flow_fallback():
    from skills_registry import routing_profiles as rp

    out = rp.select_skills(_registry(), "organize the entire image archive", profile="native-minimal")
    assert out["candidates"] == []
    assert out["decision"] == "OPTIONAL_SKILLS_DISABLED"
    assert out["profile"] == "native-minimal"


def test_balanced_on_demand_keeps_explicit_match_but_removes_generic_spine():
    from skills_registry import routing_profiles as rp

    explicit = rp.select_skills(_registry(), "debug this bug", profile="balanced-on-demand")
    assert explicit["candidates"][0]["name"] == "a-debug"
    assert explicit["candidates"][0]["reason"] == "EXPLICIT_TRIGGER"

    fallback = rp.select_skills(
        _registry(), "organize the entire image archive", profile="balanced-on-demand")
    assert fallback["candidates"] == []
    assert fallback["decision"] == "NO_MATCH"


def test_guided_profile_preserves_legacy_spine_fallback():
    from skills_registry import routing_profiles as rp

    out = rp.select_skills(
        _registry(), "organize the entire image archive", profile="guided-when-proven")
    assert out["candidates"][0]["name"] == "a-flow"
    assert out["candidates"][0]["reason"] == "SPINE_FALLBACK"
    assert out["candidates"][0]["auto_load_candidate"] is False


def test_manual_specialist_only_surfaces_manual_skills():
    from skills_registry import routing_profiles as rp

    out = rp.select_skills(
        _registry(), "create Thai invoice", profile="manual-specialist")
    assert [c["name"] for c in out["candidates"]] == ["thai-invoice"]
    assert out["candidates"][0]["reason"] == "DESCRIPTION_FALLBACK"
    assert out["candidates"][0]["auto_load_candidate"] is False


def test_precedence_is_explicit_env_project_task_model_agent_default():
    from skills_registry import routing_profiles as rp

    env = {
        "AWIKI_SKILL_PROFILE": "guided-when-proven",
        "AWIKI_SKILL_PROFILE_PROJECT_AWIKI": "manual-specialist",
        "AWIKI_SKILL_PROFILE_TASK_PLANNING": "native-minimal",
        "AWIKI_SKILL_PROFILE_MODEL_STRONG": "guided-when-proven",
        "AWIKI_SKILL_PROFILE_AGENT_CODEX": "balanced-on-demand",
    }
    assert rp.resolve_profile(
        explicit="native-minimal", agent="codex", model="strong",
        task="planning", project="a-wiki", env=env) == "native-minimal"
    assert rp.resolve_profile(
        agent="codex", model="strong", task="planning", project="a-wiki", env=env
    ) == "manual-specialist"
    env.pop("AWIKI_SKILL_PROFILE_PROJECT_AWIKI")
    assert rp.resolve_profile(
        agent="codex", model="strong", task="planning", project="a-wiki", env=env
    ) == "native-minimal"
    env.pop("AWIKI_SKILL_PROFILE_TASK_PLANNING")
    assert rp.resolve_profile(
        agent="codex", model="strong", task="planning", project="a-wiki", env=env
    ) == "guided-when-proven"
    env.pop("AWIKI_SKILL_PROFILE_MODEL_STRONG")
    assert rp.resolve_profile(
        agent="codex", model="strong", task="planning", project="a-wiki", env=env
    ) == "balanced-on-demand"
    env.pop("AWIKI_SKILL_PROFILE_AGENT_CODEX")
    assert rp.resolve_profile(
        agent="codex", model="strong", task="planning", project="a-wiki", env=env
    ) == "guided-when-proven"


def test_ambient_context_applies_when_dimension_arguments_are_omitted():
    from skills_registry import routing_profiles as rp

    env = {
        "AWIKI_PROJECT": "AWIKI",
        "AWIKI_SKILL_PROFILE_PROJECT_AWIKI": "native-minimal",
        "AWIKI_TASK": "planning",
        "AWIKI_SKILL_PROFILE_TASK_PLANNING": "guided-when-proven",
        "AWIKI_MODEL": "strong",
        "AWIKI_SKILL_PROFILE_MODEL_STRONG": "manual-specialist",
        "AWIKI_AGENT": "codex",
        "AWIKI_SKILL_PROFILE_AGENT_CODEX": "balanced-on-demand",
    }
    assert rp.resolve_profile(env=env) == "native-minimal"
    assert rp.resolve_profile(project="other", env=env) == "guided-when-proven"
    assert rp.resolve_profile(
        project="other",
        env={**env, "AWIKI_SKILL_PROFILE_PROJECT_OTHER": "manual-specialist"},
    ) == "manual-specialist"
    assert rp.resolve_profile(
        env={"AWIKI_MODEL": "strong",
             "AWIKI_SKILL_PROFILE_MODEL_STRONG": "guided-when-proven"}
    ) == "guided-when-proven"
    assert rp.resolve_profile(
        env={"AWIKI_AGENT": "codex",
             "AWIKI_SKILL_PROFILE_AGENT_CODEX": "manual-specialist"}
    ) == "manual-specialist"


@pytest.mark.parametrize("value", ["", "   "])
def test_blank_explicit_profile_is_invalid_not_omitted(value):
    from skills_registry import routing_profiles as rp

    with pytest.raises(rp.ProfileConfigurationError, match="unknown routing profile"):
        rp.resolve_profile(explicit=value, env={})
    with pytest.raises(rp.ProfileConfigurationError, match="unknown routing profile"):
        rp.select_skills(_registry(), "debug this bug", profile=value, env={})


@pytest.mark.parametrize("env", [
    {"AWIKI_SKILL_PROFILE": ""},
    {"AWIKI_SKILL_PROFILE": "   "},
    {"AWIKI_PROJECT": "AWIKI", "AWIKI_SKILL_PROFILE_PROJECT_AWIKI": ""},
    {"AWIKI_PROJECT": "AWIKI", "AWIKI_SKILL_PROFILE_PROJECT_AWIKI": "   "},
])
def test_present_blank_environment_profile_fails_closed(env):
    from skills_registry import routing_profiles as rp

    resolved, source, warning = rp.resolve_profile_state(profile=None, env=env)
    assert (resolved, source) == ("native-minimal", "invalid")
    assert warning and "unknown routing profile" in warning

    out = rp.select_skills(_registry(), "debug this bug", profile=None, env=env)
    assert out["decision"] == "INVALID_PROFILE_NATIVE_MINIMAL"
    assert out["candidates"] == []


def test_resolve_profile_fails_closed_for_invalid_environment():
    from skills_registry import routing_profiles as rp

    assert rp.resolve_profile(
        env={"AWIKI_SKILL_PROFILE": "made-up"}) == "native-minimal"


def test_invalid_environment_profile_fails_closed_to_native():
    from skills_registry import routing_profiles as rp

    out = rp.select_skills(
        _registry(), "debug this bug", profile=None,
        env={"AWIKI_SKILL_PROFILE": "made-up"})
    assert out["profile"] == "native-minimal"
    assert out["decision"] == "INVALID_PROFILE_NATIVE_MINIMAL"
    assert out["candidates"] == []
    assert "unknown routing profile" in out["warning"]


def test_invalid_explicit_profile_is_a_programmer_error():
    from skills_registry import routing_profiles as rp

    with pytest.raises(ValueError, match="unknown routing profile"):
        rp.resolve_profile(explicit="made-up", env={})


def test_invalid_explicit_selection_raises():
    from skills_registry import routing_profiles as rp

    with pytest.raises(ValueError, match="unknown routing profile"):
        rp.select_skills(_registry(), "debug this", profile="made-up")


def test_selection_is_bounded_and_never_loads_skill_bodies():
    from skills_registry import routing_profiles as rp

    out = rp.select_skills(_registry(), "debug bug", limit=99, profile="balanced-on-demand")
    assert len(out["candidates"]) <= 3
    for candidate in out["candidates"]:
        assert candidate["body_pointer"].endswith("SKILL.md")
        assert "body" not in candidate


def test_selection_explains_skipped_manual_and_spine_candidates():
    from skills_registry import routing_profiles as rp

    manual = rp.select_skills(
        _registry(), "create Thai invoice", profile="balanced-on-demand")
    assert "MANUAL_PROFILE_REQUIRED" in {
        item["reason"] for item in manual["skipped"]}

    spine = rp.select_skills(
        _registry(), "organize the entire image archive", profile="balanced-on-demand")
    assert "SPINE_FALLBACK_DISABLED" in {
        item["reason"] for item in spine["skipped"]}


def test_hard_hooks_are_not_controlled_by_optional_profiles():
    from skills_registry import routing_profiles as rp

    assert rp.HARD_GUARD_BOUNDARY.startswith("HOOKS_OUTSIDE_PROFILE")
    assert "disable" in rp.HARD_GUARD_BOUNDARY


def test_native_minimal_does_not_disable_real_claim_hook(tmp_path):
    sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))
    import agent_claims as ac

    store = tmp_path / "agent-claims.json"
    ac.acquire_or_refresh(
        agent="zcode",
        scope=["skills/awiki/**"],
        goal="deterministic guard regression",
        task_id="GUARD-NATIVE-MINIMAL",
        generation=1,
        phase="implement",
        store=store,
    )

    hook = REPO_ROOT / "scripts" / "hooks" / "check_agent_claim.py"
    env = dict(os.environ)
    for key in (
        "HOOK_SKIP", "AWIKI_CLAIM_GATE", "AWIKI_DURABLE_CLAIMS_FILE",
        "ZCODE_SESSION_ID", "CLAUDE_SESSION_ID", "CODEX_SESSION_ID",
        "GEMINI_SESSION_ID",
    ):
        env.pop(key, None)
    env.update({
        "AWIKI_AGENT": "claude",
        "AWIKI_CLAIMS_STORE": str(store),
        "AWIKI_SKILL_PROFILE": "native-minimal",
    })
    payload = {
        "tool_name": "Edit",
        "tool_input": {"file_path": "skills/awiki/a-router/SKILL.md"},
    }
    proc = subprocess.run(
        [sys.executable, str(hook)],
        input=json.dumps(payload),
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=env, cwd=str(REPO_ROOT), timeout=30,
    )
    assert proc.returncode == 2, proc.stderr
    assert "CLAIM COLLISION" in proc.stderr


def test_manual_skill_never_receives_auto_load_flag_even_with_explicit_trigger():
    from skills_registry import routing_profiles as rp

    registry = _registry()
    registry.skills.append({
        "name": "thai-domestic-invoice",
        "status": "canonical",
        "invocation": "manual",
        "description": "Create a Thai domestic invoice",
        "domain": ["thai"],
        "triggers": ["domestic invoice"],
        "path": "skills/claude-thai/thai-domestic-invoice/SKILL.md",
        "invocation_hint": "/thai-domestic-invoice",
        "a_phase": "implement",
    })
    out = rp.select_skills(
        registry, "create a domestic invoice", profile="guided-when-proven")
    candidate = next(
        item for item in out["candidates"]
        if item["name"] == "thai-domestic-invoice")
    assert candidate["reason"] == "EXPLICIT_TRIGGER"
    assert candidate["auto_load_candidate"] is False


def test_invalid_environment_warning_is_bounded():
    from skills_registry import routing_profiles as rp

    out = rp.select_skills(
        _registry(), "debug this bug", profile=None,
        env={"AWIKI_SKILL_PROFILE": "x" * 10_000})
    assert out["decision"] == "INVALID_PROFILE_NATIVE_MINIMAL"
    assert out["candidates"] == []
    assert len(out["warning"]) < 300


def test_invalid_explicit_profile_error_omits_raw_value():
    from skills_registry import routing_profiles as rp

    raw = "synthetic-private-path/value"
    with pytest.raises(rp.ProfileConfigurationError) as exc:
        rp.resolve_profile(explicit=raw, env={})
    assert "synthetic-private-path" not in str(exc.value)


@pytest.mark.parametrize("value,marker", [
    ("synthetic-private-path/value", "synthetic-private-path"),
    ("redaction-marker-value", "redaction-marker-value"),
    ("\x01" * 64, "\\x01"),
])
def test_invalid_environment_warning_omits_raw_value_and_is_bounded(value, marker):
    from skills_registry import routing_profiles as rp

    out = rp.select_skills(
        _registry(), "debug this bug", profile=None,
        env={"AWIKI_SKILL_PROFILE": value})
    warning = out["warning"]
    assert marker not in warning
    assert rp.WARNING_MAX_CHARS < 300
    assert len(warning) <= rp.WARNING_MAX_CHARS


def test_invalid_environment_warning_is_truncated_after_formatting(monkeypatch):
    from skills_registry import routing_profiles as rp

    def long_error(_raw, _source):
        raise rp.ProfileConfigurationError("x" * (rp.WARNING_MAX_CHARS + 80))

    monkeypatch.setattr(rp, "_validate_profile", long_error)
    resolved, source, warning = rp.resolve_profile_state(
        profile=None, env={"AWIKI_SKILL_PROFILE": "made-up"})
    assert (resolved, source) == ("native-minimal", "invalid")
    assert len(warning) == rp.WARNING_MAX_CHARS
    assert warning.endswith("...")


def test_resolve_profile_state_fails_closed_for_invalid_env():
    from skills_registry import routing_profiles as rp

    resolved, source, warning = rp.resolve_profile_state(
        profile=None, env={"AWIKI_SKILL_PROFILE": "made-up"})
    assert (resolved, source) == ("native-minimal", "invalid")
    assert warning and "unknown routing profile" in warning


def _starvation_registry():
    skills = []
    for index in range(15):
        skills.append({
            "name": f"auto-{index:02d}",
            "status": "canonical",
            "invocation": "auto",
            "description": "alpha beta workflow automation",
            "domain": ["alpha", "beta"],
            "triggers": ["alpha beta"],
            "path": f"skills/auto/auto-{index:02d}/SKILL.md",
            "invocation_hint": f"/auto-{index:02d}",
            "a_phase": "implement",
        })
    skills.append({
        "name": "thai-specialist",
        "status": "canonical",
        "invocation": "manual",
        "description": "alpha beta specialist workflow",
        "domain": ["thai", "specialist"],
        "triggers": ["specialist"],
        "path": "skills/claude-thai/thai-specialist/SKILL.md",
        "invocation_hint": "/thai-specialist",
        "a_phase": "implement",
    })
    return SimpleNamespace(skills=skills)


def test_manual_specialist_is_not_starved_by_many_higher_ranked_auto_skills():
    from skills_registry import routing_profiles as rp

    out = rp.select_skills(
        _starvation_registry(),
        "alpha beta specialist workflow",
        profile="manual-specialist",
        limit=3,
    )
    assert [c["name"] for c in out["candidates"]] == ["thai-specialist"]


def test_manual_specialist_description_matches_even_when_an_auto_trigger_fires():
    from skills_registry import routing_profiles as rp

    registry = _registry()
    registry.skills.append({
        "name": "invoice-automation",
        "status": "canonical",
        "invocation": "auto",
        "description": "Invoice automation workflow",
        "domain": ["business"],
        "triggers": ["invoice"],
        "path": "skills/business/invoice-automation/SKILL.md",
        "invocation_hint": "/invoice-automation",
        "a_phase": "implement",
    })
    out = rp.select_skills(
        registry, "thai invoice specialist", profile="manual-specialist")
    assert [c["name"] for c in out["candidates"]] == ["thai-invoice"]


def test_limit_zero_returns_no_candidates_and_explicit_decision():
    from skills_registry import routing_profiles as rp

    out = rp.select_skills(
        _registry(), "debug this bug", profile="balanced-on-demand", limit=0)
    assert out["candidates"] == []
    assert out["decision"] == "LIMIT_ZERO"


def test_negative_limit_returns_no_candidates_and_explicit_decision():
    from skills_registry import routing_profiles as rp

    out = rp.select_skills(
        _registry(), "debug this bug", profile="balanced-on-demand", limit=-5)
    assert out["candidates"] == []
    assert out["decision"] == "LIMIT_ZERO"


@pytest.mark.parametrize("profile", [
    "native-minimal", "balanced-on-demand",
    "guided-when-proven", "manual-specialist",
])
def test_non_positive_limit_wins_for_every_profile(profile):
    from skills_registry import routing_profiles as rp

    out = rp.select_skills(
        _registry(), "debug this bug", profile=profile, limit=0)
    assert out["candidates"] == []
    assert out["decision"] == "LIMIT_ZERO"


def test_non_positive_limit_precedes_empty_text():
    from skills_registry import routing_profiles as rp

    out = rp.select_skills(
        _registry(), "", profile="native-minimal", limit=-1)
    assert out["candidates"] == []
    assert out["decision"] == "LIMIT_ZERO"
