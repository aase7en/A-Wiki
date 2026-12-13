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
import subprocess
import sys
import unicodedata
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))

GATE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}

#: What the hook says when the payload names no edit it can read.
_UNREADABLE_PAYLOAD = ("🤝 Claim gate: the payload names no edit this hook can read; "
                       "nothing was checked.\n")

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
    """The environment of every git process that reads the claims
    (`conductor.state.git_environment`)."""
    sys.path.insert(0, str(REPO_ROOT))
    from conductor.state import git_environment
    return git_environment()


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


def _reported_directory(data: dict) -> Path:
    """The working directory the payload reports: the directory a relative
    path is counted from."""
    cwd = data.get("cwd") if isinstance(data, dict) else None
    if not (isinstance(cwd, str) and cwd.strip()):
        return REPO_ROOT
    try:
        return Path(cwd).resolve()
    except (OSError, RuntimeError):
        return Path(cwd)


def _spelled_directory(data: dict) -> Path:
    """The working directory the payload reports, as it is spelled. A
    harness that joins it with a relative path and removes the dots without
    resolving anything writes the file this spelling names. Through a link
    that is another file than the one the filesystem resolves it to. A
    relative directory is made absolute without removing its dots: spelled
    `lk/..`, it is that, and not the directory it names."""
    cwd = data.get("cwd") if isinstance(data, dict) else None
    if not (isinstance(cwd, str) and cwd.strip()):
        return REPO_ROOT
    return Path(cwd) if Path(cwd).is_absolute() else Path(os.path.join(os.getcwd(), cwd))


def _reported_workspace(data: dict) -> tuple[Path, bool]:
    """The repository of the reported working directory, and whether it is
    a Git worktree.

    The workspace is taken from the payload's working directory at its own
    repository boundary: the top level of the repository that directory is
    in. A nested Git repository is an authority boundary even when it has
    no COLLAB.md. A directory in no repository is reported as itself and as
    no worktree: it may hold several checkouts, and an edit in one of them
    belongs to that checkout.
    """
    cwd = data.get("cwd") if isinstance(data, dict) else None
    if not (isinstance(cwd, str) and cwd.strip()):
        return REPO_ROOT, True
    start = _reported_directory(data)
    git_root = _git_toplevel(start)
    if git_root is not None:
        return git_root, True
    return start, False


def _workspace_root(data: dict) -> Path:
    """Resolve authority at the payload workspace's own repo boundary."""
    return _reported_workspace(data)[0]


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


def _landing_path(file_path: str, directory: Path | str | None = None) -> str:
    """The path an edit lands on, spelled absolute.

    An absolute path is taken as given. A relative path is measured from the
    working directory the payload reports: it may stay inside the repository
    of that directory, or leave it with `..`.
    """
    if not file_path or Path(file_path).is_absolute():
        return file_path
    root = Path(directory) if directory is not None else REPO_ROOT
    return str(root / file_path)


def _inside(path: Path, root: Path) -> bool:
    """Whether ``path`` lands inside ``root``, once both are resolved."""
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except (OSError, RuntimeError, ValueError):
        return False


def _workspace_for(file_path: str, workspace_root: Path,
                   workspace_is_repository: bool = True) -> Path:
    """The workspace an edit belongs to: the one it lands in.

    Normally the one resolved from the reported working directory. A path
    can land outside it: an absolute path given from another directory, or a
    relative one that leaves the workspace with `..` and lands in a sibling
    worktree. The edit is governed by the repository it lands in, so the
    workspace is then taken from the file. The same holds for a path inside
    a reported directory that is no repository: the checkout it lands in
    holds the claims. A repository inside a reported worktree adds its own
    claims: the reported worktree governs the path and so does every
    repository between it and the path (`_nested_workspaces`).
    """
    landing = Path(_landing_path(file_path, workspace_root))
    if workspace_is_repository and _inside(landing, workspace_root):
        return workspace_root
    own = _git_toplevel(_nearest_existing_directory(landing))
    try:
        if own is not None:
            landing.resolve().relative_to(own)
            return own
    except (OSError, RuntimeError, ValueError):
        pass
    return workspace_root


def _nested_workspaces(file_path: str, outer: Path) -> list[Path]:
    """The repositories inside ``outer`` that hold the landing, the nearest
    first; none when the landing lies in no repository inside it.

    A repository can sit inside another one (a vendor checkout, a
    submodule), and inside that one again. Each keeps its own live claims
    in its own COLLAB.md, and a path is governed by every repository it
    lies in: the reported workspace reads its table for its own part, and
    each repository between it and the path reads its own. The repositories
    are found from the landing's directory up to ``outer`` by the `.git`
    entry every checkout has (a directory, or a file for a submodule or a
    worktree); ``outer`` itself is not returned, and nothing above it is
    looked at. ``outer`` is told from the directories above the landing by
    the files themselves, so a workspace typed in another case, or through
    another mount point, is still found; a landing that is not inside it
    is in no repository inside it. A directory that cannot be asked, or a
    landing whose first existing directory cannot be located, raises:
    which repositories hold the path is then unknown, and unknown is no
    permission.
    """
    landing = Path(_landing_path(file_path, outer))
    try:
        current = _nearest_existing_directory(landing).resolve()
        root = outer.resolve()
    except (OSError, RuntimeError, ValueError) as exc:
        raise DurableClaimsUnavailable(
            f"the repository of the path cannot be determined: "
            f"{landing} cannot be reached: {exc}") from exc
    on_the_way: list[Path] = []
    node = current
    while not _same_directory(node, root):
        on_the_way.append(node)
        if node == node.parent:
            return []
        node = node.parent
    roots: list[Path] = []
    for directory in on_the_way:
        try:
            nested = (directory / ".git").exists()
        except OSError as exc:
            raise DurableClaimsUnavailable(
                f"the repository of the path cannot be determined: "
                f"{directory} cannot be asked: {exc}") from exc
        if nested:
            roots.append(directory)
    return roots


def _same_directory(one: Path, other: Path) -> bool:
    """Whether two spellings name one directory, by the files themselves."""
    try:
        return os.path.samefile(one, other)
    except OSError:
        return False


def _scope_spellings(file_path: str, root: Path) -> list[str]:
    """The path of one file as a scope spells it, relative to the repository
    ``root``: as the filesystem resolves it, and as it is spelled when that
    is another name of the same file. A claim typed along a link covers the
    file by the second; one typed where the link leads, by the first. Empty
    for a file outside that repository."""
    spellings: list[str] = []
    for candidate in (_relative_path(file_path, root),
                      _spelled_relative_path(file_path, root)):
        if (not candidate or os.path.isabs(candidate) or candidate == ".."
                or candidate.startswith("../")):
            continue
        if candidate not in spellings:
            spellings.append(candidate)
    return spellings


def _nested_collision(file_path: str, agent: str, outer: Path
                      ) -> tuple[dict, str | None] | None:
    """The first live claim of another owner among the repositories inside
    ``outer`` that hold the path, the nearest repository first; None when
    there is none. A table that cannot be read raises, as the workspace's
    own table does."""
    for root in _nested_workspaces(file_path, outer):
        collision = _durable_collision(
            file_path, agent, root, _durable_claims(root),
            spelled=_spelled_relative_path(file_path, root))
        if collision is not None:
            return collision
    return None


def _relative_in_another_case(landing: Path, root: Path) -> str | None:
    """The path relative to the workspace when it is typed in another
    case, or None when it is not inside the workspace.

    On a case-insensitive filesystem `Path.resolve()` keeps the case a path
    is typed in, while git reports the workspace with the case the disk
    spells it in. `relative_to` then fails. The filesystem is asked instead
    whether the directory the path starts in is the workspace; when it is,
    the path is inside it whatever the case (the scopes are compared
    without case, as the writer compares them).
    """
    try:
        parts = landing.resolve().parts
        base = root.parts
        if len(parts) <= len(base):
            return None
        if not os.path.samefile(Path(*parts[:len(base)]), root):
            return None
    except OSError:
        return None
    return "/".join(parts[len(base):])


def _relative_path(file_path: str, workspace_root: Path | str | None = None) -> str:
    """The path an edit lands on, relative to the workspace and resolved.

    An edit lands on one path however it is spelled: absolute, or relative
    with `..` in it. Matching the spelling instead of the path matched
    nothing, and the edit went through on a claimed scope. A path that
    cannot be made relative by resolving it is outside the workspace, or
    the workspace is typed in another case than the path is: the filesystem
    is asked about that (`_relative_in_another_case`). A path outside is
    returned as spelled, and matches no scope, which is right: the claims
    of this workspace do not reach it.
    """
    raw = (file_path or "").replace("\\", "/")
    root = Path(workspace_root) if workspace_root is not None else REPO_ROOT
    if raw:
        landing = Path(_landing_path(file_path, root))
        try:
            return landing.resolve().relative_to(root.resolve()).as_posix()
        except (OSError, RuntimeError, ValueError):
            pass
        other_case = _relative_in_another_case(landing, root)
        if other_case is not None:
            return other_case
    return raw[2:] if raw.startswith("./") else raw


def _scope_covers(scope: str, rel: str, root: Path | None = None) -> bool:
    """Whether the scopes of one claim cover a path, by the writer's own
    rule.

    The writer compares a scope with a path in one case and in one Unicode
    form on both sides (conductor.bridge._scope_pattern). The hook compared
    them as spelled, so a scope published as `Scripts/**` covered nothing
    here, and the edit the writer refuses to grant was allowed through. A
    scope that cannot be checked covers nothing here; `_scope_problem`
    names it, and the caller refuses the edit on it.

    The path is a name, not a pattern: it is matched against each scope
    with `fnmatchcase` in that one case and Unicode form. A name the rule
    refuses (a colon, a control character, a part ending with a dot or a
    space, a leading `~`) is still a file, and a claim on it can only be
    published as a glob (`x[.]`, `x[ ]`, `[~]x`); matching the name as it
    is finds that glob. A scope ending `/**` covers the directory itself
    too, as the writer's overlap rule reads it. The path arrives resolved;
    the scope items are asked about the repository (`root`) as the writer
    asks.

    A path outside the workspace is returned by `_relative_path` as
    spelled; it matches no scope here. `fnmatch` lets `*` cross `/`, and a
    path claim `*.py` matched an absolute outside path before this guard:
    a false deny, no false grant. Whether a path is outside is decided on
    its spelling, before a backslash is read as a separator: where a
    backslash is a character of a name, `..\\x.py` is a file of the
    workspace, and reading it as a parent path first let an edit beside a
    live claim through. Inside, the path takes the writer's one reading
    (`conductor.bridge._scope_pattern`): a backslash separates directories
    on every platform, so a scope typed on Windows names the same files
    here, and a claim on `a\\x.py` covers the file of that name.
    """
    from fnmatch import fnmatchcase

    from conductor.bridge import _scope_pattern
    from conductor.state import _scope_items

    raw = rel
    if os.path.isabs(raw) or raw == ".." or raw.startswith("../"):
        return False
    literal = unicodedata.normalize("NFC", raw.replace("\\", "/")).casefold()
    if not literal or literal == ".":
        return False
    for item in _scope_items(scope):
        try:
            pattern = _scope_pattern(item, root)
        except OSError:
            # A path that cannot be walked covers nothing here; `_scope_problem`
            # names it, and the caller refuses the edit on it.
            continue
        if pattern is None:
            continue
        if fnmatchcase(literal, pattern):
            return True
        if pattern.endswith("/**") and fnmatchcase(literal, pattern[:-3]):
            return True
    return False


def _spelled_relative_path(file_path: str, workspace_root: Path) -> str | None:
    """The path a harness that removes `..` lexically would write, relative to
    the workspace, or None when that is outside the workspace.

    The hook evaluates a path as the filesystem resolves it, symbolic links
    included. A harness that removes `..` lexically writes another file:
    behind a link to a directory outside the repository,
    `link/../scripts/lib/foo.py` is a path outside for the hook and
    `scripts/lib/foo.py` for such a harness.

    The workspace may be spelled another way than the path is
    (`/var` and `/private/var` are one directory on macOS): `relative_to`
    then fails on two spellings of one place, and the two spellings need
    not have the same number of parts. The filesystem is asked which cut of
    the path is the workspace, from the longest to the shortest, and the
    path is inside when one cut is: what is left is relative to it.
    """
    spelled = Path(os.path.normpath(str(file_path)))
    root = Path(os.path.normpath(str(workspace_root)))
    try:
        return spelled.relative_to(root).as_posix()
    except ValueError:
        pass
    parts = spelled.parts
    for cut in range(len(parts) - 1, 0, -1):
        try:
            if os.path.samefile(Path(*parts[:cut]), root):
                return "/".join(parts[cut:])
        except OSError:
            continue
    return None


def _durable_collision(file_path: str, agent: str, workspace_root: Path,
                       claims: list[dict],
                       spelled: str | None = None) -> tuple[dict, str | None] | None:
    """The live claim of another owner, among the claims the caller read,
    that covers this path or whose scope cannot be checked; with the reason
    the scope cannot be checked, when it cannot.

    The writer refuses to publish beside a live claim whose scope is empty,
    absolute, written as Markdown, or passes through a symbolic link of the
    repository: the two cannot be proven apart. The hook compared what it
    could and let the edit through, on a scope the claim may own. It asks
    the writer's own question now (`conductor.bridge._scope_problem`), with
    the workspace for the repository, so the two cannot disagree. The
    claims are asked in turn, and the first that covers one of the
    spellings of the path, or whose scope cannot be checked, is returned
    with the reason.

    ``spelled`` is the same path with `..` and `.` removed lexically and
    symbolic links left in place (`_spelled_relative_path`): the file a
    harness that removes `..` lexically writes. When it differs from the
    path the hook resolved, both are answered for.
    """
    from conductor.bridge import _scope_problem

    paths = list(dict.fromkeys(
        path for path in (_relative_path(file_path, workspace_root), spelled) if path))
    for rel in paths:
        for claim in claims:
            if claim.get("agent", "").strip().lower() == agent.strip().lower():
                continue
            scope = claim.get("scope", "")
            problem = _scope_problem(scope, workspace_root)
            if problem is not None or _scope_covers(scope, rel, workspace_root):
                return claim, problem
    return None


def _has_own_durable_claim(file_path: str, agent: str, workspace_root: Path,
                           claims: list[dict]) -> bool:
    """Whether the agent's own live claim, among the claims the caller read,
    covers this path."""
    rel = _relative_path(file_path, workspace_root)
    for claim in claims:
        if claim.get("agent", "").strip().lower() != agent.strip().lower():
            continue
        if _scope_covers(claim.get("scope", ""), rel, workspace_root):
            return True
    return False


def _session_spellings(landing: str, workspace_root: Path, kernel_lexical: str,
                       kernel_lexical_root: Path, lexical: str, lexical_root: Path,
                       lexical_differs: bool) -> list[str]:
    """Every file the edit can write, each as a session claim spells a
    scope: relative to the repository its holder works in.

    Asked for the kernel's file alone, relative to the reported repository
    and by one name, a session claim on a file a lexical spelling writes, on
    a file of a repository nested in the reported one, or on a link's own
    spelling, was not seen. Each file is asked for relative to every
    repository whose durable claims are asked for it (its own, then every
    repository between that one and the file), and by both of its names when
    a link makes it two (`_scope_spellings`). A directory that cannot be
    asked on the way raises `DurableClaimsUnavailable`, as it does for the
    durable claims.
    """
    spellings: list[str] = []
    readings = ((landing, workspace_root, True),
                (kernel_lexical, kernel_lexical_root, kernel_lexical != landing),
                (lexical, lexical_root, lexical_differs))
    for candidate, root, asked in readings:
        if not asked:
            continue
        for governing in [root] + _nested_workspaces(candidate, root):
            for spelling in _scope_spellings(candidate, governing):
                if spelling not in spellings:
                    spellings.append(spelling)
    return spellings


def _refuse_durable_unreadable(exc: Exception, file_path: str) -> None:
    """Durable authority that exists and cannot be evaluated: deny typed,
    fail closed. The reason is the reader's, passed on as it is, so the
    repair is a matter of reading it. This fires when the checkout's table
    or the accepted line cannot be evaluated (a wrong-width row, a conflict
    marker, a claim row outside the recognised table, a repository state the
    reader refuses), or when a directory on the way to a file cannot be
    asked. A workspace with no table anywhere stays claim-free."""
    sys.stderr.write(
        "🛑 DURABLE_CLAIMS_UNREADABLE — the durable claims cannot be read,\n"
        "  so claim ownership cannot be evaluated; failing closed.\n\n"
        f"  file  : {file_path}\n"
        f"  cause : {exc}\n"
        "  fix   : repair what the cause names (the claims table, or the\n"
        "         repository state that holds it).\n"
    )


def _refuse_authority_unexpected(exc: Exception, file_path: str) -> None:
    """Anything else the authority read raised is unknown authority too. It
    left the hook with exit 1 and a traceback, which is neither the code
    that allows an edit nor the code that denies one, and a harness that
    starts this file itself may take as no block."""
    sys.stderr.write(
        "🛑 DURABLE_CLAIMS_UNREADABLE — the durable claims cannot be read,\n"
        "  so claim ownership cannot be evaluated; failing closed.\n\n"
        f"  file  : {file_path}\n"
        f"  cause : {type(exc).__name__}: {exc}\n"
    )


def _refuse_session_claim(other: object, file_path: str) -> None:
    """The edit lands inside a live session claim of another agent: denied.
    The claim is described as far as its row allows. Built from the fields
    of the row without a guard, a damaged row raised out of the hook (exit 1
    and a traceback, which a harness may take as no block)."""
    holder = other.get("agent") if isinstance(other, dict) else None
    holder = holder if isinstance(holder, str) and holder else "another agent"
    sys.stderr.write(
        f"🛑 CLAIM COLLISION — `{holder}` กำลังทำงานบนไฟล์นี้อยู่\n\n"
        f"  ไฟล์ที่จะแก้ : {file_path}\n"
    )
    try:
        mins = max(0, int((other["lease_until"] - __import__("time").time()) / 60))
        sys.stderr.write(
            f"  ผู้ถือ claim : {holder}  (phase: {other['phase']}, เหลือ {mins} นาที)\n"
            f"  เขากำลังทำ  : {other['goal']}\n"
            f"  scope       : {', '.join(other['scope'])}\n\n"
        )
    except Exception as exc:
        sys.stderr.write(
            "  note        : the claim's row in the session store cannot be\n"
            f"  described ({type(exc).__name__}: {exc}); the edit is denied all the same\n\n"
        )
    sys.stderr.write(
        f"ทางเลือก:\n"
        f"  1. คุยก่อน  → MCP `bb_post` to=\"{holder}\" บอกว่าจะแตะอะไร\n"
        f"  2. รอ       → MCP `claim_list` ดูว่าปล่อยหรือยัง\n"
        f"  3. แก้ที่อื่น → เลือกไฟล์ที่ไม่อยู่ใน scope เขา\n"
        f"  4. ถ้าแน่ใจว่าไม่ชน → HOOK_SKIP=check_agent_claim (บันทึกเหตุผลด้วย)\n\n"
        f"เหตุผลที่ block: 2026-07-27 มี agent 2 ตัวสร้าง intent-router ตัวเดียวกัน\n"
        f"พร้อมกันหลายชั่วโมงโดยไม่รู้ตัว — gate นี้มีไว้กันเรื่องนั้นซ้ำ\n"
    )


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
    # An envelope this hook cannot read names no edit it can evaluate, as a
    # payload that is not JSON does. It raised out of the hook instead (exit
    # 1, a traceback) when the payload was a list, a string or a number, or
    # when `tool_name` or `tool_input` was not what a harness sends.
    if not isinstance(data, dict):
        return 0
    tool_name = data.get("tool_name")
    tool_input = data.get("tool_input")
    if not isinstance(tool_name, str) or not isinstance(tool_input, dict):
        sys.stderr.write(_UNREADABLE_PAYLOAD)
        return 0
    if tool_name not in GATE_TOOLS:
        return 0
    # NotebookEdit names the file it edits `notebook_path`; the other gated
    # tools name it `file_path`. Read under one name only, a notebook edit
    # returned here with no check at all.
    file_path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
    if not isinstance(file_path, str):
        sys.stderr.write(_UNREADABLE_PAYLOAD)
        return 0
    if not file_path:
        return 0

    try:
        import agent_claims as ac
    except Exception:
        ac = None

    me = detect_agent()
    try:
        reported, reported_is_repository = _reported_workspace(data)
        # A relative path is counted from the working directory the payload
        # reports: that is what a harness means by it. It was counted from
        # the top level of that directory's repository. With `..` in it, the
        # path then landed outside the repository here and inside a
        # published scope for the tool, and the edit went through.
        landing = _landing_path(file_path, _reported_directory(data))
        workspace_root = _workspace_for(landing, reported, reported_is_repository)
        relative_path = _relative_path(landing, workspace_root)
        # The same edit with `..` removed lexically can be a file of another
        # repository: with `A/link` pointing at `B/sub`,
        # `link/../scripts/lib/foo.py` resolves into B and is written into A.
        # That landing is answered for in A, whose claims govern it. The
        # file is formed from the reported directory as it is spelled: a
        # harness that joins it without resolving it, and then removes the
        # dots, writes that file also when the directory is a link and the
        # dots cross it.
        spelled_landing = _landing_path(file_path, _spelled_directory(data))
        lexical = os.path.normpath(spelled_landing)
        # Another file only when removing the dots changed the spelling. A
        # directory spelled through a link that the dots do not cross names
        # one file, and it is not asked for twice.
        lexical_differs = lexical != spelled_landing
        lexical_root = _workspace_for(
            lexical, reported, reported_is_repository)
        # A third file: the resolved directory with the dots removed. A
        # harness that resolves the reported directory first, and then
        # removes the dots, writes it. It can lie in another repository than
        # the kernel's file does.
        kernel_lexical = os.path.normpath(landing)
        kernel_lexical_root = _workspace_for(
            kernel_lexical, reported, reported_is_repository)
    except Exception as exc:
        # A path this hook cannot evaluate: denied, with the reason. It
        # raised out of the hook instead (a NUL byte in the path, say), and
        # exit 1 is neither the code that allows an edit nor the code that
        # denies one.
        sys.stderr.write(
            "🛑 EDIT_PATH_UNREADABLE — the path of this edit cannot be evaluated,\n"
            "  so claim ownership cannot be evaluated either; failing closed.\n\n"
            f"  file  : {file_path!r}\n"
            f"  cause : {exc}\n"
        )
        return 2

    # The session claims are asked first, so that an edit inside one of them
    # is refused as that. A directory that cannot be asked on the way to a
    # file refuses the edit here as it does below, with the same words.
    try:
        session_spellings = _session_spellings(
            landing, workspace_root, kernel_lexical, kernel_lexical_root,
            lexical, lexical_root, lexical_differs)
    except DurableClaimsUnavailable as exc:
        _refuse_durable_unreadable(exc, file_path)
        return 2
    except Exception as exc:
        _refuse_authority_unexpected(exc, file_path)
        return 2

    other = None
    if ac is not None:
        for spelling in session_spellings:
            try:
                other = ac.collision(spelling, agent=me)
            except Exception:
                other = None
            if other:
                break

    if other:
        _refuse_session_claim(other, file_path)
        return 2

    try:
        # The durable claims are read ONCE per edit, and the same list answers
        # both questions below. Read per question, an edit on a shared
        # surface without a claim of its own cost two reads of each source.
        claims = _durable_claims(workspace_root)
        # The kernel's file, as the filesystem resolves it and as it is
        # spelled. With a link in the path and no dots those are two names
        # of one file, and a claim typed along the link covers it by the
        # second only. Removed in round 20 as redundant, that second name
        # let an edit through beside a live claim: it is not redundant, and
        # test_hook_answers_for_the_path_as_it_is_spelled_through_a_link is
        # its proof. The same file with the dots removed is answered for
        # below, in the repository it lies in.
        collision = _durable_collision(
            landing, me, workspace_root, claims,
            spelled=_spelled_relative_path(landing, workspace_root))
        # A repository inside the workspace keeps its own live claims: a
        # path in a vendor checkout or a submodule is governed by every
        # repository it lies in. The outer table is asked first and each
        # nested one next, the nearest first; a collision in any denies.
        if collision is None:
            collision = _nested_collision(landing, me, workspace_root)
        # The third reading, the resolved directory with the dots removed, is
        # answered for where it lies, as the other two are: the table of its
        # repository, then the repositories between them. It was asked of the
        # workspace's table only, and of no nested repository: a file of
        # theirs was granted, and so was a file of another repository, when
        # the kernel's file lies outside every one and the reported
        # directory is a link into a nested repository.
        if collision is None and kernel_lexical != landing:
            kernel_lexical_claims = (claims if kernel_lexical_root == workspace_root
                                     else _durable_claims(kernel_lexical_root))
            collision = _durable_collision(
                kernel_lexical, me, kernel_lexical_root, kernel_lexical_claims,
                spelled=_spelled_relative_path(kernel_lexical, kernel_lexical_root))
            if collision is None:
                collision = _nested_collision(kernel_lexical, me, kernel_lexical_root)
        # The lexical file can lie in another place than the resolved one:
        # with `A/vendor/B/link` pointing at `A/other`, `vendor/B/link/../x.py`
        # is written into B; with the reported directory a link to
        # `A/sub/deep`, `../x.py` is written into A itself. It is answered
        # for where it lies, as the resolved file is: the table of its
        # repository, then the repositories between them. Asked of the nested
        # repositories only when it lay in the repository of the resolved
        # file, a file of that repository's own table was granted.
        if collision is None and lexical_differs:
            lexical_claims = (claims if lexical_root == workspace_root
                              else _durable_claims(lexical_root))
            collision = _durable_collision(
                lexical, me, lexical_root, lexical_claims,
                spelled=_spelled_relative_path(lexical, lexical_root))
            if collision is None:
                collision = _nested_collision(lexical, me, lexical_root)
    except DurableClaimsUnavailable as exc:
        _refuse_durable_unreadable(exc, file_path)
        return 2
    except Exception as exc:
        _refuse_authority_unexpected(exc, file_path)
        return 2

    if collision:
        durable_other, problem = collision
        note = (f"  note        : {problem}, so the edit cannot be proven "
                "outside this claim\n" if problem else "")
        sys.stderr.write(
            f"🛑 DURABLE CLAIM COLLISION — {durable_other['agent']} owns this surface\n\n"
            f"  file        : {file_path}\n"
            f"  task        : {durable_other['chunk']}\n"
            f"  branch      : {durable_other['branch']}\n"
            f"  scope       : {durable_other['scope']}\n"
            f"{note}"
            "  authority   : COLLAB.md/Git (canonical durable claim)\n"
        )
        return 2

    # Unclaimed work on a shared surface — nudge, do not block.
    if is_shared_surface(relative_path):
        try:
            # Asked without writing the store: `live` reaps, and a write
            # from a reader can drop a claim another process has just added.
            mine = [c for c in ac.unexpired() if c.get("agent") == me]
        except Exception:
            mine = []
        try:
            held = _has_own_durable_claim(landing, me, workspace_root, claims)
        except Exception:
            held = True     # a nudge that cannot be decided is not given
        if not mine and not held:
            sys.stderr.write(
                f"🤝 ยังไม่ได้ประกาศ claim — กำลังแก้ shared surface ({file_path})\n"
                f"   agent อื่นจะไม่รู้ว่าคุณทำอะไรอยู่ และอาจทำซ้ำ\n"
                f"   หา exact task_id จาก WO/COLLAB ก่อน แล้วประกาศ: "
                f"MCP `claim_acquire` task_id=\"<WO-ID>\" agent=\"{me}\" "
                f"scope=[...] goal=\"<done criteria>\"\n"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
