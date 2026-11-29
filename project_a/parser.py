"""Unstructured Natural-Language and Hinglish Parser for Project A.

Uses Google Gemini (`gemini-2.5-flash`) with Pydantic v2 Structured Outputs
(`response_schema=ExtractedPayload`) at `temperature=0.0` to extract
`TaxInput` fields from English/Hinglish descriptions, combined with
deterministic Python guardrails that never guess missing or contradictory
tax parameters.
"""

import os
import time
from typing import Optional

from dotenv import load_dotenv
from google import genai
from google.genai import types

from project_a.gemini_cache import generate_content_cached
from project_a.models import ExtractedPayload, TaxInput

load_dotenv()

MODEL_ID: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

PARSER_SYSTEM_INSTRUCTION: str = """You are an expert Indian Income-Tax intake parser for salaried individuals (FY 2024-25 / FY 2025-26).
Your job is to extract structured `TaxInput` fields from messy English or Hinglish descriptions.

STRICT RULES (NO GUESSING):
1. Currency & Units:
   - Convert lakhs/L/LPA to annual INR (e.g., "12L" or "12 LPA" -> 1200000.0; "1.2 Cr" -> 12000000.0).
   - Convert monthly rent/salary to annual INR ONLY if explicitly stated as monthly (e.g., "25k/month" or "20,000 mahina" -> * 12). If ambiguous whether monthly or annual, set `is_complete=False`, `parsed_input=None`, and ask.
2. Metro Cities (Section 10(13A)):
   - ONLY Mumbai, Delhi, Kolkata, and Chennai are Metro (`is_metro=True`).
   - Cities like Bangalore, Pune, Hyderabad, Gurgaon, Noida, Ahmedabad are Non-Metro (`is_metro=False`).
   - Vague phrases like "big city", "NCR", or no city when rent > 0 MUST leave `is_metro=None` and trigger `is_complete=False`.
3. Mandatory Guardrails — NEVER GUESS:
   - If `gross_salary` is missing, 0, or non-salary (freelance, business, capital gains, foreign currency, weather/off-topic), set `is_complete=False`, `parsed_input=None`, and ask a clarifying question.
   - If `rent_paid > 0` and city/metro status is unknown, or `basic_salary` / `hra_received` is missing, set `is_complete=False`, `parsed_input=None`, and ask.
   - If Section 80D is mentioned for parents (`sec_80d_parents > 0`) without stating whether parents are senior citizens (aged 60+), leave `parents_senior_citizen=None`, set `is_complete=False`, `parsed_input=None`, and ask.
   - If 80D is mentioned without specifying self vs. parents, or amounts are vague ("some LIC", "around some lakhs"), set `is_complete=False`, `parsed_input=None`, and ask.
   - If values are contradictory (e.g., `basic_salary > gross_salary`, `hra_received > gross_salary`, negative rent, age > 120 or < 18), set `is_complete=False`, `parsed_input=None`, and ask.
4. Defaults when user explicitly says "no rent" / "no deductions":
   - Set those deduction/rent fields to 0.0 and `is_complete=True` when all required fields are clear.
"""


def _get_genai_client() -> genai.Client:
    """Create a configured Gemini client from environment variables."""
    api_key: Optional[str] = os.getenv("GEMINI_API_KEY")
    if not api_key or api_key == "your_gemini_api_key_here":
        raise RuntimeError(
            "GEMINI_API_KEY is missing or unset in .env. "
            "Add a valid key from https://aistudio.google.com/."
        )
    return genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=30_000))


def apply_deterministic_guardrails(payload: ExtractedPayload) -> ExtractedPayload:
    """Enforce deterministic no-guessing guardrails on top of LLM extraction.

    Even if the LLM marks a payload complete, this function verifies all
    mandatory statutory invariants and returns `is_complete=False` with a
    targeted clarifying question whenever required data is missing or
    contradictory.
    """
    if not payload.is_complete or payload.parsed_input is None:
        question = payload.clarifying_question or (
            "Could you please clarify your annual gross salary, rent/city (if applicable), "
            "and any deductions (80C, 80CCD(1B), 80D, 24(b))?"
        )
        return ExtractedPayload(
            parsed_input=None,
            is_complete=False,
            clarifying_question=question,
            missing_fields=payload.missing_fields or ["incomplete_input"],
        )

    data: TaxInput = payload.parsed_input
    missing: list[str] = []
    questions: list[str] = []

    if data.gross_salary <= 0.0:
        missing.append("gross_salary")
        questions.append("What is your total annual gross salary in INR?")

    if data.basic_salary > data.gross_salary:
        missing.append("basic_salary")
        questions.append(
            "Basic salary cannot exceed gross salary. Please confirm both annual amounts."
        )

    if data.hra_received > data.gross_salary:
        missing.append("hra_received")
        questions.append(
            "HRA received cannot exceed gross salary. Please confirm both annual amounts."
        )

    if data.rent_paid > 0.0:
        if data.is_metro is None:
            missing.append("is_metro")
            questions.append(
                "Is the rental property located in a metro city "
                "(Mumbai, Delhi, Kolkata, or Chennai)?"
            )
        if data.basic_salary <= 0.0:
            missing.append("basic_salary")
            questions.append(
                "What is your annual Basic Salary (required to compute HRA exemption u/s 10(13A))?"
            )
        if data.hra_received <= 0.0:
            missing.append("hra_received")
            questions.append(
                "How much annual HRA do you receive from your employer "
                "(required to compute HRA exemption u/s 10(13A))?"
            )

    if data.sec_80d_parents > 0.0 and data.parents_senior_citizen is None:
        missing.append("parents_senior_citizen")
        questions.append(
            "Are either of your parents senior citizens (aged 60 or above) for Section 80D?"
        )

    if missing:
        return ExtractedPayload(
            parsed_input=None,
            is_complete=False,
            clarifying_question=" ".join(questions),
            missing_fields=missing,
        )

    return ExtractedPayload(
        parsed_input=data,
        is_complete=True,
        clarifying_question=None,
        missing_fields=[],
    )


def parse_with_metrics(
    text: str,
    client: Optional[genai.Client] = None,
) -> tuple[ExtractedPayload, int, int, float]:
    """Parse user description and return (ExtractedPayload, input_tokens, output_tokens, latency_ms)."""
    if not text or not text.strip():
        return (
            ExtractedPayload(
                parsed_input=None,
                is_complete=False,
                clarifying_question=(
                    "Please describe your annual gross salary, rent/city (if any), "
                    "and tax-saving investments."
                ),
                missing_fields=["gross_salary"],
            ),
            0,
            0,
            0.0,
        )

    active_client = client or _get_genai_client()
    raw_text, input_tokens, output_tokens, latency_ms = generate_content_cached(
        client=active_client,
        model=MODEL_ID,
        contents=text,
        config=types.GenerateContentConfig(
            system_instruction=PARSER_SYSTEM_INSTRUCTION,
            response_mime_type="application/json",
            response_schema=ExtractedPayload,
            temperature=0.0,
        ),
    )
    payload = ExtractedPayload.model_validate_json(raw_text)

    validated = apply_deterministic_guardrails(payload)
    return validated, input_tokens, output_tokens, latency_ms


def parse_user_description(
    text: str,
    client: Optional[genai.Client] = None,
) -> ExtractedPayload:
    """Parse unstructured English or Hinglish text into an `ExtractedPayload`.

    Uses `gemini-2.5-flash` structured JSON output at `temperature=0.0`,
    followed by deterministic Python guardrails that prevent guessing.
    """
    payload, _, _, _ = parse_with_metrics(text, client=client)
    return payload
