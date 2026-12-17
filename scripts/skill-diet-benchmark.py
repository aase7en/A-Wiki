#!/usr/bin/env python3
"""Offline A/B/C benchmark for Issue #76 optional-skill routing profiles.

This fixture measures policy behavior and local routing latency. It does not
invoke a model, provider, paid API, or skill body. Provider token/cache/billing
data and answer quality are therefore explicitly unavailable, not inferred.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

from skills_registry import Registry  # noqa: E402
from skills_registry import routing_profiles as profiles  # noqa: E402


PROFILE_ORDER = ("native-minimal", "balanced-on-demand", "guided-when-proven")


def _candidate_bytes(candidates: list[dict[str, Any]]) -> int:
    return len(json.dumps(candidates, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def run_benchmark(repo_root: Path | str = REPO_ROOT) -> dict[str, Any]:
    root = Path(repo_root)
    fixture = json.loads(
        (root / "tests" / "fixtures" / "skill_diet_benchmark.json").read_text(encoding="utf-8"))
    registry = Registry.load(root / "skills-registry.json")
    results: list[dict[str, Any]] = []

    for case in fixture["cases"]:
        row: dict[str, Any] = {
            "id": case["id"],
            "category": case["category"],
            "lang": case["lang"],
            "profiles": {},
        }
        for name in PROFILE_ORDER:
            started = time.perf_counter_ns()
            selection = profiles.select_skills(
                registry, case["text"], profile=name, limit=3, env={})
            elapsed_us = (time.perf_counter_ns() - started) / 1000.0
            candidates = selection["candidates"]
            row["profiles"][name] = {
                "decision": selection["decision"],
                "candidate_count": len(candidates),
                "candidate_bytes": _candidate_bytes(candidates),
                "auto_load_count": sum(
                    1 for candidate in candidates if candidate["auto_load_candidate"]),
                "names": [candidate["name"] for candidate in candidates],
                "reasons": [candidate["reason"] for candidate in candidates],
                "elapsed_us": round(elapsed_us, 3),
            }
        results.append(row)

    aggregate: dict[str, dict[str, int]] = {}
    for name in PROFILE_ORDER:
        rows = [row["profiles"][name] for row in results]
        aggregate[name] = {
            "candidate_count": sum(row["candidate_count"] for row in rows),
            "candidate_bytes": sum(row["candidate_bytes"] for row in rows),
            "auto_load_count": sum(row["auto_load_count"] for row in rows),
            "no_match_count": sum(row["decision"] == "NO_MATCH" for row in rows),
            "disabled_count": sum(
                row["decision"] == "OPTIONAL_SKILLS_DISABLED" for row in rows),
        }

    return {
        "schema": "awiki-skill-diet-benchmark-result/v1",
        "case_count": len(results),
        "profiles": list(PROFILE_ORDER),
        "measurement": {
            "model": "NOT_INVOKED",
            "provider": "NOT_INVOKED",
            "harness": "IN_PROCESS_ROUTING_FIXTURE",
            "provider_tokens": "UNAVAILABLE",
            "provider_billing": "UNAVAILABLE",
            "model_quality": "NOT_MEASURED",
            "local_latency": "MEASURED",
            "raw_telemetry": "NOT_PUBLISHED",
        },
        "aggregate": aggregate,
        "results": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="A-Wiki skill-diet A/B/C routing benchmark")
    parser.add_argument("--json", action="store_true", help="Emit the complete fixture result")
    args = parser.parse_args()
    out = run_benchmark(REPO_ROOT)
    if args.json:
        print(json.dumps(out, ensure_ascii=True, indent=2))
    else:
        print("Skill-diet A/B/C routing benchmark (no model/provider call)")
        for name in out["profiles"]:
            stats = out["aggregate"][name]
            print(
                f"- {name}: candidates={stats['candidate_count']} "
                f"bytes={stats['candidate_bytes']} auto_load={stats['auto_load_count']} "
                f"no_match={stats['no_match_count']}")
        print("Provider tokens/billing/model quality: UNAVAILABLE/NOT_MEASURED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
