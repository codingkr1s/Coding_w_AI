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
        elif request.task.endswith(".assistant"):
            text = _assistant_answer(request)
        elif request.task.startswith("analyst.assist.") or request.task in ("analyst.suggest", "analyst.review"):
            text = _requirements_assist(request)
        else:
            text = _bundle(request) or _fixture(request)
        return LLMResponse(text=text, stop_reason="end_turn", usage=Usage(), model="mock:fixtures")


def _fixture(request: LLMRequest) -> str:
    for suffix in (".json", ".md"):
        path = FIXTURES / f"{request.task}{suffix}"
        if path.exists():
            return path.read_text(encoding="utf-8")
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
    if task.startswith("developer.") and task not in ("developer.revise", "developer.edit"):
        layer = task.split(".", 1)[1]
        paths = _LAYER_FILES.get(layer, [f"taskflow/{layer}.py"])
        if all((BUNDLE / p).exists() for p in paths):
            return json.dumps({"files": [{"path": p, "content": _read(p), "elements": []} for p in paths], "deviations": []})
    if task == "tester.suite":
        files = [{"path": p.relative_to(BUNDLE).as_posix(), "content": p.read_text(encoding="utf-8")}
                 for p in sorted((BUNDLE / "tests").rglob("test_*.py"))]
        return json.dumps({"files": files, "notes": "Canned TaskFlow suite (mock mode)."})
    if task == "tester.improve":
        # Mock behaviour: one canned TaskFlow API test with criterion markers, written to the module the prompt names.
        text = request.messages[-1]["content"]
        target = re.search(r"Return exactly one file, (\S+?)\.?\n", text)
        path = target.group(1) if target else "tests/integration/test_quality.py"
        content = ('"""(mock) Tests written to close verification gaps."""\nimport pytest\nfrom fastapi.testclient import TestClient\n\n'
                   'from taskflow.main import create_app\n\n\n@pytest.mark.requirement("REQ-1")\n@pytest.mark.criterion("REQ-1", 1)\n'
                   'def test_create_task_over_http_returns_201(tmp_path):\n'
                   '    client = TestClient(create_app(str(tmp_path / "q.db")))\n'
                   '    response = client.post("/tasks", json={"title": "Write report"})\n'
                   '    assert response.status_code == 201 and response.json()["title"] == "Write report"\n')
        return json.dumps({"files": [{"path": path, "content": content}], "notes": "(mock) one API test for REQ-1 criterion 1."})
    if task.endswith(".tools"):
        # Mock agents gather no evidence: they answer "done" at once (no tool call is ever fabricated).
        return json.dumps({"tool": "done", "args_json": "{}"})
    if task == "tester.diagnose":
        # Mock behaviour: compare the files the Tester was shown with the reference TaskFlow modules and restore the
        # ones that differ. (A real model reasons from the failing tests and requirements instead.)
        text = request.messages[-1]["content"]
        shown = re.search(r"### Source on the failing path[^\n]*\n(.*?)(?=\n### |\Z)", text, re.S)
        changed = []
        for path, body in re.findall(r"#### (\S+)\n(.*?)(?=\n#### |\Z)", shown.group(1) if shown else "", re.S):
            ref = BUNDLE / path
            if not (path.startswith("taskflow/") and ref.exists()):
                continue
            reference = ref.read_text(encoding="utf-8")
            # the shown source is excerpts (whole definitions, numbered lines): one not in the reference differs
            for chunk in body.split("\n...\n"):
                if chunk.lstrip().startswith("# module header"):
                    continue
                excerpt = re.sub(r"^ *\d+\| ?", "", chunk, flags=re.M).strip()
                if excerpt and excerpt not in reference:
                    changed.append(path)
                    break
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
    """Keyword routing so mock mode can still exercise every conversation path (a real model reads the context)."""
    phase = re.search(r"Current phase: (\w+)", prompt)
    message = prompt.rsplit("Developer message:", 1)[-1].strip().lower()
    target = "analyst" if phase and phase.group(1) == "requirements" else "architect"
    requests: list[str] = []
    question = message.endswith("?") or message.startswith(("why", "what", "how", "explain", "which", "is ", "does ", "did "))
    if re.search(r"\b(approve|lgtm)\b", message) and not question:
        intent = "approve"
    elif len(message) < 3 or (re.fullmatch(r"[a-z]{4,}(\s+\d+)?", message) and len(re.findall(r"[aeiou]", message)) <= 1):
        intent = "unclear"
    elif re.search(r"\b(weather|football|recipe)\b", message):
        intent = "out_of_scope"
    elif re.fullmatch(r"(hi|hello|thanks|thank you)[.!]?", message):
        intent = "other"
    elif question:
        intent = "question"
    else:
        intent = "change"
        parts = [p.strip(" .") for p in re.split(r";|\band also\b", message) if p.strip(" .")]
        requests = parts if len(parts) > 1 else []
    topics = [("runtime", r"\b(command|exit code|preview)\b"), ("changes", r"\bch-\d+\b|change request"),
              ("budget", r"\b(cost|costs|budget|spent|ai calls?)\b"), ("deploy", r"\b(docker|deploy\w*|container)\b"),
              ("maintenance", r"\b(drift|out of sync|reconcil\w*)\b"),
              ("verification", r"\b(coverage|not verified|acceptance criteria|verification)\b"),
              ("tests", r"\b(tests?|failing|failures?|traceback)\b"),
              ("code", r"\b(method|function|source|implementation|code)\b|\.py\b"),
              ("traceability", r"\b(trace\w*|linked|links?)\b"), ("project", r"\b(blocking|next step|status)\b"),
              ("requirements", r"\breq-\d+\b|\brequirements?\b"), ("design", r"\b(class|uml|design|decision|diagram)\b")]
    topic = next((t for t, rx in topics if re.search(rx, message)), "none") if intent == "question" else "none"
    return {"target": target, "intent": intent, "restated": message, "topic": topic, "requests": requests,
            "clarification": "(mock) Which artefact do you mean, and do you want an explanation or a change?"
            if intent == "unclear" else ""}


def _assistant_answer(request: LLMRequest) -> str:
    """A deterministic stand-in for a grounded answer: it names the evidence it was given (and what was missing), so
    the UI and the tests can see what the specialist would have read. It is not an analysis."""
    text = request.messages[-1]["content"]
    blocks = re.findall(r"### Evidence: (.+?)\n<<<data\n(.*?)\ndata>>>", text, re.S)
    agent = request.task.split(".")[0]
    first = lambda body: (body.strip().splitlines() or [""])[0][:160]   # noqa: E731
    used = [f"- **{t}**: {first(b)}" for t, b in blocks if "(NOT AVAILABLE)" not in t]
    missing = [f"{t.replace(' (NOT AVAILABLE)', '')}: {first(b)}" for t, b in blocks if "(NOT AVAILABLE)" in t]
    return (f"(mock {agent}) Answer based on the evidence Wingman retrieved:\n" + "\n".join(used)
            + ("\n\nNot available: " + "; ".join(missing) if missing else ""))


def _requirements_assist(request: LLMRequest) -> str:
    """Mock answers for the P1 assistant. They are computed from the document in the prompt (so ids and wording match
    the project) but are NOT a real review: this exists to exercise the UI and the accept/reject flow offline."""
    text = request.messages[-1]["content"]
    focus = re.search(r"### Requirement in focus\n```json\n(.*?)\n```", text, re.S)
    req = json.loads(focus.group(1)) if focus else None
    task = request.task
    if task == "analyst.suggest" and req:
        improved = {**req, "statement": req["statement"].rstrip(".") + ", and tell the user clearly when it cannot be done.",
                    "acceptance_criteria": [*req["acceptance_criteria"],
                                            "Given the action fails, when the user retries, then an understandable message explains what went wrong."]}
        return json.dumps({"requirement": improved, "rationale": "(mock) Added a failure case so the behaviour can be tested when something goes wrong."})
    if task == "analyst.review":
        doc = json.loads(re.search(r"### Requirements document\n```json\n(.*?)\n```", text, re.S).group(1))
        thin = next((r for r in doc["requirements"] if len(r["acceptance_criteria"]) < 2), None) or doc["requirements"][0]
        fixed = {**thin, "acceptance_criteria": [*thin["acceptance_criteria"], "Given invalid input, when the user submits, then nothing is saved and the problem is explained."]}
        return json.dumps({"summary": "(mock) Mostly sound; one requirement could be tested more thoroughly.",
                           "issues": [{"kind": "missing_criteria", "severity": "medium", "title": f"{thin['id']} lacks a failure case",
                                       "explanation": "(mock) Only the happy path is described, so nobody could test what happens on invalid input.",
                                       "requirement_ids": [thin["id"]], "fix": [fixed]}]})
    rid = req["id"] if req else "this requirement"
    mode = task.rsplit(".", 1)[-1]
    body = {"explain": f"(mock) {rid} says: {req['statement']}" if req else "(mock) explanation",
            "check": f"(mock) For {rid}, check what happens with empty or invalid input and whether the criteria cover it.",
            "impact": f"(mock) Changing {rid} would affect anything that reuses it, and the design, code and tests derived from it would be marked out of date."}
    return body.get(mode, f"(mock) Regarding {rid}: I would look at its acceptance criteria first.")
