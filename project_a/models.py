"""Pydantic v2 data models for Project A: Indian Income-Tax Engine.

Defines strict, validated schemas for tax inputs, step-by-step regime
breakdowns, full comparison results with statutory traces, and parser
extraction payloads.
"""

from typing import Literal, Optional

from pydantic import BaseModel, Field


class TaxInput(BaseModel):
    """Structured taxpayer profile for salaried income-tax calculation.

    Attributes:
        age: Taxpayer age in completed years (determines senior/super-senior
            slabs under Old Regime and Section 80D self cap).
        employment_type: Employment category; Project A scope is salaried.
        gross_salary: Total annual gross salary in INR.
        basic_salary: Annual basic salary in INR (used for Section 10(13A) HRA).
        hra_received: Actual annual House Rent Allowance received in INR.
        rent_paid: Actual annual rent paid in INR.
        is_metro: True if residing in Mumbai, Delhi, Kolkata, or Chennai;
            False for non-metro; None if unspecified.
        sec_80c: Investments eligible under Section 80C (cap ₹1,50,000).
        sec_80ccd_1b: Additional NPS contribution u/s 80CCD(1B) (cap ₹50,000).
        sec_80d_self: Health insurance premium for self/family u/s 80D.
        sec_80d_parents: Health insurance premium for parents u/s 80D.
        parents_senior_citizen: True if either parent is aged 60+, False if not,
            None if unspecified.
        sec_24b_interest: Home loan interest on self-occupied property u/s 24(b).
        financial_year: Assessment/Financial year string ('2024-25' or '2025-26').
    """

    age: int = Field(default=30, ge=18, le=120)
    employment_type: str = Field(default="salaried")
    gross_salary: float = Field(ge=0.0)
    basic_salary: float = Field(default=0.0, ge=0.0)
    hra_received: float = Field(default=0.0, ge=0.0)
    rent_paid: float = Field(default=0.0, ge=0.0)
    is_metro: Optional[bool] = Field(default=None)
    sec_80c: float = Field(default=0.0, ge=0.0)
    sec_80ccd_1b: float = Field(default=0.0, ge=0.0)
    sec_80d_self: float = Field(default=0.0, ge=0.0)
    sec_80d_parents: float = Field(default=0.0, ge=0.0)
    parents_senior_citizen: Optional[bool] = Field(default=None)
    sec_24b_interest: float = Field(default=0.0, ge=0.0)
    financial_year: Literal["2024-25", "2025-26"] = Field(default="2024-25")


class TaxBreakdown(BaseModel):
    """Step-by-step tax computation breakdown for a single regime."""

    regime: Literal["Old", "New"]
    gross_salary: float
    standard_deduction: float
    hra_exemption: float
    chapter_via_deductions: float
    sec_24b_deduction: float
    net_taxable_income: float
    slab_tax: float
    rebate_87a: float
    marginal_relief_87a: float
    tax_after_rebate: float
    surcharge: float
    surcharge_marginal_relief: float
    health_education_cess: float
    total_tax: float


class TaxResult(BaseModel):
    """Complete Old vs. New regime comparison with statutory clause trace."""

    financial_year: str
    old_regime: TaxBreakdown
    new_regime: TaxBreakdown
    recommended_regime: Literal["Old", "New", "Equal"]
    tax_savings: float
    trace: dict[str, dict[str, float | str]]


class ExtractedPayload(BaseModel):
    """Output schema for the natural-language / Hinglish parser.

    Enforces the no-guessing guardrail: if required fields are missing or
    ambiguous, `is_complete` must be False, `parsed_input` must be None,
    and `clarifying_question` must ask for the missing information.
    """

    parsed_input: Optional[TaxInput] = None
    is_complete: bool
    clarifying_question: Optional[str] = None
    missing_fields: list[str] = Field(default_factory=list)
