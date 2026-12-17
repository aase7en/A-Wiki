"""Compact read-only cards over the canonical skill registry and route().

This module deliberately does not duplicate matching, register hooks, execute
skills, or load SKILL.md bodies. It applies the Issue #76 routing-profile policy
over the canonical matcher (WO-AWIKI-SKILLECO-DIET-01).
"""
from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

from . import routing_profiles


DEFAULT_CORE = (
    "a-router", "a-fasttask", "a-debug", "a-plan",
    "a-council", "token-optimization", "grill-with-docs", "a-research",
)


def _purpose(description: Any, fallback: str, max_chars: int = 220) -> str:
    clean = re.sub(r"\s+", " ", str(description or fallback)).strip()
    if len(clean) <= max_chars:
        return clean
    return clean[: max_chars - 1].rstrip(" ,.;:") + "…"


def _card(skill: dict[str, Any], *, match: str, score: int,
          auto_load_candidate: bool) -> dict[str, Any]:
    raw = skill.get("triggers") or []
    triggers = [t.strip() for t in raw if isinstance(t, str) and t.strip()][:3]
    negative = skill.get("do_not_use_when")
    if not isinstance(negative, str) or not negative.strip():
        negative = "NOT_SPECIFIED_IN_REGISTRY"
    return {
        "name": skill["name"],
        "status": "canonical",
        "purpose": _purpose(skill.get("description"), skill["name"]),
        "use_when": triggers,
        "do_not_use_when": negative,
        "risk_policy": "NOT_VERIFIED",
        "invocation_hint": skill.get("invocation_hint") or "/" + skill["name"],
        "body_pointer": skill.get("path") or "",
        "match": match,
        "score": score,
        "auto_load_candidate": auto_load_candidate,
    }


def build_cards(
    registry: Any,
    query: str | None = None,
    *,
    limit: int = 3,
    core_names: Sequence[str] = DEFAULT_CORE,
    profile: str | None = None,
    agent: str | None = None,
    model: str | None = None,
    task: str | None = None,
    project: str | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Provide <=3 ranked query cards, or <=10 non-executing core cards.

    Caller must still apply actual harness capability, risk and owner approval.
    auto_load_candidate is a *read-the-skill-body* hint, never execution permission.
    """
    is_query = query is not None
    capped = min(max(int(limit), 0), 3 if is_query else 10)
    skills = {s["name"]: s for s in (getattr(registry, "skills", []) or [])
              if isinstance(s, dict) and s.get("status") == "canonical"
              and isinstance(s.get("name"), str)}
    cards: list[dict[str, Any]] = []
    if not is_query:
        resolved, profile_source, warning = routing_profiles.resolve_profile_state(
            profile, agent=agent, model=model, task=task, project=project, env=env)
        base = {
            "source": "skills-registry.json via canonical routing.route",
            "profile": resolved,
            "profile_source": profile_source,
            "full_skill_bodies_loaded": 0,
            "hard_guard_boundary": routing_profiles.HARD_GUARD_BOUNDARY,
        }
        if warning:
            return {
                **base,
                "decision": "INVALID_PROFILE_NATIVE_MINIMAL",
                "policy_decision": "INVALID_PROFILE_NATIVE_MINIMAL",
                "cards": [],
                "skipped": [],
                "warning": warning,
            }
        if capped == 0:
            return {
                **base,
                "decision": "DISCOVER_ONLY",
                "policy_decision": "LIMIT_ZERO",
                "cards": [],
                "skipped": [],
            }
        policy = routing_profiles.PROFILES[resolved]
        if policy.max_candidates == 0:
            return {
                **base,
                "decision": "OPTIONAL_SKILLS_DISABLED",
                "policy_decision": "OPTIONAL_SKILLS_DISABLED",
                "cards": [],
                "skipped": [],
            }
        catalog_names = core_names
        if policy.manual_only:
            catalog_names = [
                name for name in core_names
                if name in skills and skills[name].get("invocation") == "manual"
            ]
            if not catalog_names and tuple(core_names) == DEFAULT_CORE:
                catalog_names = [
                    name for name, skill in skills.items()
                    if skill.get("invocation") == "manual"
                ]
        for name in catalog_names:
            if name in skills:
                cards.append(_card(skills[name], match="CORE_CATALOG", score=0,
                                   auto_load_candidate=False))
            if len(cards) >= capped:
                break
        return {
            **base,
            "decision": "DISCOVER_ONLY",
            "policy_decision": "DISCOVER_ONLY",
            "cards": cards,
            "skipped": [],
        }

    selection = routing_profiles.select_skills(
        registry, str(query), profile=profile, limit=capped,
        agent=agent, model=model, task=task, project=project, env=env)
    for candidate in selection["candidates"]:
        skill = skills.get(candidate["name"])
        if skill is None:
            continue
        cards.append(_card(
            skill,
            match=candidate["reason"],
            score=candidate["score"],
            auto_load_candidate=candidate["auto_load_candidate"],
        ))
    return {
        "source": "skills-registry.json via canonical routing.route",
        "profile": selection["profile"],
        "profile_source": selection["profile_source"],
        "decision": ("NO_AUTO_SELECT"
                     if selection["decision"] in ("NO_MATCH", "LIMIT_ZERO")
                     else selection["decision"]),
        "policy_decision": selection["decision"],
        "full_skill_bodies_loaded": 0,
        "cards": cards,
        "skipped": selection["skipped"],
        "hard_guard_boundary": selection["hard_guard_boundary"],
        **({"warning": selection["warning"]} if "warning" in selection else {}),
    }
