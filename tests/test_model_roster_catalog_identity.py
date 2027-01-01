"""Synthetic regression tests for model-roster catalog ID identity.

Execute only the Python generator inside its Bash here-doc; never execute
the shell wrapper, curl, a provider, or any actual roster/config write.
"""
from __future__ import annotations

import builtins
import io
import json
import sys
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch


def _generator() -> str:
    script = (Path(__file__).resolve().parents[1] / "scripts" / "update-model-roster.sh").read_text(encoding="utf-8")
    start = script.index("import json, sys\n")
    end = script.index("\nPY\n", start)
    return script[start:end]


def _execute(data):
    output = io.StringIO()
    try:
        with (
            patch.object(sys, "argv", ["generator", "synthetic.json"]),
            patch.object(builtins, "open", lambda *args, **kwargs: io.StringIO(json.dumps({"data": data}))),
            redirect_stdout(output),
        ):
            exec(compile(_generator(), "<model-roster-generator>", "exec"), {})
        return 0, output.getvalue()
    except SystemExit as exc:
        return exc.code, output.getvalue()


def _model(model_id, price="0", context=200000):
    return {"id": model_id, "context_length": context, "pricing": {"prompt": price, "completion": price}}


def _catalog():
    return [
        _model("demo/zero-preview-reasoning"),
        _model("demo/existing-text-reasoning:free", context=150000),
        _model("demo/nonfree:free", "0.001"),
        _model("demo/existing-text-2:free", context=128000),
    ]


def test_catalog_variant_id_is_exact():
    code, out = _execute(_catalog())
    assert code == 0
    assert "demo/existing-text-reasoning:free" in out
    assert "demo/existing-text-2:free" in out
    assert "demo/nonfree:free" not in out


def test_does_not_invent_free_catalog_variant():
    code, out = _execute(_catalog())
    assert code == 0
    assert "demo/zero-preview-reasoning:free" not in out


def test_no_explicit_free_variants_refuses_generation():
    code, out = _execute([_model("demo/zero-preview-reasoning")])
    assert code != 0
    assert out == ""


def test_ranking_and_pinned_candidates_unchanged_for_exact_variants():
    code, out = _execute([
        _model("demo/existing-text-reasoning:free", context=150000),
        _model("demo/existing-text-2:free", context=128000),
    ])
    assert code == 0
    assert 'TIER1_PRIMARY="demo/existing-text-reasoning:free"' in out
    assert 'TIER3_PRIMARY="demo/existing-text-reasoning:free"' in out
    assert 'PINNED_PAID_CANDIDATES="z-ai/glm-4.6"' in out

def _assert_refused(catalog):
    code, out = _execute(catalog)
    assert code != 0
    assert out == ""


def test_sparse_catalog_with_only_short_free_variant():
    _assert_refused([
        _model("demo/bare-reasoning"),
        _model("demo/short:free", context=32000),
    ])


def test_sparse_catalog_without_explicit_reasoning_variant():
    _assert_refused([
        _model("demo/long-1:free", context=150000),
        _model("demo/long-2:free", context=128000),
        _model("demo/bare-reasoning"),
    ])


def test_sparse_catalog_without_two_long_variants():
    _assert_refused([
        _model("demo/long-reasoning:free", context=150000),
        _model("demo/medium:free", context=64000),
        _model("demo/bare-long", context=140000),
    ])


def test_duplicate_long_variant_does_not_satisfy_completeness():
    _assert_refused([
        _model("demo/duplicate-reasoning:free", context=150000),
        _model("demo/duplicate-reasoning:free", context=150000),
        _model("demo/bare-long", context=140000),
    ])
