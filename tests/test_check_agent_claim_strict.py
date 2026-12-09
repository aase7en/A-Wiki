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

import pytest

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


def _hook_in(repo: Path, tmp_path: Path, extra_env: dict | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env.pop("HOOK_SKIP", None)
    env.pop("AWIKI_CLAIM_GATE", None)
    env.pop("AWIKI_DURABLE_CLAIMS_FILE", None)
    env["AWIKI_AGENT"] = "tester"
    env["AWIKI_CLAIMS_STORE"] = str(tmp_path / "claims.json")
    env.update(extra_env or {})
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


# ------------------------------------------ unreadable is never absent (#102 A1)

PUBLISHED = "| TASK-58 | other_agent | 2026-09-27 | scripts/lib/** | main |\n"


def _repo_with_published_row(path: Path) -> str:
    """One live foreign claim on the accepted line, and NOTHING readable in
    the checkout: the working copy is put back to the empty table, so the
    accepted line is the only place the row exists and the hook cannot stop
    on a local COLLISION before it reaches it. Returns the published commit."""
    path.mkdir()
    _git(path, "init", "-b", "main")
    (path / "COLLAB.md").write_text(HEAD + PUBLISHED, encoding="utf-8")
    _git(path, "add", "COLLAB.md")
    _git(path, "commit", "-qm", "publish")
    (path / "COLLAB.md").write_text(HEAD, encoding="utf-8")
    tip = subprocess.run(["git", "rev-parse", "refs/heads/main"], cwd=path,
                         check=True, capture_output=True, text=True).stdout.strip()
    return tip


def _assert_hook_denies(tmp_path: Path, repo: Path) -> None:
    r = _hook_in(repo, tmp_path)
    assert r.returncode == 2, r.stderr
    assert "UNREADABLE" in r.stderr, r.stderr
    assert "COLLISION" not in r.stderr, r.stderr


def test_hook_fails_closed_when_the_accepted_ref_cannot_be_read(tmp_path):
    """The hook-side twin of S1h: a loose ref file that exists and cannot be
    read. It is a published claim the checkout cannot see, not an empty
    repository."""
    repo = tmp_path / "main"
    _repo_with_published_row(repo)
    loose = repo / ".git" / "refs" / "heads" / "main"
    loose.chmod(0o000)
    try:
        _assert_hook_denies(tmp_path, repo)
    finally:
        loose.chmod(0o644)


def test_hook_fails_closed_when_the_accepted_tree_cannot_be_read(tmp_path):
    """The hook-side twin of S1q: the accepted commit's root tree object is
    gone. `rev-parse --verify --quiet <ref>:COLLAB.md` exits 1 for that, the
    code this hook used to take for "no such path", so the edit was allowed."""
    repo = tmp_path / "main"
    tip = _repo_with_published_row(repo)
    tree = subprocess.run(["git", "rev-parse", f"{tip}^{{tree}}"], cwd=repo,
                          check=True, capture_output=True, text=True).stdout.strip()
    (repo / ".git" / "objects" / tree[:2] / tree[2:]).unlink()

    _assert_hook_denies(tmp_path, repo)


def test_hook_fails_closed_when_the_accepted_ref_points_nowhere(tmp_path):
    """The hook-side twin of S1l: a symbolic ref whose target does not exist.
    The ref iterator lists nothing and prints nothing, so the ref used to
    read as absent and the row published on it disappeared."""
    repo = tmp_path / "main"
    _repo_with_published_row(repo)
    _git(repo, "symbolic-ref", "refs/heads/main", "refs/heads/nope")

    _assert_hook_denies(tmp_path, repo)


def test_hook_fails_closed_on_conflict_markers_in_the_accepted_table(tmp_path):
    """The hook-side twin of S1t. A committed table that still carries merge
    conflict markers has had every row after the marker dropped by the
    reader, silently. It is not a table anyone can evaluate."""
    repo = tmp_path / "main"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    (repo / "COLLAB.md").write_text(
        HEAD + "<<<<<<< HEAD\n" + PUBLISHED + "=======\n>>>>>>> other\n", encoding="utf-8")
    _git(repo, "add", "COLLAB.md")
    _git(repo, "commit", "-qm", "committed with markers")

    _assert_hook_denies(tmp_path, repo)


def test_hook_stays_claim_free_when_main_is_only_a_namespace(tmp_path):
    """The over-tight side of the same mechanism. A repository whose branches
    are `main/fix-x` has no `main`; the name is a directory. Asking the ref
    iterator for `refs/heads/main` lists the longer name, and treating that
    as the ref denied every gated edit in such a repository."""
    repo = tmp_path / "main"
    repo.mkdir()
    _git(repo, "init", "-b", "main/fix-x")
    (repo / "COLLAB.md").write_text(HEAD, encoding="utf-8")
    _git(repo, "add", "COLLAB.md")
    _git(repo, "commit", "-qm", "seed")

    r = _hook_in(repo, tmp_path)
    assert r.returncode == 0, r.stderr
    assert "UNREADABLE" not in r.stderr and "COLLISION" not in r.stderr


def test_hook_is_not_redirected_by_an_inherited_git_dir(tmp_path):
    """Git resolves the repository from GIT_DIR before it looks at the
    directory it was started in. With an inherited GIT_DIR naming an empty
    repository, the reader was "inside a repository" that has no refs and
    reported no claims for a checkout that has one published."""
    repo = tmp_path / "main"
    _repo_with_published_row(repo)
    elsewhere = tmp_path / "elsewhere.git"
    _git(tmp_path, "init", "--bare", str(elsewhere))

    r = _hook_in(repo, tmp_path, {"GIT_DIR": str(elsewhere)})
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr and "other_agent" in r.stderr


def test_hook_does_not_honour_a_replace_ref(tmp_path):
    """The hook-side twin of S1p. A replace ref makes git serve another
    commit in place of the accepted one; a replacement whose table has no row
    left the hook with nothing to collide against."""
    repo = tmp_path / "main"
    tip = _repo_with_published_row(repo)
    _git(repo, "checkout", "-q", "--orphan", "replacement")
    _git(repo, "rm", "-q", "-rf", ".")
    (repo / "COLLAB.md").write_text(HEAD, encoding="utf-8")
    _git(repo, "add", "COLLAB.md")
    _git(repo, "commit", "-qm", "a table without the row")
    replacement = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo,
                                 check=True, capture_output=True, text=True).stdout.strip()
    _git(repo, "checkout", "-q", "main")
    _git(repo, "update-ref", f"refs/replace/{tip}", replacement)
    (repo / "COLLAB.md").write_text(HEAD, encoding="utf-8")

    r = _hook_in(repo, tmp_path)
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr and "other_agent" in r.stderr


def test_hook_fails_closed_when_the_reference_store_cannot_be_read(tmp_path):
    """The hook-side twin of S1x: the packed refs exist and are garbage, so
    git refuses to list the store at all. An error from that listing was once
    close enough to "no such ref" to make every published claim disappear."""
    repo = tmp_path / "main"
    _repo_with_published_row(repo)
    _git(repo, "pack-refs", "--all")
    (repo / ".git" / "packed-refs").write_text(": not a ref\n", encoding="utf-8")

    _assert_hook_denies(tmp_path, repo)


def test_hook_fails_closed_on_a_damaged_reftable_store(tmp_path):
    """The hook-side twin of S1y: on the reftable backend a damaged store
    lists nothing and reports nothing, so the hook saw a repository that has
    no accepted line, and allowed the edit."""
    repo = tmp_path / "main"
    made = subprocess.run(
        ["git", "init", "-b", "main", "--ref-format=reftable", str(repo)],
        capture_output=True, text=True)
    if made.returncode != 0:
        pytest.skip("this Git has no reftable backend")
    (repo / "COLLAB.md").write_text(HEAD + PUBLISHED, encoding="utf-8")
    _git(repo, "add", "COLLAB.md")
    _git(repo, "commit", "-qm", "publish")
    (repo / "COLLAB.md").write_text(HEAD, encoding="utf-8")
    for stored in (repo / ".git" / "reftable").glob("*.ref"):
        stored.write_bytes(b"")

    _assert_hook_denies(tmp_path, repo)


# ----------------- the remaining unreadable states, decided by the real hook.
# The work order makes end-to-end binding for every scenario that changes what
# the hook decides, so each state the writer tests prove at the reader is put
# in front of the hook script itself.

def test_hook_fails_closed_when_a_tracking_ref_points_nowhere(tmp_path):
    """The hook-side twin of S1m: the tracking ref of a real clone is made a
    symbol whose target does not exist. The iterator lists nothing for it,
    so the reader used to move on and find no accepted line in the clone."""
    origin, clone = tmp_path / "origin.git", tmp_path / "clone"
    _git(tmp_path, "init", "--bare", "-b", "main", str(origin))
    seed = tmp_path / "seed"
    _repo_with_published_row(seed)
    _git(seed, "remote", "add", "origin", str(origin))
    _git(seed, "push", "-q", "origin", "main")
    _git(tmp_path, "clone", "-q", str(origin), str(clone))
    (clone / "COLLAB.md").write_text(HEAD, encoding="utf-8")
    _git(clone, "symbolic-ref", "refs/remotes/origin/main", "refs/heads/nope")

    _assert_hook_denies(tmp_path, clone)


def test_hook_stays_claim_free_when_a_namespace_sits_under_the_tracking_name(tmp_path):
    """The hook-side twin of S1k: `refs/remotes/origin/main/fix-x` exists and
    `origin/main` does not. The name is a directory, not an unreadable ref,
    and the hook must not deny every edit in such a repository."""
    repo = tmp_path / "lone"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    (repo / "README.md").write_text("x\n", encoding="utf-8")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-qm", "init")
    _git(repo, "update-ref", "refs/remotes/origin/main/fix-x", "HEAD")

    r = _hook_in(repo, tmp_path)
    assert r.returncode == 0, r.stderr
    assert "UNREADABLE" not in r.stderr and "COLLISION" not in r.stderr


def test_hook_still_sees_the_published_row_beside_a_broken_longer_name(tmp_path):
    """The hook-side twin of S1n: a stray ref `refs/heads/main/fix-x` cannot be
    read, and `main` itself is healthy and carries a published row. A warning
    about the longer name must not condemn the shorter one: the hook must
    still find the row and block on it."""
    repo = tmp_path / "main"
    _repo_with_published_row(repo)
    _git(repo, "pack-refs", "--all")
    stray = repo / ".git" / "refs" / "heads" / "main" / "fix-x"
    stray.parent.mkdir(parents=True)
    stray.write_text("not-a-ref\n", encoding="utf-8")

    r = _hook_in(repo, tmp_path)
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr and "other_agent" in r.stderr


def test_hook_fails_closed_when_the_accepted_table_is_a_directory(tmp_path):
    """The hook-side twin of S1r."""
    repo = tmp_path / "main"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    (repo / "COLLAB.md").mkdir()
    (repo / "COLLAB.md" / "inner.md").write_text(HEAD, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "table is a directory")

    _assert_hook_denies(tmp_path, repo)


def test_hook_fails_closed_when_the_accepted_table_is_a_symlink(tmp_path):
    """The hook-side twin of S1s: the accepted table is a symlink to a file
    that holds a published row. The link is not followed."""
    repo = tmp_path / "main"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    (repo / "docs").mkdir()
    (repo / "docs" / "COLLAB.md").write_text(HEAD + PUBLISHED, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "seed")
    target = subprocess.run(["git", "hash-object", "-w", "--stdin"], cwd=repo,
                            input="docs/COLLAB.md", capture_output=True,
                            text=True, check=True).stdout.strip()
    _git(repo, "update-index", "--add", "--cacheinfo", f"120000,{target},COLLAB.md")
    _git(repo, "commit", "-qm", "table is a symlink")

    _assert_hook_denies(tmp_path, repo)


def test_hook_fails_closed_on_claim_rows_outside_the_recognised_table(tmp_path):
    """The hook-side twin of S1u: one edited header cell, or one stray line
    inside the table after retired rows, and the published row sits outside
    the table the strict reader recognises. It was dropped without a word,
    and the hook called the workspace claim-free."""
    header = "| Chunk/WO | Agent | Claimed | Scope | Branch / PR |\n|---|---|---|---|---|\n"
    retired = "| \u2705 DONE 2026-01-01: TASK-OLD | other_agent | 2026-01-01 | docs/** | main |\n"
    damaged = {
        "edited_header": "| Chunk / WO | Agent | Claimed | Scope | Branch / PR |\n"
                         "|---|---|---|---|---|\n" + PUBLISHED,
        "stray_line_inside": header + retired * 6 + "=======\n" + PUBLISHED,
    }
    for name, table in damaged.items():
        repo = tmp_path / name
        repo.mkdir()
        _git(repo, "init", "-b", "main")
        (repo / "COLLAB.md").write_text(table, encoding="utf-8")
        _git(repo, "add", "COLLAB.md")
        _git(repo, "commit", "-qm", "damaged table")

        _assert_hook_denies(tmp_path, repo)


def test_hook_fails_closed_when_the_workspace_repository_cannot_be_resolved(tmp_path):
    """The hook-side twin of S1v: a linked worktree whose `.git` link points
    nowhere. Git answers "not a git repository", the same as for a plain
    directory, and the hook took that for a workspace without claims."""
    root, other = tmp_path / "main", tmp_path / "other"
    _repo_with_published_row(root)
    _git(root, "worktree", "add", "-b", "feature/other", str(other))
    (other / "COLLAB.md").write_text(HEAD, encoding="utf-8")
    (other / ".git").write_text("gitdir: /nonexistent/gitdir\n", encoding="utf-8")

    _assert_hook_denies(tmp_path, other)


def test_hook_fails_closed_when_the_accepted_ref_points_at_a_non_commit(tmp_path):
    """The hook-side twin of S1w: the accepted ref points at a file. Git's own
    writer refuses to put one there, so the ref file is written by hand."""
    repo = tmp_path / "main"
    _repo_with_published_row(repo)
    blob = subprocess.run(["git", "rev-parse", "main:COLLAB.md"], cwd=repo,
                          check=True, capture_output=True, text=True).stdout.strip()
    (repo / ".git" / "refs" / "heads" / "main").write_text(blob + "\n", encoding="utf-8")

    _assert_hook_denies(tmp_path, repo)
