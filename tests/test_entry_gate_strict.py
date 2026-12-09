"""WO #58 follow-up: the entry gate consumes the same strict reader + release rule.

Before: a wrong-width foreign row was invisible (GO), and the text of a retired
`✅ DONE YYYY-MM-DD:` row still produced a false NO-GO.
"""
from __future__ import annotations

from pathlib import Path

from conductor.gate import entry_gate

HEAD = "# C\n\n| Chunk/WO | Agent | Claimed | Scope | Branch / PR |\n|---|---|---|---|---|\n"


def _gate(tmp_path: Path, body: str, topic: str) -> dict:
    (tmp_path / "COLLAB.md").write_text(HEAD + body, encoding="utf-8")
    return entry_gate(repo_root=tmp_path, topic=topic, agent="codex")


def test_narrow_foreign_row_is_not_invisible(tmp_path):
    """Unevaluable authority => NO-GO via collab_read, not a fabricated conflict."""
    v = _gate(tmp_path, "| fresh-idea | other_agent | b/** |\n", "fresh-idea")
    assert v["verdict"] == "NO-GO", v
    assert v["checks"]["collab_read"] is False, v
    assert v["conflicts"] == [], v  # never claim a conflict it could not evaluate

def test_dated_done_row_text_is_not_a_conflict(tmp_path):
    body = ("| \u2705 DONE 2026-11-01: fresh-idea closure | codex | 2026-09-01 | b/** | feat/fresh-idea |\n")
    v = _gate(tmp_path, body, "fresh-idea")
    assert v["verdict"] == "GO", v
    assert v["conflicts"] == []

def test_near_miss_marker_row_still_conflicts(tmp_path):
    body = "| \u2705 DONE: fresh-idea | codex | 2026-09-01 | b/** | feat/fresh-idea |\n"
    v = _gate(tmp_path, body, "fresh-idea")
    assert v["verdict"] == "NO-GO", v


def test_live_foreign_row_still_conflicts(tmp_path):
    v = _gate(tmp_path, "| fresh-idea | zcode | 2026-09-01 | b/** | feat/fresh-idea |\n", "fresh-idea")
    assert v["verdict"] == "NO-GO", v


def test_underscore_row_is_not_a_conflict(tmp_path):
    v = _gate(tmp_path, "| _fresh-idea | zcode | 2026-09-01 | b/** | feat/x |\n", "fresh-idea")
    assert v["verdict"] == "GO", v


def test_malformed_elsewhere_fails_closed(tmp_path):
    # unrelated narrow row: authority unevaluable -> never GO
    v = _gate(tmp_path, "| other | y | z |\n", "fresh-idea")
    assert v["verdict"] != "GO", v
