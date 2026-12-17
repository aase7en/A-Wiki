"""Contract tests for the Issue #76 A/B/C routing benchmark."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "skill-diet-benchmark.py"
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "skill_diet_benchmark.json"


def _module():
    spec = importlib.util.spec_from_file_location("skill_diet_benchmark", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def test_fixture_has_at_least_twelve_matched_cases():
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    cases = data["cases"]
    assert len(cases) >= 12
    assert len({c["id"] for c in cases}) == len(cases)
    assert {c["lang"] for c in cases} >= {"th", "en"}
    required = {
        "trivial-qa", "planning", "bug-root-cause", "architecture",
        "repo-recovery", "privacy-sensitive", "specialist", "negative-no-skill",
    }
    assert required <= {c["category"] for c in cases}


def test_benchmark_reports_abc_without_inventing_provider_metrics():
    mod = _module()
    out = mod.run_benchmark(REPO_ROOT)
    assert out["profiles"] == ["native-minimal", "balanced-on-demand", "guided-when-proven"]
    assert len(out["results"]) >= 12
    assert out["measurement"]["provider_tokens"] == "UNAVAILABLE"
    assert out["measurement"]["provider_billing"] == "UNAVAILABLE"
    assert out["measurement"]["model_quality"] == "NOT_MEASURED"
    assert out["measurement"]["local_latency"] == "MEASURED"


def test_native_profile_has_no_candidates_on_every_case():
    out = _module().run_benchmark(REPO_ROOT)
    for row in out["results"]:
        native = row["profiles"]["native-minimal"]
        assert native["candidate_count"] == 0
        assert native["auto_load_count"] == 0


def test_benchmark_aggregates_are_bounded_and_deterministic():
    mod = _module()
    first = mod.run_benchmark(REPO_ROOT)
    second = mod.run_benchmark(REPO_ROOT)
    assert first["aggregate"] == second["aggregate"]
    for profile, stats in first["aggregate"].items():
        assert stats["candidate_count"] <= 3 * first["case_count"]
        assert stats["candidate_bytes"] >= 0
        assert stats["auto_load_count"] >= 0
