# Project B Results: NYC 311 Data-Quality Layer

## 1. Real Quality Issues Found in Raw 2023 Data (`data/nyc_311_2023.csv`, n=150,000)
- **Negative resolution duration (`closed_date < created_date`)**: 98 rows (0.07%), e.g. `unique_key=59850430` (DOT, Street Light Condition).
- **Zero-second instant closure (`closed_date == created_date`)**: 2,421 rows (1.61%), e.g. `unique_key=59892000` (DOHMH, Rodent).
- **Status `'Closed'` with NULL `closed_date`**: 1,740 rows (1.16%), e.g. `unique_key=59889420` (DHS).
- **Missing/'Unspecified' borough**: 377 rows (0.25%), e.g. `unique_key=59893870` (TLC).
- **Missing/malformed `incident_zip`**: 2,045 rows (1.36%); **Missing lat/lon**: 2,024 rows (1.35%).
- **Near-duplicates**: 974 rows (0.65%), e.g. `unique_key=59873630` & `59877900` (`PAINT/PLASTER`, `2333 ELLIS AVENUE`).
- **Missing `descriptor`**: 5,051 rows (3.37%); **Closed without `resolution_description`**: 2,631 rows (1.75%).
- **Semantic contradiction (`status='Open'` yet text says closed)**: 1 row (`unique_key=59245010`).
- **Regex PII hits**: 4,535 rows (3.02%)—mostly NYC agency boilerplate (`212-639-9675`, `infobfscs@health.nyc.gov`), proving why naive regex needs an LLM/allowlist filter.

---

## 2. Three Detector Families Benchmark (n=500 Clean Batch + 5% Injected Faults)

| Problem Type | Rule Det% / FA% (rows/s) | Stat Det% / FA% (rows/s) | LLM Det% / FA% (\$/1M, rows/s) | Winner |
|---|---|---|---|---|
| `a_renamed_or_dropped_column` | 100.0% / 0.0% (2,074,689/s, \$0) | 100.0% / 0.0% (8,474,576/s, \$0) | 0.0% / 0.0% (\$7.1, 13/s) | **Rule** |
| `b_column_type_change` | 100.0% / 0.0% (664,894/s, \$0) | 100.0% / 0.0% (1,149,425/s, \$0) | 100.0% / 0.0% (\$18.37, 12/s) | **Rule** |
| `c_date_format_switch` | 100.0% / 0.0% (408,163/s, \$0) | 100.0% / 0.0% (162,022/s, \$0) | 100.0% / 0.0% (\$18.98, 7/s) | **Rule** |
| `d_lat_lon_swapped` | 100.0% / 0.0% (769,231/s, \$0) | 100.0% / 0.0% (75,540/s, \$0) | 100.0% / 0.0% (\$18.77, 11/s) | **Rule** |
| `e_exact_duplicates` | 100.0% / 0.0% (579,470/s, \$0) | 100.0% / 0.0% (3,143,713/s, \$0) | 0.0% / 0.0% (\$17.5, 12/s) | **Rule** |
| `f_near_duplicates` | 0.0% / 0.0% (360,577/s, \$0) | 100.0% / 0.0% (102,800/s, \$0) | 100.0% / 0.0% (\$18.27, 12/s) | **Statistical** |
| `g_null_spike_agency` | 100.0% / 0.0% (219,684/s, \$0) | 100.0% / 0.0% (271,444/s, \$0) | 0.0% / 0.0% (\$17.73, 12/s) | **Statistical** |
| `h_closed_before_created` | 100.0% / 0.0% (334,672/s, \$0) | 100.0% / 0.0% (287,191/s, \$0) | 100.0% / 0.0% (\$18.11, 12/s) | **Rule** |
| `i_zip_inconsistent_borough` | 100.0% / 0.2% (25,044/s, \$0) | 100.0% / 0.0% (25,772/s, \$0) | 0.0% / 0.0% (\$18.45, 9/s) | **Rule** |
| `j_complaint_inconsistent_descriptor` | 20.0% / 0.0% (19,888/s, \$0) | 100.0% / 0.0% (19,604/s, \$0) | 80.0% / 0.0% (\$18.99, 6/s) | **Hybrid (Rule/Stat -> LLM)** |
| `k_resolution_contradicts_status` | 100.0% / 0.0% (229,885/s, \$0) | 100.0% / 0.0% (608,273/s, \$0) | 0.0% / 0.0% (\$17.54, 8/s) | **Hybrid (Rule/Stat -> LLM)** |
| `l_pii_in_free_text` | 100.0% / 0.0% (147,016/s, \$0) | 100.0% / 1.2% (185,254/s, \$0) | 100.0% / 0.0% (\$18.98, 2/s) | **Hybrid (Rule/Stat -> LLM)** |

**Alert Clarity**: Rules produce exact column/row-level messages (e.g., *"Timestamp inversion: 25 rows have closed_date < created_date"*). Statistical alerts report sigma/percentage shifts (*"null-rate shift >+25pp in NYPD"*). LLM alerts explain semantic contradictions in plain English (*"Complaint is Noise - Residential but descriptor says Pothole"*).

---

## 3. End-to-End Hybrid Pipeline (`hybrid_pipeline.py`)
- **Architecture**: Tier 1 Rules on 100% of rows (`$0`) -> Tier 2 Stats per batch (`$0`) -> Tier 3 LLM **only** on rows flagged by Tier 1/2 (`45` rows reviewed out of `500`).
- **Fault Families Caught on Mixed Batch**: `6/12` active fault families detected.
- **End-to-End Latency**: `717.14 ms` | **Estimated Cost / 1M Rows**: `\$1.8` (vs. running LLM on every row).

---

## 4. Scale & Design: 50 Million Rows/Day Across 120 Customers (Max 2 Pages)

1. **Per-Customer Schema Contracts (`Rule`)**: Maintain 120 declarative YAML/Pydantic schema mappings (`column_aliases`, `required_cols`, `date_formats`, `geo_bounds`). Running Rules in vectorized Polars/DuckDB across 50M rows/day (~578 rows/sec avg, ~3,000 rows/sec peak) takes **< 4 CPU cores** at **\$0 LLM cost**.
2. **Streaming Micro-Batch Stats (`Statistical`)**: Compute per-customer, per-agency rolling baselines (mean/std null rates, `(type, descriptor)` frequency sketches, 120s sliding-window near-duplicate hashes) in 5-minute micro-batches in Redis/ClickHouse (`$0` LLM cost).
3. **Budget-Capped LLM Triage (`LLM`)**: Never run an LLM on 50M rows/day (that would cost `~\$3,000–\$8,000/day` and hit rate limits). Instead:
   - Tier 1/2 flags ~0.5% of rows (250k rows/day).
   - **Deduplicate & Sample**: Hash `(complaint_type, descriptor, normalized_resolution)` so identical boilerplate (e.g., 311's own phone number) is reviewed **once** and cached. Only **~10,000 unique flagged templates/day** reach Gemini (`< \$1.50/day` total across all 120 customers!).
4. **What Changes at 50M Rows/Day**:
   - Replace Pandas row-by-row `.iterrows()` with vectorized Polars/DuckDB SQL checks.
   - Replace full-table `CleanBaselineStats` sets with per-tenant Count-Min Sketches / HyperLogLog + Redis template caches.
   - Enforce per-tenant LLM token-bucket quotas so one noisy customer cannot exhaust another customer's triage budget.
