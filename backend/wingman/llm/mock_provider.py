"""Canned answers for offline development, UI work and automated tests.

Answers come from llm/fixtures/<task>.json (or .md for free-text tasks). Unknown
structured tasks get the smallest valid instance of the requested schema.
"""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

from .base import LLMRequest, LLMResponse, Usage
from .schema import minimal_instance

FIXTURES = Path(__file__).parent / "fixtures"


class MockProvider:
    name = "mock"

    def __init__(self, delay: float = 0.4):
        self.delay = delay

    async def status(self) -> tuple[bool, str]:
        return True, "canned demo answers"

    async def complete(self, model: str, request: LLMRequest) -> LLMResponse:
        await asyncio.sleep(self.delay)
        if request.task == "coordinator.route":
            text = json.dumps(_route(request.messages[-1]["content"]))
        else:
            text = _bundle(request) or _fixture(request)
        return LLMResponse(text=text, stop_reason="end_turn", usage=Usage(), model="mock:fixtures")


def _fixture(request: LLMRequest) -> str:
    for suffix in (".json", ".md"):
        path = FIXTURES / f"{request.task}{suffix}"
        if path.exists():
            return path.read_text()
    if request.json_schema:
        return json.dumps(minimal_instance(request.json_schema))
    return f"(mock answer for task '{request.task}')"


# The mock "Developer", "Tester" and "DevOps" answer with the reference TaskFlow project in fixtures/taskflow/.
# This is a canned demo (it matches the canned TaskFlow design) and is never used for real LLM runs.
BUNDLE = FIXTURES / "taskflow"
_LAYER_FILES = {"entrypoint": ["taskflow/__init__.py", "taskflow/main.py", "requirements.txt", "README.md"]}


def _read(rel: str) -> str:
    return (BUNDLE / rel).read_text(encoding="utf-8")


def _bundle(request: LLMRequest) -> str | None:
    task = request.task
    if task.startswith("developer.") and task != "developer.revise":
        layer = task.split(".", 1)[1]
        paths = _LAYER_FILES.get(layer, [f"taskflow/{layer}.py"])
        if all((BUNDLE / p).exists() for p in paths):
            return json.dumps({"files": [{"path": p, "content": _read(p), "elements": []} for p in paths], "deviations": []})
    if task == "tester.suite":
        files = [{"path": p.relative_to(BUNDLE).as_posix(), "content": p.read_text(encoding="utf-8")}
                 for p in sorted((BUNDLE / "tests").rglob("test_*.py"))]
        return json.dumps({"files": files, "notes": "Canned TaskFlow suite (mock mode)."})
    if task == "tester.tools":
        return json.dumps({"tool": "done", "path": ""})
    if task == "tester.diagnose":
        # Mock behaviour: compare the files the Tester was shown with the reference TaskFlow modules and restore the
        # ones that differ. (A real model reasons from the failing tests and requirements instead.)
        text = request.messages[-1]["content"]
        shown = re.search(r"### Files you looked at\n(.*)", text, re.S)
        changed = []
        for path, body in re.findall(r"#### (\S+)\n(?:```python\n)?(.*?)(?=\n#### |\Z)", shown.group(1) if shown else "", re.S):
            ref = BUNDLE / path
            if path.startswith("taskflow/") and ref.exists() and body.strip().removesuffix("```").strip() != ref.read_text(encoding="utf-8").strip():
                changed.append(path)
        if changed:
            return json.dumps({"classification": "code_defect", "explanation": "(mock) " + ", ".join(changed)
                               + " differ from the reference implementation; restoring them.", "suspect_files": changed,
                               "fix_summary": "Restore " + ", ".join(changed),
                               "files": [{"path": p, "content": _read(p), "elements": []} for p in changed]})
        return json.dumps({"classification": "environment", "explanation": "(mock) no shown TaskFlow module differs from the reference.",
                           "suspect_files": [], "fix_summary": "none", "files": []})
    if task == "devops.plan":
        return json.dumps({"entrypoint": "taskflow.main:app", "kind": "asgi", "port": 8000, "health_path": "/health",
                           "env_vars": ["TASKFLOW_DB"], "env_defaults": ["TASKFLOW_DB=/data/taskflow.db"], "data_dir": "/data", "smoke_command": ""})
    return None


def _route(prompt: str) -> dict:
    """Keyword routing so mock mode can still exercise every conversation path."""
    phase = re.search(r"Current phase: (\w+)", prompt)
    message = prompt.rsplit("Developer message:", 1)[-1].strip().lower()
    target = "analyst" if phase and phase.group(1) == "requirements" else "architect"
    if re.search(r"\b(approve|looks good|lgtm)\b", message):
        intent = "approve"
    elif message.endswith("?") or message.startswith(("why", "what", "how", "explain")):
        intent = "question"
    else:
        intent = "change"
    return {"target": target, "intent": intent, "restated": message}
