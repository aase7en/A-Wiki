"""WO-AWIKI-76-01: compact, canonical, read-only skill discovery."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from skills_registry import Registry  # noqa: E402
from skills_registry.skill_cards import build_cards  # noqa: E402


@pytest.fixture
def registry():
    return Registry({
        "skills": [
            {"name": "debugger", "status": "canonical", "description": "Investigate failures from evidence",
             "path": "skills/debugger/SKILL.md", "invocation": "auto", "triggers": ["crash", "error"]},
            {"name": "interview", "status": "canonical", "description": "Interview users about decisions",
             "path": "skills/interview/SKILL.md", "invocation": "manual", "triggers": []},
            {"name": "legacy", "status": "deprecated", "description": "Old crash routine",
             "path": "skills/legacy/SKILL.md", "triggers": ["crash"]},
        ]})
def test_query_uses_existing_router_and_excludes_deprecated(registry):
    out = build_cards(registry, query="fix crash immediately", limit=3)
    assert [x["name"] for x in out["cards"]] == ["debugger"]
    assert out["cards"][0]["match"] == "EXPLICIT_TRIGGER"
    assert out["cards"][0]["auto_load_candidate"] is True
    assert out["full_skill_bodies_loaded"] == 0
    assert "crash" in out["cards"][0]["use_when"]


def test_missed_query_is_not_auto_execute(registry):
    out = build_cards(registry, query="hello")
    assert out["cards"] == []
    assert out["decision"] == "NO_AUTO_SELECT"


def test_native_minimal_profile_returns_no_query_cards(registry):
    out = build_cards(registry, query="fix crash", profile="native-minimal")
    assert out["cards"] == []
    assert out["decision"] == "OPTIONAL_SKILLS_DISABLED"
    assert out["profile"] == "native-minimal"


def test_guided_profile_keeps_generic_spine_as_suggestion_only():
    from skills_registry import Registry
    registry = Registry({"skills": [
        {"name": "a-flow", "status": "canonical", "description": "Master workflow",
         "path": "skills/awiki/a-flow/SKILL.md", "invocation": "auto",
         "triggers": ["workflow"], "invocation_hint": "/A-Flow"},
    ]})
    out = build_cards(
        registry, query="organize the entire image archive",
        profile="guided-when-proven")
    assert out["cards"][0]["name"] == "a-flow"
    assert out["cards"][0]["match"] == "SPINE_FALLBACK"
    assert out["cards"][0]["auto_load_candidate"] is False

def test_core_cards_capped_and_not_auto_selected(registry):
    out = build_cards(registry, query=None, core_names=("debugger", "legacy", "interview"), limit=2)
    assert [x["name"] for x in out["cards"]] == ["debugger", "interview"]
    assert out["decision"] == "DISCOVER_ONLY"
    assert all(x["auto_load_candidate"] is False for x in out["cards"])


def test_long_description_is_bounded():
    reg = Registry({"skills": [{"name": "big", "status": "canonical", "description": "word " * 300,
       "path": "skills/big/SKILL.md", "triggers": ["overflow"]}]})
    out = build_cards(reg, query="overflow", limit=1)
    assert len(out["cards"][0]["purpose"]) <= 220
    assert out["cards"][0]["purpose"].endswith("…")
def test_no_invented_negative_policy(registry):
    out = build_cards(registry, query="crash")
    card = out["cards"][0]
    assert card["do_not_use_when"] == "NOT_SPECIFIED_IN_REGISTRY"
    assert card["risk_policy"] == "NOT_VERIFIED"
    assert card["body_pointer"] == "skills/debugger/SKILL.md"


def test_description_fallback_is_suggestion_only(registry):
    out = build_cards(registry, query="interview users about decisions", limit=3)
    if out["cards"]:
        assert all(not card["auto_load_candidate"] for card in out["cards"])


@pytest.mark.parametrize("prompt", [
    "crash", "fix error", "Error in build", "crashes on launch",
    "hello", "thanks", "good morning", "how are you",
    "debug crash on Windows", "investigate runtime error",
    "restart server", "error regression", "write proposal",
    "create UI design", "plan dashboard", "research market",
    "verify build", "test deployment", "make architecture",
    "compare two systems"
])
def test_20_english_prompts_are_bounded_and_nonexecuting(registry, prompt):
    out = build_cards(registry, query=prompt, limit=3)
    assert len(out["cards"]) <= 3
    assert all(c["status"] == "canonical" and "body" not in c for c in out["cards"])
    assert out["full_skill_bodies_loaded"] == 0
def test_real_registry_and_cli_json_without_full_skill_reads():
    registry = Registry.load(ROOT / "skills-registry.json")
    out = build_cards(registry, query="fix error", limit=3)
    assert out["cards"]
    assert len(out["cards"]) <= 3
    assert all(c["status"] == "canonical" for c in out["cards"])
    cmd = [sys.executable, str(ROOT / "scripts" / "skill-cards.py"), "--query",
           "fix error", "--json"]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    assert p.returncode == 0, p.stderr
    data = json.loads(p.stdout)
    assert len(data["cards"]) <= 3
    assert data["full_skill_bodies_loaded"] == 0


@pytest.mark.parametrize("prompt", [
    "ช่วยแก้บั๊กหน้าเว็บ", "หาสาเหตุระบบไม่ทำงาน", "ทดสอบระบบ",
    "สรุปรายงานสั้นๆ", "ออกแบบระบบใหม่", "วางแผนงาน",
])
def test_thai_queries_fail_closed_without_body_reads(prompt):
    registry = Registry.load(ROOT / "skills-registry.json")
    out = build_cards(registry, query=prompt)
    assert len(out["cards"]) <= 3
    assert out["full_skill_bodies_loaded"] == 0
    assert all(c["status"] == "canonical" for c in out["cards"])


def test_default_catalog_is_small_and_read_only():
    cmd = [sys.executable, str(ROOT / "scripts" / "skill-cards.py"), "--json"]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)
    assert out["decision"] == "DISCOVER_ONLY"
    assert len(out["cards"]) <= 8
    assert all(not c["auto_load_candidate"] for c in out["cards"])


def test_catalog_mode_honors_native_minimal(registry):
    out = build_cards(registry, query=None, profile="native-minimal")
    assert out["cards"] == []
    assert out["decision"] == "OPTIONAL_SKILLS_DISABLED"
    assert out["profile"] == "native-minimal"


def test_catalog_mode_validates_invalid_explicit_profile(registry):
    with pytest.raises(ValueError, match="unknown routing profile"):
        build_cards(registry, query=None, profile="made-up")


def test_catalog_mode_invalid_env_fails_closed(registry):
    out = build_cards(
        registry, query=None, profile=None,
        env={"AWIKI_SKILL_PROFILE": "made-up"})
    assert out["profile"] == "native-minimal"
    assert out["cards"] == []
    assert out["decision"] == "INVALID_PROFILE_NATIVE_MINIMAL"
    assert "unknown routing profile" in out["warning"]


def test_catalog_mode_manual_specialist_only_lists_manual_cards(registry):
    out = build_cards(
        registry, query=None, core_names=("debugger", "interview"),
        profile="manual-specialist")
    assert [c["name"] for c in out["cards"]] == ["interview"]


def test_catalog_mode_manual_specialist_falls_back_to_manual_cards(registry):
    out = build_cards(registry, query=None, profile="manual-specialist")
    assert [c["name"] for c in out["cards"]] == ["interview"]
    assert out["decision"] == "DISCOVER_ONLY"


def test_catalog_mode_reports_profile_source(registry):
    out = build_cards(
        registry, query=None,
        env={"AWIKI_SKILL_PROFILE": "guided-when-proven"})
    assert out["profile"] == "guided-when-proven"
    assert out["profile_source"] == "environment"


def test_catalog_limit_zero_precedes_native_minimal(registry):
    out = build_cards(
        registry, query=None, profile="native-minimal", limit=0)
    assert out["cards"] == []
    assert out["decision"] == "DISCOVER_ONLY"
    assert out["policy_decision"] == "LIMIT_ZERO"


def _cli_env(env_extra=None):
    env = dict(os.environ)
    for key in list(env):
        if key.startswith("AWIKI_SKILL_PROFILE") or key in {
            "AWIKI_PROJECT", "AWIKI_TASK", "AWIKI_MODEL", "AWIKI_AGENT",
        }:
            env.pop(key, None)
    env.update(env_extra or {})
    return env


def test_cli_honors_ambient_project_profile():
    env = _cli_env({
        "AWIKI_PROJECT": "AWIKI",
        "AWIKI_SKILL_PROFILE_PROJECT_AWIKI": "native-minimal",
    })
    cmd = [
        sys.executable, str(ROOT / "scripts" / "skill-cards.py"),
        "--query", "find the root cause of this crash", "--json",
    ]
    proc = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=env, timeout=20,
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["profile"] == "native-minimal"
    assert data["profile_source"] == "project"
    assert data["cards"] == []


def test_cli_explicit_profile_overrides_ambient_context():
    env = _cli_env({
        "AWIKI_PROJECT": "AWIKI",
        "AWIKI_SKILL_PROFILE_PROJECT_AWIKI": "native-minimal",
    })
    cmd = [
        sys.executable, str(ROOT / "scripts" / "skill-cards.py"),
        "--query", "find the root cause of this crash",
        "--profile", "balanced-on-demand", "--json",
    ]
    proc = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=env, timeout=20,
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["profile"] == "balanced-on-demand"
    assert data["profile_source"] == "explicit"
    assert data["cards"]


def test_cli_blank_environment_profile_fails_closed():
    env = _cli_env({"AWIKI_SKILL_PROFILE": "   "})
    cmd = [
        sys.executable, str(ROOT / "scripts" / "skill-cards.py"),
        "--query", "find the root cause of this crash", "--json",
    ]
    proc = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=env, timeout=20,
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["profile"] == "native-minimal"
    assert data["profile_source"] == "invalid"
    assert data["cards"] == []
    assert "warning" in data


def test_query_limit_zero_returns_no_cards(registry):
    out = build_cards(registry, query="fix crash", limit=0)
    assert out["cards"] == []
    assert out["decision"] == "NO_AUTO_SELECT"
    assert out["policy_decision"] == "LIMIT_ZERO"


def test_query_mode_reports_profile_source(registry):
    out = build_cards(registry, query="fix crash", profile="native-minimal")
    assert out["profile"] == "native-minimal"
    assert out["profile_source"] == "explicit"
