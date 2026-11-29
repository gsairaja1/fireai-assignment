"""Deterministic Indian Income-Tax Rules Engine (Way A) for Salaried Individuals.

Implements Finance Act 2024 (FY 2024-25 / AY 2025-26) statutory rules as pure,
deterministic functions with full Income Tax Act, 1961 section traceability.
"""

from typing import Literal

from project_a.models import TaxBreakdown, TaxInput, TaxResult

# =============================================================================
# Statutory Constants — Income Tax Act, 1961 & Finance Act 2024 (FY 2024-25)
# =============================================================================

OLD_STD_DEDUCTION_MAX: float = 50_000.0
"""Section 16(ia): Standard deduction cap for Old Regime (Finance Act 2024)."""

NEW_STD_DEDUCTION_MAX: float = 75_000.0
"""Section 16(ia): Standard deduction cap for New Regime u/s 115BAC (Finance Act 2024)."""

SEC_80C_MAX: float = 150_000.0
"""Section 80C: Maximum combined deduction for PF, PPF, LIC, ELSS, etc."""

SEC_80CCD_1B_MAX: float = 50_000.0
"""Section 80CCD(1B): Additional NPS deduction over and above Section 80C."""

SEC_80D_SELF_NORMAL_MAX: float = 25_000.0
"""Section 80D: Health insurance cap for self/family below age 60."""

SEC_80D_SELF_SENIOR_MAX: float = 50_000.0
"""Section 80D: Health insurance cap for self/family aged 60+."""

SEC_80D_PARENTS_NORMAL_MAX: float = 25_000.0
"""Section 80D: Health insurance cap for parents below age 60."""

SEC_80D_PARENTS_SENIOR_MAX: float = 50_000.0
"""Section 80D: Health insurance cap for senior citizen parents aged 60+."""

SEC_80D_COMBINED_MAX: float = 100_000.0
"""Section 80D: Combined maximum health insurance deduction cap."""

SEC_24B_SELF_OCCUPIED_MAX: float = 200_000.0
"""Section 24(b): Home loan interest deduction cap for self-occupied property."""

OLD_87A_LIMIT: float = 500_000.0
"""Section 87A: Net taxable income threshold for Old Regime rebate."""

OLD_87A_MAX_REBATE: float = 12_500.0
"""Section 87A: Maximum rebate under Old Regime."""

NEW_87A_LIMIT_2024_25: float = 700_000.0
"""Section 87A: Net taxable income threshold for New Regime rebate (Finance Act 2024)."""

NEW_87A_MAX_REBATE_2024_25: float = 25_000.0
"""Section 87A: Maximum rebate under New Regime (Finance Act 2024)."""

NEW_87A_LIMIT_2025_26: float = 1_200_000.0
"""Section 87A: Net taxable income threshold for New Regime rebate (Finance Act 2025)."""

NEW_87A_MAX_REBATE_2025_26: float = 60_000.0
"""Section 87A: Maximum rebate under New Regime (Finance Act 2025)."""

CESS_RATE: float = 0.04
"""Finance Act 2024: Health & Education Cess at 4% on (Tax after Rebate + Surcharge)."""

SURCHARGE_THRESHOLDS: list[tuple[float, float]] = [
    (50_000_000.0, 0.37),
    (20_000_000.0, 0.25),
    (10_000_000.0, 0.15),
    (5_000_000.0, 0.10),
]
"""Surcharge thresholds (INR) and rates under Old Regime; New Regime caps >5Cr at 25%."""


def compute_hra_exemption(
    basic_salary: float,
    hra_received: float,
    rent_paid: float,
    is_metro: bool,
) -> float:
    """Compute HRA exemption under Section 10(13A) and Rule 2A (Old Regime only).

    Exempt amount is min(Actual HRA, Rent Paid - 10% of Basic, k * Basic),
    where k = 0.50 for Metro (Mumbai, Delhi, Kolkata, Chennai) and 0.40 otherwise,
    floored at 0.0.
    """
    if hra_received <= 0.0 or rent_paid <= 0.0 or basic_salary <= 0.0:
        return 0.0
    rent_excess: float = max(0.0, rent_paid - 0.10 * basic_salary)
    city_cap: float = (0.50 if is_metro else 0.40) * basic_salary
    return float(round(min(hra_received, rent_excess, city_cap)))


def compute_chapter_via_deductions(input_data: TaxInput) -> tuple[float, float, float, float]:
    """Compute Chapter VI-A deductions under Old Regime (80C, 80CCD(1B), 80D).

    Returns:
        Tuple of (sec_80c_ded, sec_80ccd_1b_ded, sec_80d_ded, total_chapter_via).
    """
    sec_80c_ded: float = min(input_data.sec_80c, SEC_80C_MAX)
    sec_80ccd_1b_ded: float = min(input_data.sec_80ccd_1b, SEC_80CCD_1B_MAX)

    self_cap: float = (
        SEC_80D_SELF_SENIOR_MAX if input_data.age >= 60 else SEC_80D_SELF_NORMAL_MAX
    )
    self_80d: float = min(input_data.sec_80d_self, self_cap)

    parents_cap: float = (
        SEC_80D_PARENTS_SENIOR_MAX
        if input_data.parents_senior_citizen
        else SEC_80D_PARENTS_NORMAL_MAX
    )
    parents_80d: float = min(input_data.sec_80d_parents, parents_cap)
    sec_80d_ded: float = min(self_80d + parents_80d, SEC_80D_COMBINED_MAX)

    total_chapter_via: float = sec_80c_ded + sec_80ccd_1b_ded + sec_80d_ded
    return sec_80c_ded, sec_80ccd_1b_ded, sec_80d_ded, total_chapter_via


def compute_old_regime_slab_tax(net_taxable_income: float, age: int) -> float:
    """Compute Old Regime slab tax under Finance Act 2024 based on taxpayer age.

    - Age < 60: 0-2.5L (0%), 2.5L-5L (5%), 5L-10L (20%), >10L (30%).
    - Age 60-79: 0-3L (0%), 3L-5L (5%), 5L-10L (20%), >10L (30%).
    - Age >= 80: 0-5L (0%), 5L-10L (20%), >10L (30%).
    """
    if net_taxable_income <= 0.0:
        return 0.0

    if age >= 80:
        exemption_limit: float = 500_000.0
    elif age >= 60:
        exemption_limit = 300_000.0
    else:
        exemption_limit = 250_000.0

    tax: float = 0.0
    if net_taxable_income > 1_000_000.0:
        tax += (net_taxable_income - 1_000_000.0) * 0.30
        net_taxable_income = 1_000_000.0
    if net_taxable_income > 500_000.0:
        tax += (net_taxable_income - 500_000.0) * 0.20
        net_taxable_income = 500_000.0
    if net_taxable_income > exemption_limit:
        tax += (net_taxable_income - exemption_limit) * 0.05

    return float(round(tax))


def compute_new_regime_slab_tax_2024_25(net_taxable_income: float) -> float:
    """Compute New Regime slab tax u/s 115BAC for FY 2024-25 (Finance Act 2024).

    Slabs: 0-3L (0%), 3L-7L (5%), 7L-10L (10%), 10L-12L (15%), 12L-15L (20%), >15L (30%).
    """
    if net_taxable_income <= 300_000.0:
        return 0.0

    slabs: list[tuple[float, float, float]] = [
        (300_000.0, 700_000.0, 0.05),
        (700_000.0, 1_000_000.0, 0.10),
        (1_000_000.0, 1_200_000.0, 0.15),
        (1_200_000.0, 1_500_000.0, 0.20),
        (1_500_000.0, float("inf"), 0.30),
    ]
    tax: float = 0.0
    for lower, upper, rate in slabs:
        if net_taxable_income > lower:
            taxable_in_slab: float = min(net_taxable_income, upper) - lower
            tax += taxable_in_slab * rate
    return float(round(tax))


def compute_new_regime_slab_tax_2025_26(net_taxable_income: float) -> float:
    """Compute New Regime slab tax u/s 115BAC for FY 2025-26 (Finance Act 2025).

    Slabs: 0-4L (0%), 4L-8L (5%), 8L-12L (10%), 12L-16L (15%), 16L-20L (20%),
    20L-24L (25%), >24L (30%).
    """
    if net_taxable_income <= 400_000.0:
        return 0.0

    slabs: list[tuple[float, float, float]] = [
        (400_000.0, 800_000.0, 0.05),
        (800_000.0, 1_200_000.0, 0.10),
        (1_200_000.0, 1_600_000.0, 0.15),
        (1_600_000.0, 2_000_000.0, 0.20),
        (2_000_000.0, 2_400_000.0, 0.25),
        (2_400_000.0, float("inf"), 0.30),
    ]
    tax: float = 0.0
    for lower, upper, rate in slabs:
        if net_taxable_income > lower:
            taxable_in_slab: float = min(net_taxable_income, upper) - lower
            tax += taxable_in_slab * rate
    return float(round(tax))


def compute_rebate_87a_old(net_taxable_income: float, slab_tax: float) -> tuple[float, float, float]:
    """Compute Section 87A rebate for Old Regime (no marginal relief).

    Returns:
        Tuple of (rebate_87a, marginal_relief_87a, tax_after_rebate).
    """
    if net_taxable_income <= OLD_87A_LIMIT:
        rebate: float = min(slab_tax, OLD_87A_MAX_REBATE)
        return rebate, 0.0, max(0.0, slab_tax - rebate)
    return 0.0, 0.0, slab_tax


def compute_rebate_87a_new_2024_25(
    net_taxable_income: float,
    slab_tax: float,
) -> tuple[float, float, float]:
    """Compute Section 87A rebate and marginal relief for New Regime (FY 2024-25).

    If net_taxable_income <= ₹7,00,000, full rebate up to ₹25,000 (tax = 0).
    Above ₹7,00,000, marginal relief caps tax payable before cess at
    (net_taxable_income - ₹7,00,000).

    Returns:
        Tuple of (rebate_87a, marginal_relief_87a, tax_after_rebate).
    """
    if net_taxable_income <= NEW_87A_LIMIT_2024_25:
        rebate: float = min(slab_tax, NEW_87A_MAX_REBATE_2024_25)
        return rebate, 0.0, max(0.0, slab_tax - rebate)

    excess_income: float = net_taxable_income - NEW_87A_LIMIT_2024_25
    if slab_tax > excess_income:
        marginal_relief: float = slab_tax - excess_income
        return 0.0, float(round(marginal_relief)), float(round(excess_income))

    return 0.0, 0.0, slab_tax


def compute_rebate_87a_new_2025_26(
    net_taxable_income: float,
    slab_tax: float,
) -> tuple[float, float, float]:
    """Compute Section 87A rebate and marginal relief for New Regime (FY 2025-26).

    Under Finance Act 2025, if net_taxable_income <= ₹12,00,000, full rebate
    up to ₹60,000 (tax = 0). Above ₹12,00,000, marginal relief caps tax payable
    before cess at (net_taxable_income - ₹12,00,000).

    Returns:
        Tuple of (rebate_87a, marginal_relief_87a, tax_after_rebate).
    """
    if net_taxable_income <= NEW_87A_LIMIT_2025_26:
        rebate: float = min(slab_tax, NEW_87A_MAX_REBATE_2025_26)
        return rebate, 0.0, max(0.0, slab_tax - rebate)

    excess_income: float = net_taxable_income - NEW_87A_LIMIT_2025_26
    if slab_tax > excess_income:
        marginal_relief: float = slab_tax - excess_income
        return 0.0, float(round(marginal_relief)), float(round(excess_income))

    return 0.0, 0.0, slab_tax


def _surcharge_rate_for_income(income: float, regime: Literal["Old", "New"]) -> float:
    """Return statutory surcharge rate for a given net taxable income and regime."""
    for threshold, rate in SURCHARGE_THRESHOLDS:
        if income > threshold:
            if regime == "New" and rate > 0.25:
                return 0.25
            return rate
    return 0.0


def compute_surcharge_with_marginal_relief(
    net_taxable_income: float,
    tax_after_rebate: float,
    regime: Literal["Old", "New"],
    age: int,
    financial_year: Literal["2024-25", "2025-26"] = "2024-25",
) -> tuple[float, float]:
    """Compute surcharge and surcharge marginal relief under Finance Act 2024/2025.

    At each threshold T in {50L, 1Cr, 2Cr, 5Cr}, total (Tax + Surcharge) cannot
    exceed (Tax + Surcharge at T) + (Net Taxable Income - T).

    Returns:
        Tuple of (final_surcharge, surcharge_marginal_relief).
    """
    rate: float = _surcharge_rate_for_income(net_taxable_income, regime)
    if rate == 0.0 or tax_after_rebate <= 0.0:
        return 0.0, 0.0

    raw_surcharge: float = float(round(tax_after_rebate * rate))

    applicable_threshold: float = 0.0
    for threshold, _ in SURCHARGE_THRESHOLDS:
        if net_taxable_income > threshold:
            applicable_threshold = threshold
            break

    if regime == "Old":
        tax_at_threshold: float = compute_old_regime_slab_tax(applicable_threshold, age)
    elif financial_year == "2025-26":
        tax_at_threshold = compute_new_regime_slab_tax_2025_26(applicable_threshold)
    else:
        tax_at_threshold = compute_new_regime_slab_tax_2024_25(applicable_threshold)

    prev_rate: float = _surcharge_rate_for_income(applicable_threshold, regime)
    surcharge_at_threshold: float = float(round(tax_at_threshold * prev_rate))

    max_allowed_total: float = (
        tax_at_threshold + surcharge_at_threshold + (net_taxable_income - applicable_threshold)
    )
    raw_total: float = tax_after_rebate + raw_surcharge

    if raw_total > max_allowed_total:
        marginal_relief: float = float(round(raw_total - max_allowed_total))
        final_surcharge: float = max(0.0, raw_surcharge - marginal_relief)
        return final_surcharge, marginal_relief

    return raw_surcharge, 0.0


def compute_cess(tax_plus_surcharge: float) -> float:
    """Compute Health & Education Cess at 4% on (Tax after Rebate + Surcharge)."""
    if tax_plus_surcharge <= 0.0:
        return 0.0
    return float(round(tax_plus_surcharge * CESS_RATE))


def calculate_old_regime(input_data: TaxInput) -> tuple[TaxBreakdown, dict[str, float | str]]:
    """Calculate Old Regime tax breakdown and statutory trace for FY 2024-25."""
    std_ded: float = min(input_data.gross_salary, OLD_STD_DEDUCTION_MAX)
    is_metro: bool = bool(input_data.is_metro)
    hra_exempt: float = compute_hra_exemption(
        input_data.basic_salary,
        input_data.hra_received,
        input_data.rent_paid,
        is_metro,
    )
    ded_80c, ded_80ccd_1b, ded_80d, total_6a = compute_chapter_via_deductions(input_data)
    ded_24b: float = min(input_data.sec_24b_interest, SEC_24B_SELF_OCCUPIED_MAX)

    net_taxable: float = max(
        0.0,
        input_data.gross_salary - std_ded - hra_exempt - total_6a - ded_24b,
    )
    slab_tax: float = compute_old_regime_slab_tax(net_taxable, input_data.age)
    rebate_87a, mr_87a, tax_after_rebate = compute_rebate_87a_old(net_taxable, slab_tax)
    surcharge, surcharge_mr = compute_surcharge_with_marginal_relief(
        net_taxable,
        tax_after_rebate,
        "Old",
        input_data.age,
    )
    cess: float = compute_cess(tax_after_rebate + surcharge)
    total_tax: float = float(round(tax_after_rebate + surcharge + cess))

    breakdown = TaxBreakdown(
        regime="Old",
        gross_salary=input_data.gross_salary,
        standard_deduction=std_ded,
        hra_exemption=hra_exempt,
        chapter_via_deductions=total_6a,
        sec_24b_deduction=ded_24b,
        net_taxable_income=net_taxable,
        slab_tax=slab_tax,
        rebate_87a=rebate_87a,
        marginal_relief_87a=mr_87a,
        tax_after_rebate=tax_after_rebate,
        surcharge=surcharge,
        surcharge_marginal_relief=surcharge_mr,
        health_education_cess=cess,
        total_tax=total_tax,
    )
    trace: dict[str, float | str] = {
        "gross_salary": input_data.gross_salary,
        "sec_16_ia_std_deduction": std_ded,
        "sec_10_13a_hra_exemption": hra_exempt,
        "sec_80c": ded_80c,
        "sec_80ccd_1b": ded_80ccd_1b,
        "sec_80d": ded_80d,
        "sec_24b_home_loan_interest": ded_24b,
        "net_taxable_income": net_taxable,
        "old_slab_tax": slab_tax,
        "sec_87a_rebate": rebate_87a,
        "surcharge": surcharge,
        "surcharge_marginal_relief": surcharge_mr,
        "health_education_cess_4pct": cess,
        "total_tax": total_tax,
    }
    return breakdown, trace


def calculate_new_regime(input_data: TaxInput) -> tuple[TaxBreakdown, dict[str, float | str]]:
    """Calculate New Regime tax breakdown u/s 115BAC for FY 2024-25 or FY 2025-26."""
    std_ded: float = min(input_data.gross_salary, NEW_STD_DEDUCTION_MAX)
    net_taxable: float = max(0.0, input_data.gross_salary - std_ded)

    if input_data.financial_year == "2025-26":
        slab_tax: float = compute_new_regime_slab_tax_2025_26(net_taxable)
        rebate_87a, mr_87a, tax_after_rebate = compute_rebate_87a_new_2025_26(
            net_taxable,
            slab_tax,
        )
    else:
        slab_tax = compute_new_regime_slab_tax_2024_25(net_taxable)
        rebate_87a, mr_87a, tax_after_rebate = compute_rebate_87a_new_2024_25(
            net_taxable,
            slab_tax,
        )
    surcharge, surcharge_mr = compute_surcharge_with_marginal_relief(
        net_taxable,
        tax_after_rebate,
        "New",
        input_data.age,
        financial_year=input_data.financial_year,
    )
    cess: float = compute_cess(tax_after_rebate + surcharge)
    total_tax: float = float(round(tax_after_rebate + surcharge + cess))

    breakdown = TaxBreakdown(
        regime="New",
        gross_salary=input_data.gross_salary,
        standard_deduction=std_ded,
        hra_exemption=0.0,
        chapter_via_deductions=0.0,
        sec_24b_deduction=0.0,
        net_taxable_income=net_taxable,
        slab_tax=slab_tax,
        rebate_87a=rebate_87a,
        marginal_relief_87a=mr_87a,
        tax_after_rebate=tax_after_rebate,
        surcharge=surcharge,
        surcharge_marginal_relief=surcharge_mr,
        health_education_cess=cess,
        total_tax=total_tax,
    )
    trace: dict[str, float | str] = {
        "gross_salary": input_data.gross_salary,
        "sec_16_ia_std_deduction": std_ded,
        "sec_10_13a_hra_exemption": 0.0,
        "chapter_via_deductions": 0.0,
        "sec_24b_home_loan_interest": 0.0,
        "sec_115bac_net_taxable_income": net_taxable,
        "sec_115bac_slab_tax": slab_tax,
        "sec_87a_rebate": rebate_87a,
        "sec_87a_marginal_relief": mr_87a,
        "surcharge": surcharge,
        "surcharge_marginal_relief": surcharge_mr,
        "health_education_cess_4pct": cess,
        "total_tax": total_tax,
    }
    return breakdown, trace


def calculate_tax(input_data: TaxInput) -> TaxResult:
    """Calculate Indian Income Tax under Old and New Regimes and recommend optimal choice.

    Args:
        input_data: Validated TaxInput profile.

    Returns:
        TaxResult containing both regime breakdowns, recommended regime, savings,
        and statutory clause trace.
    """
    old_breakdown, old_trace = calculate_old_regime(input_data)
    new_breakdown, new_trace = calculate_new_regime(input_data)

    if old_breakdown.total_tax < new_breakdown.total_tax:
        recommended: Literal["Old", "New", "Equal"] = "Old"
        savings: float = new_breakdown.total_tax - old_breakdown.total_tax
    elif new_breakdown.total_tax < old_breakdown.total_tax:
        recommended = "New"
        savings = old_breakdown.total_tax - new_breakdown.total_tax
    else:
        recommended = "Equal"
        savings = 0.0

    return TaxResult(
        financial_year=input_data.financial_year,
        old_regime=old_breakdown,
        new_regime=new_breakdown,
        recommended_regime=recommended,
        tax_savings=savings,
        trace={
            "old_regime": old_trace,
            "new_regime": new_trace,
        },
    )


def format_tax_explanation(result: TaxResult) -> str:
    """Return a deterministic plain-English explanation of why Old or New Regime wins."""
    old = result.old_regime
    new = result.new_regime
    lines: list[str] = [
        f"FY {result.financial_year} Tax Summary:",
        f"- Old Regime Total Tax: ₹{old.total_tax:,.0f} (Net Taxable: ₹{old.net_taxable_income:,.0f})",
        f"- New Regime Total Tax: ₹{new.total_tax:,.0f} (Net Taxable: ₹{new.net_taxable_income:,.0f})",
    ]
    if result.recommended_regime == "Equal":
        lines.append("- Recommendation: Both regimes result in the exact same tax liability.")
    else:
        lines.append(
            f"- Recommendation: Choose the {result.recommended_regime} Regime "
            f"(saves ₹{result.tax_savings:,.0f})."
        )
        if result.recommended_regime == "Old":
            deductions = old.hra_exemption + old.chapter_via_deductions + old.sec_24b_deduction
            lines.append(
                f"- Why: Old Regime deductions (HRA ₹{old.hra_exemption:,.0f} u/s 10(13A), "
                f"Chapter VI-A ₹{old.chapter_via_deductions:,.0f}, Sec 24(b) ₹{old.sec_24b_deduction:,.0f}; "
                f"total ₹{deductions:,.0f}) outweigh the lower New Regime u/s 115BAC slab rates."
            )
        else:
            lines.append(
                "- Why: Lower New Regime u/s 115BAC slab rates and ₹75,000 Standard Deduction "
                "u/s 16(ia) (plus Section 87A rebate/marginal relief where applicable) beat Old Regime deductions."
            )
    return "\n".join(lines)
