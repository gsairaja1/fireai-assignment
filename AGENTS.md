# AGENTS.md — Project A: Indian Income-Tax Engine

## Project Scope & System Boundaries
- **Runtime**: CLI benchmarking framework in Python 3.10+ (`python project_a/benchmark_a.py` and `pytest`).
- **No Web UI / No Database / No Auth**: Inputs are parsed in memory; calculation traces live in memory.
- **Core Goal**: Evaluate three architectures — **Way A** (Hybrid: LLM Parser + Deterministic Python Rules), **Way B** (LLM at Query Time), and **Way C** (LLM-Compiled Python Code) — across FY 2024-25 and FY 2025-26.

## Mandatory Coding Guidelines
1. **Strict Python 3.10+ Type Hints**: Every function signature, method, and module-level constant must include explicit type annotations (`float`, `int`, `bool`, `str`, `Optional[...]`, `list[...]`, `dict[...]`).
2. **Pydantic v2 Schemas**: All data transfer objects (`TaxInput`, `TaxBreakdown`, `TaxResult`, `ExtractedPayload`) must be Pydantic v2 `BaseModel` classes with explicit field types, defaults, and validation constraints. Never pass raw untyped dictionaries between modules.
3. **Currency & Numeric Precision**:
   - Zero tolerance for implicit numeric conversions.
   - Currency calculations must use clean exact floats or integer-rounded rupee values (`round(...)` / Section 288B rounding to nearest rupee or exact rupee checks as required by the test suite).
   - Never silently coerce `None` to `0` for critical tax fields during parsing.
4. **Pure, Deterministic, Modular Functions**:
   - Tax calculation functions in `rules_engine.py` must be pure and deterministic (no network calls, no random state, no global mutable state, no side effects).
   - Separate slab computation, HRA exemption, Chapter VI-A deductions, Section 87A rebate + marginal relief, surcharge + marginal relief, and Health & Education Cess into small, single-purpose helper functions.
5. **Legal & Statutory Docstrings**:
   - Every tax calculation function and constant must include a concise docstring citing the exact Income Tax Act, 1961 section (e.g., Section 10(13A) for HRA, Section 16(ia) for Standard Deduction, Section 80C/80CCD(1B)/80D, Section 24(b), Section 87A, Section 115BAC for New Regime) and Finance Act year.
6. **Parser Guardrails (No Guessing)**:
   - When critical fields are missing, ambiguous, or contradictory (e.g., `rent_paid > 0` without `is_metro`, or `sec_80d` for parents without parent age / senior citizen status), `is_complete` must be `False`, `parsed_input` must be `None`, and `clarifying_question` must ask for the missing information.
