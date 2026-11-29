"""Unit tests for Project B Task 2 corruption injector."""

from project_b.injector import PROBLEM_TYPES, build_clean_base_batch, inject_corruption


def test_clean_batch_and_all_12_injectors() -> None:
    """Verify clean baseline extraction and all 12 corruption types (a-l)."""
    clean_df = build_clean_base_batch(n_rows=200, seed=42)
    assert len(clean_df) == 200
    assert "complaint_type" in clean_df.columns

    for ptype in PROBLEM_TYPES:
        corrupted_df, meta = inject_corruption(clean_df, ptype, rate=0.05, seed=42)
        assert meta.problem_type == ptype
        assert len(meta.corrupted_indices) >= 1
        assert len(corrupted_df) >= 200


def test_rules_and_stats_detectors_on_clean_and_corrupted() -> None:
    """Verify Rules and Statistical detectors run cleanly across all 12 problem types."""
    from project_b.detectors import CleanBaselineStats, detect_with_rules, detect_with_stats

    clean_df = build_clean_base_batch(n_rows=200, seed=42)
    baseline = CleanBaselineStats(clean_df)

    for ptype in PROBLEM_TYPES:
        corrupted_df, _ = inject_corruption(clean_df, ptype, rate=0.05, seed=42)
        r_res = detect_with_rules(corrupted_df, ptype)
        s_res = detect_with_stats(corrupted_df, baseline, ptype)
        assert r_res.detector_family == "rule"
        assert s_res.detector_family == "statistical"
        assert r_res.latency_ms >= 0.0
        assert s_res.latency_ms >= 0.0


def test_multi_tenant_schema_registry() -> None:
    """Verify 120-customer SchemaRegistry normalizes tenant-specific column aliases."""
    import pandas as pd

    from project_b.schema_contracts import CustomerSchemaContract, SchemaRegistry

    registry = SchemaRegistry()
    registry.register(
        CustomerSchemaContract(
            customer_id="cust_042",
            column_aliases={"ticket_id": "unique_key", "boro": "borough"},
        )
    )
    raw = pd.DataFrame([{"ticket_id": 101, "boro": "MANHATTAN"}])
    norm = registry.normalize_batch("cust_042", raw)
    assert "unique_key" in norm.columns
    assert "borough" in norm.columns
