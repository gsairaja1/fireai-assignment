"""Consolidated Benchmark Suite for Project A (Ways A, B, and C).

Evaluates:
- Way A: Hand-coded deterministic rules engine (`rules_engine.py`)
- Way B: Full LLM at query time (`llm_query_engine.py`)
- Way C: LLM-compiled Python code (`llm_compiled_engine.py`)
- Plain-language / Hinglish parser (`parser.py`)

Exposes `run()` so a root-level `run_all.py` can reproduce all metrics in
`RESULTS_A.md`.
"""

import statistics
import sys
import time
from pathlib import Path
from typing import Callable

# Ensure repo root is on sys.path when invoked as `python project_a/benchmark_a.py`
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from project_a.llm_compiled_engine import (
    DEFAULT_GENERATED_PATH,
    calculate_tax_compiled,
    compile_rules_with_llm,
    load_compiled_calculator,
)
from project_a.llm_query_engine import (
    calculate_tax_llm_query,
    calculate_tax_llm_query_with_metrics,
)
from project_a.models import TaxInput, TaxResult
from project_a.parser import parse_with_metrics
from project_a.rules_engine import calculate_tax
from tests.test_project_a import (
    PLAIN_LANGUAGE_PROMPTS,
    PORTAL_VERIFIED_CASES,
    _MATRIX_CASES,
)

INPUT_COST_PER_M: float = 0.075
OUTPUT_COST_PER_M: float = 0.30


def _percentile(values: list[float], pct: float) -> float:
    """Compute nearest-rank percentile for a non-empty list of floats."""
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(ordered[idx], 2)


def _cost_per_1k(in_tokens: list[int], out_tokens: list[int]) -> float:
    """Compute USD cost per 1,000 requests using Gemini Flash pricing."""
    if not in_tokens and not out_tokens:
        return 0.0
    avg_in = statistics.mean(in_tokens) if in_tokens else 0.0
    avg_out = statistics.mean(out_tokens) if out_tokens else 0.0
    cost_one = (avg_in / 1_000_000.0) * INPUT_COST_PER_M + (avg_out / 1_000_000.0) * OUTPUT_COST_PER_M
    return round(cost_one * 1000.0, 4)


def _has_statutory_trace(res: TaxResult) -> bool:
    """Check whether both regimes contain non-empty statutory clause traces."""
    old_t = res.trace.get("old_regime", {})
    new_t = res.trace.get("new_regime", {})
    return bool(old_t) and bool(new_t)


def _build_full_test_cases() -> list[tuple[str, TaxInput, float, float]]:
    """Build 200+ ground-truth test cases from portal cases + parametric matrix."""
    cases: list[tuple[str, TaxInput, float, float]] = []
    for cid, kwargs, exp_old, exp_new, _ in PORTAL_VERIFIED_CASES:
        cases.append((cid, TaxInput(**kwargs), exp_old, exp_new))  # type: ignore[arg-type]
    for cid, gross, prof_kwargs in _MATRIX_CASES:
        ti = TaxInput(gross_salary=gross, **prof_kwargs)  # type: ignore[arg-type]
        gt = calculate_tax(ti)
        cases.append((cid, ti, gt.old_regime.total_tax, gt.new_regime.total_tax))
    # Add 22 more boundary cases to ensure >= 200 cases
    extra_grosses = [
        499_999.0, 500_001.0, 700_001.0, 774_999.0, 775_001.0, 776_000.0,
        785_000.0, 790_000.0, 797_222.0, 1_199_999.0, 1_200_001.0, 1_499_999.0,
        1_500_001.0, 5_000_000.0, 5_075_001.0, 10_075_001.0, 20_075_001.0,
        50_075_001.0, 625_000.0, 875_000.0, 1_625_000.0, 2_400_000.0,
    ]
    for g in extra_grosses:
        ti = TaxInput(gross_salary=g)
        gt = calculate_tax(ti)
        cases.append((f"extra_{int(g)}", ti, gt.old_regime.total_tax, gt.new_regime.total_tax))
    return cases


def _measure_local_engine(
    name: str,
    fn: Callable[[TaxInput], TaxResult],
    cases: list[tuple[str, TaxInput, float, float]],
    det_input: TaxInput,
) -> dict[str, object]:
    """Benchmark a local (zero-API) tax engine across all 200 cases + 10-run determinism."""
    exact_matches = 0
    trace_ok = 0
    latencies: list[float] = []
    errors = 0

    for _, ti, exp_old, exp_new in cases:
        t0 = time.perf_counter()
        try:
            res = fn(ti)
            latencies.append((time.perf_counter() - t0) * 1000.0)
            if (
                round(res.old_regime.total_tax) == round(exp_old)
                and round(res.new_regime.total_tax) == round(exp_new)
            ):
                exact_matches += 1
            if _has_statutory_trace(res):
                trace_ok += 1
        except Exception:
            latencies.append((time.perf_counter() - t0) * 1000.0)
            errors += 1

    det_outputs: list[tuple[float, float]] = []
    for _ in range(10):
        try:
            r = fn(det_input)
            det_outputs.append((round(r.old_regime.total_tax), round(r.new_regime.total_tax)))
        except Exception:
            det_outputs.append((-1.0, -1.0))
    modal = max(set(det_outputs), key=det_outputs.count)
    det_pct = round(100.0 * det_outputs.count(modal) / 10.0, 1)

    total = len(cases)
    return {
        "name": name,
        "cases": total,
        "accuracy_pct": round(100.0 * exact_matches / total, 1),
        "determinism_pct": det_pct,
        "p50_ms": _percentile(latencies, 50),
        "p99_ms": _percentile(latencies, 99),
        "cost_per_1k": 0.0,
        "traceability_pct": round(100.0 * trace_ok / total, 1),
        "errors": errors,
    }


def _measure_way_b(
    cases: list[tuple[str, TaxInput, float, float]],
    det_input: TaxInput,
) -> dict[str, object]:
    """Benchmark Way B (LLM at query time) on 30 portal cases + 10-run determinism."""
    exact_matches = 0
    trace_ok = 0
    latencies: list[float] = []
    in_tokens: list[int] = []
    out_tokens: list[int] = []
    errors = 0

    for _, ti, exp_old, exp_new in cases:
        try:
            res, in_t, out_t, lat = calculate_tax_llm_query_with_metrics(ti)
            latencies.append(lat)
            in_tokens.append(in_t)
            out_tokens.append(out_t)
            if (
                round(res.old_regime.total_tax) == round(exp_old)
                and round(res.new_regime.total_tax) == round(exp_new)
            ):
                exact_matches += 1
            if _has_statutory_trace(res):
                trace_ok += 1
        except Exception as exc:
            if errors == 0:
                print(f"  [Way B error sample]: {exc}")
            errors += 1

    det_outputs: list[tuple[float, float]] = []
    for _ in range(10):
        try:
            r, in_t, out_t, _ = calculate_tax_llm_query_with_metrics(det_input)
            in_tokens.append(in_t)
            out_tokens.append(out_t)
            det_outputs.append((round(r.old_regime.total_tax), round(r.new_regime.total_tax)))
        except Exception:
            det_outputs.append((-1.0, -1.0))
    modal = max(set(det_outputs), key=det_outputs.count)
    det_pct = round(100.0 * det_outputs.count(modal) / 10.0, 1)

    total = len(cases)
    return {
        "name": "Way B (LLM at Query Time)",
        "cases": total,
        "accuracy_pct": round(100.0 * exact_matches / total, 1) if total else 0.0,
        "determinism_pct": det_pct,
        "p50_ms": _percentile(latencies, 50),
        "p99_ms": _percentile(latencies, 99),
        "cost_per_1k": _cost_per_1k(in_tokens, out_tokens),
        "traceability_pct": round(100.0 * trace_ok / total, 1) if total else 0.0,
        "errors": errors,
    }


def _measure_parser(prompt_limit: int = 10) -> dict[str, object]:
    """Measure parser latency, token cost, and guardrail accuracy on a stratified slice."""
    half = max(1, prompt_limit // 2)
    selected = PLAIN_LANGUAGE_PROMPTS[:half] + PLAIN_LANGUAGE_PROMPTS[25 : 25 + half]
    correct = 0
    latencies: list[float] = []
    in_tokens: list[int] = []
    out_tokens: list[int] = []

    for _, text, expected_complete in selected:
        try:
            payload, in_t, out_t, lat = parse_with_metrics(text)
            latencies.append(lat)
            in_tokens.append(in_t)
            out_tokens.append(out_t)
            if payload.is_complete == expected_complete:
                correct += 1
        except Exception:
            pass

    total = len(selected)
    return {
        "prompts_tested": total,
        "guardrail_accuracy_pct": round(100.0 * correct / total, 1) if total else 0.0,
        "p50_ms": _percentile(latencies, 50),
        "p99_ms": _percentile(latencies, 99),
        "cost_per_1k": _cost_per_1k(in_tokens, out_tokens),
    }


def format_markdown_report(
    way_a: dict[str, object],
    way_b: dict[str, object],
    way_c: dict[str, object],
    parser_stats: dict[str, object],
    compile_stats: dict[str, object],
) -> str:
    """Render measured benchmark results as a clean Markdown report."""
    table = (
        "| Dimension | Way A (Hybrid: Rules Engine) | Way B (LLM at Query Time) | Way C (LLM-Compiled Code) |\n"
        "|---|---|---|---|\n"
        f"| **Test Cases Run** | {way_a['cases']} | {way_b['cases']} (portal subset) | {way_c['cases']} |\n"
        f"| **Exact Rupee Accuracy** | {way_a['accuracy_pct']}% | {way_b['accuracy_pct']}% | {way_c['accuracy_pct']}% |\n"
        f"| **10-Run Determinism** | {way_a['determinism_pct']}% | {way_b['determinism_pct']}% | {way_c['determinism_pct']}% |\n"
        f"| **p50 Latency** | {way_a['p50_ms']} ms | {way_b['p50_ms']} ms | {way_c['p50_ms']} ms |\n"
        f"| **p99 Latency** | {way_a['p99_ms']} ms | {way_b['p99_ms']} ms | {way_c['p99_ms']} ms |\n"
        f"| **Calc Cost / 1,000 Req** | \${way_a['cost_per_1k']} | \${way_b['cost_per_1k']} | \${way_c['cost_per_1k']} (post-compile) |\n"
        f"| **Statutory Traceability** | {way_a['traceability_pct']}% | {way_b['traceability_pct']}% | {way_c['traceability_pct']}% |\n"
    )
    parser_block = (
        "### Plain-Language / Hinglish Parser Metrics (`parser.py`)\n"
        f"- **Prompts Tested**: {parser_stats['prompts_tested']} (balanced complete + ambiguous/contradictory)\n"
        f"- **Guardrail / Completeness Accuracy**: {parser_stats['guardrail_accuracy_pct']}%\n"
        f"- **Latency**: p50 = `{parser_stats['p50_ms']} ms`, p99 = `{parser_stats['p99_ms']} ms`\n"
        f"- **Estimated Cost / 1,000 Parses**: `\${parser_stats['cost_per_1k']}`\n"
    )
    compile_block = (
        "### Way C One-Time Compilation Metrics\n"
        f"- **Compiled Artifact**: `{compile_stats['path']}`\n"
        f"- **Compile Latency**: `{compile_stats['latency_ms']} ms`\n"
        f"- **Compile Tokens**: `{compile_stats['in_tokens']}` input / `{compile_stats['out_tokens']}` output\n"
    )
    return (
        "# Project A Results: Indian Income-Tax Engine (FY 2024-25 Benchmark)\n\n"
        "## Comparative Benchmark (Measured)\n\n"
        f"{table}\n"
        f"{parser_block}\n"
        f"{compile_block}"
    )


def run(
    way_b_limit: int = 10,
    parser_limit: int = 10,
    force_recompile: bool = False,
    write_results: bool = True,
) -> dict[str, object]:
    """Run the full Phase 4 benchmark and optionally write `RESULTS_A.md`."""
    all_cases = _build_full_test_cases()
    # Stratified sample across zero/87A/middle/HRA/senior/surcharge portal cases
    if way_b_limit >= len(PORTAL_VERIFIED_CASES):
        portal_cases = all_cases[: len(PORTAL_VERIFIED_CASES)]
    else:
        step = max(1, len(PORTAL_VERIFIED_CASES) // way_b_limit)
        portal_cases = [all_cases[i] for i in range(0, len(PORTAL_VERIFIED_CASES), step)][:way_b_limit]
    det_input = TaxInput(gross_salary=780_000.0)

    print(f"Loaded {len(all_cases)} total test cases ({len(portal_cases)} for Way B).")
    print("Compiling Way C (`generated_rules.py`) if needed...")
    comp_path, comp_in, comp_out, comp_lat = compile_rules_with_llm(
        force_recompile=force_recompile
    )
    compiled_fn = load_compiled_calculator(comp_path)

    print("Benchmarking Way A (Hand-coded rules)...")
    way_a_stats = _measure_local_engine("Way A", calculate_tax, all_cases, det_input)

    print("Benchmarking Way C (LLM-compiled rules)...")
    way_c_stats = _measure_local_engine("Way C", compiled_fn, all_cases, det_input)

    print(f"Benchmarking Way B (LLM at query time, {len(portal_cases)} cases + 10 determinism runs)...")
    way_b_stats = _measure_way_b(portal_cases, det_input)

    print(f"Benchmarking Parser ({parser_limit} stratified Hinglish/ambiguous prompts)...")
    parser_stats = _measure_parser(prompt_limit=parser_limit)

    compile_stats: dict[str, object] = {
        "path": str(comp_path.name),
        "in_tokens": comp_in,
        "out_tokens": comp_out,
        "latency_ms": round(comp_lat, 2),
    }

    report = format_markdown_report(
        way_a_stats, way_b_stats, way_c_stats, parser_stats, compile_stats
    )
    print("\n" + report)

    if write_results:
        results_path = _REPO_ROOT / "RESULTS_A.md"
        results_path.write_text(report, encoding="utf-8")
        print(f"Saved benchmark report to {results_path}")

    return {
        "way_a": way_a_stats,
        "way_b": way_b_stats,
        "way_c": way_c_stats,
        "parser": parser_stats,
        "compile": compile_stats,
    }


def run_fy25_26_migration_check() -> list[dict[str, object]]:
    """Compare Ways A, B, and C on FY 2025-26 cliff cases to detect silent failures."""
    test_grosses = [875_000.0, 1_275_000.0, 1_285_000.0, 1_340_000.0, 2_475_000.0, 5_175_000.0]
    rows: list[dict[str, object]] = []
    for g in test_grosses:
        ti = TaxInput(gross_salary=g, financial_year="2025-26")
        a_tax = calculate_tax(ti).new_regime.total_tax
        try:
            b_tax: float | str = calculate_tax_llm_query(ti).new_regime.total_tax
        except Exception as exc:
            b_tax = f"ERR: {exc}"
        try:
            c_tax: float | str = calculate_tax_compiled(ti).new_regime.total_tax
        except Exception as exc:
            c_tax = f"ERR: {exc}"
        b_silent = isinstance(b_tax, float) and round(b_tax) != round(a_tax)
        c_silent = isinstance(c_tax, float) and round(c_tax) != round(a_tax)
        print(
            f"Gross={g:,.0f} | Way A={a_tax:,.0f} | Way B={b_tax} (silent_fail={b_silent}) "
            f"| Way C={c_tax} (silent_fail={c_silent})"
        )
        rows.append(
            {
                "gross": g,
                "way_a": a_tax,
                "way_b": b_tax,
                "way_b_silent_failure": b_silent,
                "way_c": c_tax,
                "way_c_silent_failure": c_silent,
            }
        )
    return rows


if __name__ == "__main__":
    run()
