"""Brain Bridge v0.2 — verify / recall / claim.

thin brain-side operations for the A-Conductor control plane (and any agent):
  verify — run repo gates bounded, structured JSON (read-only side effects:
           the gates themselves are the repo's canonical checks)
  recall — search the L1 memory ledger read-only; summaries re-redacted
           before leaving the brain (defense in depth)
  claim  — append a COLLAB claim row; ONLY after an entry-gate GO and
           idempotent per (topic, agent)
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import unicodedata
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from .gate import entry_gate
from .state import (_DONE_MARKER, _SEP_CELL, _claims_header_width,
                    _expected_cells, _row_widths, _split_row, live_claims,
                    parse_claims)
from .state import git_environment as _authority_git_env

SCHEMA = "awiki-conductor/v1"
REPO_ROOT = Path(__file__).resolve().parents[1]


class VerifyError(ValueError):
    """Unknown gate — fail closed instead of silently skipping."""


class ClaimConflict(RuntimeError):
    """Refused: gate NO-GO / missing COLLAB / topic already claimed."""


# canonical gate commands (name → argv); ALL read-only for the repo tree
GATE_COMMANDS: dict[str, list[str]] = {
    "registry": [sys.executable, "scripts/hooks/registry.py", "--check"],
    "scan": [sys.executable, "scripts/security/scan_repo.py", "--ci",
             "--baseline", "scripts/security/baseline.txt"],
    "health": [sys.executable, "scripts/health/wiki_health.py", "--baseline",
               "scripts/health/wiki-health-baseline.txt"],
}


def run_verify(repo_root: Path | None = None, gates: list[str] | None = None,
               timeout: float = 300) -> dict:
    root = Path(repo_root) if repo_root else REPO_ROOT
    names = gates or ["registry"]
    unknown = [g for g in names if g not in GATE_COMMANDS]
    if unknown:
        raise VerifyError(f"unknown gate(s): {unknown} — known: {sorted(GATE_COMMANDS)}")
    results = []
    for name in names:
        started = time.monotonic()
        try:
            proc = subprocess.run(
                GATE_COMMANDS[name], capture_output=True, text=True,
                encoding="utf-8", errors="replace", cwd=str(root),
                timeout=timeout or 0.001)
            passed = proc.returncode == 0
            detail = (proc.stderr or proc.stdout or "").strip().splitlines()
            detail = detail[-1][:200] if detail else "ok"
        except subprocess.TimeoutExpired:
            passed = False
            detail = f"timeout after {timeout}s"
        results.append({"gate": name, "passed": passed, "detail": detail,
                        "duration_s": round(time.monotonic() - started, 3)})
    return {"schema": SCHEMA, "results": results,
            "all_passed": all(r["passed"] for r in results)}


def recall(query: str, ledger: Path | None = None, limit: int = 10) -> list[dict]:
    root_ledger = REPO_ROOT / ".tmp" / "memory-ledger.jsonl"
    path = Path(ledger) if ledger else root_ledger
    if not query or not path.is_file():
        return []
    sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))
    import memory_ledger  # the L1 primitive — one engine, no duplicates
    import semantic_recall  # same BM25 engine the recall_on_prompt hook uses
    hits = semantic_recall.search(path, query, limit=limit)
    if not hits:  # small ledgers (<10) fall back to term-overlap in the hook
        hits = memory_ledger.MemoryLedger(path).search(query, limit=limit)
    out = []
    for h in hits:
        entry = dict(h)
        entry["summary"] = memory_ledger._redact(str(entry.get("summary", "")))
        out.append(entry)
    return out


def _mirror_local_claim(*, topic: str, agent: str, scope: str,
                        generation: int, claims_store: Path | str | None,
                        goal: str | None = None, phase: str = "plan",
                        session_id: str | None = None) -> dict:
    """Best-effort derived TTL cache mirror; durable COLLAB remains authority."""
    sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))
    try:
        import agent_claims as ac
        claim = ac.acquire_or_refresh(
            agent=agent,
            scope=[part.strip() for part in scope.split(";") if part.strip()],
            goal=(goal or f"Durable claim mirror: {topic}"),
            task_id=topic,
            generation=max(1, generation),
            phase=phase,
            session_id=session_id or f"durable:{topic}",
            store=claims_store,
        )
    except Exception:
        return {"cache_state": "PARTIAL_UNRECONCILED", "cache_claim_id": None}
    return {"cache_state": "RECONCILED", "cache_claim_id": claim.get("id")}


def _require_branch_ref(repo_root: Path, branch: str) -> str:
    """Resolve one exact local/origin branch ref before durable claim creation.

    Asked of the checkout's own repository: the git variables that can move
    a read to another repository are not inherited, as in the authority read
    (K21)."""
    name = branch.strip()
    if not name or name.startswith("<"):
        raise ClaimConflict("new durable claim requires an exact branch")
    for ref in (f"refs/heads/{name}", f"refs/remotes/origin/{name}"):
        try:
            proc = subprocess.run(
                ["git", "rev-parse", "--verify", f"{ref}^{{commit}}"],
                cwd=str(repo_root), capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=15,
                env=_authority_git_env(),
            )
        except (OSError, subprocess.SubprocessError):
            proc = None
        if proc is not None and proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    raise ClaimConflict(f"branch ref unresolved: {name!r}")


def _require_checkout_branch(repo_root: Path, branch: str) -> str:
    """Require the mutating checkout itself to be attached to the durable branch.

    Asked of the checkout itself, with the same environment as the branch
    ref (K21)."""
    name = branch.strip()
    try:
        proc = subprocess.run(
            ["git", "branch", "--show-current"],
            cwd=str(repo_root), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=15,
            env=_authority_git_env(),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ClaimConflict(f"checkout branch unavailable: {exc}") from None
    current = proc.stdout.strip() if proc.returncode == 0 else ""
    if not current:
        raise ClaimConflict("claim requires an attached checkout branch; detached HEAD is not eligible")
    if current != name:
        raise ClaimConflict(
            f"checkout branch mismatch: checkout={current!r}, durable={name!r}")
    return current


def _claim_result(*, topic: str, generation: int, scope: str, branch: str,
                  already: bool, mirror: dict, claim_row: str | None = None) -> dict:
    cache_state = mirror["cache_state"]
    out = {
        "claimed": True,
        "already": already,
        "topic": topic,
        "task_id": topic,
        "generation": generation,
        "scope": [part.strip() for part in scope.split(";") if part.strip()],
        "branch": branch,
        "authority_source": "COLLAB.md+Git",
        "cache_state": cache_state,
        "cache_claim_id": mirror.get("cache_claim_id"),
        "ownership_state": (
            "RECONCILED" if cache_state == "RECONCILED"
            else "PARTIAL_UNRECONCILED"
        ),
    }
    if claim_row is not None:
        out["claim_row"] = claim_row
    return out


def _validate_claim_scalar(name: str, value: str, *, allow_placeholder: bool = False) -> str:
    """Reject Markdown-table/control injection in durable claim scalar fields."""
    text = (value or "").strip()
    if allow_placeholder and text.startswith("<") and text.endswith(">"):
        return text
    if not text:
        raise ClaimConflict(f"{name} is required")
    if "|" in text or any(ch in text for ch in "\r\n") or any(ord(ch) < 32 for ch in text):
        raise ClaimConflict(f"{name} contains table/control characters")
    return text


def _validate_claim_scope(scope: str, *, allow_placeholder: bool = False) -> str:
    """Require semicolon-separated, repo-relative, public-safe durable scope globs."""
    raw = (scope or "").strip()
    if allow_placeholder and raw == "<scope>":
        return raw
    if not raw:
        raise ClaimConflict("scope is required")
    if "|" in raw or any(ch in raw for ch in "\r\n") or any(ord(ch) < 32 for ch in raw):
        raise ClaimConflict("scope contains table/control characters")
    items = [part.strip() for part in raw.split(";") if part.strip()]
    if not items:
        raise ClaimConflict("scope is required")
    for item in items:
        # The canonical reader (conductor.state._scope_items) and the claim
        # hook split stored scope on BOTH comma and semicolon. A comma-bearing
        # item would therefore be read as two scopes and its declared path
        # would match nothing — collision authority would be silently lost.
        # Reject commas here rather than inventing an escaping format.
        if "," in item:
            raise ClaimConflict(
                f"scope item contains comma (reader splits on comma): {item!r}")
        if _not_a_path(item):
            # A scope cell is a path as the repository spells it. Written as
            # Markdown shows one, it would be published as written and match
            # no file: a claim that protects nothing, beside which a claim on
            # the files it means is granted.
            raise ClaimConflict(
                f"a scope item is a path, not Markdown and not a quoted string: {item!r}")
        normalized = item.replace("\\", "/")
        if (item.startswith(("/", "\\", "~")) or
                re.match(r"^[A-Za-z]:[\\/]", item) or
                any(part == ".." for part in normalized.split("/"))):
            raise ClaimConflict(f"scope must be repo-relative: {item!r}")
    return "; ".join(items)


@contextmanager
def _claim_write_lock(repo_root: Path):
    """Serialize same-repository COLLAB durable writers; this is not an authority store."""
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--git-common-dir"], cwd=str(repo_root),
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=15, env=_authority_git_env(),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ClaimConflict(f"claim writer lock unavailable: {exc}") from None
    raw = proc.stdout.strip() if proc.returncode == 0 else ""
    if not raw:
        raise ClaimConflict("claim writer lock requires a Git common-dir")
    common = Path(raw)
    if not common.is_absolute():
        common = (repo_root / common).resolve()
    lock_path = common / "awiki-claim-writer.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)

    with lock_path.open("a+b") as fh:
        if os.name == "nt":
            import msvcrt
            fh.seek(0, os.SEEK_END)
            if fh.tell() == 0:
                fh.write(b"\\0")
                fh.flush()
            fh.seek(0)
            deadline = time.monotonic() + 30.0
            while True:
                try:
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise ClaimConflict("timed out acquiring durable claim writer lock") from None
                    time.sleep(0.05)
            try:
                yield
            finally:
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def add_claim(repo_root: Path | None = None, topic: str = "",
              agent: str = "unknown", scope: str = "<scope>",
              branch: str = "<branch>",
              claims_store: Path | str | None = None,
              cache_goal: str | None = None, phase: str = "plan",
              session_id: str | None = None) -> dict:
    root = Path(repo_root) if repo_root else Path.cwd()
    collab = root / "COLLAB.md"
    if not collab.is_file():
        raise ClaimConflict("COLLAB.md missing — claim requires the continuity table")
    normalized_topic = _validate_claim_scalar("task id", topic)
    normalized_agent = _validate_claim_scalar("agent", agent)
    if normalized_agent.lower() == "unknown":
        raise ClaimConflict("durable claim requires a named agent/owner")
    normalized_scope = _validate_claim_scope(scope, allow_placeholder=True)
    normalized_branch = _validate_claim_scalar("branch", branch, allow_placeholder=True)
    claims = parse_claims(collab)
    exact_exists = False
    for c in claims:
        durable_task = c["chunk"].strip()
        if durable_task == normalized_topic:
            exact_exists = True
            break
        if durable_task.lower() == normalized_topic.lower():
            raise ClaimConflict(
                f"exact task id case mismatch: durable={durable_task!r}, requested={normalized_topic!r}")
    if not exact_exists:
        if scope == "<scope>" or not scope.strip():
            raise ClaimConflict("new durable claim requires an exact scope")
        if branch == "<branch>" or not branch.strip():
            raise ClaimConflict("new durable claim requires an exact branch")

    with _claim_write_lock(root):
        return _add_claim_unlocked(
            repo_root=root, topic=normalized_topic, agent=normalized_agent,
            scope=normalized_scope, branch=normalized_branch,
            claims_store=claims_store, cache_goal=cache_goal, phase=phase,
            session_id=session_id,
        )


_SCOPE_META = re.compile(r"[*?\[]")


def _cells(line: str) -> list[str]:
    """The cells of one table row, read from a line that may still carry
    its end. The splitting itself is `_split_row`, the readers' own."""
    return _split_row(line.strip())


#: Characters a name is not compared through: Markdown and HTML write them
#: around a path, and the hook reads them in a name a file can still carry.
_REFUSED_MARKS = "`'\"<>"


def _not_a_path(item: str) -> bool:
    """Whether a scope item is written as Markdown or HTML rather than as
    the path it means: in backticks, in quotes, in angle brackets, or
    wrapped in the underscores of emphasis.

    Published as written, such an item matches no file: the claim protects
    nothing, and a claim on the files it means is granted beside it. What
    is left, an item that is a misspelt path, cannot be told from a
    directory that does not exist yet. The wrapper of underscores is asked
    of scope items only: a path may begin and end with an underscore and be
    a file like any other.
    """
    if any(mark in item for mark in _REFUSED_MARKS):
        return True
    return len(item) > 2 and item[0] == "_" and item[-1] == "_"


def _link_on_the_way(root: Path, spelled: str) -> str | None:
    """The first symbolic link that a scope item passes through under
    ``root``, or None.

    Only the part before the first wildcard is a path that can be walked. A
    directory of a repository is often named through a symbolic link
    (`.codex/hooks` is one), and a scope spelled that way matches nothing:
    the hook compares the path of an edit as the filesystem resolves it. The
    claim protected nothing, not even under its own spelling, and a claim on
    the directory the link leads to was granted beside it. Such a scope is
    not one the writer can compare; it is refused, and the link is named.
    The hook asks for the spelling of a path as well; the rule for a scope
    is unchanged, because the writer cannot walk past a link to compare two
    claims.

    Walked as spelled, not in lower case: on a filesystem that distinguishes
    case the link exists under one spelling only.

    Raises ``OSError`` when a part of the path cannot be asked (a directory
    that cannot be read, a name too long for the filesystem): the item is
    then one that cannot be compared either, and `_scope_reason` says so.
    """
    marker = _SCOPE_META.search(spelled)
    literal = spelled[:marker.start()] if marker else spelled
    walked = Path(root)
    for part in Path(literal).parts:
        walked = walked / part
        if walked.is_symlink():
            return str(walked)
    return None


def _scope_reason(item: str, root: Path | None = None) -> str:
    """Why one scope item cannot be compared with a path."""
    if _not_a_path(item):
        return "a scope item is a path, not Markdown and not a quoted string"
    if root is None:
        return "it is not a path that can be compared with a file"
    try:
        link = _link_on_the_way(root, item)
    except OSError as exc:
        return f"its path cannot be walked ({exc})"
    if link is not None:
        return f"it passes through the symbolic link {link}; name the path the link leads to"
    return "it is not a path that can be compared with a file"


def _scope_pattern(item: str, root: Path | None = None) -> str | None:
    """Slash, case and Unicode-normalized fnmatch pattern for one scope
    item or one path; None = unsafe/unknown.

    A name can be typed composed or decomposed (`café` as one character or
    as two) and both name one file on macOS. Compared as typed, the two were
    two names, and beside a claim on one spelling of a directory a claim on
    the same files under the other was granted. The item is unified to its
    composed form first, here and wherever this rule is read.

    The case is taken as the filesystem takes it: `STRASSE` and `Straße`
    are one name to macOS, and were two to a lower case.

    A name is refused, for a scope item as for a path, when it carries a
    colon or a control character, or when one of its parts ends with a dot
    or a space: such an item matches no file, and the writer refuses to
    publish it. The hook meets those in the name of a file, and matches
    that name against the scopes as it is: a claim on such a file can only
    be published as a glob (`x[.]`, `x[ ]`, `[~]x`). The characters
    Markdown and HTML write around a path are
    refused for a scope item by `_not_a_path`, which the writer asks first;
    a file can carry them, and its path is compared as written. A backslash
    separates directories on every platform, here for a scope item and in
    the hook for a path: a scope typed on Windows names the same files
    elsewhere, and a name that carries a backslash is read as the path it
    spells there, so a claim on `a\\x.py` covers `a/x.py` too. With ``root``
    a scope item is walked on disk: one that passes through a symbolic link
    of the repository cannot be compared (`_link_on_the_way`).
    """
    spelled = unicodedata.normalize("NFC", item.strip()).replace("\\", "/")
    pat = spelled.casefold()
    if not pat or pat[0] in "/~" or re.match(r"^[a-z]:", pat):
        return None
    if ":" in pat or any(ord(ch) < 32 or ord(ch) == 127 for ch in pat):
        return None
    if any(part in ("", ".", "..") or part.endswith((".", " "))
           for part in pat.split("/")):
        return None
    if root is not None and _link_on_the_way(root, spelled) is not None:
        return None
    return pat


def _may_overlap(a: str, b: str) -> bool:
    """Conservative glob intersection, exact matching when one side is literal."""
    from fnmatch import fnmatchcase

    def forms(pattern: str) -> tuple[str, ...]:
        return (pattern, pattern[:-3]) if pattern.endswith("/**") else (pattern,)

    def prefix(pattern: str) -> str:
        marker = _SCOPE_META.search(pattern)
        return pattern[:marker.start()] if marker else pattern

    for x in forms(a):
        for y in forms(b):
            if not _SCOPE_META.search(x):
                if fnmatchcase(x, y):
                    return True
            elif not _SCOPE_META.search(y):
                if fnmatchcase(y, x):
                    return True
            else:
                xp, yp = prefix(x), prefix(y)
                if xp.startswith(yp) or yp.startswith(xp):
                    return True
    return False


def _require_the_published_row(c: dict, topic: str, scope: str, branch: str) -> None:
    """A request under the id of the requester's own row must match that
    row (M2, M3): the scope asked for is its scope, and the branch asked
    for is its branch. The row may lie in the checkout's table or only on
    the accepted line; the rule is the same for both."""
    if scope != "<scope>":
        requested_scope = [part.strip() for part in scope.split(";") if part.strip()]
        durable_scope = [part.strip() for part in c["scope"].split(";") if part.strip()]
        if requested_scope != durable_scope:
            raise ClaimConflict(
                f"'{topic}' scope mismatch: durable={durable_scope!r}, "
                f"requested={requested_scope!r}")
    durable_branch = c["branch"].strip()
    if durable_branch and branch != "<branch>" and branch.strip() != durable_branch:
        raise ClaimConflict(
            f"'{topic}' branch mismatch: durable={c['branch']!r}, requested={branch!r}")


def _scope_problem(scope: str, root: Path | None = None) -> str | None:
    """Why the scopes of one claim cannot be checked, or None.

    A claim with no scope, or with an item `_scope_pattern` refuses or
    cannot walk, cannot be proven apart from any other. The writer refuses
    to publish beside such a live claim, and the hook denies the edit beside
    it. Both ask here, so the two cannot disagree about which scope that is.
    """
    from .state import _scope_items

    items = _scope_items(scope)
    if not items:
        return "the claim has no scope"
    for item in items:
        if _not_a_path(item):
            return (f"the scope {item!r} cannot be compared with a path: "
                    f"{_scope_reason(item, root)}")
        try:
            compared = _scope_pattern(item, root) is None
        except OSError:
            compared = True     # a path that cannot be walked cannot be compared
        if compared:
            return (f"the scope {item!r} cannot be compared with a path: "
                    f"{_scope_reason(item, root)}")
    return None


def _require_scope_disjoint(root: Path, claims: list[dict], topic: str, scope: str,
                            agent: str = "") -> list[dict]:
    """Fail closed when scope may intersect any live claim (any owner, any task).

    Checks the current checkout AND the accepted line (see `_authority_claims`),
    because sibling worktrees of one repository do not see each other's rows.

    A row that carries the requested task id is the requester's own only when
    the OWNER matches. Whoever else published that id holds it, on any scope.
    So does an id that differs from it only by case: two claims that readers
    cannot tell apart.

    Returns the live rows of the accepted line it read, for the caller's next
    question about them.
    """
    from .state import _scope_items
    # Every row is checked, from the checkout AND the accepted line. Rows
    # are NOT deduplicated by task id: a same-id row with a narrower scope in a
    # stale checkout must never hide the accepted line's wider, published scope.
    # Checking a row that is present in both twice is harmless; skipping one is
    # how an overlap gets granted.
    published = _authority_claims(root)
    claims = list(claims) + published
    problem = _scope_problem(scope, root)
    if problem is not None:
        raise ClaimConflict(f"scope item cannot be checked safely: {problem}")
    requested = [_scope_pattern(item, root) for item in _scope_items(scope)]
    for c in claims:
        chunk = c["chunk"].strip()
        if chunk != topic and chunk.lower() == topic.lower():
            # The checkout's rows are refused for this before the lock is
            # taken; a published row is refused here (K13).
            raise ClaimConflict(
                f"exact task id case mismatch: durable={chunk!r}, requested={topic!r}")
        if not live_claims([c]):
            continue  # retired: the one release rule the gate and the hook read too
        if chunk == topic:
            if agent and c["agent"].strip().lower() == agent.lower():
                continue  # own row (idempotent)
            raise ClaimConflict(f"'{topic}' already claimed by {c['agent']!r}")
        problem = _scope_problem(c["scope"], root)
        if problem is not None:
            raise ClaimConflict(
                f"live claim {c['chunk']!r} cannot be checked: {problem}; cannot prove disjoint")
        for item in _scope_items(c["scope"]):
            pat = _scope_pattern(item, root)
            if any(_may_overlap(r, pat) for r in requested):
                raise ClaimConflict(
                    f"scope overlaps live claim {c['chunk']!r} ({c['agent']}): {item!r}")
    return published


# Refs that may hold the accepted claims table, most authoritative first. A
# claim row is effective once it is committed on the accepted line; a row that
# only exists in some other worktree's checkout is a proposal, not a grant.
_AUTHORITY_REFS = ("refs/remotes/origin/main", "refs/heads/main")


#: The accepted ref resolves but carries no claims table at all.
AUTHORITY_TABLE_ABSENT = "AUTHORITY_TABLE_ABSENT"


def _repository_marker(root: Path) -> bool:
    """True when ``root`` or any of its ancestors carries a ``.git`` entry."""
    try:
        start = root.resolve()
    except (OSError, RuntimeError):
        start = root
    return any(os.path.lexists(directory / ".git")
               for directory in (start, *start.parents))


def _authority_claims(root: Path, *, table_absent_ok: bool = False) -> list[dict]:
    """Live claims committed on the accepted line (origin/main, else main).

    The scope fence reads the COLLAB.md of the CURRENT checkout, so a row
    published from a sibling worktree of the same repository is invisible to
    it and an overlapping scope gets granted twice (#102). Committed history
    is shared by every worktree, so this is the cross-worktree view.

    Three outcomes are kept apart, because conflating them is how this helper
    failed open more than once:
      * ref absent            -> try the next ref; none resolve -> no view
      * table absent at ref   -> ``table_absent_ok`` decides: return no view,
                                 or raise (a repository that has an accepted
                                 line but never published a table)
      * ref or table UNREADABLE -> always raise; an accepted table that cannot
                                 be evaluated means disjointness is unprovable

    "Absent" is a finding that needs evidence; it is never the default for a
    read that went wrong. Each step answers one question positively before the
    next one is asked, and any other answer raises:

    1. repository. ``rev-parse --git-dir`` succeeds. Git gives the same "not a
       git repository" answer for a repository whose ref store or worktree
       link it cannot resolve, so a failed probe is believed only when no
       repository marker (``.git``) is on the path.
    2. refs. The whole reference store is LISTED by ``for-each-ref``, once. A
       store that cannot be read at all makes that command fail. A store
       that lists nothing while the repository holds a commit has lost its
       references: on the reftable backend that is exactly how git answers a
       damaged store, with no error and no ref. With loose and packed files
       the iterator walks the ref directories and skips one it cannot read as
       silently as a ref that does not exist, so every directory on the way
       to an authority ref must be listable before the listing is believed.
       An authority ref is present only under its exact name, and a ref that
       is not listed is absent only if nothing sits at its own path
        (``rev-parse --git-path``), under that name as spelled. A symbolic
        link is refused: at the ref's own path, which git creates none at,
        on the way to it, and at the packed-refs file. One put there by
        hand is followed, to another ref or to nothing. Nothing is
        concluded from git's prose: it depends on the locale.
    3. commit. The listed object is a commit (``cat-file -t``).
    4. table. The commit's tree can be LISTED (``ls-tree``). An empty listing
       of a readable tree is the one case of "no table". An entry that is not
       a regular file (a directory, a symlink, a submodule) raises.
    5. content. The blob is read raw (``cat-file blob``), parsed by the strict
       reader and checked by ``claims_table_defects``.
    """
    from .state import ClaimLookupError, _parse_claims_strict_text, claims_table_defects

    def _git(*args: str) -> subprocess.CompletedProcess:
        try:
            return subprocess.run(
                ["git", *args], cwd=str(root), capture_output=True, text=True,
                encoding="utf-8", errors="strict", timeout=15,
                env=_authority_git_env())
        except UnicodeDecodeError:
            raise ClaimConflict(
                f"CLAIM_TABLE_UNAVAILABLE: git {' '.join(args[:2])} answered "
                "with text that is not valid UTF-8") from None
        except (OSError, subprocess.SubprocessError) as exc:
            raise ClaimConflict(f"CLAIM_TABLE_UNAVAILABLE: authority claims unavailable: {exc}") from None

    def _unreadable(ref: str, why: str) -> ClaimConflict:
        return ClaimConflict(f"CLAIM_TABLE_UNAVAILABLE on {ref}: {why}")

    def _stored_as(ref: str) -> str:
        """``file``, ``directory`` or ``absent``: what sits at a ref's own
        path. Raises when that cannot be established, and for a symbolic
        link."""
        where = _git("rev-parse", "--git-path", ref)
        if where.returncode != 0:
            raise _unreadable(ref, "cannot ask where the ref is stored")
        path = Path(where.stdout.strip())
        if not path.is_absolute():
            path = root / path
        # Every directory on the way to the ref must be a DIRECTORY of its
        # own and LISTABLE. The iterator walks them and skips one it cannot
        # read without a word: an older packed entry is then served under
        # the same name, or the ref is not listed at all. Nothing is
        # concluded about the ref until each of them has answered. A
        # symbolic link among them is followed the same way: to a directory
        # holding an older ref, which is then served under this name. The
        # links are asked for before anything is listed: pointed at an
        # empty directory, a link makes the next directory on the way
        # vanish, and the ref would read as absent before the link is
        # reached.
        # The packed refs are read by the same listing as the loose refs. A
        # symbolic link put in their place is followed to another file, and
        # an older entry there is served for a ref whose loose file is gone.
        # Asked first: a repository whose refs are all packed has no
        # directory on the way to the ref.
        if os.path.islink(path.parents[len(ref.split("/")) - 1] / "packed-refs"):
            raise _unreadable(ref, "a symbolic link sits at the packed-refs file")
        # Indexed one by one: a slice of `parents` is answered from Python
        # 3.10 on, and this read denied every request under 3.9.
        on_the_way = [path.parents[index]
                      for index in range(len(ref.split("/")) - 1)]
        for directory in on_the_way:
            if os.path.islink(directory):
                raise _unreadable(ref, "a symbolic link sits on the way to the ref")
        names: list[str] = []
        for index, directory in enumerate(on_the_way):
            try:
                listed = os.listdir(directory)
            except FileNotFoundError:
                return "absent"
            except OSError:
                raise _unreadable(ref, "a directory that may hold the ref cannot be read")
            if index == 0:
                names = listed
        # Compared as spelled. On a case-insensitive filesystem the path of
        # `refs/heads/main` is found when only `Main` exists.
        if path.name not in names:
            return "absent"
        # Git creates no symbolic link at a ref's own path. One put there by
        # hand is followed: to another ref, and an older commit is served
        # under this name; to an empty directory, and the ref is gone
        # without a word. Neither is a ref this reader can evaluate (K12).
        if os.path.islink(path):
            raise _unreadable(ref, "a symbolic link sits at the ref's own path")
        return "directory" if os.path.isdir(path) else "file"

    # Step 1. Is this a Git repository at all? A plain directory (a foreign
    # workspace, a test fixture) is not a repository with a broken ref store,
    # and must not be reported as one. It is told apart from a repository that
    # cannot be resolved by the one thing that does not depend on git being
    # able to run: whether a repository marker is on the path.
    inside = _git("rev-parse", "--git-dir")
    if inside.returncode != 0:
        if _repository_marker(root):
            raise ClaimConflict(
                f"CLAIM_TABLE_UNAVAILABLE: the repository at {root} cannot be resolved")
        return []

    # Step 2. The reference store, listed once and whole. A store that cannot
    # be read at all makes this command fail.
    listing = _git("for-each-ref", "--format=%(refname) %(objectname)")
    if listing.returncode != 0:
        raise ClaimConflict(
            f"CLAIM_TABLE_UNAVAILABLE: cannot read the reference store of {root}")
    tips: dict[str, str] = {}
    for line in listing.stdout.splitlines():
        name, _, oid = line.partition(" ")
        tips[name] = oid
    if not tips:
        # Nothing is listed. A repository that holds no commit has nothing to
        # list. One that holds a commit and lists no ref has lost its
        # references, and on the reftable backend this is exactly how a
        # damaged store answers: no error, no ref, no warning.
        objects = _git("cat-file", "--batch-all-objects", "--batch-check=%(objecttype)")
        if objects.returncode != 0 or "commit" in objects.stdout.split():
            raise ClaimConflict(
                f"CLAIM_TABLE_UNAVAILABLE: {root} holds history but lists no reference")

    tabular = None  # resolved on first use: are the refs kept in reftable files?
    for ref in _AUTHORITY_REFS:
        if tabular is None:
            fmt = _git("rev-parse", "--show-ref-format")
            tabular = fmt.returncode == 0 and fmt.stdout.strip() == "reftable"
        # On the reftable backend a ref has no file of its own: every table
        # was read for the listing above, and there is nothing more to ask.
        stored = None if tabular else _stored_as(ref)
        if ref not in tips:
            # Not listed. With loose and packed files the iterator skips a
            # ref it cannot read (an unreadable file, a file of garbage, a
            # symbol that points nowhere) as silently as one that does not
            # exist, and it may print a warning about a DIFFERENT, longer
            # name. So the ref's own path decides: something there that is
            # not a directory (a directory is a namespace extending the name)
            # is a ref that exists and cannot be read.
            if stored == "file":
                raise _unreadable(ref, "ref exists but cannot be read")
            continue  # no such ref: legitimately absent, try the next one

        # Step 3. The ref exists. From here on nothing may be mistaken for
        # "absent". `rev-parse --verify --quiet <ref>^{commit}` is not a type
        # check: it answers for a blob too. The object itself is typed.
        tip = tips[ref]
        kind = _git("cat-file", "-t", tip)
        if kind.returncode != 0 or kind.stdout.strip() != "commit":
            raise _unreadable(ref, "ref exists but its commit cannot be resolved")

        # Step 4. The table, by its place in the tree. A path is absent only
        # when the tree can be LISTED and does not contain it; a tree that
        # cannot be read makes this command fail. Reading the path directly
        # (`rev-parse --verify --quiet <ref>:COLLAB.md`) was wrong twice: it
        # needs the blob, and it exits 1 for a tree it cannot read as well.
        tree = _git("ls-tree", "-z", "--full-tree", tip, "--", "COLLAB.md")
        if tree.returncode != 0:
            raise _unreadable(ref, "cannot read the accepted commit's tree")
        entries = [entry for entry in tree.stdout.split("\0") if entry]
        if not entries:
            if not table_absent_ok:
                raise ClaimConflict(
                    f"{AUTHORITY_TABLE_ABSENT} on {ref}: "
                    "the accepted commit carries no claims table")
            continue  # an accepted line with no table yet has nothing to overlap
        # `<mode> <type> <object>`. `git show <ref>:COLLAB.md` exits 0 for a
        # directory and for a symlink too, and prints something that is not a
        # table: a listing of names, or the link's target. The type in this
        # line follows from the mode (Git does not look at the object), so the
        # mode is what is checked: a regular file is `100644` or `100755`.
        meta, _, name = entries[0].partition("\t")
        parts = meta.split(" ")
        if (name != "COLLAB.md" or len(parts) != 3
                or parts[0] not in ("100644", "100755")):
            raise _unreadable(ref, "the accepted claims table is not a regular file")

        # Step 5. The content, raw. `cat-file blob` returns exactly the
        # stored bytes and does not substitute another object for a blob.
        table = _git("cat-file", "blob", parts[2])
        if table.returncode != 0:
            raise _unreadable(ref, "cannot read the accepted claims table")
        text = table.stdout.lstrip("\ufeff")
        try:
            rows = _parse_claims_strict_text(text)
        except ClaimLookupError as exc:
            raise _unreadable(ref, str(exc)) from None
        # The strict reader finds the table by its header. Rows that are no
        # longer under it (a conflict marker, an edited header cell) would be
        # dropped without a word, and the result would read as "no claims".
        defects = claims_table_defects(text)
        if defects:
            raise _unreadable(ref, defects[0])
        # The same release rule as the entry gate and the claim hook, read
        # from one definition: a retired row never blocks.
        return live_claims(rows)
    # No accepted line carries a table: there is nothing published to overlap.
    return []


def _locate_claims_region(collab: Path):
    """Read-only. Return (lines keepends, insert_at, bom, newline, raw, claims).
    Rejects: !=1 claims header, a header of another width, missing/non-adjacent
    separator, wrong-width rows, blank lines inside region, a table resuming
    after the region, disagreement with parse_claims_strict, and a claim row
    left outside the table by a stray line or a conflict marker."""
    from .state import (ClaimLookupError, _parse_claims_strict_text,
                        claims_table_defects)
    try:
        raw = collab.read_bytes()
        text = raw.decode("utf-8-sig")
    except (OSError, UnicodeError) as exc:
        raise ClaimConflict(f"CLAIM_TABLE_UNAVAILABLE: {exc}") from None
    try:
        claims = _parse_claims_strict_text(text)
    except ClaimLookupError as exc:
        raise ClaimConflict(str(exc)) from None
    # The same content rule as the accepted line, for the checkout's own
    # table. A stray line or a conflict marker between the separator and a
    # row leaves that row outside the recognised table, where neither this
    # reader nor the strict one counts it: the scope it claimed was granted,
    # and the new row written into the damaged file (K14). It runs before
    # the table is located, so that a header the strict reader cannot find
    # is reported by what is wrong with it.
    defects = claims_table_defects(text, "the checkout's claims table")
    if defects:
        raise ClaimConflict(f"CLAIM_TABLE_UNAVAILABLE: {defects[0]}")
    lines = text.splitlines(keepends=True)
    headers = []
    for number, line in enumerate(lines):
        if not line.strip().startswith("|"):
            continue
        header = _claims_header_width(_cells(line))
        if header is not None:
            headers.append((number, header))
    if len(headers) != 1:
        raise ClaimConflict(f"CLAIM_TABLE_AMBIGUOUS: {len(headers)} claims headers, expected exactly 1")
    h, width = headers[0]
    if h + 1 >= len(lines) or not lines[h + 1].strip().startswith("|"):
        raise ClaimConflict("CLAIM_TABLE_MALFORMED: claims header with separator required")
    sep = _cells(lines[h + 1])
    if len(sep) != width or not all(_SEP_CELL.fullmatch(c) for c in sep):
        raise ClaimConflict("CLAIM_TABLE_MALFORMED: separator must follow claims header directly")
    newline = "\r\n" if lines[h + 1].endswith("\r\n") else "\n"
    end = h + 2
    while end < len(lines) and lines[end].strip().startswith("|"):
        cells = _cells(lines[end])
        if cells[0].lower() == "lane":
            break
        if len(cells) not in _row_widths(width):
            raise ClaimConflict(
                f"CLAIM_TABLE_MALFORMED: line {end + 1} has {len(cells)} cells, "
                f"expected {_expected_cells(width)}")
        end += 1
    nxt = end
    while nxt < len(lines) and not lines[nxt].strip():
        nxt += 1
    if (nxt < len(lines) and lines[nxt].strip().startswith("|")
            and _cells(lines[nxt])[0].lower() != "lane"):
        raise ClaimConflict(f"CLAIM_TABLE_AMBIGUOUS: table resumes after blank line {nxt + 1}")
    rows = [_cells(l) for l in lines[h + 2:end]]
    live = sum(1 for c in rows if not c[0].startswith("_")
               and not all(_SEP_CELL.fullmatch(x) for x in c))
    if live != len(claims):
        raise ClaimConflict("CLAIM_TABLE_AMBIGUOUS: strict reader disagrees with located region")
    return lines, end, raw.startswith(b"\xef\xbb\xbf"), newline, raw, claims

def _require_claim_snapshot(collab: Path, expected: bytes) -> None:
    """Reject observed drift; this is not an atomic publication CAS."""
    try:
        actual = collab.read_bytes()
    except OSError as exc:
        raise ClaimConflict("CLAIM_SNAPSHOT_UNAVAILABLE") from exc
    if actual != expected:
        raise ClaimConflict("CLAIM_SNAPSHOT_CHANGED")


def _add_claim_unlocked(repo_root: Path | None = None, topic: str = "",
              agent: str = "unknown", scope: str = "<scope>",
              branch: str = "<branch>",
              claims_store: Path | str | None = None,
              cache_goal: str | None = None, phase: str = "plan",
              session_id: str | None = None) -> dict:
    root = Path(repo_root) if repo_root else Path.cwd()
    collab = root / "COLLAB.md"
    if not collab.is_file():
        raise ClaimConflict("COLLAB.md missing — claim requires the continuity table")

    topic = _validate_claim_scalar("task id", topic)
    if any(character.isspace() for character in topic):
        # The content check recognises a claim row that has been left outside
        # the claims table by its shape, and the shape has a one-word task id.
        # A row published under any other id would be invisible to it.
        raise ClaimConflict("task id contains whitespace: it would not be recognised as a claim row")
    if _DONE_MARKER.match(topic):
        raise ClaimConflict("historical DONE marker is reserved")
    if topic.startswith("_") or topic.casefold() in {"chunk/wo", "lane"}:
        raise ClaimConflict("CLAIM_TASK_ID_RESERVED")
    agent = _validate_claim_scalar("agent", agent)
    if agent.lower() == "unknown":
        raise ClaimConflict("durable claim requires a named agent/owner")
    scope = _validate_claim_scope(scope, allow_placeholder=True)
    branch = _validate_claim_scalar("branch", branch, allow_placeholder=True)
    # Strict table read + placement under the writer lock. The lenient read in
    # `add_claim` only pre-checks, before the lock; from here on every durable
    # decision is made on the strict read.
    lines, insert_at, bom, newline, preimage, claims = _locate_claims_region(collab)
    exact_matches = [c for c in claims if c["chunk"].strip() == topic]
    if len(exact_matches) > 1:
        raise ClaimConflict(f"duplicate/ambiguous durable claim rows for {topic!r}")
    for c in claims:
        durable_task = c["chunk"].strip()
        if durable_task != topic:
            if durable_task.lower() == topic.lower():
                raise ClaimConflict(
                    f"exact task id case mismatch: durable={durable_task!r}, requested={topic!r}")
            continue
        if c["agent"].strip().lower() != agent.lower():
            raise ClaimConflict(f"'{topic}' already claimed by {c['agent']!r}")
        _require_the_published_row(c, topic, scope, branch)
        durable_branch = c["branch"].strip()
        if durable_branch:
            bound = durable_branch
        else:
            # A row of four cells records no branch (a claims table with
            # four columns). The claim is bound to one all the same: the
            # branch asked for now is verified in its place.
            if branch == "<branch>" or not branch.strip():
                raise ClaimConflict(
                    f"'{topic}' records no branch; an exact branch is required to resume it")
            bound = branch
        _require_branch_ref(root, bound)
        _require_checkout_branch(root, bound)
        _require_scope_disjoint(root, claims, topic, c["scope"], agent)  # fail closed before mirror
        from .state import ClaimLookupError, claim_generation
        try:
            generation = claim_generation(root, topic)
        except ClaimLookupError as exc:
            raise ClaimConflict(str(exc)) from None
        _require_claim_snapshot(collab, preimage)
        mirror = _mirror_local_claim(
            topic=topic, agent=agent, scope=c["scope"], generation=generation,
            claims_store=claims_store, goal=cache_goal, phase=phase,
            session_id=session_id)
        return _claim_result(
            topic=topic, generation=generation, scope=c["scope"],
            branch=bound, already=True, mirror=mirror)

    if scope == "<scope>" or not scope.strip():
        raise ClaimConflict("new durable claim requires an exact scope")
    if branch == "<branch>" or not branch.strip():
        raise ClaimConflict("new durable claim requires an exact branch")
    _require_branch_ref(root, branch)
    _require_checkout_branch(root, branch)
    published = _require_scope_disjoint(root, claims, topic, scope, agent)  # fail closed before any write/mirror
    # The requester's own row is published, and this checkout's table
    # predates it. The rows of the checkout are what a request under that id
    # is compared with (M2, M3). Finding none, the request was taken for a
    # new claim, and a second row with the id was written, under another
    # scope and on another branch. The published row is measured as the
    # checkout's would be, and nothing is written until the checkout holds
    # it. A row of another owner was refused by the fence above.
    own = [c for c in published if c["chunk"].strip() == topic]
    for c in own:
        _require_the_published_row(c, topic, scope, branch)
    if own:
        raise ClaimConflict(
            f"'{topic}' is published on the accepted line and the table of this checkout "
            "does not hold it; bring the checkout up to date before the claim is taken again")
    from .state import ClaimLookupError, require_complete_claim_history
    try:
        require_complete_claim_history(root)
    except ClaimLookupError as exc:
        raise ClaimConflict(str(exc)) from None

    verdict = entry_gate(root, topic=topic, agent=agent)
    if verdict["verdict"] != "GO":
        if verdict["conflicts"]:
            raise ClaimConflict("conflict with live claim: " + "; ".join(verdict["conflicts"]))
        raise ClaimConflict("entry gate rejected durable claim: named owner/continuity required")

    claimed = date.today().isoformat()
    row = f"| {topic} | {agent} | {claimed} | {scope} | {branch} |{newline}"
    if not lines[insert_at - 1].endswith("\n"):
        lines[insert_at - 1] += newline
    lines.insert(insert_at, row)
    postimage = (b"\xef\xbb\xbf" if bom else b"") + "".join(lines).encode("utf-8")
    from .state import _parse_claims_strict_text
    expected_row = {"chunk": topic, "agent": agent, "claimed": claimed,
                    "scope": scope, "branch": branch}
    try:
        proposed_claims = _parse_claims_strict_text(postimage.decode("utf-8-sig"))
    except ClaimLookupError as exc:
        raise ClaimConflict(str(exc)) from None
    if proposed_claims != claims + [expected_row]:
        raise ClaimConflict("CLAIM_ROUNDTRIP_MISMATCH")
    _require_claim_snapshot(collab, preimage)
    collab.write_bytes(postimage)

    from .state import claim_generation
    generation = claim_generation(root, topic)
    _require_claim_snapshot(collab, postimage)
    mirror = _mirror_local_claim(
        topic=topic, agent=agent, scope=scope, generation=generation,
        claims_store=claims_store, goal=cache_goal, phase=phase,
        session_id=session_id)
    return _claim_result(
        topic=topic, generation=generation, scope=scope, branch=branch,
        already=False, mirror=mirror, claim_row=row.strip())


# ── Slice 1: wiki search + graph navigation (A-Conductor Phase 4) ──────
# Thin wrappers over the brain's existing engines — query-rag.py (hybrid
# FTS5+vec RRF), search-wiki.py (FTS5 BM25), query-graph.py (neighbors/
# hubs). The bridge adds NO engine of its own (division of labor).

def _run_json(argv: list[str], timeout: float = 120) -> list[dict]:
    proc = subprocess.run(
        [sys.executable, *argv], capture_output=True, text=True,
        encoding="utf-8", errors="replace", cwd=str(REPO_ROOT), timeout=timeout)
    if proc.returncode != 0:
        raise RuntimeError(f"{' '.join(argv[:2])} failed: "
                           f"{(proc.stderr or proc.stdout).strip()[:200]}")
    return json.loads(proc.stdout or "[]")


def search_wiki(query: str, mode: str = "hybrid", limit: int = 8) -> dict:
    if mode not in ("fts", "hybrid"):
        raise VerifyError(f"unknown search mode {mode!r} (fts|hybrid)")
    if not query.strip():
        return {"schema": SCHEMA, "mode": mode, "hits": []}
    try:
        if mode == "hybrid":
            hits = _run_json(["scripts/wiki/query-rag.py", query,
                              "--limit", str(limit), "--json"], timeout=180)
        else:
            hits = _run_json(["scripts/wiki/search-wiki.py", query,
                              "--limit", str(limit), "--json"])
    except (RuntimeError, json.JSONDecodeError):
        if mode == "hybrid":
            # vector deps missing on this machine → deterministic downgrade
            # to plain FTS, reported honestly (never a silent empty answer)
            mode = "fts"
            hits = _run_json(["scripts/wiki/search-wiki.py", query,
                              "--limit", str(limit), "--json"])
        else:
            raise
    slim = [{"path": h.get("path"), "title": h.get("title"),
             "score": h.get("score"), "snippet": (h.get("snippet") or "")[:200]}
            for h in hits[:limit]]
    return {"schema": SCHEMA, "mode": mode, "query": query, "hits": slim}


def _load_graph() -> dict:
    graph_path = REPO_ROOT / ".wiki-graph.json"
    if not graph_path.is_file():
        return {"nodes": [], "edges": []}
    return json.loads(graph_path.read_text(encoding="utf-8"))


def related_pages(page: str, edge_type: str | None = None) -> dict:
    """Graph neighbors of one page (adjacency over .wiki-graph.json)."""
    graph = _load_graph()
    edges = graph.get("edges", [])
    want = page.replace("\\", "/").lstrip("./")
    neighbors: dict[str, dict] = {}
    for e in edges:
        if edge_type and e.get("type") != edge_type:
            continue
        src = (e.get("from") or "").replace("\\", "/")
        dst = (e.get("to") or "").replace("\\", "/")
        if src == want:
            key = dst
            rel = "outgoing"
        elif dst == want:
            key = src
            rel = "incoming"
        else:
            continue
        if key and not e.get("broken"):
            slot = neighbors.setdefault(key, {"page": key, "relations": set()})
            slot["relations"].add(f'{rel}:{e.get("type", "wikilink")}')
    out = [{"page": v["page"],
            "relations": sorted(v["relations"])} for v in neighbors.values()]
    out.sort(key=lambda n: -len(n["relations"]))
    return {"schema": SCHEMA, "page": want, "neighbors": out}


def graph_hubs(limit: int = 10, domain: str | None = None) -> dict:
    graph = _load_graph()
    if domain:
        dom_by_path = {n.get("path"): n.get("domain")
                       for n in graph.get("nodes", [])}
    degree: dict[str, int] = {}
    for e in graph.get("edges", []):
        if e.get("broken"):
            continue
        for end in (e.get("from"), e.get("to")):
            if end:
                degree[end] = degree.get(end, 0) + 1
    hubs = [{"path": p, "degree": d} for p, d in degree.items()
            if not domain or dom_by_path.get(p) == domain]
    hubs.sort(key=lambda h: -h["degree"])
    return {"schema": SCHEMA, "hubs": hubs[:limit]}
