# AI Usage Note

## Tools Used & Purpose
- **AI Coding Assistant (Antigravity / Gemini)**: Used to scaffold the project structure (`AGENTS.md`, Pydantic v2 schemas), draft the 240-case `pytest` suite, implement the 12-fault corruption injector and 3 detector families in Project B, and run/analyze benchmarks.
- **Google Gemini API (`gemini-3.5-flash-lite`)**: Used as the runtime LLM under test for:
  - Project A's Hinglish/plain-language intake parser (`project_a/parser.py`).
  - Project A's Way B (`llm_query_engine.py`) and Way C (`llm_compiled_engine.py`) baselines.
  - Project B's LLM batch-review detector (`project_b/detectors.py`).

## Where the AI Was Wrong & How We Caught It
1. **Way C LLM-Compiled Code (`project_a/generated_rules.py`) — Missing Imports, Schema Mismatch, & Silent Surcharge Bug**:
   - *What went wrong*: On the first compilation, Gemini generated `regime='old'` instead of `'Old'`, omitted required `TaxBreakdown` fields (`chapter_via_deductions`, `marginal_relief_87a`), and on the second compilation used `Literal["Old", "New"]` without `from typing import Literal` (raising `NameError` at import time). Even after fixing the schema prompt, Way C still achieved only **95.0%** accuracy on FY 2024-25 and suffered a **silent ₹42,640 error** at `₹51,75,000` in FY 2025-26 (`₹12,69,840` vs. `₹12,27,200`).
   - *How we caught it*: `ast.parse()` + `importlib` loading caught the `NameError`, Pydantic v2 `BaseModel` validation caught the field/Literal mismatches, and our 240-case `pytest` ground-truth suite + `run_fy25_26_migration_check()` caught the silent arithmetic errors.
2. **Way B LLM Query Engine (`project_a/llm_query_engine.py`) — Silent Arithmetic Drift**:
   - *What went wrong*: Even at `temperature=0.0`, Way B achieved only **20.0%** exact-rupee accuracy on FY 2024-25 and **4/6 silent failures** on FY 2025-26 cliffs (e.g., returning `₹21,840` instead of `₹10,400` at `₹12.85L`).
   - *How we caught it*: Automated comparison against `PORTAL_VERIFIED_CASES` and `rules_engine.py`.
3. **Model Deprecation & Rate-Limit Assumptions**:
   - *What went wrong*: Initial guide prompts referenced `gemini-2.5-flash` (which returned `404 NOT_FOUND` for new keys) and fired back-to-back calls without pacing (hitting `429 RESOURCE_EXHAUSTED` at 15 RPM).
   - *How we caught it*: Live API verification surfaced the exact error payloads, leading us to switch to `gemini-3.5-flash-lite` and build `project_a/gemini_cache.py` with 4.2s pacing, 60s `429` retry, and disk caching.
4. **Parser Over-Cautious False Negatives on 50 Hinglish Prompts (`43/50 = 86.0%`)**:
   - *What went wrong*: On 7 complete prompts (`pl_02`, `pl_05`, `pl_08`, `pl_14`, `pl_16`, `pl_19`, `pl_23`) that omitted `age` or unmentioned deductions, Gemini marked `is_complete=False` and asked `"What is your age?"` instead of using the standard adult baseline (`age=30`) and `0.0` for unmentioned deductions.
   - *How we caught it*: Running the 50-prompt `PLAIN_LANGUAGE_PROMPTS` evaluation (`0` false positives on all 25 ambiguous prompts; all 7 mismatches were conservative false negatives). We kept this conservative behavior as an intentional safety feature and documented it in `RESULTS_A.md`.
