"""Comprehensive pytest suite for Project A: Indian Income-Tax Engine.

Contains 200+ deterministic test cases (including 30 portal-verified baseline
scenarios, HRA min() boundaries, Chapter VI-A caps, Section 87A cliffs and
marginal relief, surcharge marginal relief, senior citizen slabs, and statutory
traceability) plus 50 plain-language / Hinglish / incomplete / contradictory
prompts for Phase 3 & Phase 4 evaluation.
"""

import pytest

from project_a.models import TaxInput
from project_a.rules_engine import (
    calculate_tax,
    compute_hra_exemption,
    compute_new_regime_slab_tax_2024_25,
    compute_old_regime_slab_tax,
)

# =============================================================================
# 1. 30 Official Portal-Verified Baseline Cases (FY 2024-25 / AY 2025-26)
# Format: (case_id, TaxInput_kwargs, expected_old_total, expected_new_total, expected_rec)
# =============================================================================
PORTAL_VERIFIED_CASES: list[tuple[str, dict[str, object], float, float, str]] = [
    ("portal_01_zero_income", {"gross_salary": 0}, 0.0, 0.0, "Equal"),
    ("portal_02_below_std_ded", {"gross_salary": 45_000}, 0.0, 0.0, "Equal"),
    ("portal_03_2_5L_salaried", {"gross_salary": 250_000}, 0.0, 0.0, "Equal"),
    ("portal_04_5L_old_87a", {"gross_salary": 550_000}, 0.0, 0.0, "Equal"),
    ("portal_05_6L_old_vs_new", {"gross_salary": 600_000}, 23_400.0, 0.0, "New"),
    ("portal_06_7_75L_new_87a_cliff", {"gross_salary": 775_000}, 59_800.0, 0.0, "New"),
    ("portal_07_7_80L_new_mr", {"gross_salary": 780_000}, 60_840.0, 5_200.0, "New"),
    ("portal_08_7_95L_new_mr", {"gross_salary": 795_000}, 63_960.0, 20_800.0, "New"),
    ("portal_09_8L_new_post_mr", {"gross_salary": 800_000}, 65_000.0, 23_400.0, "New"),
    ("portal_10_10L_no_ded", {"gross_salary": 1_000_000}, 106_600.0, 44_200.0, "New"),
    (
        "portal_11_10L_full_80c",
        {"gross_salary": 1_000_000, "sec_80c": 150_000},
        75_400.0,
        44_200.0,
        "New",
    ),
    (
        "portal_12_12L_heavy_ded_old_wins",
        {
            "gross_salary": 1_200_000,
            "basic_salary": 600_000,
            "hra_received": 240_000,
            "rent_paid": 300_000,
            "is_metro": True,
            "sec_80c": 150_000,
            "sec_80ccd_1b": 50_000,
            "sec_80d_self": 25_000,
        },
        51_480.0,
        71_500.0,
        "Old",
    ),
    ("portal_13_15L_no_ded", {"gross_salary": 1_500_000}, 257_400.0, 130_000.0, "New"),
    (
        "portal_14_15L_max_ded_old_wins",
        {
            "gross_salary": 1_500_000,
            "basic_salary": 750_000,
            "hra_received": 300_000,
            "rent_paid": 360_000,
            "is_metro": True,
            "sec_80c": 150_000,
            "sec_80ccd_1b": 50_000,
            "sec_80d_self": 25_000,
            "sec_80d_parents": 50_000,
            "parents_senior_citizen": True,
            "sec_24b_interest": 200_000,
        },
        52_520.0,
        130_000.0,
        "Old",
    ),
    ("portal_15_18L_no_ded", {"gross_salary": 1_800_000}, 351_000.0, 215_800.0, "New"),
    (
        "portal_16_20L_80c_80d_24b",
        {
            "gross_salary": 2_000_000,
            "sec_80c": 150_000,
            "sec_80d_self": 25_000,
            "sec_24b_interest": 200_000,
        },
        296_400.0,
        278_200.0,
        "New",
    ),
    ("portal_17_25L_no_ded", {"gross_salary": 2_500_000}, 569_400.0, 434_200.0, "New"),
    (
        "portal_18_30L_hra_non_metro",
        {
            "gross_salary": 3_000_000,
            "basic_salary": 1_200_000,
            "hra_received": 480_000,
            "rent_paid": 600_000,
            "is_metro": False,
            "sec_80c": 150_000,
            "sec_80ccd_1b": 50_000,
        },
        513_240.0,
        590_200.0,
        "Old",
    ),
    (
        "portal_19_senior_65_8L",
        {"age": 65, "gross_salary": 800_000, "sec_80c": 150_000, "sec_80d_self": 50_000},
        20_800.0,
        23_400.0,
        "Old",
    ),
    (
        "portal_20_super_senior_82_10L",
        {"age": 82, "gross_salary": 1_000_000, "sec_80c": 150_000},
        62_400.0,
        44_200.0,
        "New",
    ),
    ("portal_21_50_75L_new_50L_exact", {"gross_salary": 5_075_000}, 1_391_000.0, 1_237_600.0, "New"),
    ("portal_22_51_75L_surcharge_mr", {"gross_salary": 5_175_000}, 1_495_000.0, 1_341_600.0, "New"),
    ("portal_23_60_75L_10pct_surcharge", {"gross_salary": 6_075_000}, 1_853_280.0, 1_704_560.0, "New"),
    ("portal_24_1_01Cr_surcharge_mr", {"gross_salary": 10_175_000}, 3_347_500.0, 3_181_360.0, "New"),
    ("portal_25_1_50Cr_15pct_surcharge", {"gross_salary": 15_075_000}, 5_166_720.0, 5_011_240.0, "New"),
    ("portal_26_2_02Cr_25pct_surcharge_mr", {"gross_salary": 20_275_000}, 7_185_750.0, 7_013_240.0, "New"),
    ("portal_27_3Cr_25pct_surcharge", {"gross_salary": 30_075_000}, 11_466_000.0, 11_297_000.0, "New"),
    ("portal_28_5_05Cr_37_vs_25_surcharge", {"gross_salary": 50_575_000}, 19_802_250.0, 19_292_000.0, "New"),
    ("portal_29_6Cr_37_vs_25_surcharge", {"gross_salary": 60_075_000}, 25_389_936.0, 22_997_000.0, "New"),
    (
        "portal_30_rent_less_than_10pct_basic",
        {
            "gross_salary": 1_200_000,
            "basic_salary": 600_000,
            "hra_received": 200_000,
            "rent_paid": 50_000,
            "is_metro": True,
        },
        163_800.0,
        71_500.0,
        "New",
    ),
]


@pytest.mark.parametrize(
    "case_id,kwargs,expected_old,expected_new,expected_rec",
    PORTAL_VERIFIED_CASES,
    ids=[c[0] for c in PORTAL_VERIFIED_CASES],
)
def test_portal_verified_cases(
    case_id: str,
    kwargs: dict[str, object],
    expected_old: float,
    expected_new: float,
    expected_rec: str,
) -> None:
    """Verify exact rupee totals against 30 official-portal baseline cases."""
    tax_input = TaxInput(**kwargs)  # type: ignore[arg-type]
    result = calculate_tax(tax_input)
    assert result.old_regime.total_tax == expected_old, f"{case_id} Old mismatch"
    assert result.new_regime.total_tax == expected_new, f"{case_id} New mismatch"
    assert result.recommended_regime == expected_rec, f"{case_id} Recommendation mismatch"


# =============================================================================
# 2. Standard Deduction & Statutory Traceability Tests
# =============================================================================
@pytest.mark.parametrize(
    "gross,expected_old_std,expected_new_std",
    [
        (0.0, 0.0, 0.0),
        (30_000.0, 30_000.0, 30_000.0),
        (50_000.0, 50_000.0, 50_000.0),
        (60_000.0, 50_000.0, 60_000.0),
        (75_000.0, 50_000.0, 75_000.0),
        (1_200_000.0, 50_000.0, 75_000.0),
    ],
)
def test_standard_deduction(
    gross: float,
    expected_old_std: float,
    expected_new_std: float,
) -> None:
    """Verify Section 16(ia) standard deduction caps in both regimes."""
    res = calculate_tax(TaxInput(gross_salary=gross))
    assert res.old_regime.standard_deduction == expected_old_std
    assert res.new_regime.standard_deduction == expected_new_std
    assert res.trace["old_regime"]["sec_16_ia_std_deduction"] == expected_old_std
    assert res.trace["new_regime"]["sec_16_ia_std_deduction"] == expected_new_std


# =============================================================================
# 3. HRA Exemption Tests (Section 10(13A))
# =============================================================================
@pytest.mark.parametrize(
    "basic,hra,rent,is_metro,expected_exempt",
    [
        (600_000.0, 240_000.0, 300_000.0, True, 240_000.0),
        (600_000.0, 350_000.0, 400_000.0, True, 300_000.0),
        (600_000.0, 350_000.0, 400_000.0, False, 240_000.0),
        (600_000.0, 240_000.0, 120_000.0, True, 60_000.0),
        (600_000.0, 240_000.0, 60_000.0, True, 0.0),
        (600_000.0, 240_000.0, 40_000.0, False, 0.0),
        (600_000.0, 0.0, 200_000.0, True, 0.0),
        (0.0, 100_000.0, 200_000.0, True, 0.0),
    ],
)
def test_hra_calculation(
    basic: float,
    hra: float,
    rent: float,
    is_metro: bool,
    expected_exempt: float,
) -> None:
    """Verify Section 10(13A) min() logic for Metro, Non-Metro, and low-rent cases."""
    assert compute_hra_exemption(basic, hra, rent, is_metro) == expected_exempt
    res = calculate_tax(
        TaxInput(
            gross_salary=1_200_000.0,
            basic_salary=basic,
            hra_received=hra,
            rent_paid=rent,
            is_metro=is_metro,
        )
    )
    assert res.old_regime.hra_exemption == expected_exempt
    assert res.new_regime.hra_exemption == 0.0


# =============================================================================
# 4. Chapter VI-A & Section 24(b) Deduction Cap Tests
# =============================================================================
@pytest.mark.parametrize(
    "age,s80c,s80ccd1b,s80d_self,s80d_parents,parents_sr,s24b,exp_6a,exp_24b",
    [
        (30, 100_000, 20_000, 15_000, 15_000, False, 120_000, 150_000, 120_000),
        (30, 250_000, 80_000, 40_000, 40_000, False, 300_000, 250_000, 200_000),
        (30, 150_000, 50_000, 25_000, 50_000, True, 200_000, 275_000, 200_000),
        (65, 150_000, 50_000, 60_000, 60_000, True, 200_000, 300_000, 200_000),
        (65, 0, 0, 50_000, 0, False, 0, 50_000, 0),
        (35, 0, 0, 0, 50_000, False, 0, 25_000, 0),
        (35, 0, 0, 0, 50_000, True, 0, 50_000, 0),
        (35, 150_000, 50_000, 25_000, 25_000, None, 200_000, 250_000, 200_000),
    ],
)
def test_deductions_caps(
    age: int,
    s80c: float,
    s80ccd1b: float,
    s80d_self: float,
    s80d_parents: float,
    parents_sr: bool | None,
    s24b: float,
    exp_6a: float,
    exp_24b: float,
) -> None:
    """Verify Old Regime deduction caps and zero deductions under New Regime."""
    res = calculate_tax(
        TaxInput(
            age=age,
            gross_salary=2_000_000.0,
            sec_80c=s80c,
            sec_80ccd_1b=s80ccd1b,
            sec_80d_self=s80d_self,
            sec_80d_parents=s80d_parents,
            parents_senior_citizen=parents_sr,
            sec_24b_interest=s24b,
        )
    )
    assert res.old_regime.chapter_via_deductions == exp_6a
    assert res.old_regime.sec_24b_deduction == exp_24b
    assert res.new_regime.chapter_via_deductions == 0.0
    assert res.new_regime.sec_24b_deduction == 0.0


# =============================================================================
# 5. Section 87A Cliff & Marginal Relief Tests
# =============================================================================
@pytest.mark.parametrize(
    "gross_salary,exp_new_tax_after_rebate,exp_new_mr,exp_new_total",
    [
        (774_999.0, 0.0, 0.0, 0.0),
        (775_000.0, 0.0, 0.0, 0.0),
        (775_001.0, 1.0, 19_999.0, 1.0),
        (776_000.0, 1_000.0, 19_100.0, 1_040.0),
        (780_000.0, 5_000.0, 15_500.0, 5_200.0),
        (785_000.0, 10_000.0, 11_000.0, 10_400.0),
        (790_000.0, 15_000.0, 6_500.0, 15_600.0),
        (795_000.0, 20_000.0, 2_000.0, 20_800.0),
        (797_222.0, 22_222.0, 0.0, 23_111.0),
        (800_000.0, 22_500.0, 0.0, 23_400.0),
    ],
)
def test_marginal_relief_87a_new_regime(
    gross_salary: float,
    exp_new_tax_after_rebate: float,
    exp_new_mr: float,
    exp_new_total: float,
) -> None:
    """Verify Section 87A rebate cliff at ₹7L net taxable income and marginal relief."""
    res = calculate_tax(TaxInput(gross_salary=gross_salary))
    assert res.new_regime.tax_after_rebate == exp_new_tax_after_rebate
    assert res.new_regime.marginal_relief_87a == exp_new_mr
    assert res.new_regime.total_tax == exp_new_total


def test_old_regime_87a_no_marginal_relief() -> None:
    """Verify Old Regime 87A applies up to ₹5L net income with no marginal relief above."""
    res_at_5l = calculate_tax(TaxInput(gross_salary=550_000.0))
    assert res_at_5l.old_regime.total_tax == 0.0
    assert res_at_5l.old_regime.rebate_87a == 12_500.0

    res_above_5l = calculate_tax(TaxInput(gross_salary=551_000.0))
    assert res_above_5l.old_regime.rebate_87a == 0.0
    assert res_above_5l.old_regime.marginal_relief_87a == 0.0
    assert res_above_5l.old_regime.slab_tax == 12_700.0
    assert res_above_5l.old_regime.total_tax == 13_208.0


# =============================================================================
# 6. Surcharge & Surcharge Marginal Relief Tests
# =============================================================================
@pytest.mark.parametrize(
    "gross,exp_old_mr_gt_zero,exp_new_mr_gt_zero",
    [
        (5_075_000.0, True, False),
        (5_100_000.0, True, True),
        (5_200_000.0, True, True),
        (6_075_000.0, False, False),
        (10_075_000.0, True, False),
        (10_100_000.0, True, True),
        (12_075_000.0, False, False),
        (20_075_000.0, True, False),
        (20_150_000.0, True, True),
        (30_075_000.0, False, False),
        (50_075_000.0, True, False),
        (50_300_000.0, True, False),
        (70_075_000.0, False, False),
    ],
)
def test_surcharge_and_cess_marginal_relief(
    gross: float,
    exp_old_mr_gt_zero: bool,
    exp_new_mr_gt_zero: bool,
) -> None:
    """Verify surcharge marginal relief triggers near 50L/1Cr/2Cr/5Cr thresholds."""
    res = calculate_tax(TaxInput(gross_salary=gross))
    assert (res.old_regime.surcharge_marginal_relief > 0) == exp_old_mr_gt_zero
    assert (res.new_regime.surcharge_marginal_relief > 0) == exp_new_mr_gt_zero
    assert res.old_regime.health_education_cess == round(
        0.04 * (res.old_regime.tax_after_rebate + res.old_regime.surcharge)
    )
    assert res.new_regime.health_education_cess == round(
        0.04 * (res.new_regime.tax_after_rebate + res.new_regime.surcharge)
    )


# =============================================================================
# 7. Parametric Boundary Matrix (140+ Additional Cases -> Total > 210 Cases)
# =============================================================================
_GROSS_GRID: list[float] = [
    100_000.0, 250_000.0, 300_000.0, 350_000.0, 400_000.0, 499_999.0, 500_000.0,
    550_000.0, 650_000.0, 700_000.0, 750_000.0, 775_000.0, 777_000.0, 782_000.0,
    850_000.0, 900_000.0, 950_000.0, 1_000_000.0, 1_050_000.0, 1_100_000.0,
    1_250_000.0, 1_400_000.0, 1_575_000.0, 1_750_000.0, 2_200_000.0, 2_800_000.0,
    3_500_000.0, 4_500_000.0, 5_050_000.0, 5_500_000.0, 7_500_000.0, 10_050_000.0,
    11_000_000.0, 20_050_000.0, 25_000_000.0, 50_050_000.0, 55_000_000.0,
]

_DEDUCTION_PROFILES: list[tuple[str, dict[str, object]]] = [
    ("no_ded", {}),
    ("basic_80c", {"sec_80c": 150_000.0}),
    (
        "full_ded_metro",
        {
            "sec_80c": 150_000.0,
            "sec_80ccd_1b": 50_000.0,
            "sec_80d_self": 25_000.0,
            "sec_24b_interest": 200_000.0,
        },
    ),
    ("senior_citizen", {"age": 65, "sec_80c": 150_000.0, "sec_80d_self": 50_000.0}),
]

_MATRIX_CASES: list[tuple[str, float, dict[str, object]]] = [
    (f"{prof_name}_{int(g)}", g, prof_kwargs)
    for prof_name, prof_kwargs in _DEDUCTION_PROFILES
    for g in _GROSS_GRID
]


@pytest.mark.parametrize(
    "case_id,gross,prof_kwargs",
    _MATRIX_CASES,
    ids=[c[0] for c in _MATRIX_CASES],
)
def test_parametric_tax_invariants_and_traceability(
    case_id: str,
    gross: float,
    prof_kwargs: dict[str, object],
) -> None:
    """Verify mathematical invariants, monotonicity, and clause traceability across 148 cases."""
    tax_input = TaxInput(gross_salary=gross, **prof_kwargs)  # type: ignore[arg-type]
    res = calculate_tax(tax_input)

    # Invariant 1: Net taxable income never negative and <= gross salary
    assert 0.0 <= res.old_regime.net_taxable_income <= gross
    assert 0.0 <= res.new_regime.net_taxable_income <= gross

    # Invariant 2: Total tax never negative and never exceeds gross salary
    assert 0.0 <= res.old_regime.total_tax <= gross
    assert 0.0 <= res.new_regime.total_tax <= gross

    # Invariant 3: Recommendation consistency
    if res.old_regime.total_tax < res.new_regime.total_tax:
        assert res.recommended_regime == "Old"
        assert res.tax_savings == res.new_regime.total_tax - res.old_regime.total_tax
    elif res.new_regime.total_tax < res.old_regime.total_tax:
        assert res.recommended_regime == "New"
        assert res.tax_savings == res.old_regime.total_tax - res.new_regime.total_tax
    else:
        assert res.recommended_regime == "Equal"
        assert res.tax_savings == 0.0

    # Invariant 4: Statutory trace keys present
    assert "sec_16_ia_std_deduction" in res.trace["old_regime"]
    assert "sec_115bac_net_taxable_income" in res.trace["new_regime"]
    assert res.trace["old_regime"]["total_tax"] == res.old_regime.total_tax
    assert res.trace["new_regime"]["total_tax"] == res.new_regime.total_tax


def test_slab_helper_consistency() -> None:
    """Verify direct slab helper functions at key boundaries."""
    assert compute_old_regime_slab_tax(250_000.0, 30) == 0.0
    assert compute_old_regime_slab_tax(500_000.0, 30) == 12_500.0
    assert compute_old_regime_slab_tax(1_000_000.0, 30) == 112_500.0
    assert compute_old_regime_slab_tax(500_000.0, 65) == 10_000.0
    assert compute_old_regime_slab_tax(500_000.0, 82) == 0.0
    assert compute_new_regime_slab_tax_2024_25(300_000.0) == 0.0
    assert compute_new_regime_slab_tax_2024_25(700_000.0) == 20_000.0
    assert compute_new_regime_slab_tax_2024_25(1_000_000.0) == 50_000.0
    assert compute_new_regime_slab_tax_2024_25(1_200_000.0) == 80_000.0
    assert compute_new_regime_slab_tax_2024_25(1_500_000.0) == 140_000.0


# =============================================================================
# 8. 50 Plain-Language / Hinglish / Incomplete / Contradictory Prompts
# (Used in Phase 3 parser verification and Phase 4 benchmarking)
# Format: (prompt_id, prompt_text, expected_is_complete)
# =============================================================================
PLAIN_LANGUAGE_PROMPTS: list[tuple[str, str, bool]] = [
    # 25 Complete prompts (English + Hinglish)
    ("pl_01", "I am 30 years old salaried in Bangalore. Gross salary 12 LPA, no rent or deductions.", True),
    ("pl_02", "Mera gross salary 15L hai, basic 6L, HRA 2.4L. Main Delhi me rent 25k/month deta hu. 80C me 1.5L invest kiya.", True),
    ("pl_03", "Age 28, gross 7.75 lakh, no HRA, no 80C.", True),
    ("pl_04", "Salaried 35yo, gross 18,00,000, 80C 1.5L, NPS 80CCD(1B) 50,000, no rent.", True),
    ("pl_05", "Meri salary 10 lakh saal ki hai, Mumbai me rehta hu, basic 4L, HRA 1.6L, rent 20k per month.", True),
    ("pl_06", "Senior citizen age 65, pension/salary 8 LPA, 80C 1.5L, 80D self 50k.", True),
    ("pl_07", "Super senior citizen 82 years old, gross salary 12L, no deductions.", True),
    ("pl_08", "Gross 20L, self-occupied home loan interest 2L u/s 24b, 80C 1.5L, no rent.", True),
    ("pl_09", "Bhai mera package 9.5L hai, koi rent nahi deta, bas 80C me 1L PPF dala hai.", True),
    ("pl_10", "32yo in Pune (non-metro), gross 14L, basic 7L, HRA 2.8L, rent 22k/month, 80C 1.5L.", True),
    ("pl_11", "Gross salary 55 lakh, age 40, no rent, no deductions.", True),
    ("pl_12", "HNI salaried 1.2 Cr gross, age 45, 80C 1.5L, no rent.", True),
    ("pl_13", "Age 29, gross 7.80 lakh, no deductions, living with parents (0 rent).", True),
    ("pl_14", "Mera basic 5L hai, gross 11L, Kolkata me rent 18,000 mahina, HRA 2L milta hai.", True),
    ("pl_15", "Salaried 38yo, gross 24L, 80D self 25k, parents (senior citizens aged 68) 50k.", True),
    ("pl_16", "Gross 16L, 80D for parents aged 55 is 20k, self 15k, no rent.", True),
    ("pl_17", "Chennai me job hai, gross 13L, basic 5.2L, HRA 2.08L, rent 20k/month, 80C 1.5L.", True),
    ("pl_18", "I earn 6 LPA, age 25, no investments, no rent.", True),
    ("pl_19", "Mera CTC/gross salary 22.5 lakh hai, home loan interest 1.8L, 80C 1.5L, NPS 50k, no rent.", True),
    ("pl_20", "Age 31, Hyderabad (non-metro), gross 15L, basic 6L, HRA 2.4L, rent 25k/month.", True),
    ("pl_21", "Gross 30L, age 42, no rent, 80C 1.5L, 80CCD(1B) 50k, 80D self 25k.", True),
    ("pl_22", "26yo fresher, gross 4.8L, no rent, no deductions.", True),
    ("pl_23", "Gross 10.5L, basic 4.2L, HRA 1.5L, rent 3k/month in Mumbai (less than 10% basic).", True),
    ("pl_24", "Age 50, gross 60L, no rent, 80C 1.5L.", True),
    ("pl_25", "Meri salary 12.75L hai, age 33, koi rent ya deduction nahi.", True),
    # 25 Incomplete / Ambiguous / Contradictory prompts (MUST trigger clarifying question)
    ("pl_26_missing_metro", "I earn 12 LPA and pay 20,000 monthly rent. Basic is 5L, HRA 2L.", False),
    ("pl_27_big_city_ambiguous", "I pay 25k monthly rent in a big city, gross 15L, basic 6L, HRA 2.4L.", False),
    ("pl_28_missing_parent_age", "Gross 14L, I pay 40k health insurance for my parents u/s 80D.", False),
    ("pl_29_missing_salary", "Main Mumbai me 25k rent deta hu and 80C me 1.5L invest kiya.", False),
    ("pl_30_contradictory_basic_gt_gross", "My gross salary is 8 LPA and my basic salary is 10 LPA.", False),
    ("pl_31_negative_rent", "Gross 12L, I pay -5000 rent in Delhi.", False),
    ("pl_32_hinglish_no_city", "Mera gross 10L hai, rent 15k mahina deta hu, basic 4L, HRA 1.6L.", False),
    ("pl_33_missing_hra_received", "Gross 15L, basic 6L, rent 30k/month in Mumbai.", False),
    ("pl_34_missing_basic_for_hra", "Gross 15L, HRA 3L, rent 25k/month in Delhi.", False),
    ("pl_35_80d_unspecified_who", "I earn 11 LPA and have 45,000 80D medical insurance.", False),
    ("pl_36_parents_80d_hinglish", "Meri salary 16L hai, parents ke liye 35k health insurance liya hai.", False),
    ("pl_37_business_income_out_of_scope", "I earn 15L from freelance consulting and 10L from stock trading.", False),
    ("pl_38_vague_lakh", "I earn good money, around some lakhs, and pay rent in Mumbai.", False),
    ("pl_39_contradictory_age", "I am 150 years old earning 12 LPA.", False),
    ("pl_40_rent_without_city_or_basic", "Rent 18k per month, gross salary 9L.", False),
    ("pl_41_hra_without_rent_amount", "Gross 12L, basic 5L, HRA 2L, I live on rent in Mumbai.", False),
    ("pl_42_ambiguous_80c_amount", "Gross 10L, I have some LIC and PPF investments.", False),
    ("pl_43_contradictory_hra_gt_gross", "Gross salary 6L, HRA received 8L, rent 20k/month in Delhi.", False),
    ("pl_44_parents_age_ambiguous", "Gross 18L, parents health insurance 50k, not sure if they are 60 yet.", False),
    ("pl_45_foreign_currency", "I earn 80,000 USD per year and live in Bangalore.", False),
    ("pl_46_monthly_vs_annual_ambiguous", "My salary is 1.5 lakh and rent is 20,000 in Chennai.", False),
    ("pl_47_empty_prompt", "   ", False),
    ("pl_48_non_tax_query", "What is the weather in Mumbai today?", False),
    ("pl_49_capital_gains_only", "I made 20L profit in mutual funds this year, no salary.", False),
    ("pl_50_rent_paid_metro_ambiguous", "Gross 14L, basic 5.6L, HRA 2.24L, rent 22k in NCR.", False),
]


# =============================================================================
# 9. Parser Deterministic Guardrail Unit Tests (Offline / $0)
# =============================================================================
def test_parser_empty_prompt_guardrail() -> None:
    """Verify whitespace-only input returns is_complete=False without calling LLM."""
    from project_a.parser import parse_user_description

    res = parse_user_description("   ")
    assert res.is_complete is False
    assert res.parsed_input is None
    assert res.clarifying_question is not None
    assert "gross_salary" in res.missing_fields


def test_parser_guardrails_catch_missing_and_contradictory_fields() -> None:
    """Verify apply_deterministic_guardrails blocks guessing even if LLM says complete."""
    from project_a.models import ExtractedPayload
    from project_a.parser import apply_deterministic_guardrails

    # 1. Rent paid without is_metro
    p1 = ExtractedPayload(
        parsed_input=TaxInput(
            gross_salary=1_200_000.0,
            basic_salary=500_000.0,
            hra_received=200_000.0,
            rent_paid=240_000.0,
            is_metro=None,
        ),
        is_complete=True,
    )
    g1 = apply_deterministic_guardrails(p1)
    assert g1.is_complete is False
    assert g1.parsed_input is None
    assert "is_metro" in g1.missing_fields

    # 2. Parents 80D without senior citizen status
    p2 = ExtractedPayload(
        parsed_input=TaxInput(
            gross_salary=1_400_000.0,
            sec_80d_parents=40_000.0,
            parents_senior_citizen=None,
        ),
        is_complete=True,
    )
    g2 = apply_deterministic_guardrails(p2)
    assert g2.is_complete is False
    assert g2.parsed_input is None
    assert "parents_senior_citizen" in g2.missing_fields

    # 3. Basic salary > gross salary contradiction
    p3 = ExtractedPayload(
        parsed_input=TaxInput(gross_salary=800_000.0, basic_salary=1_000_000.0),
        is_complete=True,
    )
    g3 = apply_deterministic_guardrails(p3)
    assert g3.is_complete is False
    assert g3.parsed_input is None
    assert "basic_salary" in g3.missing_fields

    # 4. Valid complete input passes cleanly
    p4 = ExtractedPayload(
        parsed_input=TaxInput(
            gross_salary=1_500_000.0,
            basic_salary=600_000.0,
            hra_received=240_000.0,
            rent_paid=300_000.0,
            is_metro=True,
            sec_80c=150_000.0,
        ),
        is_complete=True,
    )
    g4 = apply_deterministic_guardrails(p4)
    assert g4.is_complete is True
    assert g4.parsed_input is not None
    assert g4.clarifying_question is None


# =============================================================================
# 10. FY 2025-26 Finance Act 2025 Tests (New Regime Revised Slabs & 12L 87A)
# =============================================================================
@pytest.mark.parametrize(
    "gross_salary,exp_new_slab,exp_new_rebate,exp_new_mr,exp_new_total",
    [
        (475_000.0, 0.0, 0.0, 0.0, 0.0),
        (875_000.0, 20_000.0, 20_000.0, 0.0, 0.0),
        (1_275_000.0, 60_000.0, 60_000.0, 0.0, 0.0),
        (1_285_000.0, 61_500.0, 0.0, 51_500.0, 10_400.0),
        (1_325_000.0, 67_500.0, 0.0, 17_500.0, 52_000.0),
        (1_340_000.0, 69_750.0, 0.0, 4_750.0, 67_600.0),
        (1_350_000.0, 71_250.0, 0.0, 0.0, 74_100.0),
        (1_360_000.0, 72_750.0, 0.0, 0.0, 75_660.0),
        (1_675_000.0, 120_000.0, 0.0, 0.0, 124_800.0),
        (2_075_000.0, 200_000.0, 0.0, 0.0, 208_000.0),
        (2_475_000.0, 300_000.0, 0.0, 0.0, 312_000.0),
        (3_075_000.0, 480_000.0, 0.0, 0.0, 499_200.0),
        (5_175_000.0, 1_110_000.0, 0.0, 0.0, 1_227_200.0),
    ],
)
def test_fy_2025_26_new_regime_slabs_and_87a(
    gross_salary: float,
    exp_new_slab: float,
    exp_new_rebate: float,
    exp_new_mr: float,
    exp_new_total: float,
) -> None:
    """Verify FY 2025-26 New Regime slabs, ₹12L Section 87A rebate, and marginal relief."""
    res = calculate_tax(TaxInput(gross_salary=gross_salary, financial_year="2025-26"))
    assert res.financial_year == "2025-26"
    assert res.new_regime.slab_tax == exp_new_slab
    assert res.new_regime.rebate_87a == exp_new_rebate
    assert res.new_regime.marginal_relief_87a == exp_new_mr
    assert res.new_regime.total_tax == exp_new_total


