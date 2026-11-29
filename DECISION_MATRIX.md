# Decision Matrix: Rules vs. Statistics vs. LLMs

Every component across **Project A (Indian Income-Tax Engine)** and **Project B (NYC 311 Data-Quality Layer)** is classified as `rule`, `statistical`, `LLM`, or `hybrid`, justified by our measured benchmarks.

| Project | Component / Check | Choice | Measured Justification | Trade-offs (Auditability, Determinism, Maintenance) |
|---|---|---|---|---|
| **Project A** | Hinglish / Free-text intake (`parser.py`) | **hybrid** (LLM + Rule guardrails) | `90–100%` completeness accuracy, `1.8s` p50, `\$0.1005/1k` parses; Python guardrails (`apply_deterministic_guardrails`) block 100% of missing-field guesses. | LLM output is non-deterministic across model upgrades, so deterministic Python post-checks are mandatory to guarantee no silent guessing. |
| **Project A** | Tax calculation engine (`rules_engine.py`) | **rule** | **100.0%** accuracy vs. **20.0%** (Way B) & **95.0%** (Way C); **100.0%** 10-run determinism vs. **80.0%** (Way B); **0.07 ms** p50 vs. **3,118.67 ms** (Way B); **\$0.00/1k** vs. **\$0.4002/1k** (Way B). | Requires human updates on Budget Day (~4 min for FY 2025-26), but produced **0 silent failures** vs. **4/6** (Way B) and **1/6** (Way C). |
| **Project A** | Statutory trace & "why" (`TaxResult.trace`, `format_tax_explanation`) | **rule** | **100%** section-level traceability at `0 ms` and `\$0`. | Zero hallucinated Income Tax Act citations; every rupee maps directly to its statutory function. |
| **Project A** | Production cache & form fallback | **rule** | Redis hash cache cuts 100k DAU LLM calls by ~40% (`< 2 ms` hit); form fallback avoids `429`/`503` outages. | Simple key-invalidation needed when `financial_year` changes. |
| **Project B** | `a` Renamed/dropped column | **rule** | `100.0%` det / `0.0%` FA, `3.03M rows/s`, `\$0` (vs. LLM `0.0%` det, `\$7.10/1M`). | 100% auditable schema contract; requires per-customer YAML alias config for 120 schemas. |
| **Project B** | `b` Column type change | **rule** | `100.0%` det / `0.0%` FA, `300k rows/s`, `\$0`. | Deterministic numeric parse check; trivial to maintain. |
| **Project B** | `c` Date format switch | **rule** | `100.0%` det / `0.0%` FA, `724k rows/s`, `\$0`. | Exact regex format check; zero false alarms on clean ISO batches. |
| **Project B** | `d` Lat/lon swapped | **rule** | `100.0%` det / `0.0%` FA, `616k rows/s`, `\$0`. | NYC bounding box (`40.48..40.92`, `-74.26..-73.70`) is exact and deterministic. |
| **Project B** | `e` Exact duplicates | **rule** | `100.0%` det / `0.0%` FA, `888k rows/s`, `\$0` (vs. LLM `0.0%` det). | Exact key deduplication; needs distributed state/Bloom filter at 50M rows/day. |
| **Project B** | `f` Near-duplicates (`+45s` + text tweak) | **statistical** | `100.0%` det / `0.0%` FA, `55k rows/s`, `\$0` (Rule got `0.0%` det). | 120s sliding-window clustering catches shifted timestamps without LLM cost. |
| **Project B** | `g` Agency null spike | **statistical** | `100.0%` det / `0.0%` FA, `367k rows/s`, `\$0` (vs. LLM `0.0%` det). | Adapts automatically to each agency's baseline null rate without hardcoded per-agency thresholds. |
| **Project B** | `h` Closed < created date | **rule** | `100.0%` det / `0.0%` FA, `213k rows/s`, `\$0`. | Hard temporal invariant; 100% auditable. |
| **Project B** | `i` ZIP inconsistent with borough | **rule** | `100.0%` det / `0.2%` FA, `16k rows/s`, `\$0` (vs. LLM `0.0%` det). | Static NYC prefix map; 0.2% FA from rare boundary ZIPs (e.g., Marble Hill). |
| **Project B** | `j` Complaint Type != Descriptor | **hybrid** (Stat -> LLM) | Stat flags unseen pairs (`100%` det, `14k rows/s`, `\$0`), LLM verifies semantic mismatch (`80.0%` det / `0.0%` FA). | Cuts LLM calls to unseen pairs only; avoids false alarms on rare valid descriptors. |
| **Project B** | `k` Resolution contradicts Status | **hybrid** (Rule -> LLM) | Rule catches overt keywords (`100%` det, `124k rows/s`), LLM reviews flagged/sampled subtle text. | Balances `$0` keyword speed with semantic nuance on ambiguous phrasing. |
| **Project B** | `l` Personal PII in free text | **hybrid** (Rule -> LLM) | Regex pre-filters candidates (`100%` det, `134k rows/s`), LLM filters agency boilerplate (`100%` det / `0.0%` FA vs. 4,535 raw regex hits). | Cuts hybrid pipeline cost to `\$1.80/1M` rows (and `< \$1.50/day` at 50M rows/day with template hashing). |
