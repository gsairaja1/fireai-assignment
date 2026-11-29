"""Shared Gemini API helper with 15-RPM rate-limit pacing, 429 retry, and disk cache."""

import hashlib
import json
import time
from pathlib import Path
from typing import Any, Optional

from google import genai
from google.genai import types

CACHE_FILE: Path = Path("data/.gemini_cache.json")


def _load_cache() -> dict[str, dict[str, Any]]:
    """Load cached Gemini responses from disk."""
    if CACHE_FILE.exists():
        try:
            return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _save_cache(cache: dict[str, dict[str, Any]]) -> None:
    """Persist cached Gemini responses to disk."""
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    CACHE_FILE.write_text(json.dumps(cache), encoding="utf-8")


def generate_content_cached(
    client: genai.Client,
    model: str,
    contents: str,
    config: types.GenerateContentConfig,
    min_interval: float = 4.2,
    use_cache: bool = True,
) -> tuple[str, int, int, float]:
    """Call Gemini safely under 15-RPM free-tier limits with disk caching.

    Returns:
        Tuple of (response_text, input_tokens, output_tokens, latency_ms).
    """
    sys_inst = str(getattr(config, "system_instruction", "") or "")
    schema_name = str(getattr(config, "response_schema", "") or "")
    cache_key = hashlib.sha256(
        f"{model}|{schema_name}|{sys_inst}|{contents}".encode("utf-8")
    ).hexdigest()

    if use_cache:
        cache = _load_cache()
        if cache_key in cache:
            entry = cache[cache_key]
            return (
                str(entry["text"]),
                int(entry.get("in_tokens", 0)),
                int(entry.get("out_tokens", 0)),
                float(entry.get("latency_ms", 0.0)),
            )

    last_err: Optional[Exception] = None
    for attempt in range(5):
        try:
            if min_interval > 0:
                time.sleep(min_interval)
            t0 = time.perf_counter()
            resp = client.models.generate_content(
                model=model,
                contents=contents,
                config=config,
            )
            latency_ms = (time.perf_counter() - t0) * 1000.0
            usage = getattr(resp, "usage_metadata", None)
            in_tok = int(getattr(usage, "prompt_token_count", 0) or 0)
            out_tok = int(getattr(usage, "candidates_token_count", 0) or 0)
            text = resp.text or ""
            if use_cache and text:
                cache = _load_cache()
                cache[cache_key] = {
                    "text": text,
                    "in_tokens": in_tok,
                    "out_tokens": out_tok,
                    "latency_ms": latency_ms,
                }
                _save_cache(cache)
            return text, in_tok, out_tok, latency_ms
        except Exception as exc:
            last_err = exc
            msg = str(exc)
            if "429" in msg and attempt < 4:
                time.sleep(60.0)
                continue
            is_transient = any(
                k in msg
                for k in ("503", "500", "disconnected", "Timeout", "RemoteProtocolError")
            )
            if is_transient and attempt < 4:
                time.sleep(3.0 * (attempt + 1))
                continue
            raise
    if last_err is not None:
        raise last_err
    raise RuntimeError("Gemini call failed without response.")
