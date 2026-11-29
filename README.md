# Rules vs. LLMs — Fire AI Take-Home Assignment

Reproducible benchmarking suite for **Project A (Indian Income-Tax Engine)** and **Project B (NYC 311 Data-Quality Layer)**.

## One-Command Reproducibility

```powershell
# 1. Create virtual environment & install dependencies
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 2. Add your free-tier Gemini API key to .env
# GEMINI_API_KEY=your_key_here

# 3. Reproduce all tests and benchmarks (Project A + Project B)
python run_all.py
```

## Deliverables
- **Project A Code**: [`project_a/`](project_a/) (`models.py`, `rules_engine.py`, `parser.py`, `llm_query_engine.py`, `llm_compiled_engine.py`, `benchmark_a.py`, `gemini_cache.py`) & [`tests/test_project_a.py`](tests/test_project_a.py) (240 test cases + 50 Hinglish/ambiguous prompts)
- **Project A Results**: [`RESULTS_A.md`](RESULTS_A.md)
- **Project B Code**: [`project_b/`](project_b/) (`profile_raw.py`, `injector.py`, `detectors.py`, `hybrid_pipeline.py`, `schema_contracts.py`, `benchmark_b.py`) & [`tests/test_project_b.py`](tests/test_project_b.py)
- **Project B Results & Scale Design**: [`RESULTS_B.md`](RESULTS_B.md) & [`project_b/SCALE_AND_DESIGN.md`](project_b/SCALE_AND_DESIGN.md)
- **Decision Matrix**: [`DECISION_MATRIX.md`](DECISION_MATRIX.md)
- **AI Usage Note**: [`AI_USAGE.md`](AI_USAGE.md)
