# Project B — Scale & Design (50 Million Rows/Day Across 120 Customers)

## 1. Executive Summary
At **50,000,000 rows/day** across **120 customers with different schemas**, running an LLM on every row would cost **~\$925/day (~\$28,200/month)** and hit rate limits immediately. Instead, our **3-Tier Hybrid Pipeline** processes 99.5%+ of rows in vectorized rules and streaming statistical sketches at **\$0 LLM cost**, and deduplicates flagged free-text templates via SHA-256 hashing so total LLM spend stays **< \$1.50/day**.

```text
[120 Customer Feeds (50M rows/day)]
         │
         ▼
[Schema Contract Registry (project_b/schema_contracts.py)] ── (Rule: YAML/Pydantic aliases -> canonical cols)
         │
         ▼
[Tier 1: Vectorized Rules (Polars / DuckDB)] ─────────────── (Rule: < 50 ms p99, < 3 CPU-min/day, $0)
         │
         ▼
[Tier 2: Streaming Micro-Batch Stats (5-min windows)] ────── (Statistical: HLL, Count-Min Sketch, 120s Redis window, $0)
         │
         ├── Clean Rows (99.5%) ───────────────────────────► [Dashboard-Safe Sink (< 5s SLA)]
         │
         └── Flagged Semantic / PII Candidates (0.5% = 250k/day)
                   │
                   ▼
         [Normalized Template Hash Cache (Redis)] ─────────► Cache Hit (~96% boilerplate) -> Cached Verdict ($0)
                   │ Cache Miss (~10k unique templates/day)
                   ▼
         [Tier 3: Async Gemini Triage + Tenant Token Bucket] (LLM: < $1.50/day, off dashboard critical path)
```

---

## 2. Throughput, Latency & Cost Projections (50M Rows/Day)

- **Ingestion Volume**: `50,000,000 rows/day` = `578 rows/sec` average, `~2,890 rows/sec` at 5x peak burst.
- **Measured Baseline Scaling** (from [RESULTS_B.md](file:///c:/Users/saira/fireai_assignment/RESULTS_B.md)):
  - **Rules**: `16k–3.03M rows/s` on a single laptop core (`\$0/1M` rows).
  - **Statistics**: `14k–14.7M rows/s` (`\$0/1M` rows).
  - **LLM**: `2–13 rows/s`, `\$7.10–\$18.99/1M` rows.

| Architecture Option | Daily LLM Volume | Daily LLM Cost | Compute + Store | Total Monthly Cost | Dashboard p99 Latency |
|---|---:|---:|---:|---:|---|
| **Naive Full-LLM** (all rows) | 50,000,000 rows | ~\$925.00/day | ~\$15/day | **~\$28,200/mo** | > 60s (rate-limited) |
| **Hybrid (No Template Cache)** (0.5% flagged) | 250,000 rows | ~\$4.63/day | ~\$5/day | **~\$289/mo** | < 5s (async Tier 3) |
| **Hybrid + Template Hash Cache** (Prod) | ~10,000 templates | **< \$0.20–\$1.50/day** | ~\$5/day | **~\$156–\$200/mo** | **< 5s** |

---

## 3. Which Choices Change at 50M Rows/Day × 120 Schemas — and Why

1. **Pandas `.iterrows()` ➔ Vectorized Polars / DuckDB SQL (`Rule`)**:
   - *Why*: Row-by-row Python loops (`16k rows/s` on `i_zip_inconsistent_borough`) become CPU-bound at `2,890 rows/s` peak across 120 streams. Vectorized Polars/DuckDB joins keep all Tier 1 checks under 2 CPU cores (`< 50 ms` per 10k-row micro-batch).
2. **Single Hardcoded NYC Schema ➔ 120 Declarative Schema Contracts (`project_b/schema_contracts.py`)**:
   - *Why*: Each customer names columns differently (e.g., `ticket_id` vs. `unique_key`, `borough_name` vs. `borough`), uses different date formats, and operates in different geo-bounds. `SchemaRegistry.normalize_batch()` maps any tenant's payload onto canonical columns via versioned YAML/Pydantic contracts—zero per-customer code forks.
3. **In-Memory Python `set`s ➔ Rolling Sketches & Windowed Redis/ClickHouse (`Statistical`)**:
   - *Why*: `CleanBaselineStats` in-memory `set`s of `(complaint_type, descriptor)` or `unique_key` would consume tens of GBs across 50M rows/day × 120 tenants. Replacing them with per-tenant **HyperLogLog** (cardinality), **Count-Min Sketch** (pair frequency), and **120s Redis sliding windows** (near-duplicates) caps memory at `< 2 GB`.
4. **Per-Row LLM Calls ➔ Template Hash Deduplication + Per-Tenant Token Buckets (`LLM`)**:
   - *Why*: Our Task 1 raw profile proved that 4,535 regex PII hits were mostly repeated NYC agency boilerplate (`212-639-9675`, `infobfscs@health.nyc.gov`). Hashing `sha256(customer_id + complaint_type + normalized_text)` caches LLM verdicts so identical boilerplate is reviewed **once** per week, while per-tenant `daily_llm_token_budget` prevents one noisy customer from exhausting another customer's triage quota.
