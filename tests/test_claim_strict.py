"""Issue #74: opt-in fail-closed claims without changing lenient consumers."""
import subprocess

import pytest

from conductor import state


HEADER = "| Chunk/WO | Agent | Claimed | Scope | Branch / PR |\n|---|---|---|---|---|\n"
ROW = "| WO-P1-551 | owner | 2026-11-06 | conductor/** | main |\n"


@pytest.fixture
def repo(tmp_path):
    def git(*args):
        return subprocess.run(
            ["git", "-c", "user.name=Test", "-c", "user.email=noreply",
             *args], cwd=tmp_path, check=True, capture_output=True, text=True,
        ).stdout.strip()

    git("init", "-b", "main")
    (tmp_path / "COLLAB.md").write_text(HEADER + ROW, encoding="utf-8")
    git("add", "COLLAB.md")
    git("commit", "-m", "seed claim")
    return tmp_path


def test_happy_path_matches_legacy_canonical_record(repo):
    expected = state.read_canonical_claim(repo, "WO-P1-551")
    assert state.read_canonical_claim_strict(repo, "WO-P1-551") == expected
    assert expected["generation"] == 1


@pytest.mark.parametrize("bad", [
    "| WO-P1-551 | foreign-owner |",
    "| unrelated | foreign-owner |",
    "| unrelated | foreign-owner | date | scope | branch | extra |",
    "| _placeholder |",
    "|---|---|",
    "| WO-P1-551 | foreign-owner | date | scope | main ||",
])
def test_malformed_row_anywhere_in_claim_region_refuses(repo, bad):
    (repo / "COLLAB.md").write_text(HEADER + ROW + "\n" + bad + "\n", encoding="utf-8")
    with pytest.raises(state.ClaimLookupError, match="CLAIM_TABLE_MALFORMED"):
        state.read_canonical_claim_strict(repo, "WO-P1-551")


@pytest.mark.parametrize("conflict", [False, True])
@pytest.mark.parametrize("reader", ["parser", "canonical"])
def test_short_lane_row_cannot_hide_claims(repo, conflict, reader):
    row = ROW.replace("WO-P1-551", "TASK-X")
    text = HEADER + row + "| Lane | someone |\n"
    if conflict:
        text += row.replace("| owner |", "| conflicting-owner |")
    (repo / "COLLAB.md").write_text(text, encoding="utf-8")
    with pytest.raises(state.ClaimLookupError, match="CLAIM_TABLE_MALFORMED"):
        if reader == "parser":
            state.parse_claims_strict(repo / "COLLAB.md")
        else:
            state.read_canonical_claim_strict(repo, "TASK-X")


def test_legacy_malformed_conflict_still_skips(repo):
    (repo / "COLLAB.md").write_text(
        HEADER + ROW + "| WO-P1-551 | foreign-owner |\n", encoding="utf-8")
    assert state.read_canonical_claim(repo, "WO-P1-551")["agent"] == "owner"


def test_ambiguity_refuses(repo):
    (repo / "COLLAB.md").write_text(HEADER + ROW + ROW, encoding="utf-8")
    with pytest.raises(state.ClaimLookupError, match="CLAIM_AMBIGUOUS"):
        state.read_canonical_claim_strict(repo, "WO-P1-551")


@pytest.mark.parametrize("encoding,newline", [
    ("utf-8", "\r\n"), ("utf-8-sig", "\n"), ("utf-8-sig", "\r\n"),
])
def test_windows_bom_and_crlf_tolerance(repo, encoding, newline):
    # BOM directly before the header also exercises header recognition.
    (repo / "COLLAB.md").write_bytes((HEADER + ROW).replace("\n", newline).encode(encoding))
    result = state.read_canonical_claim_strict(repo, "WO-P1-551")
    assert result["agent"] == "owner"
    assert result["scope"] == ["conductor/**"]


@pytest.mark.parametrize("command", ["rev-parse", "log", "diff"])
def test_git_history_unavailable_is_typed_error(repo, monkeypatch, command):
    original = state._git

    def unavailable(root, *args):
        if args[0] == command:
            raise state.ClaimLookupError("GIT_UNAVAILABLE: injected " + command)
        return original(root, *args)

    monkeypatch.setattr(state, "_git", unavailable)
    with pytest.raises(state.ClaimLookupError, match="GIT_UNAVAILABLE"):
        state.read_canonical_claim_strict(repo, "WO-P1-551")


def test_legacy_git_history_failure_still_defaults_to_one(repo, monkeypatch):
    def unavailable(*args):
        raise state.ClaimLookupError("GIT_UNAVAILABLE: injected")

    monkeypatch.setattr(state, "_git", unavailable)
    assert state.claim_generation(repo, "WO-P1-551") == 1


def test_strict_generation_rejects_shallow_history(repo, monkeypatch):
    monkeypatch.setattr(state, "_git", lambda *args: "true")
    with pytest.raises(state.ClaimLookupError, match="GIT_HISTORY_SHALLOW"):
        state.claim_generation_strict(repo, "WO-P1-551")


def test_strict_generation_counts_pending_replacement(repo):
    (repo / "COLLAB.md").write_text(
        HEADER + ROW.replace("| owner |", "| replacement |"), encoding="utf-8")
    assert state.claim_generation_strict(repo, "WO-P1-551") == 2


def test_parser_region_excludes_other_tables_and_prose(tmp_path):
    collab = tmp_path / "COLLAB.md"
    collab.write_text(
        "| Lane | Description |\n|---|---|\n| malformed |\n\n" + HEADER + ROW
        + "\n| Lane | Description |\n|---|---|\n| malformed |\n"
        + "prose ends table\n| malformed |\n", encoding="utf-8")
    claims = state.parse_claims_strict(collab)
    assert claims == state.parse_claims(collab)
    assert [claim["chunk"] for claim in claims] == ["WO-P1-551"]


def test_empty_branch_cell_is_not_stripped_away(tmp_path):
    collab = tmp_path / "COLLAB.md"
    collab.write_text(HEADER + ROW.replace("main |", "|"), encoding="utf-8")
    assert state.parse_claims_strict(collab)[0]["branch"] == ""


@pytest.mark.parametrize("task,error", [("", "TASK_ID_REQUIRED"), ("missing", "CLAIM_NOT_FOUND")])
def test_exact_task_required(repo, task, error):
    with pytest.raises(state.ClaimLookupError, match=error):
        state.read_canonical_claim_strict(repo, task)


def test_file_read_failure_uses_existing_error_type(tmp_path):
    with pytest.raises(state.ClaimLookupError, match="CLAIM_TABLE_UNAVAILABLE"):
        state.parse_claims_strict(tmp_path / "absent.md")


@pytest.mark.parametrize("failure", [OSError("no git"), subprocess.TimeoutExpired("git", 15)])
def test_git_process_exceptions_are_typed(repo, monkeypatch, failure):
    def unavailable(*args, **kwargs):
        raise failure

    monkeypatch.setattr(state.subprocess, "run", unavailable)
    with pytest.raises(state.ClaimLookupError, match="GIT_UNAVAILABLE"):
        state.claim_generation_strict(repo, "WO-P1-551")


def test_git_nonzero_exit_is_typed(repo, monkeypatch):
    monkeypatch.setattr(state.subprocess, "run", lambda *args, **kwargs:
                        subprocess.CompletedProcess(args, 1, "", "history unavailable"))
    with pytest.raises(state.ClaimLookupError, match="GIT_UNAVAILABLE"):
        state.claim_generation_strict(repo, "WO-P1-551")


def test_invalid_shallow_probe_is_not_complete_history(repo, monkeypatch):
    monkeypatch.setattr(state, "_git", lambda *args: "")
    with pytest.raises(state.ClaimLookupError, match="GIT_UNAVAILABLE"):
        state.claim_generation_strict(repo, "WO-P1-551")


@pytest.mark.parametrize("header", ["| Chunk/WO | Agent |\n", HEADER + "| Chunk/WO | Agent |\n"])
def test_malformed_header_refuses(tmp_path, header):
    collab = tmp_path / "COLLAB.md"
    collab.write_text(header + ROW, encoding="utf-8")
    with pytest.raises(state.ClaimLookupError, match="CLAIM_TABLE_MALFORMED"):
        state.parse_claims_strict(collab)


def test_defects_report_a_header_of_another_width_instead_of_raising():
    """`claims_table_defects` only reports. On a claims header it cannot
    read it raised instead, and a caller that asked it alone got an
    exception where it expected a verdict."""
    text = ("| Chunk/WO | Agent | Claimed | Status | Scope | Branch |\n"
            "|---|---|---|---|---|---|\n" + ROW)
    defects = state.claims_table_defects(text)
    assert len(defects) == 1
    assert "the accepted claims table cannot be read as a claims table" in defects[0]
    assert "6 cells" in defects[0]
    assert state.claims_table_defects(text, "the checkout's claims table") == [
        defects[0].replace("the accepted claims table", "the checkout's claims table")]


# The claims table `templates/work-orders/COLLAB.md` installs: four columns.
FOUR = "| Chunk/WO | Agent | Claimed | Scope (files) |\n|---|---|---|---|\n"
FOUR_ROW = "| WO-P1-552 | owner | 2026-11-06 | conductor/** |\n"


def test_a_claims_table_of_four_columns_is_read(tmp_path):
    """The header of the tracked template. It was refused as a table of
    another width, and with it every row in it: no reader could evaluate the
    claims of a repository adopted from the template. The scope is the fourth
    cell in this table as in any other, so the table is evaluated. A
    five-cell row under the four-column header is a row the claim writer
    publishes, with the branch in a fifth cell; it is read with its branch."""
    collab = tmp_path / "COLLAB.md"
    collab.write_text(FOUR + FOUR_ROW + ROW, encoding="utf-8")

    claims = state.parse_claims_strict(collab)

    assert [(c["chunk"], c["scope"], c["branch"]) for c in claims] == [
        ("WO-P1-552", "conductor/**", ""), ("WO-P1-551", "conductor/**", "main")]


@pytest.mark.parametrize("header", [
    "| Chunk/WO | Agent | Claimed | Status |\n|---|---|---|---|\n",   # the scope is not named
    "| Chunk/WO | Owner | Claimed | Scope |\n|---|---|---|---|\n",     # the agent is not named
    "| Chunk/WO | Agent | Updated | Scope |\n|---|---|---|---|\n",     # the date is not named
])
def test_a_claims_header_of_four_cells_must_name_its_columns(tmp_path, header):
    """With four cells the readers can take the scope from the fourth cell
    only when the header says that is what it is. A four-column table of
    other columns is a table of another width."""
    collab = tmp_path / "COLLAB.md"
    collab.write_text(header + ROW, encoding="utf-8")
    with pytest.raises(state.ClaimLookupError, match="claims header at line 1 has 4 cells"):
        state.parse_claims_strict(collab)


@pytest.mark.parametrize("header, row, expected", [
    (FOUR, "| WO-X | o | d | s | b | x |\n", "expected 4 or 5 cells, got 6"),
    (HEADER, "| WO-X | o | d | s |\n", "expected 5 cells, got 4"),
])
def test_a_row_has_the_width_of_its_header_or_of_the_writers_row(tmp_path, header, row, expected):
    """Under four columns a row has four cells or five; under five, five. A
    row of four cells under a five-column header is still a wrong-width row,
    and six cells are wrong under either."""
    collab = tmp_path / "COLLAB.md"
    collab.write_text(header + row, encoding="utf-8")
    with pytest.raises(state.ClaimLookupError,
                       match="CLAIM_TABLE_MALFORMED: line 3, " + expected):
        state.parse_claims_strict(collab)


def test_a_placeholder_row_outside_the_table_is_not_a_hidden_claim():
    """The other side of the shape rule. A `_`-prefixed row is the reader's
    own placeholder wherever it lies, and makes no table unevaluable."""
    text = (HEADER + "\nThe table ends at this paragraph.\n"
            + "| _T-OLD | owner | 2026-12-10 | scripts/** | main |\n")
    assert state.claims_table_defects(text) == []


HIDDEN = {
    "four cells": "| T-H | other | 2026-12-10 | scripts/** |",
    "six cells": "| T-H | other | 2026-12-10 | scripts/** | main | x |",
    "no owner": "| T-H |  | 2026-12-10 | scripts/** | main |",
    "no scope": "| T-H | other | 2026-12-10 |  | main |",
}


@pytest.mark.parametrize("row", HIDDEN.values(), ids=HIDDEN.keys())
@pytest.mark.parametrize("typed", ["a note typed inside the table\n", "<<<<<<< HEAD\n"])
def test_a_table_that_resumes_the_claims_table_is_reported_whatever_its_rows_look_like(row, typed):
    """A line typed inside the claims table ends it for the strict reader,
    and the rows after it are not read. The content check found them by
    shape, which is five cells with an owner and a scope: a row of four
    cells (the template's shape), of six, or with an empty owner or scope
    cell was not reported, and its scope was granted. It is reported by its
    place now: the table resumes on the very next line."""
    defects = state.claims_table_defects(HEADER + typed + row + "\n", "the checkout's claims table")
    assert defects[-1] == (
        "the checkout's claims table resumes at line 4 after a line typed "
        "inside it; the rows there are not read")


def test_the_lanes_table_may_follow_the_claims_table():
    """The other side of the resume rule. The Lanes table has a header of
    its own and may sit right after the claims table, with or without a
    blank line between."""
    lanes = ("| Lane | theme | owns | never |\n|---|---|---|---|\n"
             "| A | ui | docs/** | tests/** |\n")
    assert state.claims_table_defects(HEADER + ROW + lanes) == []
    assert state.claims_table_defects(HEADER + ROW + "\n" + lanes) == []


def test_a_lanes_header_after_a_line_of_text_is_not_a_resumed_row():
    """The Lanes table has a header of its own. Behind one line of text (a
    heading, say) that header is not a table that resumes the claims table:
    no claim is written under a first cell `Lane`. It makes a difference
    only when the separator under that header does not match it, so that
    the header stands as a row on its own. Reported as resumed, it would
    have made the table unevaluable, and every edit in the repository
    denied, for a typo in the Lanes table."""
    lanes = ("| Lane | theme | owns | never |\n|---|---|---|---|\n"
             "| A | ui | docs/** | tests/** |\n")
    broken = ("| Lane | theme | owns | never |\n|---|---|---|\n"
              "| A | ui | docs/** | tests/** |\n")
    assert state.claims_table_defects(HEADER + ROW + "### Lanes\n" + lanes) == []
    assert state.claims_table_defects(HEADER + ROW + "### Lanes\n" + broken) == []


def test_a_claims_header_with_a_space_typed_into_it_is_reported():
    """The strict reader finds the claims table by the exact spelling of its
    header cell. A space typed into that cell leaves the rows under it
    outside the recognised table, where a row of four cells has no shape the
    content check recognises. The header is reported itself."""
    edited = ("| Chunk / WO | Agent | Claimed | Scope (files) |\n|---|---|---|---|\n"
              "| T-H | other | 2026-12-10 | scripts/** |\n")
    assert state.claims_table_defects(edited) == [
        "the accepted claims table has a claims header at line 1 that is not "
        "spelled `Chunk/WO`; the rows under it are not read"]
    # Under an edited header of five columns the rows have the shape of
    # claim rows and are reported by it first (K11).
    five = ("| Chunk / WO | Agent | Claimed | Scope | Branch / PR |\n"
            "|---|---|---|---|---|\n| T-H | other | 2026-12-10 | scripts/** | main |\n")
    defects = state.claims_table_defects(five)
    assert len(defects) == 2
    assert defects[0].startswith("1 claim-shaped row")


@pytest.mark.parametrize("row", [
    "| T-H |  | 2026-12-10 | scripts/** | main |",
    "| T-H | other | 2026-12-10 |  | main |",
])
def test_a_claim_row_with_no_owner_or_no_scope_is_still_a_claim_row(row):
    """A row is a claim whatever its cells hold (K11). One typed without an
    owner, or without a scope, did not have the shape of a claim row and was
    not reported outside the table."""
    text = HEADER + "\nThe table ends at this paragraph.\n" + row + "\n"
    assert state.claims_table_defects(text) == [
        "1 claim-shaped row(s) in the accepted claims table lie outside a "
        "recognised claims table (first at line 5)"]


@pytest.mark.parametrize("old,new,error", [
    ("| owner |", "| unknown |", "OWNER_UNBOUND"),
    ("conductor/**", "/private/**", "SCOPE_UNSAFE"),
    ("| main |", "| |", "BRANCH_UNBOUND"),
    ("| main |", "| main@{1} |", "BRANCH_INVALID"),
])
def test_strict_reader_keeps_existing_validation(repo, old, new, error):
    (repo / "COLLAB.md").write_text(HEADER + ROW.replace(old, new), encoding="utf-8")
    with pytest.raises(state.ClaimLookupError, match=error):
        state.read_canonical_claim_strict(repo, "WO-P1-551")
