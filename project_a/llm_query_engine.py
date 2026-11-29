"""Way B: Full LLM Query-Time Tax Calculation Engine.

Sends the statutory Indian Income-Tax rules (FY 2024-25) and the taxpayer's
`TaxInput` profile to Gemini on every request, asking the LLM to compute
both Old and New Regime taxes directly and return structured JSON.
"""

import os
import time
from typing import Literal, Optional

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from project_a.models import TaxBreakdown, TaxInput, TaxResult

load_dotenv()

MODEL_ID: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

STATUTORY_RULES_FY_2024_25: str = """
OFFICIAL INDIAN INCOME TAX RULES — FY 2024-25 (AY 2025-26) — FINANCE ACT 2024
Scope: Resident Salaried Individual.

1. Standard Deduction u/s 16(ia):
   - Old Regime: min(gross_salary, 50000)
   - New Regime (u/s 115BAC): min(gross_salary, 75000)

2. HRA Exemption u/s 10(13A) (Old Regime ONLY; 0 in New Regime):
   - If hra_received <= 0 or rent_paid <= 0 or basic_salary <= 0: 0
   - Else min(hra_received, max(0, rent_paid - 0.10 * basic_salary), k * basic_salary)
     where k = 0.50 if is_metro else 0.40, rounded to nearest rupee.

3. Chapter VI-A & Sec 24(b) Deductions (Old Regime ONLY; 0 in New Regime):
   - Section 80C: min(sec_80c, 150000)
   - Section 80CCD(1B): min(sec_80ccd_1b, 50000)
   - Section 80D: Self cap 25000 (50000 if age >= 60); Parents cap 25000 (50000 if parents_senior_citizen is True). Combined max 100000.
   - Section 24(b) home loan interest: min(sec_24b_interest, 200000)

4. Slabs (Old Regime):
   - Age < 60: 0-2.5L: 0%, 2.5L-5L: 5%, 5L-10L: 20%, >10L: 30%
   - Age 60-79: 0-3L: 0%, 3L-5L: 5%, 5L-10L: 20%, >10L: 30%
   - Age >= 80: 0-5L: 0%, 5L-10L: 20%, >10L: 30%

5. Slabs (New Regime u/s 115BAC, FY 2024-25):
   - 0-3L: 0%, 3L-7L: 5%, 7L-10L: 10%, 10L-12L: 15%, 12L-15L: 20%, >15L: 30%

6. Section 87A Rebate & Marginal Relief:
   - Old Regime: If net_taxable_income <= 500000, rebate up to 12500 (tax=0). No marginal relief.
   - New Regime: If net_taxable_income <= 700000, full rebate (tax=0). If > 700000, marginal relief caps tax_after_rebate at min(slab_tax, net_taxable_income - 700000).

7. Surcharge & Surcharge Marginal Relief (on tax_after_rebate):
   - <= 50L: 0%; >50L-1Cr: 10%; >1Cr-2Cr: 15%; >2Cr-5Cr: 25%; >5Cr: 37% (Old) / 25% (New).
   - Marginal relief at threshold T in {50L, 1Cr, 2Cr, 5Cr}:
     total (tax + surcharge) <= (tax + surcharge at T) + (net_taxable_income - T).

8. Health & Education Cess:
   - 4% on (tax_after_rebate + surcharge), rounded to nearest rupee.
   - total_tax = round(tax_after_rebate + surcharge + cess).
""".strip()

STATUTORY_RULES_FY_2025_26: str = """
OFFICIAL INDIAN INCOME TAX RULES — FY 2025-26 (AY 2026-27) — FINANCE ACT 2025
Scope: Resident Salaried Individual.

1. Standard Deduction u/s 16(ia):
   - Old Regime: min(gross_salary, 50000)
   - New Regime (u/s 115BAC): min(gross_salary, 75000)

2. HRA Exemption u/s 10(13A) & Chapter VI-A / Sec 24(b):
   - Unchanged from FY 2024-25 (Old Regime ONLY; 0 in New Regime).

3. Slabs (Old Regime):
   - Unchanged from FY 2024-25.

4. REVISED Slabs (New Regime u/s 115BAC, FY 2025-26 — Finance Act 2025):
   - 0-4L: 0%, 4L-8L: 5%, 8L-12L: 10%, 12L-16L: 15%, 16L-20L: 20%, 20L-24L: 25%, >24L: 30%

5. REVISED Section 87A Rebate & Marginal Relief (FY 2025-26):
   - Old Regime: Unchanged (<= 500000 -> rebate up to 12500).
   - New Regime: If net_taxable_income <= 1200000, full rebate up to 60000 (tax = 0).
     If net_taxable_income > 1200000, marginal relief caps tax_after_rebate at min(slab_tax, net_taxable_income - 1200000).

6. Surcharge & Surcharge Marginal Relief + 4% Cess:
   - Same surcharge thresholds/rates (with New Regime >5Cr capped at 25%) and 4% cess.
""".strip()


class _TraceItem(BaseModel):
    """Flat trace entry compatible with Gemini structured JSON schema."""

    regime: Literal["old_regime", "new_regime"]
    clause_key: str
    amount: float


class _LLMQueryOutput(BaseModel):
    """Structured output schema for Way B (avoids open dict schemas)."""

    financial_year: str
    old_regime: TaxBreakdown
    new_regime: TaxBreakdown
    recommended_regime: Literal["Old", "New", "Equal"]
    tax_savings: float
    trace_items: list[_TraceItem] = Field(default_factory=list)


def _get_genai_client() -> genai.Client:
    """Create a configured Gemini client from environment variables."""
    api_key: Optional[str] = os.getenv("GEMINI_API_KEY")
    if not api_key or api_key == "your_gemini_api_key_here":
        raise RuntimeError("GEMINI_API_KEY is missing or unset in .env.")
    return genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=30_000))


def _to_tax_result(raw: _LLMQueryOutput) -> TaxResult:
    """Convert flat LLM structured output into standard `TaxResult`."""
    trace: dict[str, dict[str, float | str]] = {"old_regime": {}, "new_regime": {}}
    for item in raw.trace_items:
        trace[item.regime][item.clause_key] = item.amount
    return TaxResult(
        financial_year=raw.financial_year,
        old_regime=raw.old_regime,
        new_regime=raw.new_regime,
        recommended_regime=raw.recommended_regime,
        tax_savings=raw.tax_savings,
        trace=trace,
    )


def calculate_tax_llm_query_with_metrics(
    input_data: TaxInput,
    rules_text: Optional[str] = None,
    client: Optional[genai.Client] = None,
) -> tuple[TaxResult, int, int, float]:
    """Compute tax via LLM at query time and return (TaxResult, in_tok, out_tok, latency_ms)."""
    active_rules = rules_text or (
        STATUTORY_RULES_FY_2025_26
        if input_data.financial_year == "2025-26"
        else STATUTORY_RULES_FY_2024_25
    )
    active_client = client or _get_genai_client()
    prompt = (
        "Compute the exact Indian Income Tax under both Old and New Regimes for this profile.\n"
        "Include statutory clause trace items (e.g., sec_16_ia_std_deduction, sec_10_13a_hra_exemption, "
        "sec_80c, sec_87a_rebate, health_education_cess_4pct, total_tax).\n\n"
        f"TaxInput JSON:\n{input_data.model_dump_json(indent=2)}"
    )

    start = time.perf_counter()
    last_err: Optional[Exception] = None
    response = None
    for attempt in range(4):
        try:
            response = active_client.models.generate_content(
                model=MODEL_ID,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=active_rules,
                    response_mime_type="application/json",
                    response_schema=_LLMQueryOutput,
                    temperature=0.0,
                ),
            )
            break
        except Exception as exc:
            last_err = exc
            msg = str(exc)
            is_transient = any(
                k in msg for k in ("503", "429", "500", "disconnected", "Timeout", "RemoteProtocolError")
            )
            if is_transient and attempt < 3:
                time.sleep(2.0 * (attempt + 1))
                continue
            raise
    if response is None and last_err is not None:
        raise last_err
    latency_ms = (time.perf_counter() - start) * 1000.0

    usage = getattr(response, "usage_metadata", None)
    input_tokens = int(getattr(usage, "prompt_token_count", 0) or 0)
    output_tokens = int(getattr(usage, "candidates_token_count", 0) or 0)

    raw_parsed = response.parsed
    if isinstance(raw_parsed, _LLMQueryOutput):
        structured = raw_parsed
    else:
        structured = _LLMQueryOutput.model_validate_json(response.text)

    return _to_tax_result(structured), input_tokens, output_tokens, latency_ms


def calculate_tax_llm_query(
    input_data: TaxInput,
    rules_text: Optional[str] = None,
    client: Optional[genai.Client] = None,
) -> TaxResult:
    """Compute tax via LLM at query time (Way B)."""
    result, _, _, _ = calculate_tax_llm_query_with_metrics(
        input_data,
        rules_text=rules_text,
        client=client,
    )
    return result
