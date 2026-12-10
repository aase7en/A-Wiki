"""Entry gate — the continuity gate as a machine verdict (read-only).

GO/NO-GO before an agent starts a topic:
   1. claims readable, in the checkout and on the accepted line? -> collab_read
      (and `unreadable` says what could not be read, and why)
   2. topic conflicts a live claim/branch?     -> no_conflict (+ conflicts[])
   3. a claim row is suggested for the agent   -> claim_row (best-effort)
"""
from __future__ import annotations

import re
from pathlib import Path

from .state import (ClaimLookupError, _parse_claims_strict_text,
                    claims_table_defects, list_branches, live_claims)


def _slug(topic: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")


def entry_gate(repo_root: Path | None = None, topic: str = "",
               agent: str = "unknown") -> dict:
    root = Path(repo_root) if repo_root else Path.cwd()
    collab = root / "COLLAB.md"
    # Same strict reader + release rule as the durable writer and the claim
    # hook, both from conductor.state. Unevaluable authority (wrong-width row
    # or header, bad encoding) is a NO-GO, never an empty claim set; a retired
    # row (exact dated DONE marker or a `_`-prefixed placeholder) is not a
    # live conflict. The table is read ONCE: the claims and the verdict on
    # the table's shape are taken from the same bytes.
    collab_ok = True
    unreadable: list[str] = []  # why the claims could not be read, each cause
    claims: list[dict] = []
    if collab.is_file():
        try:
            text = collab.read_text(encoding="utf-8-sig")
            claims = _parse_claims_strict_text(text)
            # The same content rule as the writer and the hook. A row that a
            # stray line or a conflict marker has left outside the recognised
            # table is a claim this gate cannot afford to ignore: passing the
            # topic would send an agent onto a scope that is taken (K15).
            defects = claims_table_defects(text, "the checkout's claims table")
        except (ClaimLookupError, OSError, UnicodeError) as exc:
            collab_ok = False
            unreadable.append(f"the checkout's claims table: {exc}")
        else:
            claims = live_claims(claims)
            collab_ok = not defects
            if defects:
                unreadable.append(f"the checkout's claims table: {defects[0]}")
    else:
        unreadable.append("the checkout has no COLLAB.md")
    if collab_ok:
        # The accepted line, by the reader of the writer and of the hook: a
        # claim is effective once it is committed there, so a published
        # claim conflicts in a checkout whose table predates it as well. An
        # accepted line that cannot be evaluated is a NO-GO. The writer and
        # the hook refused on it while this gate gave GO on the checkout
        # alone, and an agent was sent to start work in which every claim
        # would be refused and every edit denied. A repository with no
        # accepted line, and a directory that is no repository, carry
        # nothing published: that is not an error. Only what a read can fail
        # with is caught: a programming error in the reader is not a table
        # that cannot be read, and is not hidden behind a NO-GO.
        try:
            from .bridge import _authority_claims
            claims += _authority_claims(root, table_absent_ok=True)
        except (OSError, UnicodeError, RuntimeError) as exc:
            collab_ok = False
            unreadable.append(f"the accepted line: {exc}")
    branches = list_branches(root)

    topic_slug = _slug(topic)
    conflicts: list[str] = []
    for c in claims:
        hay = " ".join([c["chunk"], c["branch"], c["scope"]]).lower()
        if topic_slug and (topic_slug in hay.replace("|", "-") or
                           topic.lower() in hay):
            conflict = f"{c['chunk']} (agent={c['agent'] or '?'}, branch={c['branch'] or '?'})"
            # A row the checkout and the accepted line both hold is named once.
            if conflict not in conflicts:
                conflicts.append(conflict)
    for b in branches:
        if topic_slug and topic_slug in b.lower():
            conflicts.append(f"branch:{b}")

    checks = {
        "collab_read": collab.is_file() and collab_ok,
        "no_conflict": not conflicts,
        "agent_named": bool(agent and agent != "unknown"),
    }
    verdict = "GO" if all(checks.values()) else "NO-GO"
    claim_row = (f"| {topic_slug or 'task'} | {agent} | today | <scope> | "
                 f"<branch> |")
    return {"verdict": verdict, "checks": checks, "conflicts": conflicts,
            "claim_row": claim_row, "topic": topic, "agent": agent,
            "unreadable": "; ".join(unreadable)}
