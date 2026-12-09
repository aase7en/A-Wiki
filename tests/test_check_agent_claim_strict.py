"""WO #58 follow-up: the claim hook consumes the SAME strict reader as the writer.

Invariants (candidate, synthetic fixtures only — no live COLLAB is touched):
  * a durable row the strict reader rejects (wrong width) is unevaluable
    authority, never an empty claim set  -> DURABLE_CLAIMS_UNREADABLE, exit 2
  * only the EXACT dated historical markers `✅ DONE YYYY-MM-DD:` and
    `✅ **DONE YYYY-MM-DD:` release a row from collision; near-misses (DONE
    without date, "done" lowercase, a branch named *-done, scope=done, and
    a bracketed `[**]`) stay LIVE and keep blocking
  * a `_`-prefixed row is a placeholder/retired row (same rule as the reader)
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
HOOK = REPO_ROOT / "scripts" / "hooks" / "check_agent_claim.py"

HEAD = "# C\n\n| Chunk/WO | Agent | Claimed | Scope | Branch / PR |\n|---|---|---|---|---|\n"


def _run(tmp_path: Path, collab: str, file_path: str = "scripts/lib/foo.py") -> subprocess.CompletedProcess:
    durable = tmp_path / "COLLAB.md"
    durable.write_text(collab, encoding="utf-8")
    env = dict(os.environ)
    env.pop("HOOK_SKIP", None)
    env.pop("AWIKI_CLAIM_GATE", None)
    env["AWIKI_AGENT"] = "tester"
    # The hook reads this checkout's table from AWIKI_DURABLE_CLAIMS_FILE (its
    # existing test seam) and ALSO the accepted line, which it derives itself.
    env["AWIKI_DURABLE_CLAIMS_FILE"] = str(durable)
    env["AWIKI_CLAIMS_STORE"] = str(tmp_path / "claims.json")
    payload = {"tool_name": "Edit", "tool_input": {"file_path": file_path}, "cwd": str(tmp_path)}
    return subprocess.run(
        [sys.executable, str(HOOK)], input=json.dumps(payload),
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=env, cwd=str(tmp_path), timeout=30,
    )


# ---------------------------------------------------------------- strict reader


def test_narrow_foreign_row_fails_closed_instead_of_vanishing(tmp_path):
    """Lenient parse put the scope in the `claimed` column and PASSED (fail-open)."""
    r = _run(tmp_path, HEAD + "| TASK-58 | other_agent | scripts/lib/** |\n")
    assert r.returncode == 2, r.stderr
    assert "DURABLE_CLAIMS_UNREADABLE" in r.stderr


def test_narrow_row_fails_closed_even_on_unrelated_shared_path(tmp_path):
    r = _run(tmp_path, HEAD + "| X | y | z |\n", file_path="skills/awiki/a/SKILL.md")
    assert r.returncode == 2, r.stderr
    assert "DURABLE_CLAIMS_UNREADABLE" in r.stderr


def test_well_formed_foreign_row_still_blocks(tmp_path):
    r = _run(tmp_path, HEAD + "| TASK-58 | other_agent | 2026-09-27 | scripts/lib/** | feat/x |\n")
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr
    assert "other_agent" in r.stderr


# ---------------------------------------------------------------- release marker

LIVE = "| TASK-58 | other_agent | 2026-09-27 | scripts/lib/** | main |\n"


def test_exact_dated_done_marker_is_not_a_collision(tmp_path):
    r = _run(tmp_path, HEAD + "| \u2705 DONE 2026-11-01: TASK-58 | other_agent | 2026-09-27 | scripts/lib/** | main |\n")
    assert r.returncode == 0, r.stderr
    assert "DURABLE CLAIM COLLISION" not in r.stderr


def test_exact_dated_done_marker_with_bold_is_not_a_collision(tmp_path):
    r = _run(tmp_path, HEAD + "| \u2705 **DONE 2026-12-02: Issue #58** | other_agent | 2026-09-27 | scripts/lib/** | main |\n")
    assert r.returncode == 0, r.stderr
    assert "DURABLE CLAIM COLLISION" not in r.stderr


def test_near_miss_markers_are_live_and_keep_blocking(tmp_path):
    """Never infer release from spelling: only the exact dated marker counts."""
    for chunk in (
        "DONE 2026-11-01: no check emoji",
        "\u2705 DONE: no date",
        "\u2705 done 2026-11-01: lowercase",
        "\u2705 DONE 2026-1-1: loose date",
        "TASK-58 (done)",
        "\u2705 DONE 2026-11-01 TASK-58",  # no colon after date
    ):
        r = _run(tmp_path, HEAD + f"| {chunk} | other_agent | 2026-09-27 | scripts/lib/** | main |\n")
        assert r.returncode == 2, (chunk, r.stderr)
        assert "DURABLE CLAIM COLLISION" in r.stderr, chunk


def test_branch_named_done_or_scope_done_does_not_release(tmp_path):
    r = _run(tmp_path, HEAD + "| TASK-58 | other_agent | 2026-09-27 | scripts/lib/** | feat/task-58-done |\n")
    assert r.returncode == 2, r.stderr
    r = _run(tmp_path, HEAD + "| TASK-58 | other_agent | 2026-09-27 | scripts/lib/**; done | main |\n")
    assert r.returncode == 2, r.stderr


def test_done_marker_on_other_row_does_not_release_live_row(tmp_path):
    body = ("| \u2705 DONE 2026-11-01: OLD-1 | someone | 2026-09-01 | docs/** | main |\n"
            + LIVE)
    r = _run(tmp_path, HEAD + body)
    assert r.returncode == 2, r.stderr
    assert "other_agent" in r.stderr


def test_underscore_prefixed_row_is_retired(tmp_path):
    r = _run(tmp_path, HEAD + "| _TASK-58 | other_agent | 2026-09-27 | scripts/lib/** | main |\n")
    assert r.returncode == 0, r.stderr
    assert "DURABLE CLAIM COLLISION" not in r.stderr


def test_own_exact_done_row_does_not_satisfy_shared_surface_warning(tmp_path):
    """A retired row is not a live own-claim: the shared-surface nudge stays."""
    r = _run(tmp_path, HEAD + "| \u2705 DONE 2026-11-01: TASK-58 | tester | 2026-09-27 | scripts/lib/** | main |\n")
    assert r.returncode == 0, r.stderr
    assert "claim" in r.stderr.lower()


# ------------------------------------------------- cross-worktree view (#102 A1)

def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.email=noreply", "-c", "user.name=T", *args],
                   cwd=cwd, check=True, capture_output=True)


def test_hook_rejects_stale_checkout_view_of_a_published_claim(tmp_path):
    """The hook-side twin of the writer's S1. A claim is published on the
    accepted line (committed on main). A sibling worktree still sits on an
    older base, so its own COLLAB.md does not contain that row. Reading only
    its own table, the hook would see no owner and let the edit through: the
    same #102 failure class. It must consult the accepted line too."""
    root, other = tmp_path / "main", tmp_path / "other"
    root.mkdir()
    _git(root, "init", "-b", "main")
    (root / "COLLAB.md").write_text(HEAD, encoding="utf-8")
    _git(root, "add", "COLLAB.md")
    _git(root, "commit", "-m", "seed")
    _git(root, "worktree", "add", "-b", "feature/other", str(other))

    published = ("| TASK-58 | other_agent | 2026-09-27 | scripts/lib/** | main |\n")
    (root / "COLLAB.md").write_text(HEAD + published, encoding="utf-8")
    _git(root, "add", "COLLAB.md")
    _git(root, "commit", "-m", "publish TASK-58")
    assert "TASK-58" not in (other / "COLLAB.md").read_text(encoding="utf-8")

    env = dict(os.environ)
    env.pop("HOOK_SKIP", None)
    env.pop("AWIKI_CLAIM_GATE", None)
    env.pop("AWIKI_DURABLE_CLAIMS_FILE", None)
    env["AWIKI_AGENT"] = "tester"
    env["AWIKI_CLAIMS_STORE"] = str(tmp_path / "claims.json")
    payload = {"tool_name": "Edit", "tool_input": {"file_path": "scripts/lib/foo.py"},
               "cwd": str(other)}
    r = subprocess.run(
        [sys.executable, str(HOOK)], input=json.dumps(payload),
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=env, cwd=str(other), timeout=30)

    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr and "other_agent" in r.stderr


def _hook_in(repo: Path, tmp_path: Path) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env.pop("HOOK_SKIP", None)
    env.pop("AWIKI_CLAIM_GATE", None)
    env.pop("AWIKI_DURABLE_CLAIMS_FILE", None)
    env["AWIKI_AGENT"] = "tester"
    env["AWIKI_CLAIMS_STORE"] = str(tmp_path / "claims.json")
    payload = {"tool_name": "Edit", "tool_input": {"file_path": "scripts/lib/foo.py"},
               "cwd": str(repo)}
    return subprocess.run(
        [sys.executable, str(HOOK)], input=json.dumps(payload),
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=env, cwd=str(repo), timeout=30)


def _repo_on_main(path: Path, with_uncommitted_collab: bool) -> None:
    path.mkdir()
    _git(path, "init", "-b", "main")
    _git(path, "config", "user.email", "n")
    _git(path, "config", "user.name", "T")
    (path / "README.md").write_text("x\n", encoding="utf-8")
    if with_uncommitted_collab:  # how an adopted repository starts out
        (path / "COLLAB.md").write_text(HEAD, encoding="utf-8")
    _git(path, "add", "README.md")
    _git(path, "commit", "-qm", "init")


def test_hook_leaves_a_workspace_with_no_accepted_table_claim_free(tmp_path):
    """Regression guard. Giving the hook a cross-worktree view must not deny
    every edit in an ordinary workspace. A foreign repository on main with no
    COLLAB.md, and an adopted repository whose COLLAB.md is written but not
    yet committed, both have an accepted line that carries no table. That is
    not an unreadable table: the hook must stay claim-free (exit 0) instead of
    failing closed. Only an accepted table that exists and cannot be read is
    a fail-closed condition."""
    for label, with_collab in (("foreign, no COLLAB.md", False),
                               ("adopted, uncommitted COLLAB.md", True)):
        repo = tmp_path / ("adopted" if with_collab else "foreign")
        _repo_on_main(repo, with_collab)
        r = _hook_in(repo, tmp_path)
        assert r.returncode == 0, f"{label}: {r.stderr}"
        assert "UNREADABLE" not in r.stderr and "COLLISION" not in r.stderr, label


def test_hook_fails_closed_on_an_accepted_table_that_exists_but_cannot_be_read(tmp_path):
    """The other side of the distinction above. "No table yet" leaves a
    workspace claim-free; "a table that exists and cannot be read" fails
    closed. It is decided from the committed tree, never from the blob. The
    blob object is deleted here, so a blob-based probe cannot tell this from a
    path that was never there, and the hook used to report no claims."""
    repo = tmp_path / "main"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.email", "n")
    _git(repo, "config", "user.name", "T")
    (repo / "COLLAB.md").write_text(
        HEAD + "| TASK-58 | other_agent | 2026-09-27 | scripts/lib/** | main |\n",
        encoding="utf-8")
    _git(repo, "add", "COLLAB.md")
    _git(repo, "commit", "-qm", "publish")
    blob = subprocess.run(["git", "rev-parse", "main:COLLAB.md"], cwd=repo,
                          check=True, capture_output=True, text=True).stdout.strip()
    (repo / ".git" / "objects" / blob[:2] / blob[2:]).unlink()
    # Leave NO readable copy of the row in the checkout: otherwise the hook
    # finds the local row first and blocks with a COLLISION, which would prove
    # the wrong thing. The accepted line must be the only place it exists.
    (repo / "COLLAB.md").write_text(HEAD, encoding="utf-8")

    r = _hook_in(repo, tmp_path)
    assert r.returncode == 2, r.stderr
    assert "UNREADABLE" in r.stderr
