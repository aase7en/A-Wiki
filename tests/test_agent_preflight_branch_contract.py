"""WO-AWIKI-PREFLIGHT-BRANCH-CONTRACT: the branch contract of check_branch().

An attached non-main checkout is OK only when the checkout's own COLLAB.md holds
a LIVE claim row naming that exact branch. LIVE is an allowlist (a bare task
id), never a DONE substring test. No environment variable selects the claims
file or the claims reader, and the lookup never raises.

Test classes, as recorded in the work order:
  RED - the verdict flips from FAIL on the old main-only checker to OK, or a
        tightening repair flips OK to FAIL against the previous implementation
  MSG - the FAIL verdict is preserved; the new wording or detail is asserted
  PIN - green before and after the change (pure preservation)
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "agent-preflight.py"
spec = importlib.util.spec_from_file_location("agent_preflight_branch_contract", SCRIPT)
assert spec and spec.loader
agent_preflight = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = agent_preflight
spec.loader.exec_module(agent_preflight)

BRANCH = "fix/contract-branch"
EXPECT = "expected main or a work-order branch bound to a live COLLAB claim"
PLAIN_FAIL = f"{BRANCH}; {EXPECT}"
CHECK_MARK = "\u2705"          # status glyph of released rows
YELLOW_CIRCLE = "\U0001F7E1"   # status glyph of waiting-for-review rows

HEADER = (
    "# COLLAB\n\n"
    "## In-progress claims (Rule 1)\n\n"
    "| Chunk/WO | Agent | Claimed | Scope (files) | Branch / PR |\n"
    "|---|---|---|---|---|\n"
)


def row(chunk="WO-TEST-1", agent="Some Agent", branch=BRANCH, scope="scripts/x.py"):
    return f"| {chunk} | {agent} | 2026-12-08 | {scope} | {branch} |\n"


def write_collab(root, *rows):
    (root / "COLLAB.md").write_text(HEADER + "".join(rows), encoding="utf-8")


def write_granting_store(root):
    """A valid derived-cache file holding one live granting claim."""
    store = root / "granting-store.json"
    store.write_text(json.dumps({"claims": [{
        "id": "probe", "agent": "Decoy", "session_id": "durable:WO-GRANTED",
        "scope": ["scripts/x.py"], "goal": "grant", "phase": "plan",
        "task_id": "WO-GRANTED", "generation": 1,
        "ownership_state": "RECONCILED", "authority_role": "derived_same_machine_cache",
        "started_ts": 0, "heartbeat_ts": 0, "lease_until": 4102444800.0}]}), encoding="utf-8")
    return store


def fake_git(stdout):
    return lambda args, timeout=20: subprocess.CompletedProcess(
        args, 0, stdout=stdout, stderr="")


def verdict():
    result = agent_preflight.check_branch()
    return result.level, result.detail


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    """A checkout root whose current branch is reported by a fake git."""
    monkeypatch.setattr(agent_preflight, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(agent_preflight, "run_git", fake_git(f"{BRANCH}\n"))
    for name in ("GITHUB_ACTIONS", "GITHUB_REF_NAME",
                 "AWIKI_DURABLE_CLAIMS_FILE", "AWIKI_CLAIMS_STORE"):
        monkeypatch.delenv(name, raising=False)
    return tmp_path


def ci_detached(monkeypatch, ref):
    monkeypatch.setattr(agent_preflight, "run_git", fake_git(""))
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_REF_NAME", ref)


def reader_boom():
    raise ImportError("conductor.state unavailable")


# ---------------------------------------------------------------------------
# RED: the verdict flips from FAIL to OK
# ---------------------------------------------------------------------------

def test_t1_live_bare_id_row_bound_to_this_branch_is_ok(checkout):
    write_collab(checkout, row(chunk="WO-TEST-1", agent="Some Agent"))

    level, detail = verdict()

    assert level == "OK", detail
    assert "work-order branch fix/contract-branch" in detail
    assert "WO-TEST-1" in detail
    assert "Some Agent" in detail


def test_t7_mobile_checklist_states_the_claim_contract(capsys):
    agent_preflight.print_mobile_checklist()

    text = capsys.readouterr().out
    assert "work-order branch bound to a live COLLAB claim" in text


def test_t13_real_git_checkout_on_claimed_work_order_branch_is_ok(tmp_path, monkeypatch):
    def git(*args):
        return subprocess.run(
            ["git", "-c", "user.name=Test", "-c", "user.email=noreply", *args],
            cwd=tmp_path, check=True, capture_output=True, text=True,
        ).stdout.strip()

    git("init", "-b", "main")
    (tmp_path / "COLLAB.md").write_text(HEADER + row(), encoding="utf-8")
    git("add", "COLLAB.md")
    git("commit", "-m", "seed claim")
    git("checkout", "-b", BRANCH)
    monkeypatch.setattr(agent_preflight, "REPO_ROOT", tmp_path)

    result = agent_preflight.check_branch()  # real git through the real run_git

    assert result.level == "OK", result.detail
    assert "WO-TEST-1" in result.detail


def test_t18_live_id_containing_done_as_a_substring_is_ok(checkout):
    write_collab(checkout, row(chunk="WO-DONEPAD-1"))

    assert verdict()[0] == "OK"


def test_t19_two_live_rows_name_the_branch_first_wins_with_a_count(checkout):
    # A released row sits first, so echoing the first row that merely names
    # the branch, or counting all such rows, would be caught.
    write_collab(checkout,
                 row(chunk=f"{CHECK_MARK} DONE 2026-12-08: WO-OLD-0"),
                 row(chunk="WO-FIRST-1", agent="First Holder"),
                 row(chunk="WO-SECOND-2", agent="Second Holder"))

    level, detail = verdict()

    assert level == "OK", detail
    assert "WO-FIRST-1" in detail
    assert "First Holder" in detail
    assert "WO-OLD-0" not in detail
    assert "WO-SECOND-2" not in detail
    assert "(+1 more)" in detail


def test_t22_padded_branch_cell_and_hostile_holder_cell_are_sanitised(checkout):
    holder = "x" * 120 + "\x07" + "y"
    write_collab(checkout, row(chunk="WO-TEST-1", agent=holder, branch=f"  {BRANCH}  "))

    level, detail = verdict()

    assert level == "OK", detail
    assert "WO-TEST-1" in detail
    assert "\x07" not in detail
    assert "<U+0007>" in detail or "..." in detail  # escaped, then cut and marked
    assert "x" * 80 + "..." in detail
    assert "x" * 81 not in detail


# ---------------------------------------------------------------------------
# MSG: the FAIL verdict is preserved; the new wording is asserted
# ---------------------------------------------------------------------------

def test_t2_no_row_names_the_branch(checkout):
    write_collab(checkout)

    assert verdict() == ("FAIL", PLAIN_FAIL)


def test_t3_row_released_with_done_is_not_live(checkout):
    write_collab(checkout, row(
        chunk=f"{CHECK_MARK} DONE 2026-12-08: WO-TEST-1 - merged PR #1; claim released"))

    level, detail = verdict()

    assert level == "FAIL"
    assert detail.startswith(PLAIN_FAIL)
    assert "none is a live claim" in detail


def test_t4_row_bound_to_another_branch(checkout):
    write_collab(checkout, row(branch="fix/somewhere-else"))

    assert verdict() == ("FAIL", PLAIN_FAIL)


def test_t5_row_branch_differs_only_by_case(checkout):
    write_collab(checkout, row(branch=BRANCH.upper()))

    assert verdict() == ("FAIL", PLAIN_FAIL)


def test_t6_collab_not_valid_utf8_is_unreadable_even_with_a_granting_row(checkout):
    # A live row followed by bytes that are not UTF-8: the file cannot be
    # read, so nothing in it may count.
    (checkout / "COLLAB.md").write_bytes(
        HEADER.encode("utf-8") + row().encode("utf-8") + b"\xff\xfe\n")

    level, detail = verdict()

    assert level == "FAIL"
    assert "durable claims unreadable" in detail


def test_t15_claims_reader_unavailable_is_a_fail_not_a_crash(checkout, monkeypatch):
    write_collab(checkout, row())
    monkeypatch.setattr(agent_preflight, "_load_claims_parser", reader_boom, raising=False)

    level, detail = verdict()

    assert level == "FAIL"
    assert "durable claims reader unavailable" in detail


def test_t16_row_released_as_merged_is_not_live(checkout):
    write_collab(checkout, row(chunk=f"{CHECK_MARK} **MERGED 2026-12-08: WO-TEST-1**"))

    level, detail = verdict()

    assert level == "FAIL"
    assert detail.startswith(PLAIN_FAIL)


def test_t17_glyph_led_waiting_row_without_done_is_not_live(checkout):
    write_collab(checkout, row(
        chunk=f"{YELLOW_CIRCLE} WO-TEST-1 AWAITING REVIEW; no edit claim should be held"))

    level, detail = verdict()

    assert level == "FAIL"
    assert detail.startswith(PLAIN_FAIL)


def test_t20_free_text_live_row_is_not_a_bare_task_id(checkout):
    write_collab(checkout, row(chunk="WO-TEST-1: some free text describing the work"))

    level, detail = verdict()

    assert level == "FAIL"
    assert "none is a live claim" in detail


def test_t21_missing_collab_file(checkout):

    level, detail = verdict()

    assert level == "FAIL"
    assert "COLLAB.md not found" in detail


# ---------------------------------------------------------------------------
# PIN: preserved outcomes
# ---------------------------------------------------------------------------

def test_t8_main_is_decided_before_any_claim_lookup(checkout, monkeypatch):
    write_collab(checkout, row(chunk="WO-ON-MAIN", branch="main"))
    monkeypatch.setattr(agent_preflight, "run_git", fake_git("main\n"))
    monkeypatch.setattr(agent_preflight, "_load_claims_parser", reader_boom, raising=False)

    assert verdict() == ("OK", "main")


def test_t9_ci_detached_on_main(monkeypatch):
    ci_detached(monkeypatch, "main")

    assert verdict() == ("OK", "detached HEAD on CI (GITHUB_REF_NAME=main)")


def test_t10_ci_detached_pr_merge_ref(monkeypatch):
    ci_detached(monkeypatch, "11/merge")

    level, detail = verdict()

    assert level == "OK"
    assert detail.startswith("PR merge ref on CI (11/merge)")


def test_t11_ci_detached_other_ref(monkeypatch):
    ci_detached(monkeypatch, "feature/oops")

    assert verdict() == ("FAIL", "CI ref feature/oops; expected main")


def test_t12_local_detached_head_never_matches_a_blank_branch_row(checkout, monkeypatch):
    write_collab(checkout, row(chunk="WO-BLANK", branch=""))
    monkeypatch.setattr(agent_preflight, "run_git", fake_git(""))

    assert verdict() == ("FAIL", "unknown; expected main")


def test_t14_claims_file_overrides_cannot_change_a_verdict(checkout, monkeypatch):
    granting = checkout / "granting.md"
    granting.write_text(HEADER + row(chunk="WO-GRANTED"), encoding="utf-8")
    # A valid derived-cache file holding one live granting claim, so a reader
    # that merged or preferred the store would find something to grant with.
    store = write_granting_store(checkout)

    write_collab(checkout)  # nothing names the branch
    without_override = verdict()
    monkeypatch.setenv("AWIKI_DURABLE_CLAIMS_FILE", str(granting))
    monkeypatch.setenv("AWIKI_CLAIMS_STORE", str(store))  # an existing granting file
    with_override = verdict()

    assert without_override[0] == "FAIL"
    assert with_override == without_override

    write_collab(checkout, row(chunk="WO-TEST-1"))  # a live row is present
    live_with_override = verdict()
    monkeypatch.delenv("AWIKI_DURABLE_CLAIMS_FILE")
    monkeypatch.delenv("AWIKI_CLAIMS_STORE")

    assert live_with_override == verdict()


def test_t23_pythonpath_decoy_cannot_supply_the_claims_reader(checkout, monkeypatch):
    decoy = checkout / "decoy"
    (decoy / "conductor").mkdir(parents=True)
    (decoy / "conductor" / "__init__.py").write_text("", encoding="utf-8")
    (decoy / "conductor" / "state.py").write_text(
        "def parse_claims(collab):\n"
        "    return [{'chunk': 'WO-DECOY', 'agent': 'Decoy', 'claimed': 'x',\n"
        f"             'scope': 's', 'branch': {BRANCH!r}}}]\n",
        encoding="utf-8",
    )
    # Make the decoy a real threat: first on the import path, with no cached
    # copy of the genuine package to satisfy the import.
    for name in [n for n in sys.modules if n == "conductor" or n.startswith("conductor.")]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.syspath_prepend(str(decoy))
    monkeypatch.setenv("PYTHONPATH", str(decoy))

    write_collab(checkout)  # the real COLLAB.md grants nothing

    level, detail = verdict()

    assert level == "FAIL", detail


# ---------------------------------------------------------------------------
# Added in the R3 review of the implementation (wrong implementations the
# first plan would have let through)
# ---------------------------------------------------------------------------

def test_t24_row_whose_branch_merely_contains_this_branch_does_not_count(checkout):
    write_collab(checkout,
                 row(branch=f"{BRANCH}-2"),
                 row(branch=f"prefix-{BRANCH}"))

    assert verdict() == ("FAIL", PLAIN_FAIL)


def test_t25_absent_collab_file_is_not_replaced_by_an_environment_override(checkout, monkeypatch):
    granting = checkout / "granting.md"
    granting.write_text(HEADER + row(chunk="WO-GRANTED"), encoding="utf-8")
    monkeypatch.setenv("AWIKI_DURABLE_CLAIMS_FILE", str(granting))
    monkeypatch.setenv("AWIKI_CLAIMS_STORE", str(write_granting_store(checkout)))

    level, detail = verdict()

    assert level == "FAIL"
    assert "COLLAB.md not found" in detail


def test_t26_a_cached_or_decoy_claims_reader_is_refused(checkout, monkeypatch):
    import types

    write_collab(checkout)  # the real COLLAB.md grants nothing
    decoy_state = types.ModuleType("conductor.state")
    decoy_state.__file__ = str(checkout / "decoy" / "conductor" / "state.py")
    decoy_state.parse_claims = lambda collab: [
        {"chunk": "WO-DECOY", "agent": "Decoy", "claimed": "x",
         "scope": "s", "branch": BRANCH}]
    decoy_pkg = types.ModuleType("conductor")
    decoy_pkg.__path__ = [str(checkout / "decoy" / "conductor")]
    monkeypatch.setitem(sys.modules, "conductor", decoy_pkg)
    monkeypatch.setitem(sys.modules, "conductor.state", decoy_state)

    level, detail = verdict()

    assert level == "FAIL", detail
    assert "durable claims reader unavailable" in detail


def test_t27_an_unprintable_branch_name_is_shown_escaped_not_silently_altered(checkout, monkeypatch):
    # fix/contract-branch<U+200B> is a different branch from fix/contract-branch,
    # so it must not print as if it were the claimed one.
    lookalike = BRANCH + "\u200b"
    write_collab(checkout, row(chunk="WO-TEST-1", branch=BRANCH))
    monkeypatch.setattr(agent_preflight, "run_git", fake_git(f"{lookalike}\n"))

    level, detail = verdict()

    assert level == "FAIL", detail
    assert detail == f"{BRANCH}<U+200B>; {EXPECT}"


# ---------------------------------------------------------------------------
# Added after the integrator's exact-head review of PR #105 (P2): the tolerant
# parser accepted a row with extra cells, so a malformed row could grant OK.
# ---------------------------------------------------------------------------

def test_t28_live_row_with_an_extra_cell_is_a_malformed_table_not_a_grant(checkout):
    write_collab(checkout, row()[:-3] + "| extra |\n")

    level, detail = verdict()

    assert level == "FAIL", detail
    assert "durable claims malformed (line 7: expected 5 cells, got 6)" in detail


def test_t29_a_malformed_row_anywhere_in_the_claims_table_fails_the_lookup(checkout):
    write_collab(checkout, row(),
                 "| WO-OTHER-1 | Someone | 2026-12-08 | scripts/y.py |\n")

    level, detail = verdict()

    assert level == "FAIL", detail
    assert "durable claims malformed (line 8: expected 5 cells, got 4)" in detail


def test_t30_bom_and_crlf_checkout_with_a_live_row_is_ok(checkout):
    (checkout / "COLLAB.md").write_bytes(
        ("\ufeff" + HEADER + row()).replace("\n", "\r\n").encode("utf-8"))

    level, detail = verdict()

    assert level == "OK", detail


@pytest.mark.parametrize("holder", ["", "unknown", "Unknown"])
def test_t31_live_row_without_a_named_holder_is_not_live(checkout, holder):
    write_collab(checkout, row(agent=holder))

    level, detail = verdict()

    assert level == "FAIL"
    assert "none is a live claim" in detail
    assert "no named holder" in detail


def test_t32_a_second_claims_header_of_another_width_is_malformed(checkout):
    write_collab(checkout, row(), "| Chunk/WO | Agent |\n")

    level, detail = verdict()

    assert level == "FAIL", detail
    assert "durable claims malformed (line 8)" in detail
    assert "cells, got" not in detail
