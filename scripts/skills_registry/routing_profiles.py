"""Model-native skill routing profiles over the canonical A-Wiki router.

This module is a policy layer, not a second matcher. ``select_skills`` delegates
all intent scoring to ``skills_registry.routing.route`` and then decides whether
the canonical candidates are eligible for the selected context profile.

Hard safety/governance hooks are outside this module and cannot be disabled by a
profile. Profiles only control optional skill discovery and body-load hints.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any, Mapping

from . import routing


DEFAULT_PROFILE = "balanced-on-demand"
HARD_GUARD_BOUNDARY = (
    "HOOKS_OUTSIDE_PROFILE: mandatory safety, claims, privacy, provenance and "
    "verification hooks remain enforced; optional profiles cannot disable them."
)


@dataclass(frozen=True)
class ProfilePolicy:
    max_candidates: int
    allow_explicit: bool
    allow_description: bool
    allow_spine_fallback: bool
    allow_manual: bool
    manual_only: bool
    auto_load_explicit: bool


PROFILES: dict[str, ProfilePolicy] = {
    "native-minimal": ProfilePolicy(
        max_candidates=0,
        allow_explicit=False,
        allow_description=False,
        allow_spine_fallback=False,
        allow_manual=False,
        manual_only=False,
        auto_load_explicit=False,
    ),
    "balanced-on-demand": ProfilePolicy(
        max_candidates=3,
        allow_explicit=True,
        allow_description=True,
        allow_spine_fallback=False,
        allow_manual=False,
        manual_only=False,
        auto_load_explicit=True,
    ),
    "guided-when-proven": ProfilePolicy(
        max_candidates=3,
        allow_explicit=True,
        allow_description=True,
        allow_spine_fallback=True,
        allow_manual=True,
        manual_only=False,
        auto_load_explicit=True,
    ),
    "manual-specialist": ProfilePolicy(
        max_candidates=3,
        allow_explicit=True,
        allow_description=True,
        allow_spine_fallback=False,
        allow_manual=True,
        manual_only=True,
        auto_load_explicit=False,
    ),
}


class ProfileConfigurationError(ValueError):
    """A supplied routing profile is unknown."""


def _slug(value: str | None) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "", str(value or "").strip()).upper()


def _specific_env(env: Mapping[str, str], dimension: str, value: str | None) -> str | None:
    slug = _slug(value)
    if not slug:
        return None
    key = f"AWIKI_SKILL_PROFILE_{dimension.upper()}_{slug}"
    raw = str(env.get(key, "")).strip()
    return raw or None


def _validate_profile(raw: str, source: str) -> str:
    raw_text = str(raw or "")
    profile = raw_text.strip().lower()
    if profile not in PROFILES:
        shown = raw_text if len(raw_text) <= 64 else raw_text[:61] + "..."
        raise ProfileConfigurationError(
            f"unknown routing profile {shown!r} from {source}; "
            f"valid: {', '.join(PROFILES)}"
        )
    return profile


def resolve_profile(
    explicit: str | None = None,
    *,
    agent: str | None = None,
    model: str | None = None,
    task: str | None = None,
    project: str | None = None,
    env: Mapping[str, str] | None = None,
) -> str:
    """Resolve one profile with explicit > project > task > model > agent >
    global env > default.

    Specific context overrides outrank the process-wide ``AWIKI_SKILL_PROFILE``.
    Invalid explicit values raise ``ProfileConfigurationError``; invalid
    environment overrides fail closed to ``native-minimal``. Use
    ``resolve_profile_state`` when the warning text is also needed.
    """
    resolved, _source, _warning = resolve_profile_state(
        explicit, agent=agent, model=model, task=task, project=project, env=env)
    return resolved


class _RegistryView:
    """Minimal registry shape ``routing.route`` needs for a filtered skill pool."""

    def __init__(self, skills: list[dict[str, Any]]) -> None:
        self.skills = skills


def _candidate_reason(skill: dict[str, Any], text: str, score: int) -> str:
    explicit = routing.match_score(skill.get("triggers") or [], text)
    if explicit >= routing.DEFAULT_THRESHOLD:
        return "EXPLICIT_TRIGGER"
    if score == 0 and skill.get("name") == "a-flow":
        return "SPINE_FALLBACK"
    return "DESCRIPTION_FALLBACK"


def _candidate(skill: dict[str, Any], *, score: int, reason: str,
               auto_load: bool) -> dict[str, Any]:
    return {
        "name": skill["name"],
        "score": score,
        "reason": reason,
        "auto_load_candidate": auto_load,
        "invocation": skill.get("invocation") or "unknown",
        "body_pointer": skill.get("path") or "",
        "invocation_hint": skill.get("invocation_hint") or "/" + skill["name"],
    }


def _disabled(profile: str, source: str, *, warning: str | None = None,
              decision: str = "OPTIONAL_SKILLS_DISABLED") -> dict[str, Any]:
    out = {
        "source": "skills-registry.json via canonical routing.route",
        "profile": profile,
        "profile_source": source,
        "decision": decision,
        "full_skill_bodies_loaded": 0,
        "candidates": [],
        "skipped": [],
        "hard_guard_boundary": HARD_GUARD_BOUNDARY,
    }
    if warning:
        out["warning"] = warning
    return out


def _profile_and_source(
    profile: str | None,
    *,
    agent: str | None,
    model: str | None,
    task: str | None,
    project: str | None,
    env: Mapping[str, str] | None,
) -> tuple[str, str]:
    environment = os.environ if env is None else env
    if profile:
        return _validate_profile(profile, "explicit request"), "explicit"

    candidates = (
        ("project", _specific_env(environment, "project", project)),
        ("task", _specific_env(environment, "task", task)),
        ("model", _specific_env(environment, "model", model)),
        ("agent", _specific_env(environment, "agent", agent)),
        ("environment", str(environment.get("AWIKI_SKILL_PROFILE", "")).strip() or None),
    )
    for source, value in candidates:
        if value:
            return _validate_profile(value, source), source
    return DEFAULT_PROFILE, "default"


def resolve_profile_state(
    profile: str | None = None,
    *,
    agent: str | None = None,
    model: str | None = None,
    task: str | None = None,
    project: str | None = None,
    env: Mapping[str, str] | None = None,
) -> tuple[str, str, str | None]:
    """Resolve a profile for selection APIs with fail-closed environment errors.

    An explicit unknown profile raises ``ProfileConfigurationError``; an unknown
    environment override fails closed to ``native-minimal`` and returns the
    warning string so callers can explain the decision.
    """
    try:
        resolved, source = _profile_and_source(
            profile, agent=agent, model=model, task=task, project=project, env=env)
        return resolved, source, None
    except ProfileConfigurationError as exc:
        if profile:
            raise
        return "native-minimal", "invalid", str(exc)


def select_skills(
    registry: Any,
    text: str,
    *,
    profile: str | None = None,
    limit: int = 3,
    agent: str | None = None,
    model: str | None = None,
    task: str | None = None,
    project: str | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Return bounded, explained optional-skill candidates for one context.

    ``native-minimal`` never calls ``routing.route`` and therefore cannot return
    the generic ``a-flow`` fallback. An unknown environment override fails closed
    to native-minimal; an unknown explicit argument raises. A non-positive
    ``limit`` returns no candidates with decision ``LIMIT_ZERO``.
    """
    resolved, source, warning = resolve_profile_state(
        profile, agent=agent, model=model, task=task, project=project, env=env)
    if warning:
        return _disabled(
            "native-minimal", "invalid", warning=warning,
            decision="INVALID_PROFILE_NATIVE_MINIMAL")

    policy = PROFILES[resolved]
    if int(limit) <= 0:
        return _disabled(resolved, source, decision="LIMIT_ZERO")
    if not str(text or "").strip():
        return _disabled(resolved, source, decision="NO_MATCH")
    if policy.max_candidates == 0:
        return _disabled(resolved, source)

    requested = min(int(limit), policy.max_candidates)

    canonical = [
        skill for skill in (getattr(registry, "skills", []) or [])
        if isinstance(skill, dict)
        and skill.get("status") == "canonical"
        and isinstance(skill.get("name"), str)
    ]
    by_name = {skill["name"]: skill for skill in canonical}

    # ``routing.route`` truncates to ``limit`` before we apply profile policy.
    # Passing the full canonical pool size avoids starving eligible candidates
    # (for example a manual specialist ranked below many higher-scored auto
    # skills). ``manual-specialist`` also gives the canonical matcher only the
    # manual pool so an auto-skill trigger hit cannot suppress manual
    # description discovery.
    if policy.manual_only:
        match_pool = [
            skill for skill in canonical if skill.get("invocation") == "manual"
        ]
        matcher_registry: Any = _RegistryView(match_pool)
    else:
        match_pool = canonical
        matcher_registry = registry
    raw_limit = max(requested, len(match_pool))
    raw_hits = routing.route(matcher_registry, text, limit=raw_limit)

    candidates: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    for name, score in raw_hits:
        skill = by_name.get(name)
        if skill is None:
            continue
        reason = _candidate_reason(skill, text, score)
        invocation = skill.get("invocation")

        if policy.manual_only and invocation != "manual":
            skipped.append({"name": name, "reason": "MANUAL_SPECIALIST_ONLY"})
            continue
        if invocation == "manual" and not policy.allow_manual:
            skipped.append({"name": name, "reason": "MANUAL_PROFILE_REQUIRED"})
            continue
        if reason == "EXPLICIT_TRIGGER" and not policy.allow_explicit:
            skipped.append({"name": name, "reason": "EXPLICIT_TRIGGER_DISABLED"})
            continue
        if reason == "DESCRIPTION_FALLBACK" and not policy.allow_description:
            skipped.append({"name": name, "reason": "DESCRIPTION_FALLBACK_DISABLED"})
            continue
        if reason == "SPINE_FALLBACK" and not policy.allow_spine_fallback:
            skipped.append({"name": name, "reason": "SPINE_FALLBACK_DISABLED"})
            continue

        auto_load = (
            policy.auto_load_explicit
            and reason == "EXPLICIT_TRIGGER"
            and invocation == "auto"
        )
        candidates.append(_candidate(
            skill, score=score, reason=reason, auto_load=auto_load))
        if len(candidates) >= requested:
            break

    if candidates:
        decision = (
            "AUTO_LOAD_CANDIDATE"
            if any(c["auto_load_candidate"] for c in candidates)
            else "SUGGEST_ONLY"
        )
    else:
        decision = "NO_MATCH"

    return {
        "source": "skills-registry.json via canonical routing.route",
        "profile": resolved,
        "profile_source": source,
        "decision": decision,
        "full_skill_bodies_loaded": 0,
        "candidates": candidates,
        "skipped": skipped[:8],
        "hard_guard_boundary": HARD_GUARD_BOUNDARY,
    }


__all__ = [
    "DEFAULT_PROFILE",
    "HARD_GUARD_BOUNDARY",
    "PROFILES",
    "ProfileConfigurationError",
    "ProfilePolicy",
    "resolve_profile",
    "resolve_profile_state",
    "select_skills",
]
