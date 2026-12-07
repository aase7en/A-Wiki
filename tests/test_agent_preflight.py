from __future__ import annotations

import importlib.util
import sys
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "agent-preflight.py"
spec = importlib.util.spec_from_file_location("agent_preflight", SCRIPT)
assert spec and spec.loader
agent_preflight = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = agent_preflight
spec.loader.exec_module(agent_preflight)


def test_exit_code_fails_only_on_fail():
    results = [
        agent_preflight.CheckResult("OK", "one", "ok"),
        agent_preflight.CheckResult("WARN", "two", "warn"),
    ]
    assert agent_preflight.exit_code(results) == 0

    results.append(agent_preflight.CheckResult("FAIL", "three", "fail"))
    assert agent_preflight.exit_code(results) == 1


def test_session_handoff_warning_is_present():
    result = agent_preflight.check_session_handoff()

    assert result.level == "WARN"
    assert "sync.py --now" in result.detail


def test_instruction_drift_detects_missing_preflight_line(monkeypatch, tmp_path):
    (tmp_path / "AGENTS.md").write_text("no preflight here\n", encoding="utf-8")
    monkeypatch.setattr(agent_preflight, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(agent_preflight, "PREFLIGHT_DOCS", ["AGENTS.md"])

    result = agent_preflight.check_instruction_drift()

    assert result.level == "FAIL"
    assert "missing preflight line" in result.detail


def test_instruction_drift_detects_missing_brain_gate_line(monkeypatch, tmp_path):
    (tmp_path / "AGENTS.md").write_text("python scripts/agent-preflight.py\n", encoding="utf-8")
    monkeypatch.setattr(agent_preflight, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(agent_preflight, "PREFLIGHT_DOCS", ["AGENTS.md"])

    result = agent_preflight.check_instruction_drift()

    assert result.level == "FAIL"
    assert "missing brain gate line" in result.detail


def test_instruction_drift_passes_when_documented(monkeypatch, tmp_path):
    (tmp_path / "AGENTS.md").write_text(
        "python scripts/agent-preflight.py\n"
        "docs/protocols/brain-improvement-gate.md\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(agent_preflight, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(agent_preflight, "PREFLIGHT_DOCS", ["AGENTS.md"])

    result = agent_preflight.check_instruction_drift()

    assert result.level == "OK"


def test_instruction_drift_accepts_cline_directory(monkeypatch, tmp_path):
    """Cline moved from a single .clinerules file to a .clinerules/ directory
    containing rules.md + hooks/. The drift check must read rules.md when the
    entry is a directory, not treat it as a missing file."""
    rules = tmp_path / ".clinerules" / "rules.md"
    rules.parent.mkdir(parents=True)
    rules.write_text(
        "python scripts/agent-preflight.py\n"
        "docs/protocols/brain-improvement-gate.md\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(agent_preflight, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(agent_preflight, "PREFLIGHT_DOCS", [".clinerules"])

    result = agent_preflight.check_instruction_drift()

    assert result.level == "OK"


def test_hook_command_audit_blocks_absolute_paths(monkeypatch, tmp_path):
    config = tmp_path / ".codex" / "hooks.json"
    config.parent.mkdir()
    config.write_text(
        '{"hooks":[{"command":"bash \'A:\\\\GitHub\\\\A-Wiki\\\\.codex\\\\hooks\\\\stop-auto-commit.sh\'"}]}',
        encoding="utf-8",
    )
    monkeypatch.setattr(agent_preflight, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(agent_preflight, "HOOK_CONFIGS", [".codex/hooks.json"])

    result = agent_preflight.check_hook_config_commands()

    assert result.level == "FAIL"
    assert "non-portable absolute path" in result.detail


def test_hook_command_audit_passes_relative_existing_paths(monkeypatch, tmp_path):
    hook = tmp_path / ".codex" / "hooks" / "stop-auto-commit.sh"
    hook.parent.mkdir(parents=True)
    hook.write_text("#!/usr/bin/env bash\n", encoding="utf-8")
    config = tmp_path / ".codex" / "hooks.json"
    config.write_text('{"hooks":[{"command":"bash .codex/hooks/stop-auto-commit.sh"}]}', encoding="utf-8")
    monkeypatch.setattr(agent_preflight, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(agent_preflight, "HOOK_CONFIGS", [".codex/hooks.json"])

    result = agent_preflight.check_hook_config_commands()

    assert result.level == "OK"


def test_hook_command_audit_warns_for_missing_local_config(monkeypatch, tmp_path):
    monkeypatch.setattr(agent_preflight, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(agent_preflight, "HOOK_CONFIGS", [".codex/hooks.json"])

    result = agent_preflight.check_hook_config_commands()

    assert result.level == "WARN"
    assert "local config missing" in result.detail


# ---------------------------------------------------------------------------
# CI detached HEAD: actions/checkout leaves no current branch — GITHUB_REF_NAME
# carries the real branch and must satisfy the branch contract
# (an attached checkout is bound by WO-AWIKI-PREFLIGHT-BRANCH-CONTRACT).
# ---------------------------------------------------------------------------

def test_check_branch_accepts_ci_detached_head_on_main(monkeypatch):
    monkeypatch.setattr(
        agent_preflight, "run_git",
        lambda args, timeout=10: __import__("subprocess").CompletedProcess(args, 0, stdout="", stderr=""),
    )
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_REF_NAME", "main")

    result = agent_preflight.check_branch()

    assert result.level == "OK", result.detail


def test_check_branch_still_fails_detached_head_outside_ci(monkeypatch):
    monkeypatch.setattr(
        agent_preflight, "run_git",
        lambda args, timeout=10: __import__("subprocess").CompletedProcess(args, 0, stdout="", stderr=""),
    )
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)

    result = agent_preflight.check_branch()

    assert result.level == "FAIL"


# ---------------------------------------------------------------------------
# PR CI parity (2026-08-18): pull_request workflows check out the merge ref
# (GITHUB_REF_NAME = "N/merge"). That ref IS the candidate main state under
# review and is accepted by the branch contract; arbitrary CI refs still fail.
# ---------------------------------------------------------------------------
def test_check_branch_accepts_ci_pr_merge_ref(monkeypatch):
    monkeypatch.setattr(
        agent_preflight, "run_git",
        lambda args, timeout=10: __import__("subprocess").CompletedProcess(args, 0, stdout="", stderr=""),
    )
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_REF_NAME", "11/merge")

    result = agent_preflight.check_branch()

    assert result.level == "OK", result.detail


def test_check_branch_still_fails_ci_feature_branch_ref(monkeypatch):
    monkeypatch.setattr(
        agent_preflight, "run_git",
        lambda args, timeout=10: __import__("subprocess").CompletedProcess(args, 0, stdout="", stderr=""),
    )
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_REF_NAME", "feature/oops")

    result = agent_preflight.check_branch()

    assert result.level == "FAIL"


def test_expected_drive_folders_use_hospital_scoped_feedback(monkeypatch):
    monkeypatch.setattr(
        agent_preflight,
        "get_hospital_dir_name",
        lambda: "private-hospital",
    )

    folders = agent_preflight._expected_drive_folders()

    assert "private-hospital/waste-reports" in folders
    assert "private-hospital/ocr-feedback" in folders
    assert "ocr-feedback" not in folders
