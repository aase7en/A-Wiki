#!/usr/bin/env python3
"""check_agent_claim.py — PreToolUse: stop two agents building the same thing.

MANDATORY GATE. Blocks (exit 2) an Edit/Write that lands inside ANOTHER agent's
live work claim, and tells you who holds it, what they are building, which phase
they are in, and how to reach them.

Why it is a hard block and check_a_focus is only advisory
--------------------------------------------------------
check_a_focus guesses at intent ("you are in DESIGN but writing code") and can be
wrong, so it warns. This one asserts a fact ("zcode registered skills/awiki/** 20
minutes ago and is in IMPLEMENT"), and the cost of ignoring it is two agents
silently duplicating hours of work — which is exactly what happened on
2026-07-27 and is why this file exists.

Unclaimed work on a SHARED surface is a warning, not a block: claiming is the
habit being built, and blocking every first edit of a session would deadlock the
very tool needed to create the claim.

Escape hatches, all loud:
  HOOK_SKIP=check_agent_claim
  AWIKI_CLAIM_GATE=0
  AWIKI_AGENT=<name>          override the detected agent identity
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))

GATE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}

# Surfaces where two agents colliding is expensive and has actually happened.
# Editing these without a claim earns a warning; editing them inside someone
# else's claim is blocked.
SHARED_SURFACES = (
    "skills/", "scripts/skills_registry/", "scripts/hooks/", "scripts/lib/",
    "commands/", "agents/", "skills-registry.json", "AGENTS.md",
    ".claude/settings.json", ".codex/hooks.json",
)


class DurableClaimsUnavailable(RuntimeError):
    """Durable COLLAB.md exists but cannot be read, parsed or evaluated.
    Collapsing this to an empty claim set would hide foreign durable ownership
    (fail open); unknown durable authority is never permission to edit."""


def _utf8_streams() -> None:
    for s in (sys.stdin, sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            pass


def detect_agent() -> str:
    """Best-effort agent identity. Explicit override always wins."""
    explicit = os.environ.get("AWIKI_AGENT", "").strip()
    if explicit:
        return explicit
    for env, name in (
        ("ZCODE_SESSION_ID", "zcode"),
        ("CLAUDE_SESSION_ID", "claude"),
        ("CODEX_SESSION_ID", "codex"),
        ("GEMINI_SESSION_ID", "gemini"),
    ):
        if os.environ.get(env):
            return name
    return "unknown"


def is_shared_surface(path: str) -> bool:
    p = path.replace("\\", "/")
    if p.startswith("./"):
        p = p[2:]
    return p.startswith(SHARED_SURFACES)


def _authority_env() -> dict:
    """The child-git environment of the authority read (conductor.bridge)."""
    sys.path.insert(0, str(REPO_ROOT))
    from conductor.bridge import _authority_git_env
    return _authority_git_env()


def _git_toplevel(start: Path) -> Path | None:
    """Return this workspace's own Git root; never cross into a parent repo.

    Git runs with the environment the authority read uses. Inherited, a
    GIT_DIR or GIT_WORK_TREE resolves this workspace to another directory,
    and a directory with no claims in it is claim-free."""
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=str(start),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            env=_authority_env(),
        )
    except Exception:
        return None
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    try:
        return Path(proc.stdout.strip()).resolve()
    except (OSError, RuntimeError):
        return Path(proc.stdout.strip())


def _workspace_root(data: dict) -> Path:
    """Resolve authority at the payload workspace's own repo boundary."""
    cwd = data.get("cwd") if isinstance(data, dict) else None
    if not (isinstance(cwd, str) and cwd.strip()):
        return REPO_ROOT
    try:
        start = Path(cwd).resolve()
    except (OSError, RuntimeError):
        start = Path(cwd)
    git_root = _git_toplevel(start)
    # A nested Git repository is an authority boundary even when it has no
    # COLLAB.md. Non-Git workspaces likewise remain isolated to their cwd.
    return git_root if git_root is not None else start


def _durable_claims(workspace_root: Path | str | None = None) -> list[dict]:
    """Read durable claims from the payload repo, never from an unrelated brain.

    Two sources, both checked, so the hook has the same cross-worktree view as
    the writer (conductor.bridge._require_scope_disjoint):
      1. this checkout's COLLAB.md, and
      2. the accepted line (origin/main, else main), which every worktree of
         the repository shares.
    Without the second source a sibling worktree whose table predates a
    published claim would see no owner and let the edit through (#102).

    A missing COLLAB.md is intentional isolation (foreign workspace) and stays
    claim-free. A table that EXISTS but cannot be read, parsed or evaluated is
    a fail-closed condition: the durable authority is unevaluable, so
    ownership cannot be proven either way and edits must be denied, not
    allowed. Unevaluable includes a claim row that a stray line or a conflict
    marker has left outside the recognised table: the strict reader does not
    count it, and it is still a claim.

    AWIKI_DURABLE_CLAIMS_FILE still selects the first source (test seam). It is
    an environment surface on a safety check and should be retired together
    with the tests that depend on it; that is outside this claim's scope.
    """
    override = os.environ.get("AWIKI_DURABLE_CLAIMS_FILE", "").strip()
    root = Path(workspace_root) if workspace_root is not None else REPO_ROOT
    sys.path.insert(0, str(REPO_ROOT))
    local: list[dict] = []
    path = Path(override) if override else root / "COLLAB.md"
    if path.is_file():
        try:
            # Same strict reader as the durable writer: a wrong-width row is
            # unevaluable authority, never an invisible claim. A lenient read
            # once shifted a 3-cell foreign row so its scope became the
            # `claimed` column and the edit passed (fail-open).
            from conductor.state import (_parse_claims_strict_text,
                                         claims_table_defects, live_claims)
            text = path.read_text(encoding="utf-8-sig")
            local = live_claims(_parse_claims_strict_text(text))
            # Same content rule as the writer, on the same bytes. A row that
            # a stray line or a conflict marker has left outside the
            # recognised table is a claim the strict reader does not count;
            # allowing the edit then puts an agent on a scope that is taken.
            defects = claims_table_defects(text, "the checkout's claims table")
        except Exception as exc:
            raise DurableClaimsUnavailable(
                f"the claims file {path} cannot be read: {exc}") from exc
        if defects:
            raise DurableClaimsUnavailable(
                f"the claims file {path} cannot be evaluated: {defects[0]}")
    # An accepted line that carries no table yet is not an error here
    # (table_absent_ok=True): an adopted repository writes COLLAB.md before it
    # is ever committed, and a foreign repository has none at all. Those
    # workspaces stay claim-free. With that flag set the reader raises only
    # for an accepted line it cannot evaluate, and each such raise fails
    # closed: there is no message text that turns an unreadable table into an
    # empty one.
    try:
        from conductor import bridge as _bridge
        accepted = _bridge._authority_claims(root, table_absent_ok=True)
    except Exception as exc:
        raise DurableClaimsUnavailable(
            f"the claims on the accepted line cannot be read: {exc}") from exc
    return local + accepted


def _nearest_existing_directory(path: Path) -> Path:
    """The nearest directory at or above ``path`` that exists: an edit may
    create its file, and git is asked about a directory that is there."""
    start = path.parent
    while not start.is_dir() and start != start.parent:
        start = start.parent
    return start


def _workspace_for(file_path: str, workspace_root: Path) -> Path:
    """The workspace an edit belongs to.

    Normally the one resolved from the reported working directory. An
    absolute path can lie outside it: the edit was reported from another
    directory, or it lands in another repository. The edit is governed by
    the repository it lands in, so the workspace is then taken from the file.
    """
    if not file_path or not Path(file_path).is_absolute():
        return workspace_root
    try:
        Path(file_path).resolve().relative_to(workspace_root.resolve())
        return workspace_root
    except (OSError, RuntimeError, ValueError):
        pass
    own = _git_toplevel(_nearest_existing_directory(Path(file_path)))
    try:
        if own is not None:
            Path(file_path).resolve().relative_to(own)
            return own
    except (OSError, RuntimeError, ValueError):
        pass
    return workspace_root


def _relative_path(file_path: str, workspace_root: Path | str | None = None) -> str:
    """The path an edit lands on, relative to the workspace and resolved.

    An edit lands on one path however it is spelled: absolute, or relative
    with `..` in it. Matching the spelling instead of the path matched
    nothing, and the edit went through on a claimed scope. A path outside the
    workspace is returned as spelled, for the caller to see.
    """
    raw = (file_path or "").replace("\\", "/")
    root = Path(workspace_root) if workspace_root is not None else REPO_ROOT
    if raw:
        try:
            candidate = (Path(file_path) if Path(file_path).is_absolute()
                         else root / file_path)
            resolved = candidate.resolve().relative_to(root.resolve())
            return resolved.as_posix()
        except (OSError, RuntimeError, ValueError):
            pass
    return raw[2:] if raw.startswith("./") else raw


def _scope_covers(scope: str, rel: str) -> bool:
    """Whether the scopes of one claim cover a path, by the writer's own
    rule.

    The writer compares a scope with a path in lower case on both sides
    (conductor.bridge._scope_pattern and _may_overlap). The hook compared
    them as spelled, so a scope published as `Scripts/**` covered nothing
    here, and the edit the writer refuses to grant was allowed through. A
    scope the writer cannot check safely covers nothing here either.
    """
    from conductor.bridge import _may_overlap, _scope_pattern

    path = _scope_pattern(rel)
    if path is None:
        return False
    return any(_may_overlap(path, pattern)
               for pattern in map(_scope_pattern, re.split(r"[;,]", scope))
               if pattern is not None)


def _durable_collision(file_path: str, agent: str,
                       workspace_root: Path | str | None = None,
                       claims: list[dict] | None = None) -> dict | None:
    """The live claim of another owner that covers this path.

    ``claims`` is the list the caller read; it is read here when none is
    given."""
    rel = _relative_path(file_path, workspace_root)
    for claim in _durable_claims(workspace_root) if claims is None else claims:
        if claim.get("agent", "").strip().lower() == agent.strip().lower():
            continue
        if _scope_covers(claim.get("scope", ""), rel):
            return claim
    return None


def _has_own_durable_claim(file_path: str, agent: str,
                            workspace_root: Path | str | None = None,
                            claims: list[dict] | None = None) -> bool:
    """Whether the agent's own live claim covers this path (``claims`` as in
    `_durable_collision`)."""
    rel = _relative_path(file_path, workspace_root)
    for claim in _durable_claims(workspace_root) if claims is None else claims:
        if claim.get("agent", "").strip().lower() != agent.strip().lower():
            continue
        if _scope_covers(claim.get("scope", ""), rel):
            return True
    return False


def main() -> int:
    _utf8_streams()

    if os.environ.get("AWIKI_CLAIM_GATE", "1") == "0":
        sys.stderr.write("🤝 Claim gate: BYPASSED (AWIKI_CLAIM_GATE=0)\n")
        return 0
    if "check_agent_claim" in os.environ.get("HOOK_SKIP", ""):
        sys.stderr.write("🤝 Claim gate: BYPASSED (HOOK_SKIP)\n")
        return 0

    try:
        data = json.load(sys.stdin)
    except Exception:
        return 0

    if data.get("tool_name", "") not in GATE_TOOLS:
        return 0
    file_path = (data.get("tool_input") or {}).get("file_path", "")
    if not file_path:
        return 0

    try:
        import agent_claims as ac
    except Exception:
        ac = None

    me = detect_agent()
    workspace_root = _workspace_for(file_path, _workspace_root(data))
    relative_path = _relative_path(file_path, workspace_root)

    try:
        other = ac.collision(relative_path, agent=me) if ac is not None else None
    except Exception:
        other = None

    if other:
        mins = max(0, int((other["lease_until"] - __import__("time").time()) / 60))
        sys.stderr.write(
            f"🛑 CLAIM COLLISION — `{other['agent']}` กำลังทำงานบนไฟล์นี้อยู่\n\n"
            f"  ไฟล์ที่จะแก้ : {file_path}\n"
            f"  ผู้ถือ claim : {other['agent']}  (phase: {other['phase']}, เหลือ {mins} นาที)\n"
            f"  เขากำลังทำ  : {other['goal']}\n"
            f"  scope       : {', '.join(other['scope'])}\n\n"
            f"ทางเลือก:\n"
            f"  1. คุยก่อน  → MCP `bb_post` to=\"{other['agent']}\" บอกว่าจะแตะอะไร\n"
            f"  2. รอ       → MCP `claim_list` ดูว่าปล่อยหรือยัง\n"
            f"  3. แก้ที่อื่น → เลือกไฟล์ที่ไม่อยู่ใน scope เขา\n"
            f"  4. ถ้าแน่ใจว่าไม่ชน → HOOK_SKIP=check_agent_claim (บันทึกเหตุผลด้วย)\n\n"
            f"เหตุผลที่ block: 2026-07-27 มี agent 2 ตัวสร้าง intent-router ตัวเดียวกัน\n"
            f"พร้อมกันหลายชั่วโมงโดยไม่รู้ตัว — gate นี้มีไว้กันเรื่องนั้นซ้ำ\n"
        )
        return 2

    try:
        # The durable claims are read ONCE per edit, and the same list answers
        # both questions below. Read per question, an edit on a shared
        # surface without a claim of its own cost two reads of each source.
        claims = _durable_claims(workspace_root)
        durable_other = _durable_collision(file_path, me, workspace_root, claims)
        if durable_other:
            sys.stderr.write(
                f"🛑 DURABLE CLAIM COLLISION — {durable_other['agent']} owns this surface\n\n"
                f"  file        : {file_path}\n"
                f"  task        : {durable_other['chunk']}\n"
                f"  branch      : {durable_other['branch']}\n"
                f"  scope       : {durable_other['scope']}\n"
                "  authority   : COLLAB.md/Git (canonical durable claim)\n"
            )
            return 2

        # Unclaimed work on a shared surface — nudge, do not block.
        if is_shared_surface(relative_path):
            try:
                mine = [c for c in ac.live() if c.get("agent") == me]
            except Exception:
                mine = []
            if not mine and not _has_own_durable_claim(file_path, me, workspace_root, claims):
                sys.stderr.write(
                    f"🤝 ยังไม่ได้ประกาศ claim — กำลังแก้ shared surface ({file_path})\n"
                    f"   agent อื่นจะไม่รู้ว่าคุณทำอะไรอยู่ และอาจทำซ้ำ\n"
                    f"   หา exact task_id จาก WO/COLLAB ก่อน แล้วประกาศ: "
                    f"MCP `claim_acquire` task_id=\"<WO-ID>\" agent=\"{me}\" "
                    f"scope=[...] goal=\"<done criteria>\"\n"
                )
    except DurableClaimsUnavailable as exc:
        # Durable authority that exists and cannot be evaluated: deny typed,
        # fail closed. The reason is the reader's, passed on as it is, so the
        # repair is a matter of reading it. This path fires when the
        # checkout's table or the accepted line cannot be evaluated: a
        # wrong-width row, a conflict marker, a claim row outside the
        # recognised table, or a repository state the reader refuses. A
        # workspace with no table anywhere stays claim-free.
        sys.stderr.write(
            "🛑 DURABLE_CLAIMS_UNREADABLE — the durable claims cannot be read,\n"
            "  so claim ownership cannot be evaluated; failing closed.\n\n"
            f"  file  : {file_path}\n"
            f"  cause : {exc}\n"
            "  fix   : repair what the cause names (the claims table, or the\n"
            "         repository state that holds it).\n"
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
