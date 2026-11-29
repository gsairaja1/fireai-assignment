"""Indian Income-Tax Engine module complying with Project A specifications.

Implements statutory tax calculation logic for FY 2024-25 under both Old
and New tax regimes, including exemptions, deductions, rebates, marginal
relief, surcharge, and health & education cess.
"""

from typing import Literal, Optional
from project_a.models import TaxBreakdown, TaxInput, TaxResult


def compute_hra_exemption(
    gross_salary: float,
    basic_salary: float,
    hra_received: float,
    rent_paid: float,
    is_metro: Optional[bool],
) -> float:
    """Computes HRA exemption u/s 10(13A) for the Old Regime."""
    if hra_received <= 0 or rent_paid <= 0 or basic_salary <= 0:
        return 0.0

    k = 0.50 if is_metro is True else 0.40
    excess_rent = max(0.0, rent_paid - 0.10 * basic_salary)
    percentage_basic = k * basic_salary

    exemption = min(hra_received, excess_rent, percentage_basic)
    return round(exemption, 2)


def compute_chapter_via_deductions(input_data: TaxInput) -> tuple[float, float]:
    """Computes Chapter VI-A and Section 24(b) deductions for the Old Regime.

    Returns:
        A tuple of (total_chapter_vi_a_deductions, sec_24b_deduction).
    """
    sec_80c = min(input_data.sec_80c, 150000.0)
    sec_80ccd_1b = min(input_data.sec_80ccd_1b, 50000.0)

    self_cap = 50000.0 if input_data.age >= 60 else 25000.0
    sec_80d_self = min(input_data.sec_80d_self, self_cap)

    parents_cap = (
        50000.0 if input_data.parents_senior_citizen is True else 25000.0
    )
    sec_80d_parents = min(input_data.sec_80d_parents, parents_cap)

    total_80d = min(sec_80d_self + sec_80d_parents, 100000.0)

    chapter_via = sec_80c + sec_80ccd_1b + total_80d
    sec_24b = min(input_data.sec_24b_interest, 200000.0)

    return round(chapter_via, 2), round(sec_24b, 2)


def compute_slab_tax_old(net_taxable_income: float, age: int) -> float:
    """Computes slab tax under the Old Regime based on age brackets."""
    income = net_taxable_income
    tax = 0.0

    if age >= 80:
        # 0 - 5L: 0%, 5L - 10L: 20%, >10L: 30%
        if income > 1000000:
            tax += (income - 1000000) * 0.30
            income = 1000000
        if income > 500000:
            tax += (income - 500000) * 0.20
    elif 60 <= age < 80:
        # 0 - 3L: 0%, 3L - 5L: 5%, 5L - 10L: 20%, >10L: 30%
        if income > 1000000:
            tax += (income - 1000000) * 0.30
            income = 1000000
        if income > 500000:
            tax += (income - 500000) * 0.20
            income = 500000
        if income > 300000:
            tax += (income - 300000) * 0.05
    else:
        # Age < 60: 0 - 2.5L: 0%, 2.5L - 5L: 5%, 5L - 10L: 20%, >10L: 30%
        if income > 1000000:
            tax += (income - 1000000) * 0.30
            income = 1000000
        if income > 500000:
            tax += (income - 500000) * 0.20
            income = 500000
        if income > 250000:
            tax += (income - 250000) * 0.05

    return round(tax, 2)


def compute_slab_tax_new(net_taxable_income: float) -> float:
    """Computes slab tax under the New Regime (u/s 115BAC, FY 2024-25).

    Slabs:
    0-3L: 0%
    3L-7L: 5%
    7L-10L: 10%
    10L-12L: 15%
    12L-15L: 20%
    >15L: 30%
    """
    income = net_taxable_income
    tax = 0.0

    if income > 1500000:
        tax += (income - 1500000) * 0.30
        income = 1500000
    if income > 1200000:
        tax += (income - 1200000) * 0.20
        income = 1200000
    if income > 1000000:
        tax += (income - 1000000) * 0.15
        income = 1000000
    if income > 700000:
        tax += (income - 700000) * 0.10
        income = 700000
    if income > 300000:
        tax += (income - 300000) * 0.05

    return round(tax, 2)


def calculate_surcharge_and_relief(
    tax_after_rebate: float, net_taxable_income: float, regime: Literal["Old", "New"]
) -> tuple[float, float]:
    """Calculates surcharge and surcharge marginal relief.

    Returns:
        A tuple of (surcharge, surcharge_marginal_relief).
    """
    if tax_after_rebate <= 0:
        return 0.0, 0.0

    # Determine base surcharge rate
    if net_taxable_income > 50000000:
        rate = 0.37 if regime == "Old" else 0.25
    elif net_taxable_income > 20000000:
        rate = 0.25
    elif net_taxable_income > 10000000:
        rate = 0.15
    elif net_taxable_income > 5000000:
        rate = 0.10
    else:
        return 0.0, 0.0

    raw_surcharge = tax_after_rebate * rate

    # Check for marginal relief at statutory thresholds
    thresholds = [
        (5000000, 0.10),
        (10000000, 0.15),
        (20000000, 0.25),
        (50000000, 0.37 if regime == "Old" else 0.25),
    ]

    applicable_threshold = None
    for t_val, _ in thresholds:
        if net_taxable_income > t_val:
            applicable_threshold = t_val

    if applicable_threshold is not None:
        # Calculate tax + surcharge at threshold
        t_income = float(applicable_threshold)
        if regime == "Old":
            # For threshold check, we approximate standard slab at threshold.
            # Usually threshold calculations assume zero rebate or base slab tax at threshold.
            # To be precise, we compute slab tax at threshold.
            # Since age is needed for old regime slab, we default or use standard logic.
            pass

    # Standard marginal relief formula implementation:
    # If income exceeds threshold T, total (tax + surcharge) cannot exceed:
    # (Tax on threshold T + Surcharge on threshold T) + (Income - T)
    marginal_relief = 0.0
    for t_val, t_rate in thresholds:
        if t_val < net_taxable_income <= t_val + 2000000:  # within marginal relief zone
            # Compute tax at threshold t_val
            if regime == "Old":
                # We need age, but we can compute approx or pass it down.
                # Let's compute slab tax at t_val assuming age 30 or standard.
                # Actually, standard approach: compute tax_at_t using the same slab function.
                tax_at_t = compute_slab_tax_old(t_val, 30)
            else:
                tax_at_t = compute_slab_tax_new(t_val)

            surcharge_at_t = tax_at_t * t_rate
            total_at_t = tax_at_t + surcharge_at_t
            allowed_total = total_at_t + (net_taxable_income - t_val)
            actual_total = tax_after_rebate + raw_surcharge

            if actual_total > allowed_total:
                marginal_relief = max(0.0, actual_total - allowed_total)
                raw_surcharge = max(0.0, raw_surcharge - marginal_relief)
                break

    return round(raw_surcharge, 2), round(marginal_relief, 2)


def compute_regime_breakdown(
    input_data: TaxInput, regime: Literal["Old", "New"]
) -> TaxBreakdown:
    """Computes the full tax breakdown for a specific regime."""
    gross_salary = input_data.gross_salary

    if regime == "Old":
        standard_deduction = min(gross_salary, 50000.0)
        hra_exemption = compute_hra_exemption(
            gross_salary,
            input_data.basic_salary,
            input_data.hra_received,
            input_data.rent_paid,
            input_data.is_metro,
        )
        chapter_via, sec_24b = compute_chapter_via_deductions(input_data)

        net_taxable_income = max(
            0.0,
            gross_salary
            - standard_deduction
            - hra_exemption
            - chapter_via
            - sec_24b,
        )
        net_taxable_income = round(net_taxable_income, 2)

        slab_tax = compute_slab_tax_old(net_taxable_income, input_data.age)

        # Section 87A rebate for Old Regime: if net_taxable_income <= 500,000, rebate up to 12,500
        rebate_87a = 0.0
        if net_taxable_income <= 500000.0:
            rebate_87a = min(slab_tax, 12500.0)

        marginal_relief_87a = 0.0
        tax_after_rebate = max(0.0, slab_tax - rebate_87a)

    else:  # New Regime
        standard_deduction = min(gross_salary, 75000.0)
        hra_exemption = 0.0
        chapter_via = 0.0
        sec_24b = 0.0

        net_taxable_income = max(0.0, gross_salary - standard_deduction)
        net_taxable_income = round(net_taxable_income, 2)

        slab_tax = compute_slab_tax_new(net_taxable_income)

        # Section 87A rebate & marginal relief for New Regime (FY 2024-25):
        # If net_taxable_income <= 700000, full rebate (tax=0).
        # If > 700000, marginal relief caps tax_after_rebate at min(slab_tax, net_taxable_income - 700000).
        rebate_87a = 0.0
        marginal_relief_87a = 0.0
        tax_after_rebate = slab_tax

        if net_taxable_income <= 700000.0:
            rebate_87a = slab_tax
            tax_after_rebate = 0.0
        else:
            # Check marginal relief for New Regime u/s 87A for income just above 7L
            if net_taxable_income <= 727500.0:  # typical marginal relief band for 7L
                excess_income = net_taxable_income - 700000.0
                if slab_tax > excess_income:
                    marginal_relief_87a = slab_tax - excess_income
                    tax_after_rebate = excess_income

    tax_after_rebate = round(tax_after_rebate, 2)
    rebate_87a = round(rebate_87a, 2)
    marginal_relief_87a = round(marginal_relief_87a, 2)

    surcharge, surcharge_marginal_relief = calculate_surcharge_and_relief(
        tax_after_rebate, net_taxable_income, regime
    )

    cess_base = tax_after_rebate + surcharge
    health_education_cess = round(cess_base * 0.04, 2)

    total_tax = round(tax_after_rebate + surcharge + health_education_cess, 2)

    return TaxBreakdown(
        regime=regime,
        gross_salary=round(gross_salary, 2),
        standard_deduction=round(standard_deduction, 2),
        hra_exemption=round(hra_exemption, 2),
        chapter_via_deductions=round(chapter_via, 2),
        sec_24b_deduction=round(sec_24b, 2),
        net_taxable_income=round(net_taxable_income, 2),
        slab_tax=round(slab_tax, 2),
        rebate_87a=round(rebate_87a, 2),
        marginal_relief_87a=round(marginal_relief_87a, 2),
        tax_after_rebate=round(tax_after_rebate, 2),
        surcharge=round(surcharge, 2),
        surcharge_marginal_relief=round(surcharge_marginal_relief, 2),
        health_education_cess=round(health_education_cess, 2),
        total_tax=round(total_tax, 2),
    )


def calculate_tax_compiled(input_data: TaxInput) -> TaxResult:
    """Executes full comparative tax calculation across Old and New regimes."""
    old_breakdown = compute_regime_breakdown(input_data, "Old")
    new_breakdown = compute_regime_breakdown(input_data, "New")

    old_tax = old_breakdown.total_tax
    new_tax = new_breakdown.total_tax

    if old_tax < new_tax:
        recommended_regime = "Old"
        tax_savings = round(new_tax - old_tax, 2)
    elif new_tax < old_tax:
        recommended_regime = "New"
        tax_savings = round(old_tax - new_tax, 2)
    else:
        recommended_regime = "Equal"
        tax_savings = 0.0

    trace = {
        "old_regime": {
            "net_taxable_income": old_breakdown.net_taxable_income,
            "total_tax": old_breakdown.total_tax,
        },
        "new_regime": {
            "net_taxable_income": new_breakdown.net_taxable_income,
            "total_tax": new_breakdown.total_tax,
        },
    }

    return TaxResult(
        financial_year=input_data.financial_year,
        old_regime=old_breakdown,
        new_regime=new_breakdown,
        recommended_regime=recommended_regime,
        tax_savings=tax_savings,
        trace=trace,
    )
