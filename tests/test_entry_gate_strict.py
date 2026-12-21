"""WO #58 follow-up: the entry gate consumes the same strict reader + release rule.

Before: a wrong-width foreign row was invisible (GO), and the text of a retired
`✅ DONE YYYY-MM-DD:` row still produced a false NO-GO.
"""
from __future__ import annotations

from pathlib import Path

import pytest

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


# ------------------------------------------- review round 10, author-side, at e6cb9f417


def _repository(tmp_path: Path, committed: str, working: str = "") -> Path:
    """A repository on `main` whose committed table ends with `committed`,
    and whose working copy holds the empty table when `working` is empty."""
    import subprocess
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
    (repo / "COLLAB.md").write_text(HEAD + committed, encoding="utf-8")
    for args in (["add", "COLLAB.md"],
                 ["-c", "user.email=n", "-c", "user.name=T", "commit", "-qm", "table"]):
        subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)
    (repo / "COLLAB.md").write_text(HEAD + working, encoding="utf-8")
    return repo


def test_gate_refuses_when_the_accepted_line_cannot_be_evaluated(tmp_path):
    """The writer and the hook read the claims of the accepted line as well
    as the checkout's. An accepted line that could not be evaluated made
    both refuse, and the gate gave GO on the checkout alone: an agent was
    sent to start work in which every claim would be refused and every edit
    denied. The gate reads the accepted line by the same reader."""
    repo = _repository(tmp_path, "<<<<<<< HEAD\n| T-A | zcode | 2026-12-02 | b/** | main |\n")
    v = entry_gate(repo_root=repo, topic="fresh-idea", agent="codex")
    assert v["verdict"] == "NO-GO", v
    assert v["checks"]["collab_read"] is False, v
    assert v["conflicts"] == [], v  # never claim a conflict it could not evaluate


def test_gate_counts_a_claim_published_on_the_accepted_line(tmp_path):
    """A claim published on the accepted line conflicts in a checkout whose
    table predates it as well. The gate read the checkout's table only."""
    repo = _repository(tmp_path, "| fresh-idea | zcode | 2026-12-02 | b/** | main |\n")
    v = entry_gate(repo_root=repo, topic="fresh-idea", agent="codex")
    assert v["verdict"] == "NO-GO", v
    assert any("fresh-idea" in conflict for conflict in v["conflicts"]), v
    v = entry_gate(repo_root=repo, topic="another-idea", agent="codex")
    assert v["verdict"] == "GO", v


def test_gate_names_why_the_claims_could_not_be_read(tmp_path, monkeypatch):
    """A NO-GO says what was wrong. The verdict had one flag for a table
    that cannot be read, and it pointed at the checkout's own table: an
    accepted line that could not be evaluated showed as that, and so did a
    programming error in the reader, which was caught with everything else.
    The cause is carried in the result now, and only what a read can fail
    with is caught."""
    repo = _repository(tmp_path, "<<<<<<< HEAD\n| T-A | zcode | 2026-12-02 | b/** | main |\n")
    v = entry_gate(repo_root=repo, topic="fresh-idea", agent="codex")
    assert v["verdict"] == "NO-GO", v
    assert v["unreadable"].startswith("the accepted line: CLAIM_TABLE_UNAVAILABLE on "), v

    (repo / "COLLAB.md").write_text(HEAD + "| other | y | z |\n", encoding="utf-8")
    v = entry_gate(repo_root=repo, topic="fresh-idea", agent="codex")
    assert v["unreadable"].startswith("the checkout's claims table: CLAIM_TABLE_MALFORMED"), v
    (repo / "COLLAB.md").write_text(HEAD + "| fresh-idea | zcode | 2026-12-02 | b/** | main |\n"
                                     + "a note typed inside the table\n\n| T-H | zcode | x | b/** | m |\n",
                                     encoding="utf-8")
    v = entry_gate(repo_root=repo, topic="another-idea", agent="codex")
    assert "the checkout's claims table" in v["unreadable"], v
    assert v["unreadable"].count("the checkout's claims table") == 1, v

    (repo / "COLLAB.md").unlink()
    v = entry_gate(repo_root=repo, topic="fresh-idea", agent="codex")
    # Both causes: the checkout holds no table, and the accepted line of
    # this fixture is damaged.
    assert v["unreadable"].startswith("the checkout has no COLLAB.md; the accepted line: "), v

    # A programming error is not a table that cannot be read, and is not
    # hidden behind a NO-GO.
    from conductor import bridge

    def broken(*_args, **_kwargs):
        raise TypeError("programming error")

    monkeypatch.setattr(bridge, "_authority_claims", broken)
    (repo / "COLLAB.md").write_text(HEAD, encoding="utf-8")
    with pytest.raises(TypeError, match="programming error"):
        entry_gate(repo_root=repo, topic="fresh-idea", agent="codex")
