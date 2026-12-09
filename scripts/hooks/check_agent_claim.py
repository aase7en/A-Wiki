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

import fnmatch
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
    """Durable COLLAB.md exists but cannot be read/parsed. Collapsing this to
    an empty claim set would hide foreign durable ownership (fail open);
    unknown durable authority is never permission to edit."""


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


def _git_toplevel(start: Path) -> Path | None:
    """Return this workspace's own Git root; never cross into a parent repo."""
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=str(start),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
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
    claim-free. A table that EXISTS but cannot be read or parsed is a
    fail-closed condition: the durable authority is unevaluable, so ownership
    cannot be proven either way and edits must be denied, not allowed.

    AWIKI_DURABLE_CLAIMS_FILE still selects the first source (test seam). It is
    an environment surface on a safety check and should be retired together
    with the tests that depend on it; that is outside this claim's scope.
    """
    override = os.environ.get("AWIKI_DURABLE_CLAIMS_FILE", "").strip()
    root = Path(workspace_root) if workspace_root is not None else REPO_ROOT
    local: list[dict] = []
    path = Path(override) if override else root / "COLLAB.md"
    if path.is_file():
        try:
            sys.path.insert(0, str(REPO_ROOT))
            # Same strict reader as the durable writer: a wrong-width row is
            # unevaluable authority, never an invisible claim. A lenient read
            # once shifted a 3-cell foreign row so its scope became the
            # `claimed` column and the edit passed (fail-open).
            from conductor.state import parse_claims_strict
            local = _live_only(parse_claims_strict(path))
        except Exception as exc:
            raise DurableClaimsUnavailable(
                f"existing durable claims file is unreadable/unparseable: {path}") from exc
    try:
        sys.path.insert(0, str(REPO_ROOT))
        from conductor import bridge as _bridge
        accepted = _bridge._authority_claims(root, table_absent_ok=True)
    except Exception as exc:
        # An accepted line that simply carries no table yet is not an error
        # here (table_absent_ok=True): an adopted repository writes COLLAB.md
        # before it is ever committed, and a foreign repository has none at
        # all. Those workspaces must stay claim-free, not have every edit
        # denied. A resolved line whose table is UNREADABLE still fails closed.
        if "AUTHORITY_TABLE_ABSENT" in str(exc):
            accepted = []
        else:
            raise DurableClaimsUnavailable(
                f"accepted claims table is unreadable/unparseable: {exc}") from exc
    return local + accepted


def _live_only(claims: list[dict]) -> list[dict]:
    """Drop retired rows; never infer release from anything but the exact marker.

    Retired = `_`-prefixed placeholder (the reader's own rule) or the exact
    dated historical marker defined once in conductor.bridge._DONE_MARKER:
    `✅ DONE YYYY-MM-DD:` or `✅ **DONE YYYY-MM-DD:` (the two forms
    found in COLLAB.md). A bracketed `[**]` is NOT a historical form and
    does NOT release. Branch spelling (`*-done`), lowercase "done", a scope
    of `done`, or DONE without a date are NOT release.
    """
    from conductor.bridge import _DONE_MARKER
    live = []
    for claim in claims:
        chunk = str(claim.get("chunk", "")).strip()
        if chunk.startswith("_") or _DONE_MARKER.match(chunk):
            continue
        live.append(claim)
    return live


def _relative_path(file_path: str, workspace_root: Path | str | None = None) -> str:
    raw = (file_path or "").replace("\\", "/")
    root = Path(workspace_root) if workspace_root is not None else REPO_ROOT
    try:
        candidate = Path(file_path)
        if candidate.is_absolute():
            resolved = candidate.resolve().relative_to(root.resolve())
            return resolved.as_posix()
    except (OSError, RuntimeError, ValueError):
        pass
    return raw[2:] if raw.startswith("./") else raw


def _durable_collision(file_path: str, agent: str,
                       workspace_root: Path | str | None = None) -> dict | None:
    rel = _relative_path(file_path, workspace_root)
    for claim in _durable_claims(workspace_root):
        if claim.get("agent", "").strip().lower() == agent.strip().lower():
            continue
        scopes = [s.strip() for s in re.split(r"[;,]", claim.get("scope", "")) if s.strip()]
        if any(fnmatch.fnmatch(rel, scope.replace("\\", "/")) for scope in scopes):
            return claim
    return None


def _has_own_durable_claim(file_path: str, agent: str,
                           workspace_root: Path | str | None = None) -> bool:
    rel = _relative_path(file_path, workspace_root)
    for claim in _durable_claims(workspace_root):
        if claim.get("agent", "").strip().lower() != agent.strip().lower():
            continue
        scopes = [s.strip() for s in re.split(r"[;,]", claim.get("scope", "")) if s.strip()]
        if any(fnmatch.fnmatch(rel, scope.replace("\\", "/")) for scope in scopes):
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
    workspace_root = _workspace_root(data)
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
        durable_other = _durable_collision(file_path, me, workspace_root)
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
            if not mine and not _has_own_durable_claim(file_path, me, workspace_root):
                sys.stderr.write(
                    f"🤝 ยังไม่ได้ประกาศ claim — กำลังแก้ shared surface ({file_path})\n"
                    f"   agent อื่นจะไม่รู้ว่าคุณทำอะไรอยู่ และอาจทำซ้ำ\n"
                    f"   หา exact task_id จาก WO/COLLAB ก่อน แล้วประกาศ: "
                    f"MCP `claim_acquire` task_id=\"<WO-ID>\" agent=\"{me}\" "
                    f"scope=[...] goal=\"<done criteria>\"\n"
                )
    except DurableClaimsUnavailable:
        # Existing-but-unevaluable durable authority: deny typed, fail closed.
        # (A workspace with NO COLLAB.md stays isolated; this path fires only
        # when a durable claims file exists and cannot be read/parsed.)
        sys.stderr.write(
            "🛑 DURABLE_CLAIMS_UNREADABLE — existing durable claims file cannot be\n"
            "  read/parsed, so claim ownership cannot be evaluated; failing closed.\n\n"
            f"  file : {file_path}\n"
            "  fix  : repair the durable claims file (encoding/format), or point\n"
            "         AWIKI_DURABLE_CLAIMS_FILE at the correct workspace file.\n"
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
