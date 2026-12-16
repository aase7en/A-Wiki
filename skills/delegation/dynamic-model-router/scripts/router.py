#!/usr/bin/env python3
"""Dynamic Model Router — Python 3.9+ stdlib-only model selection & failover.

Routes OpenAI-compatible chat/text requests dynamically without hardcoded model
lists:
  1. Primary provider: Apexie (`free_only=True` by default, strict `is_free=True`)
  2. Fallback provider: Alibaba Token Plan (automatic failover on primary outage,
     empty free catalog, or probe failure)
  3. Live `/models` discovery with 30-minute disk cache (atomic JSON write)
  4. Family-relative version scoring (normalizes versions inside each family so
     v4 of one family is never penalized against v5/v6 of another)
  5. Optional Artificial Analysis benchmark overlay (v2 API or local JSON file)
  6. HTTP 200 `/chat/completions` liveness probe with 30-minute positive/negative
     cache (never persists API keys)
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple


DEFAULT_APEXIE_BASE_URL = "https://api.apexie.online/v1"
DEFAULT_ALIBABA_BASE_URL = "https://token-plan.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1"
DEFAULT_AA_API_URL = "https://artificialanalysis.ai/api/v2/data/llms/models"
DEFAULT_CACHE_TTL_SECONDS = 1800  # 30 minutes
DEFAULT_TIMEOUT_SECONDS = 15.0
USER_AGENT = "dynamic-model-router/1.0"

VALID_TASKS = ("general", "coding", "reasoning", "fast")

_NON_CHAT_CATEGORIES = frozenset({
    "image", "video", "audio", "tts", "asr", "speech", "embedding", "rerank", "moderation",
})
_NON_CHAT_PRICING_UNITS = frozenset({"image", "video", "audio"})
_NON_CHAT_ID_RE = re.compile(
    r"(^|/|\b)(auto|decision-model|happywan|wan\d|seedance|seedream|"
    r"text-to-video|text-to-image|image-to-video|"
    r".*[-_/\.](image|video|audio|tts|asr|realtime|embed|embedding|rerank|whisper|sora|flux|sdxl|dall-e)([-_/\.]|$))",
    re.IGNORECASE,
)

# Canonical model families, ordered to match multi-word/specific prefixes first.
_FAMILY_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("deepseek", re.compile(r"\bdeepseek\b", re.IGNORECASE)),
    ("qwen", re.compile(r"\bqwen\d*", re.IGNORECASE)),
    ("glm", re.compile(r"\b(?:chat)?glm\b", re.IGNORECASE)),
    ("nemotron", re.compile(r"\bnemotron\b", re.IGNORECASE)),
    ("gemini", re.compile(r"\bgemini\b", re.IGNORECASE)),
    ("gemma", re.compile(r"\bgemma\b", re.IGNORECASE)),
    ("gpt", re.compile(r"\bgpt\b", re.IGNORECASE)),
    ("claude", re.compile(r"\bclaude\b", re.IGNORECASE)),
    ("llama", re.compile(r"\bllama\b", re.IGNORECASE)),
    ("mistral", re.compile(r"\b(?:mistral|mixtral|codestral|devstral)\b", re.IGNORECASE)),
    ("minimax", re.compile(r"\bminimax\b", re.IGNORECASE)),
    ("kimi", re.compile(r"\bkimi\b", re.IGNORECASE)),
    ("moonshot", re.compile(r"\bmoonshot\b", re.IGNORECASE)),
    ("hunyuan", re.compile(r"\bhunyuan\b", re.IGNORECASE)),
    ("phi", re.compile(r"\bphi(?=[-_.]?\d|\b)", re.IGNORECASE)),
    ("command", re.compile(r"\bcommand\b", re.IGNORECASE)),
    ("step", re.compile(r"\bstep(?=[-_.]?\d|\b)", re.IGNORECASE)),
    ("yi", re.compile(r"\byi(?=[-_.]?\d|\b)", re.IGNORECASE)),
)

_PROVIDER_PREFIX_RE = re.compile(
    r"^(?:bedrock/[^.]+\.|bedrock/|deepseek-ai/|deepseek/|zai-org/|zhipu/|nvidia/|"
    r"openai/|google/|anthropic/|meta-llama/|meta/|mistralai/|alibaba/|qwen/|minimax/|tencent/|bytedance/|ali/)",
    re.IGNORECASE,
)

_PARAMS_RE = re.compile(r"(?:^|[-_.\s])(\d+(?:\.\d+)?)b(?=$|[-_.\s/:])", re.IGNORECASE)
_ACTIVE_PARAMS_RE = re.compile(r"(?:^|[-_.\s])a(\d+(?:\.\d+)?)b(?=$|[-_.\s/:])", re.IGNORECASE)
_DATE_REV_RE = re.compile(r"(?:^|[-_.])(\d{4}|\d{8})(?=$|[-_.:]|-v\d)", re.IGNORECASE)

_FRONTIER_TOKENS = frozenset({
    "ultra", "max", "pro", "opus", "sol", "astra", "reasoning", "reasoner", "r1", "o3", "o4", "heavy",
})
_BALANCED_TOKENS = frozenset({
    "plus", "sonnet", "coder", "coding", "chat", "medium", "standard", "instruct",
})
_FAST_TOKENS = frozenset({
    "flash", "mini", "lite", "nano", "haiku", "turbo", "fast", "hydrogen", "air", "swift", "instant",
})


class RoutingError(RuntimeError):
    """Raised when no live model could be routed across configured providers."""

    def __init__(self, message: str, attempts: Optional[List[Dict[str, Any]]] = None) -> None:
        super().__init__(message)
        self.attempts = attempts or []


@dataclass
class ProviderConfig:
    name: str
    base_url: str
    api_key: str
    free_only: bool = False


@dataclass
class ParsedModelInfo:
    model_id: str
    family: str
    version: Tuple[int, int, int]
    date_revision: int
    params_b: float
    active_params_b: float
    tier: str  # "frontier" | "balanced" | "fast"
    category: str
    is_free: Optional[bool]
    created: int


@dataclass
class AAEntry:
    slug: str
    name: str
    intelligence_index: Optional[float] = None
    coding_index: Optional[float] = None
    math_index: Optional[float] = None
    speed_tps: Optional[float] = None
    ttft_s: Optional[float] = None


@dataclass
class ProbeResult:
    provider: str
    model_id: str
    ok: bool
    status_code: Optional[int]
    latency_ms: int
    error: Optional[str] = None
    cached: bool = False
    probed_at: float = 0.0


@dataclass
class RankedCandidate:
    provider: str
    model_id: str
    family: str
    version: Tuple[int, int, int]
    date_revision: int
    params_b: float
    tier: str
    category: str
    is_free: Optional[bool]
    family_version_score: float
    tier_task_score: float
    size_score: float
    freshness_score: float
    heuristic_score: float
    aa_matched: bool
    aa_slug: Optional[str]
    aa_score: Optional[float]
    score: float

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["version"] = list(self.version)
        return d


@dataclass
class RouteDecision:
    provider: str
    base_url: str
    model_id: str
    task: str
    score: float
    fallback_used: bool
    fallback_reason: Optional[str]
    probe_status: Optional[int]
    probe_latency_ms: int
    probe_cached: bool
    candidate: RankedCandidate
    attempts: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "provider": self.provider,
            "base_url": self.base_url,
            "model_id": self.model_id,
            "task": self.task,
            "score": round(self.score, 6),
            "fallback_used": self.fallback_used,
            "fallback_reason": self.fallback_reason,
            "probe_status": self.probe_status,
            "probe_latency_ms": self.probe_latency_ms,
            "probe_cached": self.probe_cached,
            "candidate": self.candidate.to_dict(),
            "attempts": self.attempts,
        }


# ---------------------------------------------------------------------------
# Model parsing & filtering
# ---------------------------------------------------------------------------

def _strip_provider_prefix(model_id: str) -> str:
    cleaned = _PROVIDER_PREFIX_RE.sub("", model_id.strip())
    if "/" in cleaned:
        cleaned = cleaned.rsplit("/", 1)[-1]
    return cleaned


def _detect_family(model_id: str, owned_by: str = "") -> str:
    core = _strip_provider_prefix(model_id)
    for fam, pat in _FAMILY_PATTERNS:
        if pat.search(core):
            return fam
    for fam, pat in _FAMILY_PATTERNS:
        if pat.search(model_id) or (owned_by and pat.search(owned_by)):
            return fam
    # Fallback: first alphabetic token of cleaned model ID
    m = re.match(r"([a-z]+)", core.lower())
    return m.group(1) if m else "unknown"


def _extract_version(model_id: str, family: str) -> Tuple[int, int, int]:
    """Extract (major, minor, patch) near the model family, ignoring params/dates/bedrock v1:0."""
    core = _strip_provider_prefix(model_id).lower()
    # Remove bedrock trailing -v1:0 or :0 suffix
    core = re.sub(r"-v\d+:\d+$", "", core)
    core = re.sub(r":\d+$", "", core)
    # Remove parameter size tokens (235b, a22b, 550b, a55b, 70b)
    core_no_params = re.sub(r"(?:^|[-_.])a?\d+(?:\.\d+)?b(?=$|[-_.])", "", core)
    # Remove 4-digit / 8-digit date revision suffixes (1017, 1214, 0813, 2507, 20261201)
    core_clean = re.sub(r"(?:^|[-_.])(?:\d{4}|\d{8})(?=$|[-_.])", "", core_no_params)

    # Pattern 1: right after family name: e.g. qwen3.8, qwen4, deepseek-v4.1, glm-5.4, nemotron-3, gpt-6.2
    fam_re = re.compile(
        rf"{re.escape(family)}[-_.]?(?:v)?(\d+)(?:\.(\d+))?(?:\.(\d+))?",
        re.IGNORECASE,
    )
    m = fam_re.search(core_clean)
    if m:
        major = int(m.group(1))
        minor = int(m.group(2)) if m.group(2) is not None else 0
        patch = int(m.group(3)) if m.group(3) is not None else 0
        return (major, minor, patch)

    # Pattern 2: standalone vX.Y or leading version number
    m2 = re.search(r"(?:^|[-_.])v?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?=$|[-_.])", core_clean)
    if m2:
        major = int(m2.group(1))
        minor = int(m2.group(2)) if m2.group(2) is not None else 0
        patch = int(m2.group(3)) if m2.group(3) is not None else 0
        return (major, minor, patch)

    return (0, 0, 0)


def _extract_date_revision(model_id: str) -> int:
    core = _strip_provider_prefix(model_id)
    core = re.sub(r"-v\d+:\d+$", "", core)
    matches = _DATE_REV_RE.findall(core)
    best = 0
    for token in matches:
        val = int(token)
        # Filter out obvious non-date numbers if any; accept MMDD (0101..1231), YYMM (2401..3912), YYYYMMDD
        if 101 <= val <= 9999 or 20200101 <= val <= 20991231:
            if val > best:
                best = val
    return best


def _extract_params(model_id: str) -> Tuple[float, float]:
    core = _strip_provider_prefix(model_id)
    active = 0.0
    am = _ACTIVE_PARAMS_RE.search(core)
    if am:
        active = float(am.group(1))
    total = 0.0
    for m in _PARAMS_RE.finditer(core):
        val = float(m.group(1))
        if val > total:
            total = val
    return total, active


def _detect_tier(model_id: str, category: str, params_b: float) -> str:
    tokens = set(re.findall(r"[a-z0-9]+", _strip_provider_prefix(model_id).lower()))
    cat_low = category.strip().lower()
    if cat_low == "fast" or (tokens & _FAST_TOKENS):
        return "fast"
    if cat_low == "reasoning" or (tokens & _FRONTIER_TOKENS) or params_b >= 200.0:
        return "frontier"
    if cat_low in ("coding", "chat") or (tokens & _BALANCED_TOKENS):
        return "balanced"
    return "balanced"


def parse_model_info(raw: Dict[str, Any]) -> ParsedModelInfo:
    model_id = str(raw.get("id") or "").strip()
    owned_by = str(raw.get("owned_by") or "")
    category = str(raw.get("category") or "")
    is_free_val = raw.get("is_free")
    is_free = is_free_val if isinstance(is_free_val, bool) else None
    created_raw = raw.get("created")
    created = int(created_raw) if isinstance(created_raw, (int, float)) else 0

    family = _detect_family(model_id, owned_by)
    version = _extract_version(model_id, family)
    date_rev = _extract_date_revision(model_id)
    params_b, active_b = _extract_params(model_id)
    tier = _detect_tier(model_id, category, params_b)

    return ParsedModelInfo(
        model_id=model_id,
        family=family,
        version=version,
        date_revision=date_rev,
        params_b=params_b,
        active_params_b=active_b,
        tier=tier,
        category=category,
        is_free=is_free,
        created=created,
    )


def is_chat_model(raw: Dict[str, Any]) -> bool:
    model_id = str(raw.get("id") or "").strip()
    if not model_id:
        return False
    category = str(raw.get("category") or "").strip().lower()
    if category and category in _NON_CHAT_CATEGORIES:
        return False
    pricing_unit = str(raw.get("pricing_unit") or "").strip().lower()
    if pricing_unit and pricing_unit in _NON_CHAT_PRICING_UNITS:
        return False
    if _NON_CHAT_ID_RE.search(model_id):
        return False
    return True


def filter_eligible_models(
    raw_models: Sequence[Dict[str, Any]],
    provider: str,
    free_only: bool = False,
) -> List[Dict[str, Any]]:
    eligible: List[Dict[str, Any]] = []
    for raw in raw_models:
        if not isinstance(raw, dict):
            continue
        if not is_chat_model(raw):
            continue
        if free_only:
            # Strict fail-closed check: only explicit boolean True passes free_only.
            if raw.get("is_free") is not True:
                continue
        eligible.append(raw)
    return eligible


# ---------------------------------------------------------------------------
# Artificial Analysis benchmark overlay
# ---------------------------------------------------------------------------

def _normalize_slug(text: str) -> str:
    cleaned = _strip_provider_prefix(text).lower()
    cleaned = re.sub(r"-v\d+:\d+$", "", cleaned)
    cleaned = re.sub(r":\d+$", "", cleaned)
    cleaned = re.sub(r"[^a-z0-9]+", "-", cleaned).strip("-")
    return cleaned


def _to_float(val: Any) -> Optional[float]:
    if isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def parse_aa_payload(payload: Any) -> List[AAEntry]:
    """Parse either AA API v2 JSON (`{'data': [...]}`) or flat dict/list overlays."""
    entries: List[AAEntry] = []
    if isinstance(payload, dict) and isinstance(payload.get("data"), list):
        items = payload["data"]
        for item in items:
            if not isinstance(item, dict):
                continue
            slug = str(item.get("slug") or item.get("id") or item.get("name") or "").strip()
            name = str(item.get("name") or slug).strip()
            if not slug:
                continue
            evals = item.get("evaluations") if isinstance(item.get("evaluations"), dict) else {}
            intel = _to_float(
                evals.get("artificial_analysis_intelligence_index", item.get("intelligence_index"))
            )
            coding = _to_float(
                evals.get("artificial_analysis_coding_index", item.get("coding_index"))
            )
            math_idx = _to_float(
                evals.get("artificial_analysis_math_index", item.get("math_index"))
            )
            speed = _to_float(
                item.get("median_output_tokens_per_second", item.get("speed_tps"))
            )
            ttft = _to_float(
                item.get("median_time_to_first_token_seconds", item.get("ttft_s"))
            )
            entries.append(
                AAEntry(
                    slug=slug,
                    name=name,
                    intelligence_index=intel,
                    coding_index=coding,
                    math_index=math_idx,
                    speed_tps=speed,
                    ttft_s=ttft,
                )
            )
        return entries

    if isinstance(payload, dict):
        for key, val in payload.items():
            if not isinstance(val, dict):
                continue
            entries.append(
                AAEntry(
                    slug=str(key),
                    name=str(val.get("name") or key),
                    intelligence_index=_to_float(val.get("intelligence_index")),
                    coding_index=_to_float(val.get("coding_index")),
                    math_index=_to_float(val.get("math_index")),
                    speed_tps=_to_float(val.get("speed_tps")),
                    ttft_s=_to_float(val.get("ttft_s")),
                )
            )
        return entries

    if isinstance(payload, list):
        return parse_aa_payload({"data": payload})

    return entries


def load_aa_overlay(
    aa_file: Optional[str] = None,
    api_key: Optional[str] = None,
    api_url: str = DEFAULT_AA_API_URL,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> List[AAEntry]:
    """Load Artificial Analysis benchmark entries from local JSON file or live API."""
    file_path = aa_file or os.environ.get("ARTIFICIAL_ANALYSIS_FILE")
    if file_path:
        p = Path(file_path)
        if p.exists():
            try:
                raw = json.loads(p.read_text(encoding="utf-8"))
                return parse_aa_payload(raw)
            except (OSError, json.JSONDecodeError):
                return []

    key = api_key if api_key is not None else os.environ.get("ARTIFICIAL_ANALYSIS_API_KEY", "")
    if key:
        req = urllib.request.Request(
            api_url,
            headers={
                "x-api-key": key,
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if resp.status == 200:
                    raw = json.loads(resp.read().decode("utf-8", errors="replace"))
                    return parse_aa_payload(raw)
        except Exception:
            return []
    return []


def match_aa_entry(model_id: str, entries: Sequence[AAEntry]) -> Optional[AAEntry]:
    if not entries:
        return None
    norm_full = _normalize_slug(model_id)
    # Variant without trailing 4-digit/8-digit date revision
    norm_nodate = re.sub(r"-(?:\d{4}|\d{8})$", "", norm_full)
    # Variant with dots/dashes collapsed between version digits (e.g. glm-5-3 vs glm-53)
    norm_tokens = set(norm_nodate.split("-"))

    # Pass 1: exact normalized slug or name match
    for e in entries:
        eslug = _normalize_slug(e.slug)
        ename = _normalize_slug(e.name)
        if norm_full in (eslug, ename) or norm_nodate in (eslug, ename):
            return e

    # Pass 2: high-overlap token match (same family + version tokens)
    best_entry: Optional[AAEntry] = None
    best_overlap = 0.0
    for e in entries:
        eslug = _normalize_slug(e.slug)
        etokens = set(eslug.split("-"))
        if not etokens or not norm_tokens:
            continue
        inter = len(norm_tokens & etokens)
        union = len(norm_tokens | etokens)
        jaccard = inter / union
        if jaccard >= 0.75 and jaccard > best_overlap:
            best_overlap = jaccard
            best_entry = e
    return best_entry


def _compute_aa_task_score(entry: AAEntry, task: str) -> Optional[float]:
    intel = min(max((entry.intelligence_index or 0.0) / 100.0, 0.0), 1.0) if entry.intelligence_index is not None else None
    coding = min(max((entry.coding_index or 0.0) / 100.0, 0.0), 1.0) if entry.coding_index is not None else None
    math_s = min(max((entry.math_index or 0.0) / 100.0, 0.0), 1.0) if entry.math_index is not None else None
    speed_s = (
        min(max(math.log1p(max(entry.speed_tps, 0.0)) / math.log1p(250.0), 0.0), 1.0)
        if entry.speed_tps is not None
        else None
    )
    ttft_s = (
        min(max(1.0 - (entry.ttft_s / 3.0), 0.0), 1.0)
        if entry.ttft_s is not None
        else None
    )

    if task == "coding":
        parts = [(coding, 0.65), (intel, 0.25), (speed_s, 0.10)]
    elif task == "reasoning":
        parts = [(intel, 0.55), (math_s, 0.35), (coding, 0.10)]
    elif task == "fast":
        parts = [(speed_s, 0.50), (ttft_s, 0.20), (intel, 0.30)]
    else:
        parts = [(intel, 0.60), (coding, 0.25), (speed_s, 0.15)]

    weighted = [(val, w) for val, w in parts if val is not None]
    if not weighted:
        return None
    total_w = sum(w for _, w in weighted)
    return sum(val * w for val, w in weighted) / total_w


# ---------------------------------------------------------------------------
# Family-relative version scoring & ranking
# ---------------------------------------------------------------------------

def _tier_task_score(info: ParsedModelInfo, task: str) -> float:
    cat = info.category.strip().lower()
    if task == "fast":
        base = {"fast": 1.0, "balanced": 0.60, "frontier": 0.35}.get(info.tier, 0.55)
        if cat == "fast":
            base = min(1.0, base + 0.05)
        return base
    if task == "coding":
        base = {"frontier": 0.95, "balanced": 0.78, "fast": 0.52}.get(info.tier, 0.65)
        if cat == "coding" or "coder" in info.model_id.lower():
            base = min(1.0, base + 0.08)
        return base
    if task == "reasoning":
        base = {"frontier": 1.0, "balanced": 0.70, "fast": 0.42}.get(info.tier, 0.60)
        if cat == "reasoning":
            base = min(1.0, base + 0.05)
        return base
    # general
    return {"frontier": 0.95, "balanced": 0.78, "fast": 0.55}.get(info.tier, 0.65)


def _size_score(params_b: float, task: str) -> float:
    if params_b <= 0.0:
        return 0.50
    log_norm = min(max(math.log10(max(params_b, 1.0)) / math.log10(600.0), 0.0), 1.0)
    if task == "fast":
        # Smaller/lighter models are mildly favored for fast tasks
        return max(0.25, 1.0 - 0.5 * log_norm)
    return log_norm


def rank_candidates(
    raw_models: Sequence[Dict[str, Any]],
    provider: str,
    task: str = "general",
    aa_overlay: Optional[Sequence[AAEntry]] = None,
) -> List[RankedCandidate]:
    if task not in VALID_TASKS:
        raise ValueError(f"Unsupported task {task!r}; expected one of {VALID_TASKS}")

    parsed = [parse_model_info(m) for m in raw_models]
    if not parsed:
        return []

    # Group distinct version keys by family for family-relative normalization.
    # Key includes (version_tuple, date_revision) so newer date snapshots within
    # the same major.minor version rank cleanly above older ones.
    family_keys: Dict[str, List[Tuple[Tuple[int, int, int], int]]] = {}
    for info in parsed:
        key = (info.version, info.date_revision)
        family_keys.setdefault(info.family, []).append(key)

    family_unique_sorted: Dict[str, List[Tuple[Tuple[int, int, int], int]]] = {
        fam: sorted(set(keys)) for fam, keys in family_keys.items()
    }

    created_values = [info.created for info in parsed if info.created > 0]
    min_created = min(created_values) if created_values else 0
    max_created = max(created_values) if created_values else 0

    aa_entries = list(aa_overlay or [])
    ranked: List[RankedCandidate] = []

    for info in parsed:
        uniq = family_unique_sorted[info.family]
        key = (info.version, info.date_revision)
        if len(uniq) <= 1:
            fam_ver_score = 1.0
        else:
            fam_ver_score = uniq.index(key) / float(len(uniq) - 1)

        tt_score = _tier_task_score(info, task)
        sz_score = _size_score(info.params_b, task)

        if max_created > min_created and info.created > 0:
            fresh_score = (info.created - min_created) / float(max_created - min_created)
        elif info.date_revision > 0:
            fresh_score = 0.75
        else:
            fresh_score = 0.50

        heuristic = (
            0.38 * fam_ver_score
            + 0.44 * tt_score
            + 0.12 * sz_score
            + 0.06 * fresh_score
        )

        aa_entry = match_aa_entry(info.model_id, aa_entries)
        aa_score = _compute_aa_task_score(aa_entry, task) if aa_entry is not None else None
        if aa_score is not None:
            # Blend heuristic and empirical AA benchmark; unmatched models remain at heuristic
            final_score = 0.55 * heuristic + 0.45 * aa_score
        else:
            final_score = heuristic

        ranked.append(
            RankedCandidate(
                provider=provider,
                model_id=info.model_id,
                family=info.family,
                version=info.version,
                date_revision=info.date_revision,
                params_b=info.params_b,
                tier=info.tier,
                category=info.category,
                is_free=info.is_free,
                family_version_score=round(fam_ver_score, 6),
                tier_task_score=round(tt_score, 6),
                size_score=round(sz_score, 6),
                freshness_score=round(fresh_score, 6),
                heuristic_score=round(heuristic, 6),
                aa_matched=aa_score is not None,
                aa_slug=aa_entry.slug if (aa_entry is not None and aa_score is not None) else None,
                aa_score=round(aa_score, 6) if aa_score is not None else None,
                score=round(final_score, 6),
            )
        )

    ranked.sort(
        key=lambda c: (
            -c.score,
            -c.family_version_score,
            -c.date_revision,
            -c.params_b,
            c.model_id,
        )
    )
    return ranked


# ---------------------------------------------------------------------------
# 30-minute atomic JSON cache
# ---------------------------------------------------------------------------

def default_cache_path() -> Path:
    env_path = os.environ.get("DYNAMIC_MODEL_ROUTER_CACHE")
    if env_path:
        return Path(env_path)
    home = Path.home()
    return home / ".cache" / "dynamic-model-router" / "cache.json"


class JsonCache:
    """Atomic JSON file cache for /models snapshots and HTTP 200 probe results."""

    def __init__(self, path: Path, ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS) -> None:
        self.path = path
        self.ttl_seconds = max(0, int(ttl_seconds))

    def _load(self) -> Dict[str, Any]:
        if not self.path.exists():
            return {"version": 1, "models": {}, "probes": {}}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("version", 1)
                data.setdefault("models", {})
                data.setdefault("probes", {})
                return data
        except (OSError, json.JSONDecodeError):
            pass
        return {"version": 1, "models": {}, "probes": {}}

    def _save(self, data: Dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            prefix=".dmr-cache-", suffix=".tmp", dir=str(self.path.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2, ensure_ascii=False)
            os.replace(tmp_name, str(self.path))
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def get_models(self, provider: str, base_url: str, now: float) -> Optional[List[Dict[str, Any]]]:
        data = self._load()
        entry = data.get("models", {}).get(provider)
        if not isinstance(entry, dict):
            return None
        if entry.get("base_url") != base_url:
            return None
        fetched_at = float(entry.get("fetched_at", 0.0))
        if (now - fetched_at) > self.ttl_seconds:
            return None
        models = entry.get("models")
        return models if isinstance(models, list) else None

    def set_models(self, provider: str, base_url: str, models: List[Dict[str, Any]], now: float) -> None:
        data = self._load()
        data["models"][provider] = {
            "base_url": base_url,
            "fetched_at": now,
            "models": models,
        }
        self._save(data)

    def get_probe(self, provider: str, model_id: str, base_url: str, now: float) -> Optional[ProbeResult]:
        data = self._load()
        key = f"{provider}:{model_id}"
        entry = data.get("probes", {}).get(key)
        if not isinstance(entry, dict):
            return None
        if entry.get("base_url") != base_url:
            return None
        probed_at = float(entry.get("probed_at", 0.0))
        if (now - probed_at) > self.ttl_seconds:
            return None
        return ProbeResult(
            provider=provider,
            model_id=model_id,
            ok=bool(entry.get("ok")),
            status_code=entry.get("status_code"),
            latency_ms=int(entry.get("latency_ms", 0)),
            error=entry.get("error"),
            cached=True,
            probed_at=probed_at,
        )

    def set_probe(self, result: ProbeResult, base_url: str) -> None:
        data = self._load()
        key = f"{result.provider}:{result.model_id}"
        data["probes"][key] = {
            "base_url": base_url,
            "probed_at": result.probed_at,
            "ok": result.ok,
            "status_code": result.status_code,
            "latency_ms": result.latency_ms,
            "error": result.error,
        }
        self._save(data)

    def inspect(self) -> Dict[str, Any]:
        return self._load()

    def clear(self) -> bool:
        if self.path.exists():
            self.path.unlink()
            return True
        return False


# ---------------------------------------------------------------------------
# HTTP transport (stdlib urllib only)
# ---------------------------------------------------------------------------

def fetch_models_live(
    cfg: ProviderConfig,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> List[Dict[str, Any]]:
    if not cfg.base_url:
        raise RuntimeError(f"{cfg.name}: base_url is not configured")
    url = cfg.base_url.rstrip("/")
    if not url.endswith("/models"):
        url = f"{url}/models"
    headers = {
        "Accept": "application/json",
        "User-Agent": USER_AGENT,
    }
    if cfg.api_key:
        headers["Authorization"] = f"Bearer {cfg.api_key}"
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        if resp.status != 200:
            raise RuntimeError(f"{cfg.name}: /models returned HTTP {resp.status}")
        payload = json.loads(resp.read().decode("utf-8", errors="replace"))
    items = payload.get("data", payload) if isinstance(payload, dict) else payload
    if not isinstance(items, list):
        raise RuntimeError(f"{cfg.name}: unexpected /models payload shape")
    return [m for m in items if isinstance(m, dict)]


def probe_model_live(
    cfg: ProviderConfig,
    model_id: str,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    now: Optional[float] = None,
) -> ProbeResult:
    ts = now if now is not None else time.time()
    url = f"{cfg.base_url.rstrip('/')}/chat/completions"
    body = json.dumps(
        {
            "model": model_id,
            "messages": [{"role": "user", "content": "ping"}],
            "max_tokens": 4,
            "temperature": 0,
        }
    ).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": USER_AGENT,
    }
    if cfg.api_key:
        headers["Authorization"] = f"Bearer {cfg.api_key}"
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")

    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            latency_ms = int((time.monotonic() - t0) * 1000)
            status = int(resp.status)
            raw_text = resp.read().decode("utf-8", errors="replace")
            if status != 200:
                return ProbeResult(
                    provider=cfg.name,
                    model_id=model_id,
                    ok=False,
                    status_code=status,
                    latency_ms=latency_ms,
                    error=f"HTTP {status}",
                    cached=False,
                    probed_at=ts,
                )
            try:
                data = json.loads(raw_text)
            except json.JSONDecodeError as exc:
                return ProbeResult(
                    provider=cfg.name,
                    model_id=model_id,
                    ok=False,
                    status_code=status,
                    latency_ms=latency_ms,
                    error=f"invalid JSON: {exc}",
                    cached=False,
                    probed_at=ts,
                )
            if isinstance(data, dict) and data.get("error"):
                err_obj = data["error"]
                err_msg = err_obj.get("message", str(err_obj)) if isinstance(err_obj, dict) else str(err_obj)
                return ProbeResult(
                    provider=cfg.name,
                    model_id=model_id,
                    ok=False,
                    status_code=status,
                    latency_ms=latency_ms,
                    error=f"API error in 200 body: {err_msg[:180]}",
                    cached=False,
                    probed_at=ts,
                )
            choices = data.get("choices") if isinstance(data, dict) else None
            if not isinstance(choices, list) or len(choices) == 0:
                return ProbeResult(
                    provider=cfg.name,
                    model_id=model_id,
                    ok=False,
                    status_code=status,
                    latency_ms=latency_ms,
                    error="HTTP 200 missing non-empty choices",
                    cached=False,
                    probed_at=ts,
                )
            return ProbeResult(
                provider=cfg.name,
                model_id=model_id,
                ok=True,
                status_code=200,
                latency_ms=latency_ms,
                error=None,
                cached=False,
                probed_at=ts,
            )
    except urllib.error.HTTPError as exc:
        latency_ms = int((time.monotonic() - t0) * 1000)
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace")[:180]
        except Exception:
            pass
        return ProbeResult(
            provider=cfg.name,
            model_id=model_id,
            ok=False,
            status_code=int(exc.code),
            latency_ms=latency_ms,
            error=f"HTTP {exc.code}: {detail}".strip(": "),
            cached=False,
            probed_at=ts,
        )
    except Exception as exc:
        latency_ms = int((time.monotonic() - t0) * 1000)
        return ProbeResult(
            provider=cfg.name,
            model_id=model_id,
            ok=False,
            status_code=None,
            latency_ms=latency_ms,
            error=f"{type(exc).__name__}: {exc}",
            cached=False,
            probed_at=ts,
        )


# ---------------------------------------------------------------------------
# Router orchestrator
# ---------------------------------------------------------------------------

def provider_configs_from_env(allow_paid: bool = False) -> Tuple[ProviderConfig, ProviderConfig]:
    apexie = ProviderConfig(
        name="apexie",
        base_url=os.environ.get("APEXIE_PACKAGE_BASE_URL", DEFAULT_APEXIE_BASE_URL).rstrip("/"),
        api_key=os.environ.get("APEXIE_PACKAGE_API_KEY", ""),
        free_only=not allow_paid,
    )
    alibaba = ProviderConfig(
        name="alibaba",
        base_url=os.environ.get("ALIBABA_TOKEN_PLAN_BASE_URL", DEFAULT_ALIBABA_BASE_URL).rstrip("/"),
        api_key=os.environ.get("ALIBABA_TOKEN_PLAN_API_KEY", ""),
        free_only=False,
    )
    return apexie, alibaba


class ModelRouter:
    def __init__(
        self,
        apexie: ProviderConfig,
        alibaba: ProviderConfig,
        cache_path: Optional[Path] = None,
        cache_ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        aa_overlay: Optional[Sequence[AAEntry]] = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.providers: Dict[str, ProviderConfig] = {
            "apexie": apexie,
            "alibaba": alibaba,
        }
        self.cache = JsonCache(cache_path or default_cache_path(), ttl_seconds=cache_ttl_seconds)
        self.timeout_seconds = timeout_seconds
        self.aa_overlay: List[AAEntry] = list(aa_overlay or [])
        self.clock = clock

    def get_ranked_models(
        self,
        provider_name: str,
        task: str = "general",
        force_refresh: bool = False,
        use_cache: bool = True,
    ) -> List[RankedCandidate]:
        cfg = self.providers[provider_name]
        now = self.clock()
        raw_models: Optional[List[Dict[str, Any]]] = None
        if use_cache and not force_refresh:
            raw_models = self.cache.get_models(cfg.name, cfg.base_url, now)
        if raw_models is None:
            raw_models = fetch_models_live(cfg, timeout=self.timeout_seconds)
            if use_cache:
                self.cache.set_models(cfg.name, cfg.base_url, raw_models, now)
        eligible = filter_eligible_models(raw_models, provider=cfg.name, free_only=cfg.free_only)
        return rank_candidates(eligible, provider=cfg.name, task=task, aa_overlay=self.aa_overlay)

    def probe_candidate(
        self,
        provider_name: str,
        model_id: str,
        force_refresh: bool = False,
        use_cache: bool = True,
    ) -> ProbeResult:
        cfg = self.providers[provider_name]
        now = self.clock()
        if use_cache and not force_refresh:
            cached = self.cache.get_probe(cfg.name, model_id, cfg.base_url, now)
            if cached is not None:
                return cached
        res = probe_model_live(cfg, model_id, timeout=self.timeout_seconds, now=now)
        if use_cache:
            self.cache.set_probe(res, cfg.base_url)
        return res

    def route(
        self,
        task: str = "general",
        provider: str = "auto",
        probe: bool = True,
        force_refresh: bool = False,
        use_cache: bool = True,
        max_probes_per_provider: int = 8,
    ) -> RouteDecision:
        if provider == "auto":
            chain = ["apexie", "alibaba"]
        elif provider in self.providers:
            chain = [provider]
        else:
            raise ValueError(f"Unknown provider {provider!r}; expected auto|apexie|alibaba")

        attempts: List[Dict[str, Any]] = []
        primary_failure_reasons: List[str] = []

        for idx, pname in enumerate(chain):
            cfg = self.providers[pname]
            is_fallback = idx > 0
            try:
                candidates = self.get_ranked_models(
                    pname,
                    task=task,
                    force_refresh=force_refresh,
                    use_cache=use_cache,
                )
            except Exception as exc:
                reason = f"{pname} /models failed: {type(exc).__name__}: {exc}"
                attempts.append({"provider": pname, "stage": "models", "ok": False, "error": reason})
                if not is_fallback:
                    primary_failure_reasons.append(reason)
                continue

            if not candidates:
                reason = f"{pname} returned 0 eligible models (free_only={cfg.free_only})"
                attempts.append({"provider": pname, "stage": "filter", "ok": False, "error": reason})
                if not is_fallback:
                    primary_failure_reasons.append(reason)
                continue

            if not probe:
                winner = candidates[0]
                return RouteDecision(
                    provider=pname,
                    base_url=cfg.base_url,
                    model_id=winner.model_id,
                    task=task,
                    score=winner.score,
                    fallback_used=is_fallback,
                    fallback_reason="; ".join(primary_failure_reasons) if is_fallback else None,
                    probe_status=None,
                    probe_latency_ms=0,
                    probe_cached=False,
                    candidate=winner,
                    attempts=attempts,
                )

            probed_count = 0
            for cand in candidates:
                if probed_count >= max_probes_per_provider:
                    break
                probed_count += 1
                res = self.probe_candidate(
                    pname,
                    cand.model_id,
                    force_refresh=force_refresh,
                    use_cache=use_cache,
                )
                attempts.append(
                    {
                        "provider": pname,
                        "stage": "probe",
                        "model_id": cand.model_id,
                        "ok": res.ok,
                        "status_code": res.status_code,
                        "latency_ms": res.latency_ms,
                        "cached": res.cached,
                        "error": res.error,
                    }
                )
                if res.ok:
                    return RouteDecision(
                        provider=pname,
                        base_url=cfg.base_url,
                        model_id=cand.model_id,
                        task=task,
                        score=cand.score,
                        fallback_used=is_fallback,
                        fallback_reason="; ".join(primary_failure_reasons) if is_fallback else None,
                        probe_status=res.status_code,
                        probe_latency_ms=res.latency_ms,
                        probe_cached=res.cached,
                        candidate=cand,
                        attempts=attempts,
                    )

            reason = f"{pname}: all {probed_count} probed candidate(s) failed HTTP 200 check"
            if not is_fallback:
                primary_failure_reasons.append(reason)

        raise RoutingError(
            "No live model available across providers: "
            + "; ".join(a.get("error") or f"{a.get('provider')}:{a.get('model_id')} failed" for a in attempts[-4:]),
            attempts=attempts,
        )


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="dynamic-model-router",
        description="Dynamic OpenAI-compatible model router (Apexie free_only -> Alibaba fallback).",
    )
    sub = p.add_subparsers(dest="command")

    def add_common(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("--task", choices=VALID_TASKS, default="general")
        sp.add_argument("--provider", choices=("auto", "apexie", "alibaba"), default="auto")
        sp.add_argument("--allow-paid", action="store_true", help="Allow paid Apexie models (default: free_only)")
        sp.add_argument("--aa-file", default=None, help="Path to Artificial Analysis JSON overlay")
        sp.add_argument("--cache-file", default=None, help="Path to JSON cache file")
        sp.add_argument(
            "--cache-ttl",
            type=int,
            default=int(os.environ.get("DYNAMIC_MODEL_ROUTER_CACHE_TTL", str(DEFAULT_CACHE_TTL_SECONDS))),
            help="Cache TTL in seconds (default: 1800 = 30 min)",
        )
        sp.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_SECONDS)
        sp.add_argument("--refresh", action="store_true", help="Bypass cache and fetch/probe fresh")
        sp.add_argument("--no-cache", action="store_true", help="Disable reading/writing cache")
        sp.add_argument("--json", action="store_true", help="Emit JSON output")

    sp_route = sub.add_parser("route", help="Select the best live model with HTTP 200 probe")
    add_common(sp_route)
    sp_route.add_argument("--no-probe", action="store_true", help="Skip HTTP 200 chat probe (rank only)")

    sp_list = sub.add_parser("list", help="List ranked eligible models")
    add_common(sp_list)
    sp_list.add_argument("--top", type=int, default=20)

    sp_probe = sub.add_parser("probe", help="Probe a specific provider+model")
    add_common(sp_probe)
    sp_probe.add_argument("--model", required=True)

    sp_cache = sub.add_parser("cache", help="Inspect or clear the 30-minute cache")
    sp_cache.add_argument("--cache-file", default=None)
    sp_cache.add_argument("--clear", action="store_true")
    sp_cache.add_argument("--show", action="store_true")
    sp_cache.add_argument("--json", action="store_true")

    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _build_parser()
    raw_argv = list(argv) if argv is not None else sys.argv[1:]
    if not raw_argv or raw_argv[0].startswith("-"):
        raw_argv = ["route"] + raw_argv
    args = parser.parse_args(raw_argv)

    cache_path = Path(args.cache_file) if getattr(args, "cache_file", None) else default_cache_path()

    if args.command == "cache":
        cache = JsonCache(cache_path)
        if args.clear:
            removed = cache.clear()
            out = {"cleared": removed, "cache_file": str(cache_path)}
            print(json.dumps(out, indent=2) if args.json else f"Cache cleared={removed}: {cache_path}")
            return 0
        data = cache.inspect()
        if args.json:
            print(json.dumps({"cache_file": str(cache_path), **data}, indent=2))
        else:
            print(f"Cache file: {cache_path}")
            print(f"Providers cached: {list(data.get('models', {}).keys())}")
            print(f"Probes cached: {len(data.get('probes', {}))}")
        return 0

    apexie, alibaba = provider_configs_from_env(allow_paid=args.allow_paid)
    aa_entries = load_aa_overlay(aa_file=args.aa_file, timeout=args.timeout)
    router = ModelRouter(
        apexie=apexie,
        alibaba=alibaba,
        cache_path=cache_path,
        cache_ttl_seconds=args.cache_ttl,
        timeout_seconds=args.timeout,
        aa_overlay=aa_entries,
    )
    use_cache = not args.no_cache

    if args.command == "list":
        providers = ["apexie", "alibaba"] if args.provider == "auto" else [args.provider]
        all_candidates: List[Dict[str, Any]] = []
        errors: List[str] = []
        for pname in providers:
            try:
                cands = router.get_ranked_models(
                    pname, task=args.task, force_refresh=args.refresh, use_cache=use_cache
                )
                all_candidates.extend(c.to_dict() for c in cands[: args.top])
            except Exception as exc:
                errors.append(f"{pname}: {exc}")
        payload = {
            "task": args.task,
            "aa_entries_loaded": len(aa_entries),
            "candidates": all_candidates,
            "errors": errors,
        }
        if args.json:
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        else:
            for c in all_candidates:
                aa_tag = f" AA={c['aa_score']:.2f}" if c["aa_matched"] else ""
                print(
                    f"[{c['provider']:7s}] {c['score']:.3f} | {c['model_id']} "
                    f"(fam={c['family']} v={'.'.join(map(str, c['version']))} "
                    f"famRel={c['family_version_score']:.2f} tier={c['tier']}{aa_tag})"
                )
            for e in errors:
                print(f"WARN: {e}", file=sys.stderr)
        return 0 if all_candidates else 1

    if args.command == "probe":
        pname = "apexie" if args.provider == "auto" else args.provider
        res = router.probe_candidate(
            pname, args.model, force_refresh=args.refresh, use_cache=use_cache
        )
        if args.json:
            print(json.dumps(asdict(res), indent=2, ensure_ascii=False))
        else:
            state = "OK" if res.ok else "FAIL"
            print(
                f"{state} [{res.provider}] {res.model_id} status={res.status_code} "
                f"latency={res.latency_ms}ms cached={res.cached} error={res.error or '-'}"
            )
        return 0 if res.ok else 1

    # Default: route
    try:
        decision = router.route(
            task=args.task,
            provider=args.provider,
            probe=not args.no_probe,
            force_refresh=args.refresh,
            use_cache=use_cache,
        )
    except RoutingError as exc:
        err_payload = {"ok": False, "error": str(exc), "attempts": exc.attempts}
        if args.json:
            print(json.dumps(err_payload, indent=2, ensure_ascii=False))
        else:
            print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(decision.to_dict(), indent=2, ensure_ascii=False))
    else:
        fb = f" (FALLBACK: {decision.fallback_reason})" if decision.fallback_used else ""
        print(
            f"SELECTED [{decision.provider}] {decision.model_id} "
            f"score={decision.score:.3f} http={decision.probe_status} "
            f"latency={decision.probe_latency_ms}ms cached={decision.probe_cached}{fb}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
