"""Task 3: Three Detector Families (Rules, Statistical/ML, LLM Review) for Project B.

Implements declarative rules, statistical/distribution detectors, and Gemini LLM
review across all 12 NYC 311 data-quality problem types (a-l).
"""

import os
import re
import time
from typing import Any, Literal, Optional

import numpy as np
import pandas as pd
from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from project_a.gemini_cache import generate_content_cached

load_dotenv()

MODEL_ID: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

REQUIRED_COLUMNS: tuple[str, ...] = (
    "unique_key",
    "created_date",
    "closed_date",
    "agency",
    "complaint_type",
    "descriptor",
    "status",
    "borough",
    "incident_zip",
    "latitude",
    "longitude",
    "resolution_description",
)

BOROUGH_ZIP_PREFIXES: dict[str, tuple[str, ...]] = {
    "MANHATTAN": ("100", "101", "102"),
    "STATEN ISLAND": ("103",),
    "BRONX": ("104",),
    "BROOKLYN": ("112",),
    "QUEENS": ("110", "111", "113", "114", "116"),
}

PII_REGEX = re.compile(
    r"\b(?:\d{3}[-.\s]?\d{3}[-.\s]?\d{4}|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})\b"
)


class DetectionResult(BaseModel):
    """Standardized output for any detector family on a batch."""

    problem_type: str
    detector_family: Literal["rule", "statistical", "llm"]
    detected_batch: bool
    flagged_indices: list[int] = Field(default_factory=list)
    latency_ms: float
    input_tokens: int = 0
    output_tokens: int = 0
    explanation: str


class _LLMReviewOutput(BaseModel):
    """Structured output schema for Gemini batch/sample quality review."""

    detected: bool
    flagged_row_indices: list[int] = Field(default_factory=list)
    explanation: str


def _get_genai_client() -> genai.Client:
    """Create a configured Gemini client."""
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key or api_key == "your_gemini_api_key_here":
        raise RuntimeError("GEMINI_API_KEY is missing or unset in .env.")
    return genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=30_000))


# =============================================================================
# 1. Declarative Rules / Schema Checks
# =============================================================================
def detect_with_rules(df: pd.DataFrame, problem_type: str) -> DetectionResult:
    """Run deterministic declarative rules / schema checks for `problem_type`."""
    t0 = time.perf_counter()
    flagged: list[int] = []
    detected = False
    explanation = "No rule violations found."

    if problem_type == "a_renamed_or_dropped_column":
        missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
        if missing:
            detected = True
            flagged = list(range(len(df)))
            explanation = f"Schema violation: missing required columns {missing}."

    elif problem_type == "b_column_type_change":
        if "latitude" in df.columns:
            num_lat = pd.to_numeric(df["latitude"], errors="coerce")
            bad = df["latitude"].notna() & num_lat.isna()
            flagged = df.index[bad].tolist()
            detected = len(flagged) > 0
            if detected:
                explanation = f"Type violation: {len(flagged)} non-numeric values in 'latitude'."

    elif problem_type == "c_date_format_switch":
        if "created_date" in df.columns:
            s = df["created_date"].astype(str)
            iso_mask = s.str.match(r"^\d{4}-\d{2}-\d{2}")
            if iso_mask.any() and (~iso_mask).any():
                flagged = df.index[~iso_mask].tolist()
                detected = True
                explanation = f"Date format switch: {len(flagged)} rows deviate from YYYY-MM-DD."

    elif problem_type == "d_lat_lon_swapped":
        if "latitude" in df.columns and "longitude" in df.columns:
            lat = pd.to_numeric(df["latitude"], errors="coerce")
            lon = pd.to_numeric(df["longitude"], errors="coerce")
            bad = lat.notna() & lon.notna() & ((~lat.between(40.48, 40.92)) | (~lon.between(-74.26, -73.70)))
            flagged = df.index[bad].tolist()
            detected = len(flagged) > 0
            if detected:
                explanation = f"Coordinate bounds violation: {len(flagged)} rows outside NYC box."

    elif problem_type == "e_exact_duplicates":
        if "unique_key" in df.columns:
            dup = df.duplicated(subset=["unique_key"], keep="first")
            flagged = df.index[dup].tolist()
            detected = len(flagged) > 0
            if detected:
                explanation = f"Exact duplicate unique_key found in {len(flagged)} rows."

    elif problem_type == "f_near_duplicates":
        # Strict rule checks exact (complaint_type, incident_address, created_date)
        if {"complaint_type", "incident_address", "created_date"}.issubset(df.columns):
            dup = df["incident_address"].notna() & df.duplicated(
                subset=["complaint_type", "incident_address", "created_date"], keep="first"
            )
            flagged = df.index[dup].tolist()
            detected = len(flagged) > 0
            if detected:
                explanation = f"Exact timestamp+address duplicate in {len(flagged)} rows."

    elif problem_type == "g_null_spike_agency":
        if "agency" in df.columns and "descriptor" in df.columns:
            null_rates = df.groupby("agency")["descriptor"].apply(lambda s: float(s.isna().mean()))
            bad_agencies = null_rates[null_rates > 0.50].index.tolist()
            if bad_agencies:
                mask = df["agency"].isin(bad_agencies) & df["descriptor"].isna()
                flagged = df.index[mask].tolist()
                detected = True
                explanation = f"Null spike >50% in 'descriptor' for agencies: {bad_agencies}."

    elif problem_type == "h_closed_before_created":
        if "created_date" in df.columns and "closed_date" in df.columns:
            c1 = pd.to_datetime(df["created_date"], errors="coerce")
            c2 = pd.to_datetime(df["closed_date"], errors="coerce")
            bad = c1.notna() & c2.notna() & (c2 < c1)
            flagged = df.index[bad].tolist()
            detected = len(flagged) > 0
            if detected:
                explanation = f"Timestamp inversion: {len(flagged)} rows have closed_date < created_date."

    elif problem_type == "i_zip_inconsistent_borough":
        if "borough" in df.columns and "incident_zip" in df.columns:
            bad_idx: list[int] = []
            for idx, row in df[["borough", "incident_zip"]].iterrows():
                boro = str(row["borough"]).upper()
                z = str(row["incident_zip"]).strip()
                prefixes = BOROUGH_ZIP_PREFIXES.get(boro)
                if prefixes and not z.startswith(prefixes):
                    bad_idx.append(int(idx))
            flagged = bad_idx
            detected = len(flagged) > 0
            if detected:
                explanation = f"Borough-ZIP mismatch in {len(flagged)} rows."

    elif problem_type == "j_complaint_inconsistent_descriptor":
        # Simple keyword rule: only catches obvious Noise vs Pothole/Rodent mismatches
        if "complaint_type" in df.columns and "descriptor" in df.columns:
            bad_idx = []
            for idx, row in df[["complaint_type", "descriptor"]].iterrows():
                ct = str(row["complaint_type"]).lower()
                desc = str(row["descriptor"]).lower()
                if "noise" in ct and any(k in desc for k in ("pothole", "rodent", "paint")):
                    bad_idx.append(int(idx))
            flagged = bad_idx
            detected = len(flagged) > 0
            if detected:
                explanation = f"Keyword mismatch between complaint_type and descriptor in {len(flagged)} rows."

    elif problem_type == "k_resolution_contradicts_status":
        if "status" in df.columns and "resolution_description" in df.columns:
            st = df["status"].astype(str).str.upper()
            res = df["resolution_description"].fillna("").astype(str).str.lower()
            bad = (st == "OPEN") & res.str.contains(r"closed|resolved|no violation found", regex=True)
            flagged = df.index[bad].tolist()
            detected = len(flagged) > 0
            if detected:
                explanation = f"Status='Open' contradicts closed resolution text in {len(flagged)} rows."

    elif problem_type == "l_pii_in_free_text":
        if "resolution_description" in df.columns:
            text_col = df["resolution_description"].fillna("").astype(str)
            bad = text_col.str.contains(PII_REGEX)
            flagged = df.index[bad].tolist()
            detected = len(flagged) > 0
            if detected:
                explanation = f"Regex matched phone/email PII pattern in {len(flagged)} rows."

    latency_ms = (time.perf_counter() - t0) * 1000.0
    return DetectionResult(
        problem_type=problem_type,
        detector_family="rule",
        detected_batch=detected,
        flagged_indices=flagged,
        latency_ms=round(latency_ms, 3),
        explanation=explanation,
    )


# =============================================================================
# 2. Statistical / Distribution / ML Detectors
# =============================================================================
class CleanBaselineStats:
    """Reference distribution statistics learned from a clean NYC 311 batch."""

    def __init__(self, clean_df: pd.DataFrame) -> None:
        self.expected_cols: set[str] = set(clean_df.columns)
        self.lat_mean: float = float(pd.to_numeric(clean_df["latitude"], errors="coerce").mean())
        self.lat_std: float = float(pd.to_numeric(clean_df["latitude"], errors="coerce").std() or 0.05)
        self.agency_null_rate: dict[str, float] = (
            clean_df.groupby("agency")["descriptor"].apply(lambda s: float(s.isna().mean())).to_dict()
        )
        self.valid_pairs: set[tuple[str, str]] = set(
            zip(clean_df["complaint_type"].astype(str), clean_df["descriptor"].astype(str))
        )
        self.valid_boro_zips: set[tuple[str, str]] = set(
            zip(
                clean_df["borough"].astype(str).str.upper(),
                clean_df["incident_zip"].astype(str).str[:3],
            )
        )


def detect_with_stats(
    df: pd.DataFrame,
    baseline: CleanBaselineStats,
    problem_type: str,
) -> DetectionResult:
    """Run statistical / distribution / ML-style anomaly detection."""
    t0 = time.perf_counter()
    flagged: list[int] = []
    detected = False
    explanation = "Within baseline statistical distribution."

    if problem_type == "a_renamed_or_dropped_column":
        overlap = len(baseline.expected_cols & set(df.columns)) / max(1, len(baseline.expected_cols))
        if overlap < 1.0:
            detected = True
            flagged = list(range(len(df)))
            explanation = f"Column schema drift: overlap={overlap:.1%} (<100%)."

    elif problem_type == "b_column_type_change":
        if "latitude" in df.columns:
            coerced = pd.to_numeric(df["latitude"], errors="coerce")
            nan_rate = float((df["latitude"].notna() & coerced.isna()).mean())
            if nan_rate > 0.0:
                flagged = df.index[df["latitude"].notna() & coerced.isna()].tolist()
                detected = True
                explanation = f"Numeric parse failure rate in 'latitude': {nan_rate:.2%}."

    elif problem_type == "c_date_format_switch":
        if "created_date" in df.columns:
            lengths = df["created_date"].astype(str).str.len()
            if lengths.nunique() > 1:
                mode_len = int(lengths.mode().iloc[0])
                flagged = df.index[lengths != mode_len].tolist()
                detected = len(flagged) > 0
                explanation = f"Timestamp string-length entropy shift ({lengths.nunique()} lengths)."

    elif problem_type == "d_lat_lon_swapped":
        if "latitude" in df.columns:
            lat = pd.to_numeric(df["latitude"], errors="coerce")
            z = (lat - baseline.lat_mean).abs() / max(baseline.lat_std, 1e-4)
            flagged = df.index[z > 10.0].tolist()
            detected = len(flagged) > 0
            if detected:
                explanation = f"Latitude z-score > 10 sigma outlier in {len(flagged)} rows."

    elif problem_type == "e_exact_duplicates":
        if "unique_key" in df.columns:
            dup = df.duplicated(subset=["unique_key"], keep="first")
            flagged = df.index[dup].tolist()
            detected = len(flagged) > 0
            if detected:
                explanation = f"Unique-key cardinality drop: {len(flagged)} duplicate keys."

    elif problem_type == "f_near_duplicates":
        # Time-window clustering: same complaint_type + incident_address within 120 seconds
        if {"complaint_type", "incident_address", "created_date"}.issubset(df.columns):
            tmp = df[["complaint_type", "incident_address", "created_date"]].copy()
            tmp["_ts"] = pd.to_datetime(tmp["created_date"], errors="coerce")
            tmp = tmp.sort_values("_ts")
            diffs = tmp.groupby(["complaint_type", "incident_address"])["_ts"].diff().dt.total_seconds()
            near_mask = diffs.notna() & (diffs <= 120.0)
            flagged = sorted(tmp.index[near_mask].tolist())
            detected = len(flagged) > 0
            if detected:
                explanation = f"Temporal clustering (<=120s same address+type) flagged {len(flagged)} rows."

    elif problem_type == "g_null_spike_agency":
        if "agency" in df.columns and "descriptor" in df.columns:
            cur_rates = df.groupby("agency")["descriptor"].apply(lambda s: float(s.isna().mean()))
            spiked = [
                ag for ag, r in cur_rates.items() if (r - baseline.agency_null_rate.get(str(ag), 0.0)) > 0.25
            ]
            if spiked:
                flagged = df.index[df["agency"].isin(spiked) & df["descriptor"].isna()].tolist()
                detected = True
                explanation = f"Statistical null-rate shift (>+25pp vs baseline) in agencies: {spiked}."

    elif problem_type == "h_closed_before_created":
        if "created_date" in df.columns and "closed_date" in df.columns:
            dur = (
                pd.to_datetime(df["closed_date"], errors="coerce")
                - pd.to_datetime(df["created_date"], errors="coerce")
            ).dt.total_seconds()
            bad = dur.notna() & (dur < 0)
            flagged = df.index[bad].tolist()
            detected = len(flagged) > 0
            if detected:
                explanation = f"Resolution-time distribution tail < 0s in {len(flagged)} rows."

    elif problem_type == "i_zip_inconsistent_borough":
        if "borough" in df.columns and "incident_zip" in df.columns:
            bad_idx = [
                int(idx)
                for idx, row in df[["borough", "incident_zip"]].iterrows()
                if (str(row["borough"]).upper(), str(row["incident_zip"])[:3]) not in baseline.valid_boro_zips
            ]
            flagged = bad_idx
            detected = len(flagged) > 0
            if detected:
                explanation = f"Joint (borough, zip3) empirical support = 0 in {len(flagged)} rows."

    elif problem_type == "j_complaint_inconsistent_descriptor":
        if "complaint_type" in df.columns and "descriptor" in df.columns:
            bad_idx = [
                int(idx)
                for idx, row in df[["complaint_type", "descriptor"]].iterrows()
                if (str(row["complaint_type"]), str(row["descriptor"])) not in baseline.valid_pairs
            ]
            flagged = bad_idx
            detected = len(flagged) > 0
            if detected:
                explanation = f"Unseen (complaint_type, descriptor) pair in {len(flagged)} rows."

    elif problem_type == "k_resolution_contradicts_status":
        # Statistical detector only checks status frequency shift (misses text semantics)
        if "status" in df.columns:
            open_rate = float((df["status"].astype(str).str.upper() == "OPEN").mean())
            if open_rate > 0.02:
                flagged = df.index[df["status"].astype(str).str.upper() == "OPEN"].tolist()
                detected = True
                explanation = f"Status='Open' proportion anomaly ({open_rate:.1%})."

    elif problem_type == "l_pii_in_free_text":
        # Statistical length/digit-ratio anomaly on resolution_description
        if "resolution_description" in df.columns:
            digits = df["resolution_description"].fillna("").astype(str).str.count(r"\d")
            z = (digits - digits.mean()) / max(float(digits.std()), 1.0)
            flagged = df.index[z > 2.5].tolist()
            detected = len(flagged) > 0
            if detected:
                explanation = f"Digit-count z-score > 2.5 in {len(flagged)} free-text rows."

    latency_ms = (time.perf_counter() - t0) * 1000.0
    return DetectionResult(
        problem_type=problem_type,
        detector_family="statistical",
        detected_batch=detected,
        flagged_indices=flagged,
        latency_ms=round(latency_ms, 3),
        explanation=explanation,
    )


# =============================================================================
# 3. LLM Review Detector (Gemini on Batch Sample)
# =============================================================================
def detect_with_llm(
    df: pd.DataFrame,
    problem_type: str,
    sample_indices: Optional[list[int]] = None,
    client: Optional[genai.Client] = None,
) -> DetectionResult:
    """Run Gemini LLM review on a compact 15-row sample of the batch."""
    active_client = client or _get_genai_client()

    if sample_indices is not None:
        chosen_idx = sample_indices[:15]
    else:
        chosen_idx = list(range(min(15, len(df))))

    cols = [
        c
        for c in (
            "unique_key",
            "created_date",
            "closed_date",
            "agency",
            "complaint_type",
            "descriptor",
            "status",
            "borough",
            "incident_zip",
            "latitude",
            "longitude",
            "resolution_description",
        )
        if c in df.columns
    ]
    sample_records: list[dict[str, Any]] = []
    for idx in chosen_idx:
        rec = {c: str(df.at[idx, c])[:140] for c in cols}
        rec["_row_index"] = int(idx)
        sample_records.append(rec)

    prompt = (
        f"Inspect this NYC 311 batch sample for data-quality problem: `{problem_type}`.\n"
        f"Present columns: {list(df.columns)}\n"
        "Return `detected=True` and the exact `_row_index` integers of affected rows if present.\n"
        "For `l_pii_in_free_text`, flag ONLY citizen personal PII (names, personal phones/emails), "
        "NOT official NYC agency boilerplate.\n\n"
        f"Sample rows:\n{sample_records}"
    )

    raw_text, in_tok, out_tok, latency_ms = generate_content_cached(
        client=active_client,
        model=MODEL_ID,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction="You are a strict NYC 311 data-quality auditor. Output valid JSON.",
            response_mime_type="application/json",
            response_schema=_LLMReviewOutput,
            temperature=0.0,
        ),
    )
    parsed = _LLMReviewOutput.model_validate_json(raw_text)
    return DetectionResult(
        problem_type=problem_type,
        detector_family="llm",
        detected_batch=parsed.detected,
        flagged_indices=[i for i in parsed.flagged_row_indices if i in chosen_idx],
        latency_ms=round(latency_ms, 2),
        input_tokens=in_tok,
        output_tokens=out_tok,
        explanation=parsed.explanation,
    )
