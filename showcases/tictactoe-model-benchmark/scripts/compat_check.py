"""Compatibility check (read-only use of Wingman): one structured-output call per candidate model through Wingman's own
OpenRouterProvider and strict_schema, with real agent schemas (RequirementsDoc, Diagnosis). Prints model, validity,
tokens and reported cost. Wingman's code is imported, not modified.

Usage (from backend/): .venv/Scripts/python.exe ../showcases/tictactoe-model-benchmark/scripts/compat_check.py
       ... compat_check.py gemini:gemini-2.5-flash-lite   (other models; writes evidence/compat-check-<model>.json)
"""
import asyncio
import json
import os
import sys
import time

sys.path.insert(0, os.getcwd())
from wingman.config import load_settings  # noqa: E402
from wingman.llm.base import LLMRequest  # noqa: E402
from wingman.llm.openrouter_provider import OpenRouterProvider  # noqa: E402
from wingman.llm.gemini_provider import GeminiProvider  # noqa: E402
from wingman.llm.schema import strict_schema  # noqa: E402
from wingman.models.code import Diagnosis  # noqa: E402
from wingman.models.requirements import RequirementsDoc  # noqa: E402

# (provider, model): OpenRouter blocks Google models on this key (guardrail), so Gemini goes through Wingman's gemini provider
MODELS = [("openrouter", "deepseek/deepseek-v4.1-flash-1017"), ("gemini", "gemini-3-flash-preview"), ("gemini", "gemini-3.1-pro-preview")]
if sys.argv[1:]:
    MODELS = [tuple(a.split(":", 1)) for a in sys.argv[1:]]
CASES = [
    ("analyst", RequirementsDoc, "Write a requirements document for: a 3x3 Tic-Tac-Toe for two players on one device. "
                                 "At most 3 requirements, each with 1-2 acceptance criteria."),
    ("tester", Diagnosis, "A test expected 'X wins' but the page showed 'O wins' after X completed the top row. "
                          "The board code is not shown. Diagnose with classification insufficient_evidence, no files."),
]


async def main() -> None:
    settings = load_settings()
    providers = {"openrouter": OpenRouterProvider(settings.openrouter_api_key, settings.openrouter_base_url),
                 "gemini": GeminiProvider(settings.gemini_api_key)}
    results = []
    for prov, model in MODELS:
        provider = providers[prov]
        for task, schema_model, prompt in CASES:
            started = time.time()
            req = LLMRequest(system="You are a precise assistant. Answer only with JSON matching the schema.",
                             messages=[{"role": "user", "content": prompt}], task=f"compat.{task}",
                             json_schema=strict_schema(schema_model), schema_name=schema_model.__name__,
                             max_tokens=8000, effort="low")
            row = {"provider": prov, "model": model, "schema": schema_model.__name__}
            try:
                resp = await provider.complete(model, req)
                try:
                    schema_model.model_validate_json(resp.text)
                    row["valid"] = True
                except Exception as e:  # invalid against the schema
                    row["valid"] = False
                    row["error"] = str(e)[:200]
                row.update(served_by=resp.model, stop=resp.stop_reason, input_tokens=resp.usage.input_tokens,
                           output_tokens=resp.usage.output_tokens, usd=round(resp.usage.cost_usd, 6), cost_known=resp.usage.cost_known)
            except Exception as e:
                row.update(valid=False, error=f"{type(e).__name__}: {str(e)[:300]}")
            row["seconds"] = round(time.time() - started, 1)
            print(json.dumps(row), flush=True)
            results.append(row)
    name = "compat-check.json" if not sys.argv[1:] else f"compat-check-{'-'.join(m for _, m in MODELS)}.json"
    out = os.path.join(os.path.dirname(__file__), "..", "evidence", name)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump({"checked_at": time.strftime("%Y-%m-%d %H:%M:%S"), "results": results}, open(out, "w"), indent=1)


asyncio.run(main())
