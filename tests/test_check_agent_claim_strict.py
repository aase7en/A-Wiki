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

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

import pytest

from tests.test_conductor import (_clone_with_a_published_tracking_ref,
                                  _link_put_on_the_way, _older_interpreter)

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


def _hook_env(tmp_path: Path, extra_env: dict | None = None) -> dict:
    """The environment of one run of the hook script: no bypass, the caller
    named `tester`, and a claims store of this test's own."""
    env = dict(os.environ)
    env.pop("HOOK_SKIP", None)
    env.pop("AWIKI_CLAIM_GATE", None)
    env.pop("AWIKI_DURABLE_CLAIMS_FILE", None)
    env["AWIKI_AGENT"] = "tester"
    env["AWIKI_CLAIMS_STORE"] = str(tmp_path / "claims.json")
    env.update(extra_env or {})
    return env


def _hook_run(payload: str, repo: Path, tmp_path: Path,
              process_cwd: str | None = None,
              extra_env: dict | None = None,
              python: str = sys.executable) -> subprocess.CompletedProcess:
    """Run the real hook script once, on one payload as a harness hands it
    over. `python` is the interpreter that starts it when that is not the
    one running the tests."""
    return subprocess.run(
        [python, str(HOOK)], input=payload,
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=_hook_env(tmp_path, extra_env), cwd=process_cwd or str(repo), timeout=30)


def _hook_in(repo: Path, tmp_path: Path, extra_env: dict | None = None,
             file_path: str = "scripts/lib/foo.py",
             payload_cwd: str | None = None,
             process_cwd: str | None = None,
             tool_name: str = "Edit",
             tool_input: dict | None = None) -> subprocess.CompletedProcess:
    """Run the real hook script on one Edit. `payload_cwd` is the directory
    the harness reports for the edit when that is not the repository;
    `process_cwd` is the directory the hook process itself runs in when that
    differs (a harness may start a hook from anywhere). `tool_name` and
    `tool_input` replace the Edit payload when a gated tool names its file
    differently."""
    payload = {"tool_name": tool_name,
               "tool_input": tool_input if tool_input is not None else {"file_path": file_path},
               "cwd": payload_cwd or str(repo)}
    return _hook_run(json.dumps(payload), repo, tmp_path, process_cwd, extra_env)


def _raw_hook(repo: Path, tmp_path: Path, payload: str) -> subprocess.CompletedProcess:
    """Run the real hook script on a payload as given, not one `_hook_in`
    builds: what a harness sends when what it sends is not an envelope."""
    return _hook_run(payload, repo, tmp_path)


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


# ------------------------------------------ review round 6 (#102 A1, 77b49d23d)


def _clone_with_unreadable_ref_directory(path: Path, shape: str) -> Path:
    """A clone whose published row exists only on `origin/main`, in a
    directory that cannot be read (the writer's K1). The clone itself comes
    from the one definition shared with tests/test_conductor.py; the caller
    makes the directory readable again."""
    clone = _clone_with_a_published_tracking_ref(path, shape, row=HEAD + PUBLISHED)
    (clone / ".git" / "refs" / "remotes" / "origin").chmod(0o000)
    return clone


@pytest.mark.parametrize("shape", ["packed", "loose"])
def test_hook_fails_closed_when_the_directory_of_the_accepted_ref_cannot_be_read(
        tmp_path, shape):
    """The hook-side twin of K1. Git skips a loose-ref directory it cannot
    read without a word: it serves an older packed entry under the same
    name, or lists nothing and the ref reads as absent. In both shapes the
    published row vanished from the hook's view and the edit was allowed."""
    clone = _clone_with_unreadable_ref_directory(tmp_path / shape, shape)
    directory = clone / ".git" / "refs" / "remotes" / "origin"
    try:
        _assert_hook_denies(tmp_path / shape, clone)
    finally:
        directory.chmod(0o755)
    # With the directory readable again the row is simply there.
    r = _hook_in(clone, tmp_path / shape)
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr and "other_agent" in r.stderr


def test_hook_stays_claim_free_when_the_accepted_branch_has_another_case(tmp_path):
    """The hook-side twin of K3: on a case-insensitive filesystem a branch
    `Main` was found by path when `refs/heads/main` was asked for, the hook
    was told the ref could not be read, and every edit in the repository
    was denied. Red against the old code only on a case-insensitive
    filesystem; on a case-sensitive one the old code passed here too."""
    repo = tmp_path / "lone"
    repo.mkdir()
    _git(repo, "init", "-b", "Main")
    (repo / "README.md").write_text("x\n", encoding="utf-8")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-qm", "init")

    r = _hook_in(repo, tmp_path)
    assert r.returncode == 0, r.stderr
    assert "UNREADABLE" not in r.stderr and "COLLISION" not in r.stderr


def test_hook_fails_closed_on_a_claims_table_of_another_width(tmp_path):
    """The hook-side twin of K4, on the accepted line and in the checkout. A
    six-column claims table was read positionally, the fourth cell of each
    row became the scope, and the row matched nothing: the edit passed."""
    wide = ("| Chunk/WO | Agent | Claimed | Status | Scope | Branch |\n"
            "|---|---|---|---|---|---|\n"
            "| TASK-58 | other_agent | 2026-09-27 | active | scripts/lib/** | main |\n")
    for name, accepted, checkout in (("accepted", wide, HEAD), ("checkout", HEAD, wide)):
        repo = tmp_path / name
        repo.mkdir()
        _git(repo, "init", "-b", "main")
        (repo / "COLLAB.md").write_text(accepted, encoding="utf-8")
        _git(repo, "add", "COLLAB.md")
        _git(repo, "commit", "-qm", "table")
        (repo / "COLLAB.md").write_text(checkout, encoding="utf-8")

        _assert_hook_denies(tmp_path, repo)


def test_hook_fails_closed_on_a_malformed_row_on_the_accepted_line(tmp_path):
    """The hook-side twin of K5: a wrong-width row committed on the accepted
    line, with a healthy checkout. It is unevaluable authority there too."""
    repo = tmp_path / "main"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    (repo / "COLLAB.md").write_text(
        HEAD + "| TASK-58 | other_agent | 2026-09-27 | scripts/lib/** |\n", encoding="utf-8")
    _git(repo, "add", "COLLAB.md")
    _git(repo, "commit", "-qm", "damaged table")
    (repo / "COLLAB.md").write_text(HEAD, encoding="utf-8")

    _assert_hook_denies(tmp_path, repo)
    # The refusal is the reader's own verdict on that row. With the guard
    # that gives it removed the hook denies as well, through an exception it
    # catches on the way; only this message tells the two apart.
    assert "CLAIM_TABLE_MALFORMED: line 5" in _hook_in(repo, tmp_path).stderr


def test_hook_lets_an_edit_through_when_the_published_row_is_retired(tmp_path):
    """The hook-side twin of K6. The release rule is read through the
    accepted line: a row carrying the exact dated DONE marker does not
    block, and the same marker without its date still does."""
    marker = "\u2705 DONE 2026-01-01: TASK-OLD"
    for name, row, collides in (
            ("dated", f"| {marker} | other_agent | 2026-01-01 | scripts/lib/** | main |\n", False),
            ("undated", "| \u2705 DONE: TASK-OLD | other_agent | 2026-01-01 | scripts/lib/** | main |\n", True)):
        repo = tmp_path / name
        repo.mkdir()
        _git(repo, "init", "-b", "main")
        (repo / "COLLAB.md").write_text(HEAD + row, encoding="utf-8")
        _git(repo, "add", "COLLAB.md")
        _git(repo, "commit", "-qm", "retired row")
        (repo / "COLLAB.md").write_text(HEAD, encoding="utf-8")   # nothing readable locally

        r = _hook_in(repo, tmp_path)
        assert ("DURABLE CLAIM COLLISION" in r.stderr) is collides, r.stderr
        assert "UNREADABLE" not in r.stderr, r.stderr
        assert r.returncode == (2 if collides else 0), r.stderr


def test_hook_does_not_follow_an_inherited_git_work_tree(tmp_path):
    """The hook's own git call inherited the environment. With GIT_WORK_TREE
    set to a plain directory the workspace resolved to that directory, which
    has no claims, and the edit was allowed."""
    repo = tmp_path / "main"
    _repo_with_published_row(repo)
    plain = tmp_path / "plain"
    plain.mkdir()

    r = _hook_in(repo, tmp_path, {"GIT_WORK_TREE": str(plain)})
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr and "other_agent" in r.stderr


def test_hook_leaves_a_repository_with_no_commit_claim_free(tmp_path):
    """The hook-side twin of K10: a repository that lists no ref and holds no
    commit is new, not damaged."""
    repo = tmp_path / "fresh"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    (repo / "COLLAB.md").write_text(HEAD, encoding="utf-8")

    r = _hook_in(repo, tmp_path)
    assert r.returncode == 0, r.stderr
    assert "UNREADABLE" not in r.stderr and "COLLISION" not in r.stderr


def test_hook_names_the_cause_when_the_claims_cannot_be_read(tmp_path):
    """The refusal says what could not be evaluated. It used to report a
    claims file that may not exist, drop the reader's reason, and point at
    an environment override."""
    repo = tmp_path / "main"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    (repo / "COLLAB.md").write_text(
        HEAD + "<<<<<<< HEAD\n" + PUBLISHED + ">>>>>>> other\n", encoding="utf-8")
    _git(repo, "add", "COLLAB.md")
    _git(repo, "commit", "-qm", "conflicted table")

    r = _hook_in(repo, tmp_path)
    assert r.returncode == 2, r.stderr
    assert "UNREADABLE" in r.stderr and "merge-conflict marker" in r.stderr
    assert "AWIKI_DURABLE_CLAIMS_FILE" not in r.stderr


def test_hook_fails_closed_when_the_accepted_table_is_not_utf8(tmp_path):
    """The hook-side twin of K8: the accepted table is not text that can be
    decoded, so it cannot be evaluated."""
    repo = tmp_path / "main"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    blob = subprocess.run(
        ["git", "hash-object", "-w", "--stdin"], cwd=repo, check=True, capture_output=True,
        input=bytes(HEAD, "utf-8") + b"| TASK-58 | o | 2026-09-27 | scripts/\xff** | main |\n"
    ).stdout.decode().strip()
    _git(repo, "update-index", "--add", "--cacheinfo", f"100644,{blob},COLLAB.md")
    _git(repo, "commit", "-qm", "not utf-8")
    (repo / "COLLAB.md").write_text(HEAD, encoding="utf-8")

    _assert_hook_denies(tmp_path, repo)


@pytest.mark.parametrize("variable", ["GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY"])
def test_hook_ignores_inherited_git_variables_that_move_the_read(tmp_path, variable):
    """The hook-side twin of K9: the hook process inherits a variable that
    names another reference store or another object store."""
    repo = tmp_path / "main"
    _repo_with_published_row(repo)
    elsewhere = tmp_path / "elsewhere.git"
    _git(tmp_path, "init", "--bare", str(elsewhere))

    r = _hook_in(repo, tmp_path, {
        variable: str(elsewhere if variable == "GIT_COMMON_DIR" else tmp_path / "objects")})
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr and "other_agent" in r.stderr


# ------------------------------------------ review round 7 (#102 A1, 1862cb247)


@pytest.mark.parametrize("date_cell", ["today", "n/a"])
def test_hook_fails_closed_on_a_hidden_row_with_an_unrecognised_date(tmp_path, date_cell):
    """The hook-side twin of K11. A published row whose third cell is not an
    ISO date, and that a stray line has left outside the claims table, was
    not recognised as a claim row: the table read as healthy and empty, and
    an edit inside the published scope was allowed."""
    repo = tmp_path / "main"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    (repo / "COLLAB.md").write_text(
        HEAD + "a note typed inside the table\n"
        + f"| TASK-58 | other_agent | {date_cell} | scripts/lib/** | main |\n",
        encoding="utf-8")
    _git(repo, "add", "COLLAB.md")
    _git(repo, "commit", "-qm", "damaged table")
    (repo / "COLLAB.md").write_text(HEAD, encoding="utf-8")   # nothing readable locally

    _assert_hook_denies(tmp_path, repo)
    assert "claim-shaped row" in _hook_in(repo, tmp_path).stderr


@pytest.mark.parametrize("target", ["../../heads/main", ""])
def test_hook_fails_closed_when_a_symbolic_link_sits_at_the_accepted_ref_path(
        tmp_path, target):
    """The hook-side twin of K12. The tracking ref's own path is a symbolic
    link, put there by hand. Git follows it to another ref and serves an
    older commit without the published row, or, for a link to an empty
    directory, lists nothing for the ref. The edit inside the published scope
    was allowed in both shapes."""
    clone = _clone_with_a_published_tracking_ref(
        tmp_path / "clone", "packed", row=HEAD + PUBLISHED)
    loose = clone / ".git" / "refs" / "remotes" / "origin" / "main"
    assert loose.is_file()
    loose.unlink()
    if target:
        loose.symlink_to(target)               # the clone's own `main`: the seed commit
    else:
        empty = tmp_path / "empty"
        empty.mkdir()
        loose.symlink_to(empty, target_is_directory=True)

    _assert_hook_denies(tmp_path, clone)


@pytest.mark.parametrize("between", ["a note typed inside the table\n", "<<<<<<< HEAD\n"])
def test_hook_fails_closed_when_the_checkout_table_hides_a_row(tmp_path, between):
    """The checkout's own table is read by the same content rule as the
    accepted line. A row that a stray line or a conflict marker had left
    outside the table was invisible: the hook saw the rows before the damage
    and allowed an edit inside the hidden row's scope. The accepted line is
    healthy here; the damage is in the checkout."""
    repo = tmp_path / "main"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    (repo / "COLLAB.md").write_text(HEAD, encoding="utf-8")
    _git(repo, "add", "COLLAB.md")
    _git(repo, "commit", "-qm", "empty table")
    (repo / "COLLAB.md").write_text(HEAD + between + PUBLISHED, encoding="utf-8")

    _assert_hook_denies(tmp_path, repo)
    assert "the checkout's claims table" in _hook_in(repo, tmp_path).stderr


@pytest.mark.parametrize("scope, path", [
    ("Scripts/**", "scripts/lib/foo.py"),      # the scope was published in another case
    ("scripts/**", "Scripts/lib/foo.py"),      # the edit is spelled in another case
])
def test_hook_covers_a_path_as_the_writer_does_whatever_the_case(tmp_path, scope, path):
    """The writer compares a scope with a path in lower case on both sides,
    so it refuses a claim under `scripts/lib/**` on a path spelled
    `Scripts/lib/y.py`, and the other way round. The hook compared them as
    spelled and allowed the edit the writer would have refused to grant."""
    repo = tmp_path / "main"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    (repo / "COLLAB.md").write_text(
        HEAD + f"| TASK-58 | other_agent | 2026-09-27 | {scope} | main |\n", encoding="utf-8")
    _git(repo, "add", "COLLAB.md")
    _git(repo, "commit", "-qm", "publish")
    (repo / "COLLAB.md").write_text(HEAD, encoding="utf-8")

    r = _hook_in(repo, tmp_path, file_path=path)
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr and "other_agent" in r.stderr


def test_hook_checks_the_path_an_edit_lands_on_however_it_is_spelled(tmp_path):
    """A relative path with `..` in it, and an absolute path given while the
    harness reports a directory outside the repository, were matched as
    spelled against the published scopes and matched nothing. The edit lands
    on one path whatever its spelling: the hook resolves it first, against
    the workspace the harness reports and not against the directory the hook
    process happens to run in, and takes the workspace from the file when
    the reported directory is not in it."""
    repo = tmp_path / "main"
    _repo_with_published_row(repo)
    target = repo / "scripts" / "lib" / "foo.py"
    target.parent.mkdir(parents=True)
    target.write_text("x\n", encoding="utf-8")
    outside = tmp_path / "outside"
    outside.mkdir()

    r = _hook_in(repo, tmp_path, file_path="docs/../scripts/lib/foo.py",
                 process_cwd=str(outside))
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr, r.stderr
    r = _hook_in(repo, tmp_path, file_path=str(target), payload_cwd=str(outside))
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr, r.stderr


def test_hook_reads_the_claims_once_per_edit(tmp_path, monkeypatch):
    """An edit on a shared surface with no claim of the caller's own read the
    claims twice: once for another owner's claim and once for the caller's
    own. One read is eight git processes in this fixture, so such an edit
    started seventeen and an ordinary edit nine. The claims are read once
    per edit now, whatever the surface, and the process counts of the two
    edits are equal."""
    import importlib.util as ilu
    import io
    spec = ilu.spec_from_file_location("claim_hook_reads_once", HOOK)
    mod = ilu.module_from_spec(spec)
    spec.loader.exec_module(mod)
    repo = tmp_path / "main"
    _repo_with_published_row(repo)
    started: list[str] = []
    reads: list[int] = []
    real_run = subprocess.run
    real_read = mod._durable_claims

    def counting_run(*args, **kwargs):
        if args and args[0] and args[0][0] == "git":
            started.append(args[0][1])
        return real_run(*args, **kwargs)

    def counting_read(*args, **kwargs):
        reads.append(1)
        return real_read(*args, **kwargs)

    for name in ("HOOK_SKIP", "AWIKI_CLAIM_GATE", "AWIKI_DURABLE_CLAIMS_FILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AWIKI_AGENT", "tester")
    monkeypatch.setenv("AWIKI_CLAIMS_STORE", str(tmp_path / "claims.json"))
    monkeypatch.setattr(subprocess, "run", counting_run)
    monkeypatch.setattr(mod, "_durable_claims", counting_read)

    def edit(path: str) -> int:
        started.clear()
        reads.clear()
        payload = {"tool_name": "Edit", "tool_input": {"file_path": path}, "cwd": str(repo)}
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
        return mod.main()

    assert edit("README.md") == 0                       # an ordinary file
    assert len(reads) == 1
    ordinary = len(started)
    assert ordinary > 0
    assert edit("skills/new/SKILL.md") == 0        # a shared surface, no claim of its own
    assert len(reads) == 1
    assert len(started) == ordinary


# ------------------------------------------ review round 8 (#102 A1, 18ad7b008)


def test_hook_checks_a_relative_path_that_leaves_the_reported_workspace(tmp_path):
    """A relative path is measured from the working directory the harness
    reports, and with `..` it can leave it. `../sibling/scripts/lib/foo.py`,
    reported from one worktree, is an edit in a sibling worktree of the same
    repository. That path was matched as spelled against every scope, matched
    nothing, and the edit went through with neither a check nor a notice,
    while the same file as an absolute path was refused. An edit is governed
    by the checkout it lands in, and the path is measured once, whatever way
    it takes out of the workspace: `..`, or a symbolic link inside the first
    worktree that points at the sibling."""
    repo = tmp_path / "main"
    _repo_with_published_row(repo)
    sibling = tmp_path / "sibling"
    _git(repo, "worktree", "add", "-b", "feature/other", str(sibling))
    (sibling / "COLLAB.md").write_text(HEAD, encoding="utf-8")
    plain = tmp_path / "plain"
    plain.mkdir()
    inside = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=plain,
                            capture_output=True, text=True)
    if inside.returncode == 0:
        pytest.skip("the temporary directory lies inside a repository")

    r = _hook_in(repo, tmp_path, file_path="../sibling/scripts/lib/foo.py")
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr, r.stderr
    (repo / "alias").symlink_to(sibling, target_is_directory=True)
    r = _hook_in(repo, tmp_path, file_path="alias/scripts/lib/foo.py")
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr, r.stderr
    # A path that leaves the workspace for a directory that is in no
    # repository is claim-free, as it was.
    r = _hook_in(repo, tmp_path, file_path="../plain/README.md")
    assert r.returncode == 0, r.stderr
    assert "COLLISION" not in r.stderr and "UNREADABLE" not in r.stderr, r.stderr


def _template_with_a_claim() -> str:
    """The claims table of the tracked template, with one claim in the place
    of its placeholder row. The template is read from the repository, so the
    test holds the table a repository adopted from it really has; the
    assertions say what the test expects the template to install."""
    template = (REPO_ROOT / "templates" / "work-orders" / "COLLAB.md").read_text(encoding="utf-8")
    lines = template.splitlines(keepends=True)
    header = next(i for i, line in enumerate(lines) if line.startswith("| Chunk/WO |"))
    assert lines[header + 1].startswith("|---") and lines[header + 2].startswith("| _")
    lines[header + 2] = "| TASK-58 | other_agent | 2026-09-27 | scripts/lib/** |\n"
    return "".join(lines)


def test_hook_evaluates_the_claims_table_the_tracked_template_installs(tmp_path):
    """`templates/work-orders/COLLAB.md` installs a claims table of four
    columns. Its header was refused as a table of another width, so in a
    repository adopted from the template the hook could read no claim at
    all and denied every edit as unreadable, inside a claimed scope and
    outside it alike. The table is evaluated like any other."""
    repo = tmp_path / "main"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    (repo / "COLLAB.md").write_text(_template_with_a_claim(), encoding="utf-8")
    _git(repo, "add", "COLLAB.md")
    _git(repo, "commit", "-qm", "adopted from the template")

    r = _hook_in(repo, tmp_path, file_path="docs/README.md")
    assert r.returncode == 0, r.stderr
    assert "UNREADABLE" not in r.stderr and "COLLISION" not in r.stderr, r.stderr
    r = _hook_in(repo, tmp_path, file_path="scripts/lib/foo.py")
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr and "other_agent" in r.stderr, r.stderr


@pytest.mark.parametrize("place", ["refs/remotes/origin", "refs/remotes", "packed-refs"])
def test_hook_fails_closed_when_a_symbolic_link_sits_on_the_way_to_the_accepted_ref(
        tmp_path, place):
    """The hook-side twin of K18. Git creates no symbolic link under
    `.git/refs`, nor at the `packed-refs` file. A link at a directory on the
    way to the tracking ref, or at the packed-refs file, was followed, and it
    decided what the listing showed: the older packed commit was served,
    which has no published row. An edit inside the published scope was
    allowed."""
    clone = _clone_with_a_published_tracking_ref(
        tmp_path / "clone", "packed", row=HEAD + PUBLISHED)
    _link_put_on_the_way(clone, place, tmp_path / "away")

    r = _hook_in(clone, tmp_path)
    assert r.returncode == 2, r.stderr
    assert "UNREADABLE" in r.stderr and "symbolic link" in r.stderr, r.stderr
    assert "COLLISION" not in r.stderr, r.stderr


def test_hook_covers_a_path_whose_workspace_directory_is_typed_in_another_case(tmp_path):
    """`Path.resolve()` keeps the case a path is typed in, while git reports
    the workspace with the case the disk spells it in. On a filesystem that
    does not distinguish case, a path whose workspace directory is typed in
    another case was not recognised as inside the workspace: it was matched
    as spelled against the published scopes, matched nothing, and the edit
    inside the published scope went through."""
    repo = tmp_path / "main"
    _repo_with_published_row(repo)
    probe = repo / "CaseProbe"
    probe.mkdir()
    try:
        same = os.path.samefile(probe, repo / "CASEPROBE")
    except OSError:
        same = False
    probe.rmdir()
    if not same:
        pytest.skip("the filesystem here distinguishes case in file names")

    typed = str(repo.with_name(repo.name.upper())) + "/scripts/lib/foo.py"
    assert typed != str(repo / "scripts/lib/foo.py")

    r = _hook_in(repo, tmp_path, file_path=typed)
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr and "other_agent" in r.stderr, r.stderr


def test_hook_asks_the_filesystem_whether_a_path_is_inside_the_workspace(tmp_path, monkeypatch):
    """The check above, on any filesystem. The filesystem is asked whether
    the directory a path starts in is the workspace, and the answer decides:
    the path is then taken as inside it, or left as it was spelled."""
    import importlib.util as ilu
    spec = ilu.spec_from_file_location("claim_hook_another_case", HOOK)
    mod = ilu.module_from_spec(spec)
    spec.loader.exec_module(mod)
    typed = Path("/repos/MAIN/scripts/lib/foo.py")
    root = Path("/repos/main")

    monkeypatch.setattr(mod.os.path, "samefile", lambda a, b: True)
    assert mod._relative_in_another_case(typed, root) == "scripts/lib/foo.py"
    monkeypatch.setattr(mod.os.path, "samefile", lambda a, b: False)
    assert mod._relative_in_another_case(typed, root) is None

    def no_answer(a, b):
        raise FileNotFoundError(a)               # a filesystem that distinguishes case
    monkeypatch.setattr(mod.os.path, "samefile", no_answer)
    assert mod._relative_in_another_case(typed, root) is None


def test_hook_measures_a_relative_path_from_a_directory_that_is_no_repository(tmp_path):
    """The harness reports a working directory that is not a repository: the
    parent directory of a checkout, from which an edit names the file as
    `main/scripts/lib/foo.py`. The path was measured from that directory as
    if it were the workspace, matched no scope, and the edit inside the
    published scope went through. The checkout the file lands in holds the
    claims. A path that lands in no repository at all stays claim-free."""
    repo = tmp_path / "main"
    _repo_with_published_row(repo)
    (repo / "scripts" / "lib").mkdir(parents=True)
    reported = tmp_path
    inside = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=reported,
                            capture_output=True, text=True)
    if inside.returncode == 0:
        pytest.skip("the temporary directory lies inside a repository")

    r = _hook_in(repo, tmp_path, file_path="main/scripts/lib/foo.py",
                 payload_cwd=str(reported), process_cwd=str(repo))
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr, r.stderr
    r = _hook_in(repo, tmp_path, file_path="elsewhere/README.md",
                 payload_cwd=str(reported), process_cwd=str(repo))
    assert r.returncode == 0, r.stderr
    assert "COLLISION" not in r.stderr and "UNREADABLE" not in r.stderr, r.stderr


@pytest.mark.parametrize("scope", [
    "scripts/../scripts/lib/**", "", "/abs/**", "scripts/lib/**:x",
    "`scripts/lib/**`",    # written as Markdown
    "link/**",             # through a symbolic link in the repository
    "_scripts/**_",        # wrapped in the underscores of Markdown emphasis
])
def test_hook_denies_beside_a_live_claim_whose_scope_cannot_be_checked(tmp_path, scope):
    """The hook and the writer disagreed on a live claim whose scope is
    empty, absolute, or not a path the rule can compare. The writer refuses
    to publish beside it, because the two cannot be proven apart. The hook
    compared what it could, covered nothing, and allowed any edit, on a path
    the claim may own. It denies the edit and names the cause.

    A scope cannot be compared when it is written as Markdown, in backticks
    (it matches no file, and a claim on the files it meant was granted
    beside it), and when its path passes through a symbolic link of the
    repository (the hook compares an edit's path as the filesystem resolves
    it, so the claim protected nothing, not even under its own spelling)."""
    repo = tmp_path / "main"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    (repo / "COLLAB.md").write_text(
        HEAD + f"| TASK-58 | other_agent | 2026-09-27 | {scope} | main |\n", encoding="utf-8")
    _git(repo, "add", "COLLAB.md")
    _git(repo, "commit", "-qm", "publish")
    if scope == "link/**":
        (repo / "link").symlink_to("scripts/lib")

    r = _hook_in(repo, tmp_path, file_path="docs/README.md")
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr, r.stderr
    assert "cannot be proven outside this claim" in r.stderr, r.stderr
    if scope == "link/**":
        assert "symbolic link" in r.stderr, r.stderr
        # The files under the link's own spelling are inside the claim too.
        through = _hook_in(repo, tmp_path, file_path="link/foo.py")
        assert through.returncode == 2, through.stderr
    elif "`" in scope or scope.startswith("_"):
        assert "not Markdown" in r.stderr, r.stderr
        # The files the scope meant: denied, since the claim cannot be read.
        meant = _hook_in(repo, tmp_path, file_path="scripts/lib/foo.py")
        assert meant.returncode == 2, meant.stderr

    from conductor.bridge import ClaimConflict, add_claim
    with pytest.raises(ClaimConflict, match="cannot prove disjoint"):
        add_claim(repo_root=repo, topic="TASK-59", agent="tester", scope="docs/**",
                  branch="main", claims_store=tmp_path / "claims.json")


@pytest.mark.parametrize("row", [
    "| TASK-58 | other_agent | 2026-09-27 | scripts/lib/** |",                # four cells
    "| TASK-58 | other_agent | 2026-09-27 | scripts/lib/** | main | x |",    # six cells
])
def test_hook_fails_closed_on_a_hidden_row_of_another_width(tmp_path, row):
    """The hook-side twin of K19. A stray line inside the claims table ends
    it, and the rows after it are not read. The content check found such a
    row by its shape, five cells with an owner and a scope: one of four
    cells, the shape the tracked template has, or of six, was not reported,
    and an edit inside its scope was allowed. The table that resumes on the
    next line is reported, on the accepted line and in the checkout."""
    for where in ("accepted", "checkout"):
        repo = tmp_path / where
        repo.mkdir()
        _git(repo, "init", "-b", "main")
        if where == "checkout":
            (repo / "COLLAB.md").write_text(HEAD, encoding="utf-8")
            _git(repo, "add", "COLLAB.md")
            _git(repo, "commit", "-qm", "empty table")
        (repo / "COLLAB.md").write_text(
            HEAD + "a note typed inside the table\n" + row + "\n", encoding="utf-8")
        if where == "accepted":
            _git(repo, "add", "COLLAB.md")
            _git(repo, "commit", "-qm", "damaged table")
            (repo / "COLLAB.md").write_text(HEAD, encoding="utf-8")

        r = _hook_in(repo, tmp_path)
        assert r.returncode == 2, f"{where}: {r.stderr}"
        assert "UNREADABLE" in r.stderr and "resumes at line 6" in r.stderr, r.stderr
        assert "COLLISION" not in r.stderr, r.stderr


def test_hook_fails_closed_when_the_claims_header_was_edited(tmp_path):
    """The hook-side twin of K20. The claims table is found by the exact
    spelling of its first cell. With a space typed into it, the rows under
    it are outside the recognised table; with four cells, under the
    template's header, they have no shape the content check knows, and the
    table read as having no claim. An edit inside the published scope was
    allowed."""
    edited = ("| Chunk / WO | Agent | Claimed | Scope (files) |\n|---|---|---|---|\n"
              "| TASK-58 | other_agent | 2026-09-27 | scripts/lib/** |\n")
    repo = tmp_path / "main"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    (repo / "COLLAB.md").write_text(edited, encoding="utf-8")
    _git(repo, "add", "COLLAB.md")
    _git(repo, "commit", "-qm", "edited header")
    (repo / "COLLAB.md").write_text(HEAD, encoding="utf-8")

    _assert_hook_denies(tmp_path, repo)
    assert "not spelled `Chunk/WO`" in _hook_in(repo, tmp_path).stderr


def test_hook_checks_a_notebook_edit_by_the_file_it_names(tmp_path):
    """`NotebookEdit` is a gated tool. Its payload names the file it edits
    `notebook_path`, not `file_path`, so the hook found no path and returned
    0: an edit inside a published scope was allowed."""
    repo = tmp_path / "main"
    _repo_with_published_row(repo)

    r = _hook_in(repo, tmp_path, tool_name="NotebookEdit",
                 tool_input={"notebook_path": "scripts/lib/foo.ipynb"})
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr and "other_agent" in r.stderr, r.stderr
    r = _hook_in(repo, tmp_path, tool_name="NotebookEdit",
                 tool_input={"notebook_path": "docs/notes.ipynb"})
    assert r.returncode == 0, r.stderr
    assert "COLLISION" not in r.stderr and "UNREADABLE" not in r.stderr, r.stderr


# ------------------------------------------------ review round 10, author-side, at e6cb9f417


def test_hook_counts_a_relative_path_from_the_working_directory_the_payload_reports(tmp_path):
    """A relative path is counted from the working directory the payload
    reports: that is what a harness means by it, and Cline sends its
    workspace root with paths relative to it. The hook counted the path from
    the top level of that directory's repository instead. With `..` in it,
    the path landed outside the repository for the hook and inside a
    published scope for the tool, and the edit went through."""
    inside = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=tmp_path,
                            capture_output=True, text=True)
    if inside.returncode == 0:
        pytest.skip("the temporary directory lies inside a repository")
    repo = tmp_path / "main"
    _repo_with_published_row(repo)
    (repo / "work").mkdir()

    r = _hook_in(repo, tmp_path, file_path="../scripts/lib/foo.py",
                 payload_cwd=str(repo / "work"))
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr and "other_agent" in r.stderr, r.stderr
    # From inside the published scope, a path without `..`. The directory
    # exists: a reported directory that is no directory yet is a workspace
    # of its own for the hook, and the path is counted from it either way.
    # Counted from the top level of the repository this would be
    # `lib/foo.py`, outside the scope, and allowed.
    (repo / "scripts" / "lib").mkdir(parents=True)
    r = _hook_in(repo, tmp_path, file_path="lib/foo.py", payload_cwd=str(repo / "scripts"))
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr and "other_agent" in r.stderr, r.stderr
    # From the top level the first spelling leaves the repository, for a
    # place no claim holds.
    r = _hook_in(repo, tmp_path, file_path="../scripts/lib/foo.py")
    assert r.returncode == 0, r.stderr
    assert "COLLISION" not in r.stderr, r.stderr


@pytest.mark.parametrize("composed, decomposed", [
    ("caf\u00e9", "cafe\u0301"),
    ("\uac00", "\u1100\u1161"),     # a Hangul syllable, one character or two
])
def test_hook_covers_a_path_typed_in_another_unicode_form(tmp_path, composed, decomposed):
    """A name can be typed composed or decomposed, and both name one file
    on macOS. The hook compared a path with a scope as typed, so a path in
    the other form matched no scope, and an edit inside the published scope
    went through. The forms are unified before the comparison, by the
    writer's own rule, so the two agree whichever form a row was typed in."""
    assert composed != decomposed
    assert unicodedata.normalize("NFC", composed) == unicodedata.normalize("NFC", decomposed)
    for scope_form, path_form in ((composed, decomposed), (decomposed, composed)):
        repo = tmp_path / ("main" if scope_form == composed else "other")
        repo.mkdir()
        _git(repo, "init", "-b", "main")
        (repo / "COLLAB.md").write_text(
            HEAD + f"| TASK-58 | other_agent | 2026-09-27 | docs/{scope_form}/** | main |\n",
            encoding="utf-8")
        _git(repo, "add", "COLLAB.md")
        _git(repo, "commit", "-qm", "publish")

        r = _hook_in(repo, tmp_path, file_path=f"docs/{path_form}/x.md")
        assert r.returncode == 2, (scope_form, r.stderr)
        assert "DURABLE CLAIM COLLISION" in r.stderr, r.stderr
        r = _hook_in(repo, tmp_path, file_path=f"docs/{scope_form}/x.md")
        assert r.returncode == 2, (scope_form, r.stderr)


def test_hook_denies_an_edit_whose_path_it_cannot_evaluate(tmp_path):
    """A path the hook cannot evaluate is denied, with the reason. A NUL
    byte in it raised out of the hook: exit 1, which is neither the code
    that allows an edit nor the code that denies one."""
    repo = tmp_path / "main"
    _repo_with_published_row(repo)

    r = _hook_in(repo, tmp_path, file_path="docs/a\x00b.md")
    assert r.returncode == 2, (r.returncode, r.stderr)
    assert "EDIT_PATH_UNREADABLE" in r.stderr, r.stderr
    assert "Traceback" not in r.stderr, r.stderr


def test_hook_governs_a_nested_repository_by_the_worktree_reported(tmp_path):
    """A nested Git repository inside the worktree the payload reports is no
    boundary of its own for an edit reported from that worktree: the file is
    governed by the worktree's claims. Taken as a boundary, the edit would
    have been evaluated against the nested repository's table, which holds
    no claim, and allowed inside a published scope. The nested repository
    is a boundary when it is the working directory the payload reports:
    then its own table, which holds no claim here, is what governs."""
    repo = tmp_path / "main"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    (repo / "COLLAB.md").write_text(
        HEAD + "| TASK-58 | other_agent | 2026-09-27 | vendor/** | main |\n", encoding="utf-8")
    _git(repo, "add", "COLLAB.md")
    _git(repo, "commit", "-qm", "publish")
    (repo / "COLLAB.md").write_text(HEAD, encoding="utf-8")
    nested = repo / "vendor" / "tool"
    nested.mkdir(parents=True)
    _git(nested, "init", "-b", "main")

    r = _hook_in(repo, tmp_path, file_path="vendor/tool/x.py")
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr and "other_agent" in r.stderr, r.stderr
    r = _hook_in(repo, tmp_path, file_path="docs/README.md")
    assert r.returncode == 0, r.stderr
    assert "COLLISION" not in r.stderr, r.stderr
    r = _hook_in(nested, tmp_path, file_path="x.py", payload_cwd=str(nested))
    assert r.returncode == 0, r.stderr
    assert "COLLISION" not in r.stderr, r.stderr


# ------------------------------------------- review round 11 (#102 A1, 5f726acdc)

_REFUSED_NAMES = [
    "scripts/lib/new:file.py",
    "scripts/lib/new'file.py",
    'scripts/lib/new"file.py',
    "scripts/lib/new`file.py",
    "scripts/lib/sub./x.py",
    "scripts/lib/sub /x.py",
]


@pytest.mark.parametrize("name", _REFUSED_NAMES)
def test_hook_covers_a_file_whose_name_the_scope_rule_refuses(tmp_path, name):
    """The scope rule refuses a name with a colon, a control character, or
    a part that ends with a dot or a space, and the writer refuses such a
    scope. Such a name can be created on macOS. The hook read the refusal
    as "no scope covers this path", and the edit was allowed inside a
    published claim: a file was written into the claimed directory
    (security, P2, a regression of this PR; the hook used to deny by the
    spelling of the directory). The rule refuses the name, not the place.
    The path is matched as the literal name against each scope, in the
    writer's one case and Unicode form. A name with a quote in it is
    compared as written."""
    repo = tmp_path / "main"
    _repo_with_published_row(repo)

    r = _hook_in(repo, tmp_path, file_path=name)
    assert r.returncode == 2, (name, r.stderr)
    assert "DURABLE CLAIM COLLISION" in r.stderr, r.stderr
    # A file of the same name outside every claim is allowed.
    r = _hook_in(repo, tmp_path, file_path="docs/" + name.split("/", 2)[2])
    assert r.returncode == 0, (name, r.stderr)
    assert "COLLISION" not in r.stderr, r.stderr


def test_hook_denies_the_path_a_lexically_resolving_harness_writes(tmp_path):
    """The hook evaluates a path as the filesystem resolves it, symbolic
    links included. A harness that removes `..` lexically writes another
    file: behind a link to a directory outside the repository,
    `link/../scripts/lib/foo.py` is a path outside the repository for the
    hook, and `scripts/lib/foo.py` for that harness (security, P2; already
    so before this PR). Both paths are answered for."""
    inside = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=tmp_path,
                            capture_output=True, text=True)
    if inside.returncode == 0:
        pytest.skip("the temporary directory lies inside a repository")
    repo = tmp_path / "main"
    _repo_with_published_row(repo)
    outside = tmp_path / "outside"
    outside.mkdir()
    (repo / "link").symlink_to(outside, target_is_directory=True)

    r = _hook_in(repo, tmp_path, file_path="link/../scripts/lib/foo.py")
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr, r.stderr
    # Behind the same link, a place no claim holds.
    r = _hook_in(repo, tmp_path, file_path="link/../docs/x.md")
    assert r.returncode == 0, r.stderr
    assert "COLLISION" not in r.stderr, r.stderr

    # A third reading: a harness that resolves the reported directory first
    # and then removes the dots. Reported in a link into the claimed
    # directory, with a link inside the path that the dots cross, it writes
    # `scripts/lib/foo.py`. The kernel writes `foo.py`, and so does a
    # harness that removes the dots before resolving anything (round 19:
    # that second reading answers for the first two spellings on its own,
    # and this one is the proof of the statement that answers for the
    # third).
    (repo / "scripts" / "lib" / "deep").mkdir(parents=True)
    (repo / "other").mkdir()
    (repo / "scripts" / "lib" / "m").symlink_to(repo / "other", target_is_directory=True)
    (repo / "lk").symlink_to(repo / "scripts" / "lib" / "deep", target_is_directory=True)
    r = _hook_in(repo, tmp_path, payload_cwd=str(repo / "lk"), file_path="../m/../foo.py")
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr, r.stderr


@pytest.mark.parametrize("spelled, other", [
    ("Stra\u00dfe", "STRASSE"),
    ("\u017ftra\u00dfe", "strasse"),
    ("\ufb01le", "FILE"),
])
def test_hook_covers_a_path_in_the_case_the_filesystem_takes_it(tmp_path, spelled, other):
    """The filesystem of macOS does not distinguish `STRASSE` from
    `Straße`. The rule compared the two sides in lower case, which keeps
    them apart, so a path in the other spelling matched no scope and the
    edit landed in the claimed directory (security, P3). The case of the
    filesystem is taken now, by the writer's rule."""
    for scope_form, path_form in ((spelled, other), (other, spelled)):
        repo = tmp_path / ("main" if scope_form == spelled else "other")
        repo.mkdir()
        _git(repo, "init", "-b", "main")
        (repo / "COLLAB.md").write_text(
            HEAD + f"| TASK-58 | other_agent | 2026-09-27 | docs/{scope_form}/** | main |\n",
            encoding="utf-8")
        _git(repo, "add", "COLLAB.md")
        _git(repo, "commit", "-qm", "publish")

        r = _hook_in(repo, tmp_path, file_path=f"docs/{path_form}/x.md")
        assert r.returncode == 2, (scope_form, r.stderr)
        assert "DURABLE CLAIM COLLISION" in r.stderr, r.stderr


@pytest.mark.parametrize("envelope", [
    [], 7, "an edit",
    {"tool_name": ["Edit"], "tool_input": {"file_path": "scripts/lib/foo.py"}},
    {"tool_name": "Edit", "tool_input": ["scripts/lib/foo.py"]},
    {"tool_name": "Edit", "tool_input": "scripts/lib/foo.py"},
    {"tool_name": "Edit", "tool_input": {"file_path": ["scripts/lib/foo.py"]}},
])
def test_hook_answers_a_payload_it_cannot_read_without_a_traceback(tmp_path, envelope):
    """A payload names no edit this hook can read when it is not an object,
    or when `tool_name` or `tool_input` is not what a harness sends. The
    hook raised out of itself on each of them: exit 1 and a traceback,
    which is neither the code that allows an edit nor the code that denies
    one, while a payload that is not JSON answered 0. Both answer 0 now,
    and the hook says that it read no edit. No well-formed payload lets an
    edit through by this: a harness builds the envelope."""
    repo = tmp_path / "main"
    _repo_with_published_row(repo)

    r = _raw_hook(repo, tmp_path, json.dumps(envelope))
    assert r.returncode == 0, (envelope, r.stderr)
    assert "Traceback" not in r.stderr, (envelope, r.stderr)
    if isinstance(envelope, dict):
        assert "names no edit" in r.stderr, (envelope, r.stderr)


# ------------------------------ round 13: a root spelled another way, and ~


def _hook_module():
    """The hook's own functions, imported for the question a subprocess
    cannot be aimed at (the workspace spelled another way)."""
    spec = importlib.util.spec_from_file_location("check_agent_claim_r13", HOOK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_lexical_path_is_measured_however_the_workspace_is_spelled(tmp_path):
    """`_spelled_relative_path` compared the workspace as spelled with
    `relative_to`: a root named `/private/var/...` while the payload names
    it `/var/...` (one directory on macOS) made it drop the lexical path,
    and the file a harness that removes `..` lexically writes was answered
    for by its resolved path only. The filesystem is asked about the prefix
    now, as `_relative_in_another_case` asks it."""
    module = _hook_module()
    var_root = Path(tempfile.mkdtemp(prefix="r13-root-"))
    try:
        real_root = Path(os.path.realpath(str(var_root)))
        if str(real_root) == str(var_root):
            pytest.skip("the temporary directory has one spelling here")
        landing = str(var_root / "scripts" / "lib" / "foo.py")
        assert module._spelled_relative_path(landing, var_root) == "scripts/lib/foo.py"
        assert module._spelled_relative_path(landing, real_root) == "scripts/lib/foo.py"
    finally:
        shutil.rmtree(var_root, ignore_errors=True)


def test_a_root_level_name_that_begins_with_a_tilde_is_inside_a_claim_on_everything(tmp_path):
    """The writer refuses a scope item that starts with `~` (it is an
    absolute home path, not a name). A file of the repository may start
    with it: `~x` at the root is inside a claim of `**`, and before the
    literal match the hook read the rule's refusal as outside."""
    module = _hook_module()
    assert module._scope_covers("**", "~x") is True
    assert module._scope_covers("**", "~user/x.py") is True

    r = _run(tmp_path, HEAD + "| T-9 | other_agent | 2026-12-01 | ** | main |\n",
             file_path="~x")
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr


# ------------------------------ round 15: a glob for a refused name, and a second repository


@pytest.mark.parametrize("name, scope, outside", [
    ("scripts/lib/x.", "scripts/lib/x[.]", "docs/x."),
    ("scripts/lib/x ", "scripts/lib/x[ ]", "docs/x "),
    ("~x", "[~]x", "docs/x."),
])
def test_hook_covers_a_refused_name_that_a_glob_scope_can_name(
        tmp_path, name, scope, outside):
    """The writer refuses a scope item whose part ends with a dot or a
    space, or that begins with `~`, so the only legal spelling of a claim
    on such a file is a glob (`x[.]`, `x[ ]`, `[~]x`). The hook refused the
    literal path and compared only its stand-in, which the glob does not
    match: a claim that names the file granted the edit (security, P2).
    The scope is matched against the literal path as well."""
    row = f"| T-9 | other_agent | 2026-12-01 | {scope} | main |\n"

    r = _run(tmp_path, HEAD + row, file_path=name)
    assert r.returncode == 2, (name, r.stderr)
    assert "DURABLE CLAIM COLLISION" in r.stderr, r.stderr

    r = _run(tmp_path, HEAD + row, file_path=outside)
    assert r.returncode == 0, (name, r.stderr)
    assert "COLLISION" not in r.stderr, r.stderr


def _repository_with_row(path: Path, row: str | None) -> None:
    """A repository on main whose committed table carries one row, or none."""
    path.mkdir()
    _git(path, "init", "-b", "main")
    (path / "COLLAB.md").write_text(HEAD + (row or ""), encoding="utf-8")
    _git(path, "add", "COLLAB.md")
    _git(path, "commit", "-qm", "seed")


def test_hook_answers_the_lexical_landing_in_the_repository_it_lies_in(tmp_path):
    """A harness that removes `..` lexically can write into a repository
    other than the one the path resolves into: with `A/link` pointing at
    `B/sub`, `link/../scripts/lib/foo.py` resolves to `B/scripts/lib/foo.py`
    and is written as `A/scripts/lib/foo.py`. The hook took the workspace
    from the resolved landing, `_spelled_relative_path` returned None
    against it, and the lexical file inside A's published claim was never
    checked: the edit was granted (security, P2). Both landings are
    answered for, each in the repository it lies in."""
    a, b = tmp_path / "A", tmp_path / "B"
    _repository_with_row(
        a, "| T-9 | other_agent | 2026-12-01 | scripts/lib/** | main |\n")
    _repository_with_row(b, None)
    (b / "sub").mkdir()
    (a / "link").symlink_to(b / "sub", target_is_directory=True)

    for spelled in ("link/../scripts/lib/foo.py",
                    str(a / "link" / ".." / "scripts/lib/foo.py")):
        r = _hook_in(a, tmp_path, file_path=spelled)
        assert r.returncode == 2, (spelled, r.stderr)
        assert "DURABLE CLAIM COLLISION" in r.stderr, r.stderr
        assert "other_agent" in r.stderr, r.stderr

    # The same lexical path outside every claim is allowed.
    r = _hook_in(a, tmp_path, file_path="link/../docs/x.md")
    assert r.returncode == 0, r.stderr
    assert "COLLISION" not in r.stderr, r.stderr


def test_hook_answers_a_resolved_landing_claim_in_the_repository_it_lies_in(tmp_path):
    """The other half of the same pair: the claim is in B, where the path
    resolves, and A's table is empty. Adding the lexical landing must not
    stop the resolved landing from being answered for."""
    a, b = tmp_path / "A", tmp_path / "B"
    _repository_with_row(a, None)
    _repository_with_row(
        b, "| T-9 | other_agent | 2026-12-01 | scripts/lib/** | main |\n")
    (b / "sub").mkdir()
    (a / "link").symlink_to(b / "sub", target_is_directory=True)

    r = _hook_in(a, tmp_path, file_path="link/../scripts/lib/foo.py")
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr, r.stderr
    assert "other_agent" in r.stderr, r.stderr


def test_hook_reads_a_nested_repositorys_live_claim(tmp_path):
    """A repository inside the reported worktree keeps its own live claims.
    A path in it is governed by the workspace the path lands in; the outer
    table is asked too, so neither authority is dropped (security round 16,
    P2)."""
    a, b = tmp_path / "A", tmp_path / "A" / "vendor" / "B"
    _repository_with_row(a, None)
    (a / "vendor").mkdir()
    _repository_with_row(
        b, "| T-9 | other_agent | 2026-12-01 | scripts/lib/** | main |\n")

    for spelled in ("vendor/B/scripts/lib/foo.py",
                    str(b / "scripts/lib/foo.py")):
        r = _hook_in(a, tmp_path, file_path=spelled)
        assert r.returncode == 2, (spelled, r.stderr)
        assert "DURABLE CLAIM COLLISION" in r.stderr, r.stderr
        assert "other_agent" in r.stderr, r.stderr

    # From the nested repository itself, the same claim blocks.
    r = _hook_in(b, tmp_path, file_path="scripts/lib/foo.py")
    assert r.returncode == 2, r.stderr

    # The outer table keeps its reach over the nested tree.
    c, nested = tmp_path / "C", tmp_path / "C" / "vendor" / "B"
    _repository_with_row(
        c, "| T-10 | other_agent | 2026-12-01 | vendor/** | main |\n")
    (c / "vendor").mkdir()
    _repository_with_row(nested, None)
    r = _hook_in(c, tmp_path, file_path="vendor/B/scripts/lib/foo.py")
    assert r.returncode == 2, r.stderr

    # A path of the outer workspace is not governed by the nested table.
    r = _hook_in(a, tmp_path, file_path="scripts/lib/foo.py")
    assert r.returncode == 0, r.stderr
    assert "COLLISION" not in r.stderr, r.stderr


def test_hook_does_not_apply_a_claim_to_a_path_outside_the_workspace(tmp_path):
    """A scope is a name inside the workspace. An absolute path outside it
    was compared as a name too, and a path claim `*.py` matched it (the
    fnmatch `*` crosses `/`): a false deny, no false grant (security round
    16, P3)."""
    c = tmp_path / "C"
    _repository_with_row(
        c, "| T-9 | other_agent | 2026-12-01 | *.py | main |\n")
    outside = tmp_path / "outside" / "file.py"
    outside.parent.mkdir()
    outside.write_text("x\n", encoding="utf-8")
    (c / "inside.py").write_text("x\n", encoding="utf-8")

    for spelled in (str(outside), "../outside/file.py"):
        r = _hook_in(c, tmp_path, file_path=spelled)
        assert r.returncode == 0, (spelled, r.stderr)
        assert "COLLISION" not in r.stderr, r.stderr

    r = _hook_in(c, tmp_path, file_path="inside.py")
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr, r.stderr
    assert "other_agent" in r.stderr, r.stderr


def test_hook_reads_a_nested_repository_reached_by_a_lexical_spelling(tmp_path):
    """The lexical spelling can land in a nested repository of the outer
    workspace while the resolved landing lies elsewhere: the nested table
    is asked for the lexical file too, so a live claim there is not lost."""
    a, b = tmp_path / "A", tmp_path / "B"
    c = a / "vendor" / "C"
    _repository_with_row(a, None)
    (a / "vendor").mkdir()
    _repository_with_row(
        c, "| T-9 | other_agent | 2026-12-01 | scripts/lib/** | main |\n")
    _repository_with_row(b, None)
    (b / "sub").mkdir()
    (a / "link").symlink_to(b / "sub", target_is_directory=True)

    # Resolved: B/vendor/C/... (not there); lexical: A/vendor/C/... (C).
    r = _hook_in(a, tmp_path, file_path="link/../vendor/C/scripts/lib/foo.py")
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr, r.stderr
    assert "other_agent" in r.stderr, r.stderr


def test_scope_covers_reads_the_directory_form_and_an_empty_path():
    """A scope ending /** covers the directory itself, as the writer's
    overlap rule reads it; an empty path and `.` match no scope, so a claim
    on `**` cannot deny a path the writer never names (standards round 16,
    P3)."""
    module = _hook_module()
    assert module._scope_covers("scripts/lib/**", "scripts/lib") is True
    assert module._scope_covers("**", "") is False
    assert module._scope_covers("**", ".") is False


def _three_level_repositories(base: Path, middle_row: str) -> tuple[Path, Path, Path]:
    """A holds B and B holds C; B's committed table carries `middle_row`,
    A's and C's carry none."""
    base.mkdir(parents=True, exist_ok=True)
    a = base / "A"
    _repository_with_row(a, None)
    (a / "vendor").mkdir()
    b = a / "vendor" / "B"
    _repository_with_row(b, middle_row)
    (b / "vendor").mkdir()
    c = b / "vendor" / "C"
    _repository_with_row(c, None)
    return a, b, c


def test_hook_reads_every_repository_between_the_landing_and_the_workspace(tmp_path):
    """A repository can sit two levels down: A holds B and B holds C. The
    nested table asked for a path in C was the nearest one, C's, so a live
    claim of B was bypassed from A, as the nested table itself was bypassed
    from its parent before (security round 16, P2, one level deeper).
    Every repository between the landing and the reported workspace adds
    its claims, the nearest first; a repository above the reported
    workspace is not read."""
    for scope in ("**", "vendor/**"):
        base = tmp_path / scope.replace("/", "_").replace("*", "x")
        a, b, c = _three_level_repositories(
            base, f"| T-11 | other_agent | 2026-12-01 | {scope} | main |\n")

        r = _hook_in(a, tmp_path, file_path="vendor/B/vendor/C/lib/x.py")
        assert r.returncode == 2, (scope, r.stderr)
        assert "DURABLE CLAIM COLLISION" in r.stderr, (scope, r.stderr)
        assert "other_agent" in r.stderr, (scope, r.stderr)

        # Invoked from B, the same claim blocks the same path.
        r = _hook_in(b, tmp_path, file_path="vendor/C/lib/x.py")
        assert r.returncode == 2, (scope, r.stderr)

        # Invoked from C, the repository the path lands in governs alone.
        r = _hook_in(c, tmp_path, file_path="lib/x.py")
        assert r.returncode == 0, (scope, r.stderr)
        assert "COLLISION" not in r.stderr, (scope, r.stderr)

    # The repositories on the way, the one the path lands in first.
    module = _hook_module()
    roots = module._nested_workspaces(str(c / "lib" / "x.py"), a)
    assert len(roots) == 2, roots
    assert roots[0].samefile(c) and roots[1].samefile(b), roots


def test_hook_reads_every_repository_a_lexical_spelling_passes_through(tmp_path):
    """The lexical half of the same rule. `link/../vendor/B/vendor/C/x.py`
    resolves into another repository and is written into A; the nested
    table asked for that file was the nearest one, so a live claim of the
    repository that holds the path was bypassed."""
    a, _, _ = _three_level_repositories(
        tmp_path, "| T-11 | other_agent | 2026-12-01 | ** | main |\n")
    d = tmp_path / "D"
    _repository_with_row(d, None)
    (d / "sub").mkdir()
    (a / "link").symlink_to(d / "sub", target_is_directory=True)

    # Resolved: D/vendor/B/... (not there); lexical: A/vendor/B/vendor/C.
    r = _hook_in(a, tmp_path, file_path="link/../vendor/B/vendor/C/lib/x.py")
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr, r.stderr
    assert "other_agent" in r.stderr, r.stderr


def test_a_stray_git_entry_fails_closed_and_names_the_cause(tmp_path):
    """A `.git` entry marks a repository without asking Git. A `.git` file
    that resolves to no repository leaves the nested table unreadable: the
    hook fails closed and names the cause, over-tight and never a grant. An
    empty `.git` directory is a repository with no table, so it is
    claim-free. The outer table is asked first, so its claim still denies."""
    d = tmp_path / "D"
    _repository_with_row(d, None)
    junk = d / "junk" / "deep"
    junk.mkdir(parents=True)
    (junk / ".git").write_text("garbage: not a repository\n", encoding="utf-8")
    (junk / "x.py").write_text("x\n", encoding="utf-8")
    r = _hook_in(d, tmp_path, file_path="junk/deep/x.py")
    assert r.returncode == 2, r.stderr
    assert "DURABLE_CLAIMS_UNREADABLE" in r.stderr, r.stderr

    e = tmp_path / "E"
    _repository_with_row(e, None)
    (e / "junk2" / ".git").mkdir(parents=True)
    r = _hook_in(e, tmp_path, file_path="junk2/x.py")
    assert r.returncode == 0, r.stderr
    assert "COLLISION" not in r.stderr, r.stderr

    f = tmp_path / "F"
    _repository_with_row(f, "| T-11 | other_agent | 2026-12-01 | src/** | main |\n")
    (f / "src" / "nested").mkdir(parents=True)
    (f / "src" / "nested" / ".git").write_text("garbage\n", encoding="utf-8")
    r = _hook_in(f, tmp_path, file_path="src/nested/a.py")
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr, r.stderr
    assert "other_agent" in r.stderr, r.stderr


@pytest.mark.skipif(getattr(os, "geteuid", lambda: 1)() == 0,
                    reason="root may ask any directory")
def test_hook_fails_closed_when_a_directory_on_the_way_cannot_be_asked(tmp_path):
    """A directory between the landing and the workspace that cannot be
    asked leaves it unknown which repositories hold the path, and the walk
    that finds them answered none, so a live claim of the repository under
    it was not read. Unknown is no permission: the hook fails closed and
    names the cause."""
    a, b, _ = _three_level_repositories(
        tmp_path, "| T-11 | other_agent | 2026-12-01 | ** | main |\n")
    locked = b / "locked"
    locked.mkdir()
    (locked / "x.py").write_text("x\n", encoding="utf-8")
    locked.chmod(0o000)
    try:
        r = _hook_in(a, tmp_path, file_path="vendor/B/locked/x.py")
    finally:
        locked.chmod(0o700)
    assert r.returncode == 2, r.stderr
    assert "DURABLE_CLAIMS_UNREADABLE" in r.stderr, r.stderr
    assert "cannot be determined" in r.stderr, r.stderr


@pytest.mark.skipif(os.sep == "\\", reason="a backslash is no character of a name there")
def test_a_name_with_a_backslash_is_still_a_file_of_the_workspace(tmp_path):
    """Where a backslash does not separate directories it is a character of
    a name, and `..\\x.py` is a file of the workspace. The guard that keeps
    a scope from a path outside the workspace replaced every backslash by a
    slash first, read that name as a parent path, and let the edit through
    beside a live claim on `**` and on `*.py` (exit 0, where exit 2 was
    answered before the guard): a grant inside a claim, brought in by the
    round-16 fix (security round 17, P2). Whether a path is outside is
    decided on its spelling now; inside, the path takes the writer's one
    reading, and that reading finds the claim."""
    module = _hook_module()
    assert module._scope_covers("**", "..\\x.py") is True
    assert module._scope_covers("*.py", "..\\x.py") is True
    # The guard itself still holds: a path outside matches no scope.
    assert module._scope_covers("*.py", "../outside/file.py") is False
    assert module._scope_covers("**", "/outside/file.py") is False

    for scope in ("**", "*.py"):
        repo = tmp_path / scope.replace("*", "x").replace(".", "_")
        _repository_with_row(
            repo, f"| T-12 | other_agent | 2026-12-01 | {scope} | main |\n")
        r = _hook_in(repo, tmp_path, file_path="..\\x.py")
        assert r.returncode == 2, (scope, r.stderr)
        assert "DURABLE CLAIM COLLISION" in r.stderr, (scope, r.stderr)
        assert "other_agent" in r.stderr, (scope, r.stderr)


@pytest.mark.skipif(getattr(os, "geteuid", lambda: 1)() == 0,
                    reason="root may ask any directory")
def test_hook_fails_closed_when_the_landing_cannot_be_reached_at_all(tmp_path):
    """The directory that cannot be asked can sit further from the landing
    than one level: two levels above it. The first existing directory could
    not even be located then, that failure was answered as no nested
    repository, and the live claim of B, which holds that directory, was not
    read (exit 0; security round 17, P2). Unknown is no permission: exit 2,
    the cause named."""
    a, b, _ = _three_level_repositories(
        tmp_path, "| T-11 | other_agent | 2026-12-01 | ** | main |\n")
    locked = b / "locked"
    (locked / "C").mkdir(parents=True)
    (locked / "C" / "x.py").write_text("x\n", encoding="utf-8")
    locked.chmod(0o000)
    try:
        r = _hook_in(a, tmp_path, file_path="vendor/B/locked/C/x.py")
    finally:
        locked.chmod(0o700)
    assert r.returncode == 2, r.stderr
    assert "DURABLE_CLAIMS_UNREADABLE" in r.stderr, r.stderr
    assert "cannot be determined" in r.stderr, r.stderr


@pytest.mark.skipif(getattr(os, "geteuid", lambda: 1)() == 0,
                    reason="root may ask any directory")
def test_hook_fails_closed_when_the_unreadable_directory_is_above_the_nested_repository(tmp_path):
    """The other place the first existing directory cannot be located: the
    directory that cannot be asked holds the nested repository itself. The
    walk never began, the failure was answered as no nested repository, and
    the live claim of the repository under it was not read (exit 0;
    security round 17, P2). Exit 2, the cause named."""
    d = tmp_path / "D"
    _repository_with_row(d, None)
    (d / "vendor" / "lock").mkdir(parents=True)
    _repository_with_row(
        d / "vendor" / "lock" / "C",
        "| T-11 | other_agent | 2026-12-01 | ** | main |\n")
    (d / "vendor" / "lock" / "C" / "x.py").write_text("x\n", encoding="utf-8")
    (d / "vendor" / "lock").chmod(0o000)
    try:
        r = _hook_in(d, tmp_path, file_path="vendor/lock/C/x.py")
    finally:
        (d / "vendor" / "lock").chmod(0o700)
    assert r.returncode == 2, r.stderr
    assert "DURABLE_CLAIMS_UNREADABLE" in r.stderr, r.stderr
    assert "cannot be determined" in r.stderr, r.stderr


def test_hook_reads_a_nested_repository_under_another_case_of_the_workspace(tmp_path):
    """The nested repositories of a landing were looked for only when the
    landing was inside the workspace as both are spelled. On a filesystem
    that does not distinguish case, a working directory or an absolute path
    typed in another case than the disk spells it failed that test: the
    nested repository was never looked for and its live claim was not read
    (exit 0; security round 17, P2)."""
    a = tmp_path / "outer"
    _repository_with_row(a, None)
    (a / "vendor").mkdir()
    _repository_with_row(
        a / "vendor" / "B",
        "| T-12 | other_agent | 2026-12-01 | scripts/lib/** | main |\n")
    probe = a / "CaseProbe"
    probe.mkdir()
    try:
        same = os.path.samefile(probe, a / "CASEPROBE")
    except OSError:
        same = False
    probe.rmdir()
    if not same:
        pytest.skip("the filesystem here distinguishes case in file names")
    typed = a.with_name(a.name.upper())
    (a / "work").mkdir()

    # The working directory the payload reports, typed in another case.
    r = _hook_in(a, tmp_path, payload_cwd=str(typed),
                 file_path="vendor/B/scripts/lib/foo.py")
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr, r.stderr
    assert "other_agent" in r.stderr, r.stderr

    # An absolute path whose part inside the workspace is typed in another case.
    r = _hook_in(a / "work", tmp_path, file_path=str(
        typed / "vendor" / "B" / "scripts" / "lib" / "foo.py"))
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr, r.stderr
    assert "other_agent" in r.stderr, r.stderr


def test_hook_reads_a_nested_repository_for_a_lexical_landing_in_the_same_repository(tmp_path):
    """The lexical file was asked for its nested repositories only when it
    landed in another repository than the resolved path. It can land in
    another place of the same one: with `A/vendor/B/link` pointing at
    `A/other`, `vendor/B/link/../x.py` resolves to `A/x.py` and is written
    into B. Both landings have A as their repository, so B was never asked
    and its live claim was not read (exit 0; security round 17, P2)."""
    a = tmp_path / "A"
    _repository_with_row(a, None)
    (a / "vendor").mkdir()
    b = a / "vendor" / "B"
    _repository_with_row(b, "| T-12 | other_agent | 2026-12-01 | ** | main |\n")
    (a / "other").mkdir()
    (b / "link").symlink_to(a / "other", target_is_directory=True)

    r = _hook_in(a, tmp_path, file_path="vendor/B/link/../x.py")
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr, r.stderr
    assert "other_agent" in r.stderr, r.stderr

    # The same through a link into a directory that lies in no repository.
    plain = tmp_path / "plain"
    (plain / "sub").mkdir(parents=True)
    (b / "link3").symlink_to(plain / "sub", target_is_directory=True)
    r = _hook_in(a, tmp_path, file_path="vendor/B/link3/../x.py")
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr, r.stderr

    # A lexical landing that is the resolved one, outside every claim.
    r = _hook_in(a, tmp_path, file_path="other/../x.py")
    assert r.returncode == 0, r.stderr
    assert "COLLISION" not in r.stderr, r.stderr


# ------------------------------------------ review round 18 (#102 A1, 9db1d12b1)


def test_hook_answers_under_an_older_interpreter(tmp_path):
    """The project declares Python 3.9 as its oldest interpreter
    (`pyproject.toml`), and a harness starts its hooks with whatever
    `python3` comes first. Under the system Python 3.9 the hook denied every
    gated edit: the authority read indexed the parents of a path with a
    slice, which that interpreter has no answer for, and the failure was
    read as unreadable authority (security round 18, P2). Under the oldest
    interpreter on this machine it answers as it does here."""
    python = _older_interpreter()
    if python is None:
        pytest.skip("no interpreter older than this one is installed")
    plain = tmp_path / "plain"
    _repository_with_row(plain, None)
    claimed = tmp_path / "claimed"
    _repository_with_row(
        claimed, "| T-13 | other_agent | 2026-12-01 | scripts/lib/** | main |\n")
    outer = tmp_path / "outer"
    _repository_with_row(outer, None)
    (outer / "vendor").mkdir()
    _repository_with_row(
        outer / "vendor" / "B", "| T-13 | other_agent | 2026-12-01 | ** | main |\n")

    def under(repo: Path, file_path: str) -> subprocess.CompletedProcess:
        return _hook_run(json.dumps({"tool_name": "Edit",
                                     "tool_input": {"file_path": file_path},
                                     "cwd": str(repo)}), repo, tmp_path, python=python)

    r = under(plain, "README.md")
    assert r.returncode == 0, r.stderr
    assert "Traceback" not in r.stderr and "UNREADABLE" not in r.stderr, r.stderr
    r = under(claimed, "scripts/lib/foo.py")
    assert r.returncode == 2 and "DURABLE CLAIM COLLISION" in r.stderr, r.stderr
    r = under(outer, "vendor/B/x.py")
    assert r.returncode == 2 and "DURABLE CLAIM COLLISION" in r.stderr, r.stderr


@pytest.mark.skipif(os.sep == "\\", reason="a backslash is the separator there: the name is a directory and a file")
def test_a_scope_that_names_a_file_with_a_backslash_protects_that_file(tmp_path):
    """The writer reads a backslash as a separator on every platform, so a
    scope typed on Windows names the same files elsewhere. The hook read the
    path as it was spelled: beside a live claim on `a\\x.py` the comparison
    was `a\\x.py` against the pattern `a/x.py`, and the file of that name
    was granted beside its own claim (exit 0; exit 2 at the base of this
    PR) while that other file was denied (security round 18, P2). A path
    inside the workspace takes the writer's one reading now. The two names
    are one to that reading: both are denied, and no claim on one lets an
    edit to the other through."""
    for scope, name in (("a\\x.py", "literal"), ("*\\x.py", "glob")):
        repo = tmp_path / name
        _repository_with_row(
            repo, f"| T-13 | other_agent | 2026-12-01 | {scope} | main |\n")
        for spelled in ("a\\x.py", "a/x.py"):
            r = _hook_in(repo, tmp_path, file_path=spelled)
            assert r.returncode == 2, (scope, spelled, r.stderr)
            assert "DURABLE CLAIM COLLISION" in r.stderr, (scope, spelled, r.stderr)
            assert "other_agent" in r.stderr, (scope, spelled, r.stderr)


def test_hook_answers_for_a_working_directory_reported_through_a_link(tmp_path):
    """The lexical file was formed from the reported working directory after
    the filesystem had resolved it. A harness that joins that directory as
    it is spelled writes another file: with `X/lb2` a link to `A/vendor/B`,
    a relative `../x.py` is `X/x.py` for it and `A/vendor/x.py` for the
    filesystem. The hook read the dots from where the link leads, and the
    claimed file in X was never asked for (exit 0; security round 18, P2).
    The lexical file is formed from the reported directory as spelled."""
    x = tmp_path / "X"
    _repository_with_row(x, "| T-13 | other_agent | 2026-12-01 | x.py | main |\n")
    a = tmp_path / "A"
    _repository_with_row(a, None)
    (a / "vendor").mkdir()
    _repository_with_row(a / "vendor" / "B", None)
    (x / "lb2").symlink_to(a / "vendor" / "B", target_is_directory=True)

    r = _hook_in(a, tmp_path, payload_cwd=str(x / "lb2"), file_path="../x.py")
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr, r.stderr
    assert "other_agent" in r.stderr, r.stderr
    # Spelled directly, the file was always answered for.
    r = _hook_in(x, tmp_path, file_path="x.py")
    assert r.returncode == 2, r.stderr


@pytest.mark.skipif(getattr(os, "geteuid", lambda: 1)() == 0,
                    reason="root may walk any directory")
def test_hook_refuses_rather_than_crashes_when_a_live_scope_item_cannot_be_walked(tmp_path):
    """A live claim whose scope names a path that cannot be walked cannot be
    proven apart from any edit. The walk raised out of the hook: exit 1 and
    a traceback, which a harness that starts the file itself may take as no
    block (security round 18, P3). The hook refuses with the reason named,
    as it does for a scope it cannot compare."""
    repo = tmp_path / "locked"
    _repository_with_row(
        repo, "| T-13 | other_agent | 2026-12-01 | lock/x.py; src/** | main |\n")
    locked = repo / "lock"
    locked.mkdir()
    (locked / "x.py").write_text("x\n", encoding="utf-8")
    locked.chmod(0o000)
    try:
        answers = [_hook_in(repo, tmp_path, file_path=spelled)
                   for spelled in ("src/x.py", "README.md")]
    finally:
        locked.chmod(0o700)
    for r in answers:
        assert "Traceback" not in r.stderr, r.stderr
        assert r.returncode == 2, r.stderr
        assert "DURABLE CLAIM COLLISION" in r.stderr, r.stderr
        assert "cannot be compared with a path" in r.stderr, r.stderr


def test_hook_refuses_rather_than_crashes_when_a_live_scope_item_is_too_long(tmp_path):
    """The same for a scope item no filesystem can hold: exit 2 with the
    reason named, not exit 1 and a traceback (security round 18, P3)."""
    repo = tmp_path / "long"
    item = "a" * 300 + "/" + "b" * 300 + "/x.py"
    _repository_with_row(
        repo, f"| T-13 | other_agent | 2026-12-01 | {item}; src/** | main |\n")
    for spelled in ("src/x.py", "README.md"):
        r = _hook_in(repo, tmp_path, file_path=spelled)
        assert "Traceback" not in r.stderr, r.stderr
        assert r.returncode == 2, r.stderr
        assert "cannot be compared with a path" in r.stderr, r.stderr


def test_hook_fails_closed_when_reading_the_authority_raises_the_unexpected(tmp_path, monkeypatch):
    """Anything else that reading the authority raises is unknown authority
    too. Only the reader's own typed error was caught; anything else left
    the hook with exit 1 and a traceback, which is neither the code that
    allows an edit nor the code that denies one (security round 18, P3)."""
    import importlib.util as ilu
    import io
    spec = ilu.spec_from_file_location("claim_hook_unexpected", HOOK)
    mod = ilu.module_from_spec(spec)
    spec.loader.exec_module(mod)
    repo = tmp_path / "plain"
    _repository_with_row(repo, None)

    def explode(*_args, **_kwargs):
        raise RuntimeError("a failure no reader typed")

    for name in ("HOOK_SKIP", "AWIKI_CLAIM_GATE", "AWIKI_DURABLE_CLAIMS_FILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(
        {"tool_name": "Edit", "tool_input": {"file_path": "README.md"}, "cwd": str(repo)})))
    monkeypatch.setattr(mod, "_durable_claims", explode)
    assert mod.main() == 2

    # The same when what raises is the finding of the files to ask of the
    # session claims (they are found by walking to them). The first call
    # read the payload to its end: it is given again.
    spec = ilu.spec_from_file_location("claim_hook_unexpected_2", HOOK)
    mod = ilu.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(
        {"tool_name": "Edit", "tool_input": {"file_path": "README.md"}, "cwd": str(repo)})))
    monkeypatch.setattr(mod, "_session_spellings", explode)
    assert mod.main() == 2


# ------------------------------------------ review round 19 (#102 A1, 41433905e)


def test_hook_answers_for_the_lexical_file_in_the_repository_it_lies_in(tmp_path):
    """Since round 18 the lexical file is formed from the reported directory
    as it is spelled. Landing in the repository of the resolved file, it was
    asked of the nested repositories only. A harness that joins a directory
    reached through a link without resolving it, and then removes the dots,
    writes a file of that repository, and its own table was not asked for
    that file (exit 0; security round 19, P2). The lexical file is answered
    for where it lies, as the resolved one is: the table of its repository,
    then the repositories between them."""
    # The kernel writes sub/x.py; a harness that removes the dots writes x.py.
    a = tmp_path / "A"
    _repository_with_row(a, "| T-14 | other_agent | 2026-12-01 | x.py | main |\n")
    (a / "sub" / "deep").mkdir(parents=True)
    (a / "lk").symlink_to(a / "sub" / "deep", target_is_directory=True)
    r = _hook_in(a, tmp_path, payload_cwd=str(a / "lk"), file_path="../x.py")
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr and "other_agent" in r.stderr, r.stderr
    # From where the link leads, the file is another one and is not claimed.
    r = _hook_in(a, tmp_path, payload_cwd=str(a / "sub" / "deep"), file_path="../x.py")
    assert r.returncode == 0, r.stderr

    # A nested repository reached through a link of its own.
    (a / "vendor").mkdir()
    b = a / "vendor" / "B"
    _repository_with_row(b, "| T-14 | other_agent | 2026-12-01 | x.py | main |\n")
    (b / "sub" / "deep").mkdir(parents=True)
    (b / "lk").symlink_to(b / "sub" / "deep", target_is_directory=True)
    r = _hook_in(a, tmp_path, payload_cwd=str(b / "lk"), file_path="../x.py")
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr, r.stderr

    # Through two links into another repository: the spelling names a file there.
    s = tmp_path / "S"
    _repository_with_row(s, "| T-14 | other_agent | 2026-12-01 | sub/x.py | main |\n")
    (s / "sub").mkdir()
    t = tmp_path / "T"
    _repository_with_row(t, None)
    (s / "sub" / "w").symlink_to(t, target_is_directory=True)
    (a / "lk9").symlink_to(s / "sub", target_is_directory=True)
    r = _hook_in(a, tmp_path, payload_cwd=str(a / "lk9" / "w"), file_path="../x.py")
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr and "other_agent" in r.stderr, r.stderr

    # A shape a repository tracks: `.codex/hooks` a link to `../.claude/hooks`.
    tracked = tmp_path / "tracked"
    _repository_with_row(
        tracked, "| T-14 | other_agent | 2026-12-01 | .codex/hooks.json | main |\n")
    (tracked / ".codex").mkdir()
    (tracked / ".claude" / "hooks").mkdir(parents=True)
    (tracked / ".codex" / "hooks").symlink_to("../.claude/hooks", target_is_directory=True)
    r = _hook_in(tracked, tmp_path, payload_cwd=str(tracked / ".codex" / "hooks"),
                 file_path="../hooks.json")
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr, r.stderr
    # Where the link leads, the file is not the claimed one.
    r = _hook_in(tracked, tmp_path, payload_cwd=str(tracked / ".claude" / "hooks"),
                 file_path="../hooks.json")
    assert r.returncode == 0, r.stderr


def test_hook_denies_when_a_live_session_claim_cannot_be_described(tmp_path):
    """A live session claim of another agent covers the file, and its row in
    the session store cannot be described. The message was built from the
    fields of the row without a guard: a lease that is not a number, or a row
    without its goal or its phase, raised out of the hook (exit 1 and a
    traceback, which a harness may take as no block; security round 19, P3).
    The edit is denied, and the claim is described as far as its row
    allows."""
    repo = tmp_path / "plain"
    _repository_with_row(repo, None)
    (repo / "src").mkdir()
    row = {"id": "abc123def456", "agent": "other_agent", "session_id": "s",
           "scope": ["**"], "goal": "the goal", "phase": "implement", "task_id": "T-1",
           "generation": 1, "ownership_state": "RECONCILED",
           "authority_role": "derived_same_machine_cache", "started_ts": 1,
           "heartbeat_ts": 1, "lease_until": 9999999999}
    store = tmp_path / "store.json"

    def edit(claimed: dict) -> subprocess.CompletedProcess:
        store.write_text(json.dumps({"claims": [claimed]}), encoding="utf-8")
        return _hook_in(repo, tmp_path, file_path="src/x.py",
                        extra_env={"AWIKI_CLAIMS_STORE": str(store)})

    whole = edit(row)
    assert whole.returncode == 2 and "other_agent" in whole.stderr, whole.stderr
    assert "the goal" in whole.stderr, whole.stderr
    for name, broken in (("a lease that is not a number", dict(row, lease_until="9999999999")),
                         ("no goal", {k: v for k, v in row.items() if k != "goal"}),
                         ("no phase", {k: v for k, v in row.items() if k != "phase"})):
        r = edit(broken)
        assert "Traceback" not in r.stderr, (name, r.stderr)
        assert r.returncode == 2, (name, r.stderr)
        assert "CLAIM COLLISION" in r.stderr and "other_agent" in r.stderr, (name, r.stderr)


def test_hook_answers_for_an_edit_in_a_checkout_a_reported_directory_holds(tmp_path):
    """A directory that is no repository is reported as itself and as no
    worktree: it may hold several checkouts, and an edit in one of them
    belongs to that checkout. Taken for the workspace itself, the edit's
    path was counted from that directory, and a live session claim of the
    checkout, asked for by that path, was not found. The two statements of
    the rule had no test of their own: one case of another test proved them
    by a reported directory that did not exist, and stopped proving them
    when that directory was created (round 19, found by the mutation
    check). A durable claim of the checkout is read either way, through the
    repositories inside the reported directory, so the proof is a session
    claim."""
    inside = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=tmp_path,
                            capture_output=True, text=True)
    if inside.returncode == 0:
        pytest.skip("the temporary directory lies inside a repository")
    holder = tmp_path / "checkouts"
    holder.mkdir()
    checkout = holder / "A"
    _repository_with_row(checkout, None)
    row = {"id": "abc123def456", "agent": "other_agent", "session_id": "s",
           "scope": ["x.py"], "goal": "the goal", "phase": "implement", "task_id": "T-1",
           "generation": 1, "ownership_state": "RECONCILED",
           "authority_role": "derived_same_machine_cache", "started_ts": 1,
           "heartbeat_ts": 1, "lease_until": 9999999999}
    store = tmp_path / "store.json"
    store.write_text(json.dumps({"claims": [row]}), encoding="utf-8")
    env = {"AWIKI_CLAIMS_STORE": str(store)}

    r = _hook_in(checkout, tmp_path, payload_cwd=str(holder), file_path="A/x.py",
                 extra_env=env)
    assert r.returncode == 2, r.stderr
    assert "CLAIM COLLISION" in r.stderr and "other_agent" in r.stderr, r.stderr
    assert "DURABLE" not in r.stderr, r.stderr
    # Another file of that checkout is in no claim.
    r = _hook_in(checkout, tmp_path, payload_cwd=str(holder), file_path="A/y.py",
                 extra_env=env)
    assert r.returncode == 0, r.stderr
    assert "COLLISION" not in r.stderr, r.stderr
    # The nudge on a shared surface is counted from the checkout too. Taken
    # for the workspace itself, the plain directory makes the path one under
    # a repository of its own, which is no shared surface, and no nudge is
    # given. Since round 21 the session claims of the checkout are reached
    # by another route as well, and this is what the two statements of the
    # rule still change (the mutation check of that round).
    (checkout / "scripts" / "lib").mkdir(parents=True)
    r = _hook_in(checkout, tmp_path, payload_cwd=str(holder),
                 file_path="A/scripts/lib/x.py", extra_env=env)
    assert r.returncode == 0, r.stderr
    assert "ยังไม่ได้ประกาศ claim" in r.stderr, r.stderr


# ------------------------------------------ review round 20 (#102 A1, 1d7b628ad)


def _session_row(*scope: str) -> dict:
    """A live reconciled session claim of another agent on `scope`."""
    return {"id": "abc123def456", "agent": "other_agent", "session_id": "s",
            "scope": list(scope), "goal": "the goal", "phase": "implement",
            "task_id": "T-1", "generation": 1, "ownership_state": "RECONCILED",
            "authority_role": "derived_same_machine_cache", "started_ts": 1,
            "heartbeat_ts": 1, "lease_until": 9999999999}


def _session_claim_on(tmp_path: Path, *scope: str) -> dict:
    """The environment of one run of the hook with a live session claim of
    another agent on `scope`, and no durable claim anywhere."""
    store = tmp_path / "session-store.json"
    store.write_text(json.dumps({"claims": [_session_row(*scope)]}), encoding="utf-8")
    return {"AWIKI_CLAIMS_STORE": str(store)}


def test_hook_leaves_the_session_store_as_it_found_it(tmp_path):
    """The hook only asks the session store. It asked through a function
    that reaps, and so writes: a hook reading while another process adds a
    claim could drop it, and it reached more entries once damaged ones were
    passed over (security round 21, P3). The store is left as it was, on
    the refusal and on the nudge alike."""
    repo = tmp_path / "plain"
    _repository_with_row(repo, None)
    (repo / "scripts" / "lib").mkdir(parents=True)
    row = _session_row("src/**")
    expired = dict(row, id="d1", lease_until=1)
    store = tmp_path / "session-store.json"
    store.write_text(json.dumps({"claims": [1, expired, row]}), encoding="utf-8")
    before = store.read_bytes()
    env = {"AWIKI_CLAIMS_STORE": str(store)}

    r = _hook_in(repo, tmp_path, file_path="src/x.py", extra_env=env)
    assert r.returncode == 2 and "CLAIM COLLISION" in r.stderr, r.stderr
    r = _hook_in(repo, tmp_path, file_path="scripts/lib/x.py", extra_env=env)
    assert r.returncode == 0, r.stderr
    assert "ยังไม่ได้ประกาศ claim" in r.stderr, r.stderr
    assert store.read_bytes() == before


def test_hook_counts_a_reported_directory_spelled_with_dots_as_it_is_spelled(tmp_path):
    """A reported directory is spelled as a harness spells it, dots included.
    Spelled relatively, the dots were removed from it before the path was
    joined to it: `lk/..` became the directory itself, the join carried no
    dots, and the lexical file was never asked for. With `A/lk` a link to
    `A/sub/deep` and A claiming `x.py`, a harness that removes the dots
    lexically writes `A/x.py`, and the hook answered exit 0 (the same
    directory spelled absolutely: exit 2; a regression of round 19, security
    round 20, P2)."""
    a = tmp_path / "A"
    _repository_with_row(a, "| T-16 | other_agent | 2026-12-01 | x.py | main |\n")
    (a / "sub" / "deep").mkdir(parents=True)
    (a / "lk").symlink_to(a / "sub" / "deep", target_is_directory=True)

    r = _hook_in(a, tmp_path, payload_cwd="lk/..", file_path="x.py")
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr and "other_agent" in r.stderr, r.stderr
    # From where the link leads, the file is another one and is not claimed.
    r = _hook_in(a, tmp_path, payload_cwd=str(a / "sub" / "deep"), file_path="../x.py")
    assert r.returncode == 0, r.stderr

    # Through a link into another repository, spelled from above it.
    y = tmp_path / "Y"
    _repository_with_row(y, "| T-16 | other_agent | 2026-12-01 | x.py | main |\n")
    (a / "vendor").mkdir()
    _repository_with_row(a / "vendor" / "B", None)
    (y / "lb").symlink_to(a / "vendor" / "B", target_is_directory=True)
    r = _hook_in(a, tmp_path, payload_cwd=f"../{y.name}/lb/..", file_path="x.py")
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr and "other_agent" in r.stderr, r.stderr


def test_hook_answers_for_the_third_reading_in_the_repository_it_lies_in(tmp_path):
    """A harness that resolves the reported directory and then removes the
    dots writes a third file. Its path was asked of the table of the reported
    repository only; landing in a repository nested in that one, it was not
    asked there (exit 0; security round 20, P2). With `A/lkx` a link to
    `A/sub/deep`, `../../vendor/B/link/../x.py` is `A/x.py` for the kernel
    and `vendor/B/x.py` for that harness, inside a claim of B. Reported in a
    link into B, the same dots make the kernel's file lie outside every
    repository and the third reading `vendor/x.py`, inside a claim of A: the
    third reading is answered for in the repository it lies in."""
    a = tmp_path / "A"
    _repository_with_row(a, "| T-16 | other_agent | 2026-12-01 | vendor/x.py | main |\n")
    (a / "sub" / "deep").mkdir(parents=True)
    (a / "other").mkdir()
    (a / "vendor").mkdir()
    _repository_with_row(
        a / "vendor" / "B", "| T-16 | other_agent | 2026-12-01 | x.py | main |\n")
    (a / "vendor" / "B" / "link").symlink_to(a / "other", target_is_directory=True)
    (a / "lkx").symlink_to(a / "sub" / "deep", target_is_directory=True)

    r = _hook_in(a, tmp_path, payload_cwd=str(a / "lkx"),
                 file_path="../../vendor/B/link/../x.py")
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr and "other_agent" in r.stderr, r.stderr

    # Reported in a link into a nested repository, the kernel's file can lie
    # outside every repository, and the third reading in the outer one: it is
    # answered for in the repository it lies in, not in the reported one.
    y = tmp_path / "Y"
    _repository_with_row(y, None)
    (y / "lb").symlink_to(a / "vendor" / "B", target_is_directory=True)
    r = _hook_in(y, tmp_path, payload_cwd=str(y / "lb"), file_path="link/../../x.py")
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr and "other_agent" in r.stderr, r.stderr


def test_hook_asks_the_session_claims_for_every_file_the_edit_can_write(tmp_path):
    """A session claim was asked for the kernel's file only. A lexical
    spelling can write another file, and a live session claim on that file
    was not seen (exit 0; security round 20, P2; older than this PR). Each
    file the edit can write is asked for now: the kernel's, the third
    reading (the reported directory resolved, the dots removed), and the
    spelling above (the reported directory as spelled, the dots removed).
    The third reading's ask had no test of its own (standards round 21,
    P2); its shape is the third here."""
    a = tmp_path / "A"
    _repository_with_row(a, None)
    (a / "sub" / "deep").mkdir(parents=True)
    (a / "lk").symlink_to(a / "sub" / "deep", target_is_directory=True)
    env = _session_claim_on(tmp_path, "x.py")

    for kwargs in ({"file_path": "lk/../x.py"},
                   {"payload_cwd": str(a / "lk"), "file_path": "../x.py"}):
        r = _hook_in(a, tmp_path, extra_env=env, **kwargs)
        assert r.returncode == 2, (kwargs, r.stderr)
        assert "CLAIM COLLISION" in r.stderr and "DURABLE" not in r.stderr, (kwargs, r.stderr)
    # Another file is in no claim.
    r = _hook_in(a, tmp_path, file_path="lk/../y.py", extra_env=env)
    assert r.returncode == 0, r.stderr

    # The third reading, in a repository nested in the reported one: the
    # kernel writes A/other/x.py, and the reading vendor/B/link/x.py.
    (a / "other").mkdir()
    (a / "vendor").mkdir()
    _repository_with_row(a / "vendor" / "B", None)
    (a / "vendor" / "B" / "link").symlink_to(a / "other", target_is_directory=True)
    third = _session_claim_on(tmp_path, "vendor/B/link/x.py")
    r = _hook_in(a, tmp_path, payload_cwd=str(a / "lk"),
                 file_path="../../vendor/B/link/sub/../x.py", extra_env=third)
    assert r.returncode == 2, r.stderr
    assert "CLAIM COLLISION" in r.stderr and "DURABLE" not in r.stderr, r.stderr

    # The third reading in a repository nested in the reported one, with
    # the session claim spelled relative to the nested one. Through B's own
    # link `lkO` the kernel writes A/other/x.py; with the dots removed the
    # path is B's own x.py. No other file the edit can write is named `x.py`
    # relative to B: the third reading is asked for by its own entry.
    (a / "other" / "deep").mkdir()
    (a / "vendor" / "B" / "lkO").symlink_to(a / "other" / "deep", target_is_directory=True)
    nested_third = _session_claim_on(tmp_path, "x.py")
    r = _hook_in(a, tmp_path, payload_cwd=str(a / "lk"),
                 file_path="../../vendor/B/lkO/../x.py", extra_env=nested_third)
    assert r.returncode == 2, r.stderr
    assert "CLAIM COLLISION" in r.stderr and "DURABLE" not in r.stderr, r.stderr

    # Each file as a claim spells its scope: relative to a repository nested
    # in the reported one too, and as the filesystem resolves a link as well
    # as it is spelled (security round 21, P2; older than this PR).
    _repository_with_row(a / "vendor" / "C", None)
    nested = _session_claim_on(tmp_path, "lib/**")
    r = _hook_in(a, tmp_path, file_path="vendor/C/lib/x.py", extra_env=nested)
    assert r.returncode == 2, r.stderr
    assert "CLAIM COLLISION" in r.stderr and "DURABLE" not in r.stderr, r.stderr

    resolved = _session_claim_on(tmp_path, "sub/deep/x.py")
    r = _hook_in(a, tmp_path, file_path="lk/../lk/x.py", extra_env=resolved)
    assert r.returncode == 2, r.stderr
    assert "CLAIM COLLISION" in r.stderr and "DURABLE" not in r.stderr, r.stderr

    tracked = tmp_path / "tracked"
    _repository_with_row(tracked, None)
    (tracked / ".claude" / "hooks").mkdir(parents=True)
    (tracked / ".codex").mkdir()
    (tracked / ".codex" / "hooks").symlink_to("../.claude/hooks", target_is_directory=True)
    spelled = _session_claim_on(tmp_path, ".codex/**")
    r = _hook_in(tracked, tmp_path, file_path=".codex/hooks/x.py", extra_env=spelled)
    assert r.returncode == 2, r.stderr
    assert "CLAIM COLLISION" in r.stderr and "DURABLE" not in r.stderr, r.stderr


def test_hook_reads_a_nested_repository_for_a_lexical_file_behind_a_reported_link(tmp_path):
    """The file of the spelling that removes the dots can lie in a repository
    nested in the reported one, behind a reported directory that is a link.
    Since round 20 the resolved directory with the dots removed is answered
    on its own, and that route asks the nested repositories for the spelling
    above whenever the two files are one. They are not one here: the kernel's
    file and the third reading lie in the reported repository B, and the
    spelling above lands in C, a repository nested in B, where its claim is.
    The mutation check found that no test proved that ask (round 20)."""
    a = tmp_path / "A"
    _repository_with_row(a, None)
    (a / "vendor").mkdir()
    b = a / "vendor" / "B"
    _repository_with_row(b, None)
    (b / "sub" / "deep").mkdir(parents=True)
    (b / "vendor").mkdir()
    c = b / "vendor" / "C"
    _repository_with_row(c, "| T-16 | other_agent | 2026-12-01 | x.py | main |\n")
    (b / "lkB").symlink_to(b / "sub" / "deep", target_is_directory=True)

    # The kernel and the third reading write B/sub/vendor/C/x.py; the
    # spelling that removes the dots writes B/vendor/C/x.py, in C.
    r = _hook_in(a, tmp_path, payload_cwd=str(b / "lkB"), file_path="../vendor/C/x.py")
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr and "other_agent" in r.stderr, r.stderr


# ------------------------------------------ review round 21 (#102 A1, 6580ed0cc)


def test_hook_answers_for_the_path_as_it_is_spelled_through_a_link(tmp_path):
    """A path is answered for twice when a link is in it and no dots are: as
    the filesystem resolves it, and as it is spelled. A claim typed along the
    link covers the file by the second name only. The statement that asks
    for it was removed in round 20 as redundant, and with it gone an edit to
    `.codex/hooks/x.py` was granted beside a live claim on `.codex/**`,
    where `.codex/hooks` is a link to `../.claude/hooks`, the shape a
    repository tracks (exit 0; exit 2 before and after). The mutation check
    had said that no test proved the statement. It was right, and the
    survivor was explained away instead: this is the test (standards round
    21, P1)."""
    tracked = tmp_path / "tracked"
    _repository_with_row(tracked, "| T-17 | other_agent | 2026-12-01 | .codex/** | main |\n")
    (tracked / ".claude" / "hooks").mkdir(parents=True)
    (tracked / ".claude" / "hooks" / "x.py").write_text("x\n", encoding="utf-8")
    (tracked / ".codex").mkdir()
    (tracked / ".codex" / "hooks").symlink_to("../.claude/hooks", target_is_directory=True)

    r = _hook_in(tracked, tmp_path, file_path=".codex/hooks/x.py")
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr and "other_agent" in r.stderr, r.stderr
    # Spelled as the filesystem resolves it, the file is outside that claim.
    r = _hook_in(tracked, tmp_path, file_path=".claude/hooks/x.py")
    assert r.returncode == 0, r.stderr

    # A glob typed along a link.
    globbed = tmp_path / "globbed"
    _repository_with_row(globbed, "| T-17 | other_agent | 2026-12-01 | li*/** | main |\n")
    (globbed / "real").mkdir()
    (globbed / "link").symlink_to(globbed / "real", target_is_directory=True)
    r = _hook_in(globbed, tmp_path, file_path="link/x.py")
    assert r.returncode == 2, r.stderr
    assert "DURABLE CLAIM COLLISION" in r.stderr and "other_agent" in r.stderr, r.stderr
