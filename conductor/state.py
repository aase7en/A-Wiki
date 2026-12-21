"""Unified read-only status: COLLAB claims + git branches + hard-gate count.

The conductor never mutates anything through this module — status is a
snapshot others (gate/CLI) reason over.
"""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
from pathlib import Path

SCHEMA = "awiki-conductor/v1"


def parse_claims(collab: Path) -> list[dict]:
    """Parse the in-progress claim table from COLLAB.md (tolerant, read-only)."""
    if not collab.is_file():
        return []
    claims: list[dict] = []
    in_table = False
    for line in collab.read_text(encoding="utf-8").splitlines():
        # anchor ONLY on the claims header — COLLAB has other tables (Lanes)
        if line.startswith("|") and "chunk/wo" in line.lower():
            in_table = True
            continue
        if in_table and line.startswith("|") and "chunk/wo" not in line.lower()                 and set(line.replace("|", "").replace("-", "").strip()) <= set(": "):
            continue  # separator row of the claims table
        if not in_table:
            continue
        if not line.strip():
            # Formatting-only blank lines are tolerated inside the claims
            # section; a non-table prose line still terminates the section.
            continue
        if not line.strip().startswith("|"):
            in_table = False
            continue
        if line.lower().startswith("| lane"):
            in_table = False  # a different table starts
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 4 or cells[0].startswith("_"):
            continue
        claims.append({
            "chunk": cells[0],
            "agent": cells[1] if len(cells) > 1 else "",
            "claimed": cells[2] if len(cells) > 2 else "",
            "scope": cells[3] if len(cells) > 3 else "",
            "branch": cells[4] if len(cells) > 4 else "",
        })
    return claims


class ClaimLookupError(ValueError):
    """Canonical durable claim cannot be resolved exactly and safely."""


def parse_claims_strict(collab: Path) -> list[dict]:
    """Read the claims region, rejecting every row/header width mismatch.

    UTF-8 BOM and CRLF checkouts are supported explicitly. Unlike parse_claims,
    unreadable files and malformed rows raise ClaimLookupError, even when the
    offending row is unrelated to the requested task or is a placeholder.
    """
    try:
        text = collab.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        raise ClaimLookupError(f"CLAIM_TABLE_UNAVAILABLE: {exc}") from None
    return _parse_claims_strict_text(text)


_SEP_CELL = re.compile(r":?-+:?")


def _split_row(line: str) -> list[str]:
    """The cells of one table row. Only the outer delimiters are removed;
    empty edge cells are kept."""
    body = line[1:-1] if line.endswith("|") else line[1:]
    return [cell.strip() for cell in body.split("|")]


def _name(cell: str) -> str:
    """A header cell as a name: lower case, letters and digits only."""
    return re.sub(r"[^a-z0-9]+", "", cell.lower())


def _claims_header_width(cells: list[str]) -> int | None:
    """The width of a claims header, or None for any other row.

    A claims header starts with ``Chunk/WO``. With five cells that is all the
    readers need: they take the owner, the date, the scope and the branch
    from fixed positions. A header of four cells must also NAME the columns:
    `templates/work-orders/COLLAB.md` installs one (`Chunk/WO | Agent |
    Claimed | Scope (files)`), and every repository adopted from it holds
    its claims there. In that table the scope is the fourth cell as well, so
    the readers can evaluate it. They refused it as a table of another
    width, and in such a repository no edit could prove itself outside a
    claim.
    """
    if cells[0].lower() != "chunk/wo":
        return None
    if len(cells) == 5:
        return 5
    if (len(cells) == 4 and [_name(cell) for cell in cells[1:3]] == ["agent", "claimed"]
            and _name(cells[3]).startswith("scope")):
        return 4
    return None


def _row_widths(width: int) -> tuple[int, ...]:
    """The widths a row may have under a claims header of ``width`` cells.

    Under five columns a row has five cells. Under four it has four (no
    branch is recorded), or five: the claim writer publishes its row with
    the branch in a fifth cell, in a table whose header has four as in any
    other.
    """
    return (width, 5) if width == 4 else (5,)


def _expected_cells(width: int) -> str:
    """What a row under a claims header of ``width`` cells may have, as a
    message says it (`_row_widths`)."""
    return " or ".join(str(cells) for cells in _row_widths(width))


def _table_rows(text: str):
    """Yield ``(number, cells, width)`` for every table row in ``text``.

    ``width`` is the width of the claims table the row is taken to belong
    to, and 0 when the row is not under a recognised claims header: a row
    counts as a claim only under a claims header, with one of the widths
    that header allows (`_row_widths`), and before the first line that is
    not a table row. The readers of this module share this one walk, so none
    of them can disagree with another about where the table ends.

    A claims header has exactly five columns, or four that name the agent,
    the date and the scope (`_claims_header_width`). Every reader takes the
    owner, the date, the scope and the branch from fixed positions, so a
    table of another width is not a table any of them can evaluate: read
    positionally, its fourth cell (a status, say) would be taken for the
    scope.
    """
    width = 0
    lines = text.splitlines()
    for number, line in enumerate(lines, 1):
        line = line.strip()
        if not line:
            continue
        if not line.startswith("|"):
            width = 0
            continue
        cells = _split_row(line)
        if cells[0].lower() == "chunk/wo":
            header = _claims_header_width(cells)
            if header is None:
                raise ClaimLookupError(
                    f"CLAIM_TABLE_MALFORMED: claims header at line {number} has "
                    f"{len(cells)} cells, expected 5, or 4 that name Agent, "
                    "Claimed and Scope")
            width = header
            continue
        if cells[0].lower() == "lane":
            # A different table needs a matching separator, not just a Lane cell.
            separator = lines[number].strip() if number < len(lines) else ""
            if separator.startswith("|") and separator.endswith("|"):
                separator_cells = _split_row(separator)
                if len(separator_cells) == len(cells) and all(
                        _SEP_CELL.fullmatch(cell) for cell in separator_cells):
                    width = 0
                    continue
        yield number, cells, width


def _parse_claims_strict_text(text: str) -> list[dict]:
    """Parse the exact already-decoded snapshot; no filesystem access."""
    claims: list[dict] = []
    for _number, cells, width in _table_rows(text):
        if not width:
            continue
        if len(cells) not in _row_widths(width):
            raise ClaimLookupError(
                f"CLAIM_TABLE_MALFORMED: line {_number}, expected "
                f"{_expected_cells(width)} cells, got {len(cells)}")
        if all(_SEP_CELL.fullmatch(cell) for cell in cells):
            continue
        if cells[0].startswith("_"):
            continue
        claims.append({
            "chunk": cells[0], "agent": cells[1], "claimed": cells[2],
            "scope": cells[3], "branch": cells[4] if len(cells) > 4 else "",
        })
    return claims


_DONE_MARKER = re.compile(r"^\u2705\s+(?:\*\*)?DONE\s+\d{4}-\d{2}-\d{2}:")


def live_claims(claims: list[dict]) -> list[dict]:
    """The claims that are still in force: neither a `_`-prefixed placeholder
    nor a row carrying the exact dated historical marker.

    Retired = `_`-prefixed placeholder (the reader's own rule) or the exact
    dated marker `✅ DONE YYYY-MM-DD:` / `✅ **DONE YYYY-MM-DD:` (the two forms
    found in COLLAB.md). A bracketed `[**]` is NOT a historical form and does
    NOT release. Branch spelling (`*-done`), lowercase "done", a scope of
    `done`, or DONE without a date are NOT release: nothing about a row
    releases it but the row's own id.

    Defined once. The entry gate, the claim writer's authority read and the
    edit hook all read through it, so none of them can release a row that
    another still holds.
    """
    live = []
    for claim in claims:
        chunk = str(claim.get("chunk", "")).strip()
        if chunk.startswith("_") or _DONE_MARKER.match(chunk):
            continue
        live.append(claim)
    return live


def _claim_shaped(cells: list[str]) -> bool:
    """Whether table cells have the shape of a claim row, whichever table
    they sit in: five cells and a task id (one word) in the first.

    The other cells are not looked at. The second is the owner of a claim,
    the third the date it was taken and the fourth its scope, and a row is a
    claim whatever they hold: an ISO date, nothing, ``today`` (the spelling
    the entry gate itself suggests), a typo, or no owner and no scope at
    all. Recognising only some of these left a hand-typed row outside the
    table unreported, and the scope it claimed was granted (K11). A separator
    row is not a claim row.
    """
    if len(cells) != 5 or cells[0].startswith("_"):
        return False
    if any(character.isspace() for character in cells[0]):
        return False
    return not all(_SEP_CELL.fullmatch(cell) for cell in cells)


def _resumed_row(rows: list, lines: list[str]) -> int | None:
    """The number of the first row of a table that resumes the claims table
    right after a line typed inside it, or None.

    ``rows`` is what `_table_rows` yielded for ``lines``. The claims table
    ends at its last row. When the line after a row is neither a row nor
    blank, it was typed inside the table: a note, a conflict marker. A table
    row on the very next line is the table continuing after that line, and
    the strict reader counts none of its rows, whatever their cells hold:
    four, six, no owner, no scope. No shape can be recognised there. The
    Lanes table may follow the claims table; its header is not a resumed
    row.
    """
    for row, following in zip(rows, rows[1:]):
        if (not row[2] or following[2] or following[1][0].lower() == "lane"
                or following[0] != row[0] + 2):
            continue
        typed = lines[row[0]].strip()
        # The line between the two rows. A Lane header is a row of its own
        # table: the Lanes table may follow the claims table directly.
        if typed and not typed.startswith("|"):
            return following[0]
    return None


def _edited_header_number(lines: list[str]) -> int | None:
    """The number of a claims header whose spelling was edited, or None.

    The strict reader finds the claims table by the exact spelling of its
    header cell. A space typed into that cell leaves every row of the table
    outside the recognised table, and a row of four or six cells there has
    no shape the content check can recognise.
    """
    for number, line in enumerate(lines, 1):
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        first = _split_row(stripped)[0]
        if first.lower() != "chunk/wo" and _name(first) == "chunkwo":
            return number
    return None


def claims_table_defects(text: str,
                         table: str = "the accepted claims table") -> list[str]:
    """Reasons why a COLLAB.md must not be read as "no claims".

    The strict reader finds the claims table by the exact spelling of its
    header and ends it at the first line that is not a table row. That is
    right for a healthy document and silent for a damaged one: a merge
    conflict marker, one edited header cell or one stray line inside the
    table leaves every claim after it outside the recognised table, and the
    reader returns the rows it still sees without a word about the rest.
    This check tells the two apart. It only reports; the caller decides what
    to do with a report.

    A row outside the table is reported by its shape (five cells and a task
    id), wherever it lies. A row of another shape is reported by its place:
    a table that resumes the claims table right after a line typed inside
    it, and a table under a claims header whose spelling was edited.

    ``table`` names the table in the report: the accepted line's by default,
    or ``"the checkout's claims table"`` for a reader of the working copy.

    A claims header of another width is reported too. The writer, the entry
    gate and the hook read the table strictly before they call this, and the
    strict reader refuses such a header first, so they do not see that
    report. It is here for a caller that comes without the strict read.
    """
    defects: list[str] = []
    lines = text.splitlines()
    for number, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped.startswith("<<<<<<< ") or stripped.startswith(">>>>>>> "):
            defects.append(f"{table} carries a merge-conflict marker at line {number}")
    # Row by row, not by comparing totals: rows that are still counted can
    # outnumber the ones that were dropped.
    try:
        rows = list(_table_rows(text))
    except ClaimLookupError as exc:
        # A claims header of another width: no row under it can be evaluated.
        return defects + [f"{table} cannot be read as a claims table: {exc}"]
    outside = [number for number, cells, width in rows
               if not width and _claim_shaped(cells)]
    if outside:
        defects.append(
            f"{len(outside)} claim-shaped row(s) in {table} lie "
            f"outside a recognised claims table (first at line {outside[0]})")
    resumed = _resumed_row(rows, lines)
    if resumed is not None:
        defects.append(
            f"{table} resumes at line {resumed} after a line typed inside it; "
            "the rows there are not read")
    edited = _edited_header_number(lines)
    if edited is not None:
        defects.append(
            f"{table} has a claims header at line {edited} that is not spelled "
            "`Chunk/WO`; the rows under it are not read")
    return defects


def _scope_items(raw: str) -> list[str]:
    return [part.strip() for part in re.split(r"[;,]", raw) if part.strip()]


#: Environment variables that move a Git command to another repository, make
#: it read this one through another object store, or change which repository
#: is found from a directory that is not one. Every git process that reads
#: the claims must describe the repository at the given root and nothing
#: else, so a child git process inherits none of them. Three of them were
#: shown to move the authority read when inherited (GIT_DIR, GIT_COMMON_DIR,
#: GIT_OBJECT_DIRECTORY; S1o, K9), and GIT_DIR moved the branch checks of
#: the writer (K21), the branch list of the entry gate, the generation of a
#: claim and the place of the writer's lock (K26). The others are removed on
#: the same principle: no value was found that makes them matter.
#: The readers are the writer, the entry gate, the canonical reader and the
#: hook, and this is the environment of their git processes. Three other
#: git processes of the package are not theirs and keep the caller's
#: environment: `agent_claims._canonical_repo_root`, which only decides
#: where the TTL cache file lives, and two of the review pipeline
#: (`conductor/pipeline.py`, `conductor/review_bridge.py`), which read no
#: claim.
GIT_REDIRECTS = frozenset({
    "GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE",
    "GIT_REPLACE_REF_BASE", "GIT_CEILING_DIRECTORIES",
    "GIT_DISCOVERY_ACROSS_FILESYSTEM", "GIT_PREFIX", "GIT_IMPLICIT_WORK_TREE",
})


def git_environment() -> dict:
    """The child-process environment of every git process that reads the
    claims."""
    env = {key: value for key, value in os.environ.items() if key not in GIT_REDIRECTS}
    # A replace ref makes git serve another object in place of a committed
    # one. What is committed is what is read.
    env["GIT_NO_REPLACE_OBJECTS"] = "1"
    return env


def _git(repo_root: Path, *args: str) -> str:
    try:
        proc = subprocess.run(
            ["git", *args], cwd=str(repo_root), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=15, env=git_environment(),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ClaimLookupError(f"GIT_UNAVAILABLE: {exc}") from None
    if proc.returncode != 0:
        raise ClaimLookupError(
            f"GIT_UNAVAILABLE: {(proc.stderr or proc.stdout).strip()[:160]}")
    return proc.stdout.strip()


def require_complete_claim_history(repo_root: Path | str) -> None:
    """Fail closed when Git history is intentionally incomplete.

    Durable claim generation is derived from COLLAB history. A shallow clone
    cannot prove prior generations, so it must never mint a canonical
    generation/claim id or persist a new durable claim from partial history.
    """
    root = Path(repo_root)
    try:
        shallow = _git(root, "rev-parse", "--is-shallow-repository").strip().lower()
    except ClaimLookupError:
        # Preserve legacy behavior for non-Git/test roots; callers that require
        # Git identity still fail at their existing branch/history checks.
        return
    if shallow == "true":
        raise ClaimLookupError(
            "GIT_HISTORY_SHALLOW: fetch full history before resolving durable claim generation"
        )


def claim_generation(repo_root: Path, task_id: str) -> int:
    """Return the current durable COLLAB generation for one exact task id.

    Every committed claim-row addition/replacement advances generation. The
    current uncommitted claim-row addition/replacement also counts so a newly
    reacquired task rotates generation *before* the mandatory claim commit.
    """
    require_complete_claim_history(repo_root)
    escaped = re.escape(task_id.strip())
    if not escaped:
        raise ClaimLookupError("TASK_ID_REQUIRED")
    row = re.compile(rf"^\+\|\s*{escaped}\s*\|", re.MULTILINE)

    committed = 0
    try:
        patch = _git(repo_root, "log", "--format=", "--patch", "--", "COLLAB.md")
        committed = len(row.findall(patch))
    except ClaimLookupError:
        pass

    pending = 0
    try:
        # HEAD comparison includes both staged and unstaged changes.
        working = _git(repo_root, "diff", "HEAD", "--", "COLLAB.md")
        pending = len(row.findall(working))
    except ClaimLookupError:
        pass

    return max(1, committed + pending)


def claim_generation_strict(repo_root: Path, task_id: str) -> int:
    """Derive generation only after successful full-history, log and diff reads.

    Every Git failure propagates as ClaimLookupError (GIT_UNAVAILABLE); shallow
    history raises GIT_HISTORY_SHALLOW. No legacy best-effort fallback is used.
    """
    escaped = re.escape(task_id.strip())
    if not escaped:
        raise ClaimLookupError("TASK_ID_REQUIRED")
    shallow = _git(repo_root, "rev-parse", "--is-shallow-repository").lower()
    if shallow == "true":
        raise ClaimLookupError(
            "GIT_HISTORY_SHALLOW: fetch full history before resolving durable claim generation")
    if shallow != "false":
        raise ClaimLookupError("GIT_UNAVAILABLE: invalid shallow-history response")
    row = re.compile(rf"^\+\|\s*{escaped}\s*\|", re.MULTILINE)
    patch = _git(repo_root, "log", "--format=", "--patch", "--", "COLLAB.md")
    working = _git(repo_root, "diff", "HEAD", "--", "COLLAB.md")
    return max(1, len(row.findall(patch)) + len(row.findall(working)))


def _repo_identity(repo_root: Path) -> str:
    try:
        remote = _git(repo_root, "remote", "get-url", "origin")
    except ClaimLookupError:
        return repo_root.name
    match = re.search(r"github\.com[/:]([^/]+/[^/]+?)(?:\.git)?$", remote)
    return match.group(1) if match else repo_root.name


def _validate_branch_name(repo_root: Path, branch: str) -> str:
    branch = (branch or "").strip()
    if not branch or branch.startswith("<"):
        raise ClaimLookupError("BRANCH_UNBOUND")
    try:
        _git(repo_root, "check-ref-format", "--branch", branch)
    except ClaimLookupError:
        raise ClaimLookupError(f"BRANCH_INVALID: {branch}") from None
    return branch


def _branch_head(repo_root: Path, branch: str) -> str:
    branch = _validate_branch_name(repo_root, branch)
    # Resolve only literal branch refs. `show-ref --verify` does not interpret
    # reflog/revision expressions, so values like main@{1} cannot masquerade
    # as durable branch identity.
    for ref in (f"refs/remotes/origin/{branch}", f"refs/heads/{branch}"):
        try:
            sha = _git(repo_root, "show-ref", "--verify", "--hash", ref)
        except ClaimLookupError:
            continue
        if not re.fullmatch(r"[0-9a-f]{40}", sha):
            continue
        try:
            commit = _git(repo_root, "rev-parse", "--verify", f"{sha}^{{commit}}")
        except ClaimLookupError:
            continue
        if re.fullmatch(r"[0-9a-f]{40}", commit):
            return commit
    raise ClaimLookupError(f"BRANCH_HEAD_UNRESOLVED: {branch}")


def _public_scope_items(raw: str) -> list[str]:
    items = _scope_items(raw)
    if not items:
        raise ClaimLookupError("SCOPE_UNSAFE: empty scope")
    for item in items:
        normalized = item.replace("\\", "/")
        if ("|" in item or any(ch in item for ch in "\r\n") or
                any(ord(ch) < 32 for ch in item) or
                item.startswith(("/", "\\", "~")) or
                re.match(r"^[A-Za-z]:[\\/]", item) or
                any(part == ".." for part in normalized.split("/"))):
            raise ClaimLookupError(f"SCOPE_UNSAFE: {item!r}")
    return items


def read_canonical_claim(repo_root: Path | str, task_id: str) -> dict:
    """Read one exact canonical repo claim from COLLAB/Git.

    No fuzzy task matching and no machine-local worktree path is emitted.
    The consuming runtime must independently verify its local worktree binding.
    """
    return _read_canonical_claim(repo_root, task_id, strict=False)


def read_canonical_claim_strict(repo_root: Path | str, task_id: str) -> dict:
    """Opt-in fail-closed canonical reader; legacy consumers are unchanged.

    Raises ClaimLookupError on malformed tables, ambiguity or unavailable Git
    history, in addition to the existing owner/branch/scope validation errors.
    COLLAB.md is decoded as UTF-8 with optional BOM and CRLF tolerance.
    """
    return _read_canonical_claim(repo_root, task_id, strict=True)


def _read_canonical_claim(repo_root: Path | str, task_id: str, *, strict: bool) -> dict:
    root = Path(repo_root)
    task = (task_id or "").strip()
    if not task:
        raise ClaimLookupError("TASK_ID_REQUIRED")
    parser = parse_claims_strict if strict else parse_claims
    matches = [c for c in parser(root / "COLLAB.md")
               if c["chunk"].strip() == task]
    if not matches:
        raise ClaimLookupError(f"CLAIM_NOT_FOUND: {task}")
    if len(matches) != 1:
        raise ClaimLookupError(f"CLAIM_AMBIGUOUS: {task}")
    claim = matches[0]
    owner = claim["agent"].strip()
    if not owner or owner.lower() == "unknown":
        raise ClaimLookupError(f"OWNER_UNBOUND: {task}")
    generation = (claim_generation_strict(root, task) if strict
                  else claim_generation(root, task))
    head = _branch_head(root, claim["branch"])
    scope = _public_scope_items(claim["scope"])
    digest_input = "\0".join((
        _repo_identity(root), task, str(generation), owner,
        claim["claimed"], claim["branch"], ";".join(scope),
    ))
    claim_id = "awiki-claim-" + hashlib.sha256(
        digest_input.encode("utf-8")).hexdigest()[:20]
    return {
        "schema": "awiki-claim-reader/v1",
        "authority_source": "COLLAB.md+Git",
        "repository": _repo_identity(root),
        "task_id": task,
        "claim_id": claim_id,
        "generation": generation,
        "agent": owner,
        "claimed_at": claim["claimed"],
        "scope": scope,
        "branch": claim["branch"],
        "branch_head_sha": head,
        "worktree_binding": "CONSUMER_VERIFY_REQUIRED",
    }


def list_branches(repo_root: Path) -> list[str]:
    """The branches of the repository at ``repo_root``, whatever git
    variables the caller inherited (a `GIT_DIR` of another repository made
    the entry gate look there)."""
    try:
        out = subprocess.run(
            ["git", "branch", "--format=%(refname:short)"],
            capture_output=True, text=True, timeout=15, cwd=str(repo_root),
            env=git_environment(),
        )
    except (OSError, subprocess.SubprocessError):
        return []
    return [b for b in out.stdout.split() if b]


def count_hard_gates(repo_root: Path) -> int:
    sys_path = repo_root / "scripts" / "hooks"
    if not sys_path.is_dir():
        return 0
    import sys
    inserted = str(sys_path)
    if inserted not in sys.path:
        sys.path.insert(0, inserted)
    try:
        import registry  # type: ignore
    except Exception:
        return 0
    return sum(1 for e in registry.HOOK_REGISTRY.values()
               if e.get("classification") == "hard")


def conductor_status(repo_root: Path | None = None) -> dict:
    root = Path(repo_root) if repo_root else Path.cwd()
    return {
        "schema": SCHEMA,
        "repo": root.name,
        "claims": parse_claims(root / "COLLAB.md"),
        "branches": list_branches(root),
        "gate_tools": count_hard_gates(root),
    }
