from __future__ import annotations

import ast
import http.server
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = REPO_ROOT / "skills" / "delegation" / "dynamic-model-router"
SKILL_MD = SKILL_DIR / "SKILL.md"
ROUTER_SCRIPT = SKILL_DIR / "scripts" / "router.py"


def _load_router_module():
    if not ROUTER_SCRIPT.exists():
        raise FileNotFoundError(f"router script not found: {ROUTER_SCRIPT}")
    spec = importlib.util.spec_from_file_location("dynamic_model_router", str(ROUTER_SCRIPT))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["dynamic_model_router"] = mod
    spec.loader.exec_module(mod)
    return mod


APEXIE_SAMPLE_MODELS: list[dict[str, Any]] = [
    {
        "id": "bedrock/qwen.qwen3-235b-a22b-2507-v1:0",
        "object": "model",
        "created": 0,
        "owned_by": "Alibaba Qwen",
        "category": "Chat",
        "model_tier": "official",
        "pricing_unit": "token",
        "is_free": True,
    },
    {
        "id": "deepseek-ai/deepseek-v4.1-flash-1017",
        "object": "model",
        "created": 0,
        "owned_by": "DeepSeek",
        "category": "Fast",
        "model_tier": "official",
        "pricing_unit": "token",
        "is_free": True,
    },
    {
        "id": "deepseek/deepseek-v4.1-flash-1214",
        "object": "model",
        "created": 0,
        "owned_by": "DeepSeek",
        "category": "Fast",
        "model_tier": "official",
        "pricing_unit": "token",
        "is_free": True,
    },
    {
        "id": "gemini-4-hydrogen",
        "object": "model",
        "created": 0,
        "owned_by": "Google",
        "category": "Fast",
        "model_tier": "official",
        "pricing_unit": "token",
        "is_free": True,
    },
    {
        "id": "nvidia/nemotron-3-ultra-550b-a55b",
        "object": "model",
        "created": 0,
        "owned_by": "NVIDIA",
        "category": "Chat",
        "model_tier": "official",
        "pricing_unit": "token",
        "is_free": True,
    },
    {
        "id": "zai-org/glm-5.3-flash",
        "object": "model",
        "created": 0,
        "owned_by": "Zhipu GLM",
        "category": "Fast",
        "model_tier": "official",
        "pricing_unit": "token",
        "is_free": True,
    },
    {
        "id": "gpt-6.2-sol",
        "object": "model",
        "created": 0,
        "owned_by": "OpenAI",
        "category": "Reasoning",
        "model_tier": "official",
        "pricing_unit": "token",
        "is_free": False,
    },
    {
        "id": "glm-5.3",
        "object": "model",
        "created": 0,
        "owned_by": "Zhipu GLM",
        "category": "Coding",
        "model_tier": "official",
        "pricing_unit": "token",
        "is_free": False,
    },
    {
        "id": "hy-image-3.5-preview-global",
        "object": "model",
        "created": 0,
        "owned_by": "Tencent",
        "category": "Image",
        "pricing_unit": "image",
        "is_free": True,
    },
    {
        "id": "ali/happyhorse-1-1/text-to-video-spicy",
        "object": "model",
        "created": 0,
        "owned_by": "Ali",
        "category": "Video",
        "pricing_unit": "video",
        "is_free": False,
    },
]

ALIBABA_SAMPLE_MODELS: list[dict[str, Any]] = [
    {"id": "qwen3.7-max", "object": "model", "created": 1779367398, "owned_by": "system"},
    {"id": "qwen3.7-plus", "object": "model", "created": 1780806507, "owned_by": "system"},
    {"id": "qwen3.6-flash", "object": "model", "created": 1779173747, "owned_by": "system"},
    {"id": "glm-5.2", "object": "model", "created": 1781605418, "owned_by": "system"},
    {"id": "deepseek-v4-pro", "object": "model", "created": 1779173747, "owned_by": "system"},
    {"id": "wan2.7-image", "object": "model", "created": 1779173747, "owned_by": "system"},
    {"id": "qwen-audio-3.0-tts-plus", "object": "model", "created": 1785248243, "owned_by": "system"},
    {"id": "deepseek-v4-flash-0731", "object": "model", "created": 1785513696, "owned_by": "system"},
    {"id": "qwen3.8-max", "object": "model", "created": 1785722409, "owned_by": "system"},
    {"id": "deepseek-v4-pro-0813", "object": "model", "created": 1786615063, "owned_by": "system"},
    {"id": "qwen3.8-flash", "object": "model", "created": 1787731683, "owned_by": "system"},
    {"id": "deepseek-v4.1-flash", "object": "model", "created": 1789351565, "owned_by": "system"},
    {"id": "glm-5.3", "object": "model", "created": 1789541875, "owned_by": "system"},
    {"id": "auto", "object": "model", "created": 1789973043, "owned_by": "system"},
    {"id": "wan3.0-video", "object": "model", "created": 1791856789, "owned_by": "system"},
    {"id": "deepseek-v4.1-flash-1017", "object": "model", "created": 1792388476, "owned_by": "system"},
    {"id": "qwen-image-3.0-pro", "object": "model", "created": 1792656638, "owned_by": "system"},
    {"id": "qwen-audio-3.0-asr-flash", "object": "model", "created": 1792656638, "owned_by": "system"},
    {"id": "qwen4-max", "object": "model", "created": 1794794362, "owned_by": "system"},
    {"id": "decision-model", "object": "model", "created": 1794794362, "owned_by": "system"},
    {"id": "glm-5.4", "object": "model", "created": 1794794362, "owned_by": "system"},
    {"id": "happywan", "object": "model", "created": 1794794362, "owned_by": "system"},
    {"id": "deepseek-v4.1-flash-1214", "object": "model", "created": 1794794362, "owned_by": "system"},
]


class _MockOpenAIServer:
    """In-process stdlib OpenAI-compatible mock server for E2E HTTP tests."""

    def __init__(
        self,
        models: list[dict[str, Any]],
        fail_models: bool = False,
        failing_chat_models: set[str] | None = None,
        error_body_models: set[str] | None = None,
        require_user_agent: bool = True,
    ) -> None:
        self.models = models
        self.fail_models = fail_models
        self.failing_chat_models = set(failing_chat_models or set())
        self.error_body_models = set(error_body_models or set())
        self.require_user_agent = require_user_agent
        self.models_calls = 0
        self.chat_calls: list[str] = []
        self.seen_headers: list[dict[str, str]] = []
        self._server: http.server.ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def __enter__(self) -> "_MockOpenAIServer":
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: Any) -> None:
                pass

            def _check_ua(self) -> bool:
                ua = self.headers.get("User-Agent", "")
                outer.seen_headers.append(
                    {
                        "path": self.path,
                        "user_agent": ua,
                        "auth": self.headers.get("Authorization", ""),
                    }
                )
                if outer.require_user_agent and (not ua or ua.startswith("Python-urllib")):
                    self.send_response(403)
                    self.end_headers()
                    self.wfile.write(b'{"error":"forbidden user-agent"}')
                    return False
                return True

            def do_GET(self) -> None:
                if not self._check_ua():
                    return
                if self.path.endswith("/models"):
                    outer.models_calls += 1
                    if outer.fail_models:
                        self.send_response(503)
                        self.end_headers()
                        self.wfile.write(b'{"error":"upstream down"}')
                        return
                    payload = json.dumps({"object": "list", "data": outer.models}).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(payload)
                    return
                self.send_response(404)
                self.end_headers()

            def do_POST(self) -> None:
                if not self._check_ua():
                    return
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length) if length > 0 else b"{}"
                body = json.loads(raw.decode("utf-8"))
                model_id = str(body.get("model", ""))
                outer.chat_calls.append(model_id)
                if model_id in outer.failing_chat_models:
                    self.send_response(429)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(b'{"error":{"message":"rate limited"}}')
                    return
                if model_id in outer.error_body_models:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(b'{"error":{"message":"soft error in 200"}}')
                    return
                resp = {
                    "id": "chatcmpl-test",
                    "object": "chat.completion",
                    "model": model_id,
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}}],
                }
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(resp).encode("utf-8"))

        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    @property
    def base_url(self) -> str:
        assert self._server is not None
        host, port = self._server.server_address
        return f"http://{host}:{port}/v1"

    def __exit__(self, *exc: Any) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=2)


class TestStdlibOnlyAndSkillArtifacts(unittest.TestCase):
    def test_router_uses_stdlib_only(self) -> None:
        source = ROUTER_SCRIPT.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(ROUTER_SCRIPT))
        stdlib = set(sys.stdlib_module_names)
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                imported.add(node.module.split(".")[0])
        third_party = sorted(m for m in imported if m not in stdlib)
        self.assertEqual(third_party, [], f"Non-stdlib imports forbidden: {third_party}")

    def test_skill_md_and_registry_entry_exist(self) -> None:
        self.assertTrue(SKILL_MD.exists(), "SKILL.md must exist")
        text = SKILL_MD.read_text(encoding="utf-8")
        self.assertIn("name: dynamic-model-router", text)
        self.assertIn("domain:", text)
        self.assertIn("lifecycle_phase:", text)

        reg = json.loads((REPO_ROOT / "skills-registry.json").read_text(encoding="utf-8"))
        matches = [s for s in reg["skills"] if s.get("name") == "dynamic-model-router"]
        self.assertEqual(len(matches), 1, "dynamic-model-router must be registered once")
        entry = matches[0]
        self.assertEqual(entry["path"], "skills/delegation/dynamic-model-router/SKILL.md")
        self.assertEqual(entry["status"], "canonical")


class TestModelParsingAndFiltering(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = _load_router_module()

    def test_parse_real_provider_models(self) -> None:
        qwen_bedrock = self.mod.parse_model_info(
            {"id": "bedrock/qwen.qwen3-235b-a22b-2507-v1:0", "category": "Chat", "is_free": True}
        )
        self.assertEqual(qwen_bedrock.family, "qwen")
        self.assertEqual(qwen_bedrock.version, (3, 0, 0))
        self.assertEqual(qwen_bedrock.date_revision, 2507)
        self.assertEqual(qwen_bedrock.params_b, 235.0)

        ds_new = self.mod.parse_model_info(
            {"id": "deepseek/deepseek-v4.1-flash-1214", "category": "Fast", "is_free": True}
        )
        ds_old = self.mod.parse_model_info(
            {"id": "deepseek-ai/deepseek-v4.1-flash-1017", "category": "Fast", "is_free": True}
        )
        self.assertEqual(ds_new.family, "deepseek")
        self.assertEqual(ds_old.family, "deepseek")
        self.assertEqual(ds_new.version, (4, 1, 0))
        self.assertGreater(ds_new.date_revision, ds_old.date_revision)

        nemotron = self.mod.parse_model_info(
            {"id": "nvidia/nemotron-3-ultra-550b-a55b", "category": "Chat", "is_free": True}
        )
        self.assertEqual(nemotron.family, "nemotron")
        self.assertEqual(nemotron.version, (3, 0, 0))
        self.assertEqual(nemotron.params_b, 550.0)
        self.assertEqual(nemotron.tier, "frontier")

        qwen4 = self.mod.parse_model_info({"id": "qwen4-max"})
        self.assertEqual(qwen4.family, "qwen")
        self.assertEqual(qwen4.version, (4, 0, 0))
        self.assertEqual(qwen4.tier, "frontier")

        glm54 = self.mod.parse_model_info({"id": "glm-5.4"})
        self.assertEqual(glm54.family, "glm")
        self.assertEqual(glm54.version, (5, 4, 0))

    def test_apexie_free_only_and_non_chat_filtering(self) -> None:
        eligible = self.mod.filter_eligible_models(
            APEXIE_SAMPLE_MODELS, provider="apexie", free_only=True
        )
        ids = {m["id"] for m in eligible}
        self.assertIn("nvidia/nemotron-3-ultra-550b-a55b", ids)
        self.assertIn("deepseek/deepseek-v4.1-flash-1214", ids)
        self.assertNotIn("gpt-6.2-sol", ids)
        self.assertNotIn("glm-5.3", ids)
        # Image/Video excluded even if is_free=True
        self.assertNotIn("hy-image-3.5-preview-global", ids)
        self.assertNotIn("ali/happyhorse-1-1/text-to-video-spicy", ids)

        # Missing is_free on Apexie must fail-closed under free_only=True
        missing_flag = [{"id": "mystery-model-1", "category": "Chat"}]
        self.assertEqual(
            self.mod.filter_eligible_models(missing_flag, provider="apexie", free_only=True),
            [],
        )

    def test_alibaba_non_chat_and_meta_filtering(self) -> None:
        eligible = self.mod.filter_eligible_models(
            ALIBABA_SAMPLE_MODELS, provider="alibaba", free_only=False
        )
        ids = {m["id"] for m in eligible}
        for excluded in (
            "wan2.7-image",
            "wan3.0-video",
            "qwen-audio-3.0-tts-plus",
            "qwen-audio-3.0-asr-flash",
            "qwen-image-3.0-pro",
            "auto",
            "decision-model",
            "happywan",
        ):
            self.assertNotIn(excluded, ids)
        for kept in ("qwen4-max", "glm-5.4", "deepseek-v4.1-flash-1214", "deepseek-v4-pro-0813"):
            self.assertIn(kept, ids)


class TestFamilyRelativeScoringAndAAOverlay(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = _load_router_module()

    def test_family_relative_version_scoring_within_and_across_families(self) -> None:
        eligible = self.mod.filter_eligible_models(
            ALIBABA_SAMPLE_MODELS, provider="alibaba", free_only=False
        )
        ranked = self.mod.rank_candidates(eligible, provider="alibaba", task="general")
        by_id = {c.model_id: c for c in ranked}

        # Within-family monotonicity
        self.assertGreater(by_id["glm-5.4"].family_version_score, by_id["glm-5.3"].family_version_score)
        self.assertGreater(by_id["glm-5.3"].family_version_score, by_id["glm-5.2"].family_version_score)
        self.assertGreater(by_id["qwen4-max"].family_version_score, by_id["qwen3.8-max"].family_version_score)
        self.assertGreater(by_id["qwen3.8-max"].family_version_score, by_id["qwen3.7-max"].family_version_score)
        self.assertGreater(
            by_id["deepseek-v4.1-flash-1214"].family_version_score,
            by_id["deepseek-v4.1-flash-1017"].family_version_score,
        )

        # Cross-family fairness: qwen4-max (v4.0, latest in qwen) must beat glm-5.2 (v5.2, oldest in glm)
        self.assertEqual(by_id["qwen4-max"].family_version_score, 1.0)
        self.assertEqual(by_id["glm-5.2"].family_version_score, 0.0)
        self.assertGreater(by_id["qwen4-max"].score, by_id["glm-5.2"].score)

    def test_task_profile_prefers_fast_models_for_fast_task(self) -> None:
        eligible = self.mod.filter_eligible_models(
            APEXIE_SAMPLE_MODELS, provider="apexie", free_only=True
        )
        fast_ranked = self.mod.rank_candidates(eligible, provider="apexie", task="fast")
        reasoning_ranked = self.mod.rank_candidates(eligible, provider="apexie", task="reasoning")

        self.assertEqual(fast_ranked[0].tier, "fast")
        self.assertIn(
            reasoning_ranked[0].model_id,
            {"nvidia/nemotron-3-ultra-550b-a55b", "bedrock/qwen.qwen3-235b-a22b-2507-v1:0"},
        )
        # Newer deepseek flash revision must beat older revision for fast task
        ds_ids = [c.model_id for c in fast_ranked if c.family == "deepseek"]
        self.assertEqual(
            ds_ids,
            ["deepseek/deepseek-v4.1-flash-1214", "deepseek-ai/deepseek-v4.1-flash-1017"],
        )

    def test_artificial_analysis_overlay_v2_and_flat_formats(self) -> None:
        aa_v2 = {
            "data": [
                {
                    "slug": "glm-5-3-flash",
                    "name": "GLM 5.3 Flash",
                    "evaluations": {
                        "artificial_analysis_intelligence_index": 92.0,
                        "artificial_analysis_coding_index": 95.0,
                        "artificial_analysis_math_index": 88.0,
                    },
                    "median_output_tokens_per_second": 210.0,
                    "median_time_to_first_token_seconds": 0.25,
                },
                {
                    "slug": "nemotron-3-ultra-550b-a55b",
                    "name": "Nemotron 3 Ultra",
                    "evaluations": {
                        "artificial_analysis_intelligence_index": 40.0,
                        "artificial_analysis_coding_index": 35.0,
                        "artificial_analysis_math_index": 45.0,
                    },
                    "median_output_tokens_per_second": 45.0,
                    "median_time_to_first_token_seconds": 1.2,
                },
            ]
        }
        with tempfile.TemporaryDirectory() as td:
            aa_path = Path(td) / "aa.json"
            aa_path.write_text(json.dumps(aa_v2), encoding="utf-8")
            overlay = self.mod.load_aa_overlay(aa_file=str(aa_path))
            eligible = self.mod.filter_eligible_models(
                APEXIE_SAMPLE_MODELS, provider="apexie", free_only=True
            )
            ranked = self.mod.rank_candidates(
                eligible, provider="apexie", task="coding", aa_overlay=overlay
            )
            by_id = {c.model_id: c for c in ranked}
            self.assertTrue(by_id["zai-org/glm-5.3-flash"].aa_matched)
            self.assertTrue(by_id["nvidia/nemotron-3-ultra-550b-a55b"].aa_matched)
            self.assertFalse(by_id["gemini-4-hydrogen"].aa_matched)
            # Strong AA coding score should elevate glm-5.3-flash above demoted nemotron
            self.assertGreater(
                by_id["zai-org/glm-5.3-flash"].score,
                by_id["nvidia/nemotron-3-ultra-550b-a55b"].score,
            )

        # Flat dict format also supported
        flat_aa = {
            "qwen4-max": {"intelligence_index": 88, "coding_index": 90, "speed_tps": 90},
            "glm-5.4": {"intelligence_index": 55, "coding_index": 50, "speed_tps": 70},
        }
        entries = self.mod.parse_aa_payload(flat_aa)
        m = self.mod.match_aa_entry("qwen4-max", entries)
        self.assertIsNotNone(m)
        self.assertEqual(m.coding_index, 90.0)


class TestLiveHttpFailoverAndCache(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = _load_router_module()

    def test_primary_success_and_30min_cache_hit_and_expiry(self) -> None:
        now = [1_800_000_000.0]

        with _MockOpenAIServer(APEXIE_SAMPLE_MODELS) as apexie, _MockOpenAIServer(
            ALIBABA_SAMPLE_MODELS
        ) as alibaba, tempfile.TemporaryDirectory() as td:
            cache_path = Path(td) / "cache.json"
            router = self.mod.ModelRouter(
                apexie=self.mod.ProviderConfig(
                    name="apexie",
                    base_url=apexie.base_url,
                    api_key="test-apexie-secret-value",
                    free_only=True,
                ),
                alibaba=self.mod.ProviderConfig(
                    name="alibaba",
                    base_url=alibaba.base_url,
                    api_key="test-alibaba-secret-value",
                    free_only=False,
                ),
                cache_path=cache_path,
                cache_ttl_seconds=1800,
                clock=lambda: now[0],
            )

            # 1st call: fetches /models and probes HTTP 200
            d1 = router.route(task="general")
            self.assertEqual(d1.provider, "apexie")
            self.assertFalse(d1.fallback_used)
            self.assertFalse(d1.probe_cached)
            self.assertEqual(d1.probe_status, 200)
            self.assertEqual(apexie.models_calls, 1)
            self.assertEqual(len(apexie.chat_calls), 1)
            self.assertEqual(alibaba.models_calls, 0)

            # Secrets must NEVER appear in cache file
            cache_text = cache_path.read_text(encoding="utf-8")
            self.assertNotIn("test-apexie-secret-value", cache_text)
            self.assertNotIn("test-alibaba-secret-value", cache_text)

            # 2nd call within 30 minutes (at +1200s): uses cached models & probe
            now[0] += 1200.0
            d2 = router.route(task="general")
            self.assertEqual(d2.model_id, d1.model_id)
            self.assertTrue(d2.probe_cached)
            self.assertEqual(apexie.models_calls, 1)
            self.assertEqual(len(apexie.chat_calls), 1)

            # 3rd call after 30 minutes (+1801s from initial): cache expired -> re-fetch & re-probe
            now[0] += 601.0
            d3 = router.route(task="general")
            self.assertEqual(d3.model_id, d1.model_id)
            self.assertFalse(d3.probe_cached)
            self.assertEqual(apexie.models_calls, 2)
            self.assertEqual(len(apexie.chat_calls), 2)

    def test_apexie_probe_failover_to_next_free_and_then_alibaba_fallback(self) -> None:
        free_ids = {m["id"] for m in APEXIE_SAMPLE_MODELS if m.get("is_free") and m.get("category") not in ("Image", "Video")}
        # Case A: Top Apexie free model returns HTTP 429 -> picks 2nd Apexie free model
        with _MockOpenAIServer(
            APEXIE_SAMPLE_MODELS,
            failing_chat_models={"nvidia/nemotron-3-ultra-550b-a55b"},
        ) as apexie, _MockOpenAIServer(ALIBABA_SAMPLE_MODELS) as alibaba, tempfile.TemporaryDirectory() as td:
            router = self.mod.ModelRouter(
                apexie=self.mod.ProviderConfig("apexie", apexie.base_url, "k1", free_only=True),
                alibaba=self.mod.ProviderConfig("alibaba", alibaba.base_url, "k2", free_only=False),
                cache_path=Path(td) / "cache.json",
            )
            d = router.route(task="general")
            self.assertEqual(d.provider, "apexie")
            self.assertFalse(d.fallback_used)
            self.assertNotEqual(d.model_id, "nvidia/nemotron-3-ultra-550b-a55b")
            self.assertIn(d.model_id, free_ids)
            self.assertEqual(alibaba.models_calls, 0)

        # Case B: ALL Apexie free models fail probe (including soft error in HTTP 200) -> falls back to Alibaba
        with _MockOpenAIServer(
            APEXIE_SAMPLE_MODELS,
            failing_chat_models=free_ids - {"zai-org/glm-5.3-flash"},
            error_body_models={"zai-org/glm-5.3-flash"},
        ) as apexie, _MockOpenAIServer(ALIBABA_SAMPLE_MODELS) as alibaba, tempfile.TemporaryDirectory() as td:
            router = self.mod.ModelRouter(
                apexie=self.mod.ProviderConfig("apexie", apexie.base_url, "k1", free_only=True),
                alibaba=self.mod.ProviderConfig("alibaba", alibaba.base_url, "k2", free_only=False),
                cache_path=Path(td) / "cache.json",
            )
            d = router.route(task="general")
            self.assertEqual(d.provider, "alibaba")
            self.assertTrue(d.fallback_used)
            self.assertTrue(bool(d.fallback_reason))
            self.assertEqual(d.model_id, "qwen4-max")
            self.assertEqual(d.probe_status, 200)

        # Case C: Apexie /models endpoint itself is down (503) -> immediate fallback to Alibaba
        with _MockOpenAIServer(APEXIE_SAMPLE_MODELS, fail_models=True) as apexie, _MockOpenAIServer(
            ALIBABA_SAMPLE_MODELS
        ) as alibaba, tempfile.TemporaryDirectory() as td:
            router = self.mod.ModelRouter(
                apexie=self.mod.ProviderConfig("apexie", apexie.base_url, "k1", free_only=True),
                alibaba=self.mod.ProviderConfig("alibaba", alibaba.base_url, "k2", free_only=False),
                cache_path=Path(td) / "cache.json",
            )
            d = router.route(task="coding")
            self.assertEqual(d.provider, "alibaba")
            self.assertTrue(d.fallback_used)
            self.assertIn("apexie", d.fallback_reason.lower())

    def test_cli_end_to_end_json_and_cache_commands(self) -> None:
        with _MockOpenAIServer(APEXIE_SAMPLE_MODELS) as apexie, _MockOpenAIServer(
            ALIBABA_SAMPLE_MODELS
        ) as alibaba, tempfile.TemporaryDirectory() as td:
            cache_file = Path(td) / "cli-cache.json"
            env = {
                **os.environ,
                "APEXIE_PACKAGE_BASE_URL": apexie.base_url,
                "APEXIE_PACKAGE_API_KEY": "cli-secret-apexie",
                "ALIBABA_TOKEN_PLAN_BASE_URL": alibaba.base_url,
                "ALIBABA_TOKEN_PLAN_API_KEY": "cli-secret-alibaba",
                "DYNAMIC_MODEL_ROUTER_CACHE": str(cache_file),
            }
            res = subprocess.run(
                [sys.executable, str(ROUTER_SCRIPT), "route", "--task", "fast", "--json"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            data = json.loads(res.stdout)
            self.assertEqual(data["provider"], "apexie")
            self.assertEqual(data["probe_status"], 200)
            self.assertFalse(data["fallback_used"])
            self.assertNotIn("cli-secret-apexie", res.stdout)

            # Second CLI call hits disk cache
            res2 = subprocess.run(
                [sys.executable, str(ROUTER_SCRIPT), "route", "--task", "fast", "--json"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res2.returncode, 0, res2.stderr)
            data2 = json.loads(res2.stdout)
            self.assertTrue(data2["probe_cached"])
            self.assertEqual(apexie.models_calls, 1)

            # List command
            res_list = subprocess.run(
                [sys.executable, str(ROUTER_SCRIPT), "list", "--provider", "alibaba", "--json"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_list.returncode, 0, res_list.stderr)
            listed = json.loads(res_list.stdout)
            self.assertGreater(len(listed["candidates"]), 5)
            self.assertEqual(listed["candidates"][0]["model_id"], "qwen4-max")

            # Cache clear command
            res_clear = subprocess.run(
                [sys.executable, str(ROUTER_SCRIPT), "cache", "--clear", "--json"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_clear.returncode, 0, res_clear.stderr)
            self.assertFalse(cache_file.exists())


if __name__ == "__main__":
    unittest.main()
