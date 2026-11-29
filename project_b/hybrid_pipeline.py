"""Task 5: End-to-End Hybrid Data-Quality Pipeline for Project B.

Combines:
1. Cheap declarative Rules on every row ($0) for structural/numeric invariants.
2. Statistical per-batch checks ($0) for near-duplicates, null spikes, and candidate
   unseen (complaint_type, descriptor) pairs.
3. Targeted Gemini LLM review ONLY on flagged/sampled rows (for semantic
   contradictions and filtering agency boilerplate from citizen PII).
"""

import time
from typing import Optional

import pandas as pd
from google import genai
from pydantic import BaseModel, Field

from project_b.detectors import (
    CleanBaselineStats,
    DetectionResult,
    detect_with_llm,
    detect_with_rules,
    detect_with_stats,
)

RULE_OWNED_TYPES: tuple[str, ...] = (
    "a_renamed_or_dropped_column",
    "b_column_type_change",
    "c_date_format_switch",
    "d_lat_lon_swapped",
    "e_exact_duplicates",
    "h_closed_before_created",
    "i_zip_inconsistent_borough",
)

STAT_OWNED_TYPES: tuple[str, ...] = (
    "f_near_duplicates",
    "g_null_spike_agency",
)


class HybridPipelineReport(BaseModel):
    """End-to-end summary of one hybrid pipeline run over a batch."""

    total_rows: int
    total_latency_ms: float
    llm_rows_reviewed: int
    input_tokens: int
    output_tokens: int
    estimated_cost_per_million_rows: float
    results_by_problem: dict[str, DetectionResult] = Field(default_factory=dict)


def run_hybrid_pipeline(
    df: pd.DataFrame,
    baseline: CleanBaselineStats,
    run_llm: bool = True,
    client: Optional[genai.Client] = None,
) -> HybridPipelineReport:
    """Execute the 3-tier hybrid data-quality pipeline on a batch."""
    t0 = time.perf_counter()
    results: dict[str, DetectionResult] = {}
    total_in_tok = 0
    total_out_tok = 0
    llm_rows = 0

    # Tier 1: Declarative Rules on every row ($0)
    for ptype in RULE_OWNED_TYPES:
        results[ptype] = detect_with_rules(df, ptype)

    # Tier 2: Statistical per-batch detectors ($0)
    for ptype in STAT_OWNED_TYPES:
        results[ptype] = detect_with_stats(df, baseline, ptype)

    # Tier 3: Hybrid Pre-Filter -> Targeted LLM Review (only on flagged/sampled rows)
    # 3j: Stats flags unseen (complaint_type, descriptor) pairs -> LLM verifies true mismatch
    stat_j = detect_with_stats(df, baseline, "j_complaint_inconsistent_descriptor")
    if run_llm and stat_j.flagged_indices:
        llm_j = detect_with_llm(
            df,
            "j_complaint_inconsistent_descriptor",
            sample_indices=stat_j.flagged_indices[:15],
            client=client,
        )
        llm_rows += min(15, len(stat_j.flagged_indices))
        total_in_tok += llm_j.input_tokens
        total_out_tok += llm_j.output_tokens
        results["j_complaint_inconsistent_descriptor"] = llm_j
    else:
        results["j_complaint_inconsistent_descriptor"] = stat_j

    # 3k: Rules flags Open+closed keyword -> LLM confirms semantic contradiction (or samples 10 rows)
    rule_k = detect_with_rules(df, "k_resolution_contradicts_status")
    if run_llm:
        cand_k = rule_k.flagged_indices[:15] if rule_k.flagged_indices else list(range(min(10, len(df))))
        llm_k = detect_with_llm(
            df,
            "k_resolution_contradicts_status",
            sample_indices=cand_k,
            client=client,
        )
        llm_rows += len(cand_k)
        total_in_tok += llm_k.input_tokens
        total_out_tok += llm_k.output_tokens
        # Combine deterministic hits + LLM confirmation
        combined_k = sorted(set(rule_k.flagged_indices) | set(llm_k.flagged_indices))
        results["k_resolution_contradicts_status"] = DetectionResult(
            problem_type="k_resolution_contradicts_status",
            detector_family="llm",
            detected_batch=bool(combined_k) or llm_k.detected_batch,
            flagged_indices=combined_k,
            latency_ms=round(rule_k.latency_ms + llm_k.latency_ms, 2),
            input_tokens=llm_k.input_tokens,
            output_tokens=llm_k.output_tokens,
            explanation=llm_k.explanation,
        )
    else:
        results["k_resolution_contradicts_status"] = rule_k

    # 3l: Regex PII pre-filter -> LLM filters out agency boilerplate vs citizen PII
    rule_l = detect_with_rules(df, "l_pii_in_free_text")
    if run_llm and rule_l.flagged_indices:
        llm_l = detect_with_llm(
            df,
            "l_pii_in_free_text",
            sample_indices=rule_l.flagged_indices[:15],
            client=client,
        )
        llm_rows += min(15, len(rule_l.flagged_indices))
        total_in_tok += llm_l.input_tokens
        total_out_tok += llm_l.output_tokens
        results["l_pii_in_free_text"] = llm_l
    else:
        results["l_pii_in_free_text"] = rule_l

    total_ms = (time.perf_counter() - t0) * 1000.0
    n_rows = max(1, len(df))
    batch_cost = (total_in_tok / 1_000_000.0) * 0.075 + (total_out_tok / 1_000_000.0) * 0.30
    cost_per_m = round((batch_cost / n_rows) * 1_000_000.0, 2)

    return HybridPipelineReport(
        total_rows=len(df),
        total_latency_ms=round(total_ms, 2),
        llm_rows_reviewed=llm_rows,
        input_tokens=total_in_tok,
        output_tokens=total_out_tok,
        estimated_cost_per_million_rows=cost_per_m,
        results_by_problem=results,
    )
