"""Way C: LLM-Compiled Python Tax Calculation Engine.

Sends the statutory tax rules text to Gemini once to synthesize a standalone
Python module (`project_a/generated_rules.py`) containing
`calculate_tax_compiled(input_data: TaxInput) -> TaxResult`, validates its
syntax, and dynamically loads and executes it locally at $0 per query.
"""

import ast
import importlib.util
import os
import re
import time
from pathlib import Path
from typing import Callable, Optional

from dotenv import load_dotenv
from google import genai
from google.genai import types

from project_a.llm_query_engine import (
    STATUTORY_RULES_FY_2024_25,
    STATUTORY_RULES_FY_2025_26,
)
from project_a.models import TaxInput, TaxResult

load_dotenv()

MODEL_ID: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
DEFAULT_GENERATED_PATH: Path = Path(__file__).resolve().parent / "generated_rules.py"
DEFAULT_GENERATED_2025_26_PATH: Path = Path(__file__).resolve().parent / "generated_rules_2025_26.py"
MODELS_PATH: Path = Path(__file__).resolve().parent / "models.py"


def _get_genai_client() -> genai.Client:
    """Create a configured Gemini client from environment variables."""
    api_key: Optional[str] = os.getenv("GEMINI_API_KEY")
    if not api_key or api_key == "your_gemini_api_key_here":
        raise RuntimeError("GEMINI_API_KEY is missing or unset in .env.")
    return genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=60_000))


def _strip_code_fences(raw_text: str) -> str:
    """Strip Markdown ```python ... ``` fences if present."""
    cleaned = raw_text.strip()
    match = re.search(r"```(?:python)?\s*(.*?)```", cleaned, flags=re.DOTALL)
    if match:
        return match.group(1).strip() + "\n"
    return cleaned + "\n"


def compile_rules_with_llm(
    rules_text: str = STATUTORY_RULES_FY_2024_25,
    output_path: Path = DEFAULT_GENERATED_PATH,
    force_recompile: bool = False,
    client: Optional[genai.Client] = None,
) -> tuple[Path, int, int, float]:
    """Ask Gemini once to synthesize `generated_rules.py` from statutory rules.

    Returns:
        Tuple of (output_path, input_tokens, output_tokens, compile_latency_ms).
    """
    if output_path.exists() and not force_recompile:
        return output_path, 0, 0, 0.0

    active_client = client or _get_genai_client()
    models_source = MODELS_PATH.read_text(encoding="utf-8")
    prompt = f"""Write a complete, standalone Python 3.10+ module implementing Indian Income-Tax calculation.

REQUIREMENTS:
1. Import `TaxBreakdown`, `TaxInput`, `TaxResult` from `project_a.models` (exact definitions shown below), and import any `typing` types you use (`Literal`, `Optional`, etc.).
2. Define `def calculate_tax_compiled(input_data: TaxInput) -> TaxResult:` as the entry point.
3. Use the EXACT field names and Literal values from `project_a/models.py`:
   - `TaxBreakdown`: `regime` MUST be `"Old"` or `"New"` (capitalized!), `gross_salary`, `standard_deduction`, `hra_exemption`, `chapter_via_deductions`, `sec_24b_deduction`, `net_taxable_income`, `slab_tax`, `rebate_87a`, `marginal_relief_87a`, `tax_after_rebate`, `surcharge`, `surcharge_marginal_relief`, `health_education_cess`, `total_tax`.
   - `TaxResult`: `financial_year`, `old_regime`, `new_regime`, `recommended_regime` (`"Old"`, `"New"`, or `"Equal"`), `tax_savings`, `trace` (`{{"old_regime": {{...}}, "new_regime": {{...}}}}`).
4. Implement EVERY rule below accurately, including Standard Deduction, HRA min() exemption, Chapter VI-A caps, Section 24(b), Old & New slabs, Section 87A rebate + marginal relief, Surcharge + surcharge marginal relief at 50L/1Cr/2Cr/5Cr, and 4% Health & Education Cess.
5. Output ONLY valid Python code (no prose outside Python comments/docstrings).

EXACT `project_a/models.py` SCHEMA:
```python
{models_source}
```

STATUTORY RULES:
{rules_text}
"""
    start = time.perf_counter()
    last_err: Optional[Exception] = None
    response = None
    for attempt in range(4):
        try:
            response = active_client.models.generate_content(
                model=MODEL_ID,
                contents=prompt,
                config=types.GenerateContentConfig(temperature=0.0),
            )
            break
        except Exception as exc:
            last_err = exc
            msg = str(exc)
            is_transient = any(
                k in msg for k in ("503", "429", "500", "disconnected", "Timeout", "RemoteProtocolError")
            )
            if is_transient and attempt < 3:
                time.sleep(2.0 * (attempt + 1))
                continue
            raise
    if response is None and last_err is not None:
        raise last_err
    latency_ms = (time.perf_counter() - start) * 1000.0

    usage = getattr(response, "usage_metadata", None)
    input_tokens = int(getattr(usage, "prompt_token_count", 0) or 0)
    output_tokens = int(getattr(usage, "candidates_token_count", 0) or 0)

    source_code = _strip_code_fences(response.text or "")
    # Validate Python syntax before writing to disk
    ast.parse(source_code)
    output_path.write_text(source_code, encoding="utf-8")
    return output_path, input_tokens, output_tokens, latency_ms


def load_compiled_calculator(
    module_path: Path = DEFAULT_GENERATED_PATH,
) -> Callable[[TaxInput], TaxResult]:
    """Dynamically import `calculate_tax_compiled` from the synthesized module."""
    if not module_path.exists():
        raise FileNotFoundError(
            f"Compiled rules file not found at {module_path}. Call compile_rules_with_llm() first."
        )
    spec = importlib.util.spec_from_file_location("project_a.generated_rules", str(module_path))
    if spec is None or spec.loader is None:
        raise ImportError(f"Unable to load module spec from {module_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    fn = getattr(module, "calculate_tax_compiled", None)
    if not callable(fn):
        raise AttributeError(f"{module_path} does not define callable `calculate_tax_compiled`")
    return fn


def calculate_tax_compiled(
    input_data: TaxInput,
    module_path: Optional[Path] = None,
    auto_compile: bool = True,
) -> TaxResult:
    """Execute the LLM-compiled Python tax engine (Way C)."""
    if module_path is None:
        if input_data.financial_year == "2025-26":
            target_path = DEFAULT_GENERATED_2025_26_PATH
            rules = STATUTORY_RULES_FY_2025_26
        else:
            target_path = DEFAULT_GENERATED_PATH
            rules = STATUTORY_RULES_FY_2024_25
    else:
        target_path = module_path
        rules = STATUTORY_RULES_FY_2024_25

    if auto_compile and not target_path.exists():
        compile_rules_with_llm(rules_text=rules, output_path=target_path)
    fn = load_compiled_calculator(module_path=target_path)
    return fn(input_data)
