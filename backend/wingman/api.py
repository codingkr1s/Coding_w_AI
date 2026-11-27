"""HTTP API for the web UI. Long-running agent work runs in the background and
reports progress through the Server-Sent Events stream /api/projects/{id}/events."""

from __future__ import annotations

import asyncio
import json
import re

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from . import __version__
from .config import REPO_ROOT, Settings, load_settings
from .llm import LLMRouter
from .models.design import DesignModel
from .models.code import CodeManifest, DeployReport, DriftReport, Proposal, TestReport
from .models.requirements import Clarifications, RequirementsDoc
from .models.requirements_ai import AiReview, Suggestions
from .models.review import ReviewReport
from .models.testing import PreflightReport
from .api_observability import fallback_view, register as register_observability
from .changes import ChangeError, blocker_of
from .orchestrator import BusyError, Orchestrator, SuggestionError
from .store import EventBus, Project, ProjectStore
from .tools.codewriter import CodeWriter, UnsafePathError
from .tools.plantuml import PlantUMLRenderer
from .tools.uml import render_views


class CreateProject(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(min_length=10, max_length=8000)


ChatView = Literal["overview", "requirements", "design", "review", "code", "tests", "deploy", "preview", "maintenance",
                   "changes", "blueprint", "verify", "evidence", "activity"]


class ChatContext(BaseModel):
    """What the developer is looking at when they write: a hint, never proof. The orchestrator checks every id
    against the project (assistant.resolve_focus) and reads the artefacts itself; a file must be one of the app's."""
    requirement_id: str | None = Field(default=None, pattern=r"^REQ-\d+$")
    view: ChatView | None = None
    element: str | None = Field(default=None, max_length=200, pattern=r"^[\w:./ -]+$")
    file: str | None = Field(default=None, max_length=300, pattern=r"^[\w./-]+$")
    symbol: str | None = Field(default=None, max_length=120, pattern=r"^[A-Za-z_]\w*(\.[A-Za-z_]\w*)?$")
    change_id: str | None = Field(default=None, pattern=r"^CH-\d+$")
    failure_group: str | None = Field(default=None, max_length=300)


class ApplyIn(BaseModel):
    override_reason: str | None = Field(default=None, max_length=500)


class ChatIn(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    context: ChatContext | None = None

    @field_validator("text")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("The message is empty.")
        return value


class AssistIn(BaseModel):
    action: str = Field(pattern="^(explain|check|suggest|impact)$")
    requirement_id: str = Field(pattern=r"^REQ-\d+$")
    text: str | None = Field(default=None, max_length=2000)


class AnswerIn(BaseModel):
    question_id: str
    answer: str = ""


class AnswersIn(BaseModel):
    answers: list[AnswerIn]


class ApproveIn(BaseModel):
    phase: str
    override_reason: str | None = Field(default=None, max_length=500)


class RepairIn(BaseModel):
    repair_ids: list[str] = Field(min_length=1, max_length=50)


class FixIssuesIn(BaseModel):
    group_keys: list[str] = Field(min_length=1, max_length=50)


class FixTestsIn(BaseModel):
    group_keys: list[str] = Field(default_factory=list, max_length=50)   # empty: every failure group, shared causes first
    decision: str | None = None        # answer to an ambiguity of ONE group: "code" (the test is right) | "tests"


class DiagnoseIn(BaseModel):
    group_keys: list[str] = Field(default_factory=list, max_length=50)   # empty: every failure the Tester can diagnose


class GenerateIn(BaseModel):
    overwrite: bool = False          # also overwrite files the developer edited (after reviewing the conflicts)
    override_reason: str | None = Field(default=None, max_length=500)
    replace_repaired: bool = False   # code only: also regenerate files that hold an accepted repair (default: kept)


class FileIn(BaseModel):
    content: str = Field(max_length=400_000)


class ReconcileIn(BaseModel):
    direction: str = Field(pattern="^(code_to_design|design_to_code|defer)$")
    accept: list[str] | None = None


class ChangeIn(BaseModel):
    text: str = Field(min_length=3, max_length=4000)


class ImpactIn(BaseModel):
    seeds: list[str] = Field(min_length=1, max_length=20)


class ChangeCreateIn(BaseModel):
    kind: str = Field(pattern="^(auto|requirement|design|code|bug|tests|edit)$")
    text: str = Field(min_length=3, max_length=4000)
    file: str = Field(default="", max_length=400)


class RunTestsIn(BaseModel):
    force: bool = False          # run although the preflight reports a blocking problem


class DeclareIn(BaseModel):
    distribution: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    code_version: int


class FindingStatusIn(BaseModel):
    status: str = Field(pattern="^(accepted|open)$")
    reason: str = Field(default="", max_length=500)


class ChangeRetargetIn(BaseModel):
    kind: str = Field(pattern="^(requirement|design|code|bug|tests|edit)$")
    file: str = Field(default="", max_length=400)


class ChangeRejectIn(BaseModel):
    keep_applied: bool = False      # at the code gate: keep the requirements/design already written (else restored)


class ChangeApproveIn(BaseModel):
    resolution: str | None = Field(default=None, pattern="^(code_to_design|design_to_code|defer|close|propose_code|keep_code)$")


class ReanalyzeIn(BaseModel):
    fresh: bool = False      # ignore cached AI answers (an explicit "try again"); costs new calls


class MutationIn(BaseModel):
    limit: int = Field(default=10, ge=1, le=40)


class MutantVerdictIn(BaseModel):
    verdict: str = Field(pattern="^(equivalent|gap)$")
    reason: str = Field(min_length=5, max_length=500)


class BudgetIn(BaseModel):
    max_calls_per_operation: int | None = Field(default=None, ge=1, le=1000)
    max_calls_per_project: int | None = Field(default=None, ge=1, le=100_000)
    max_tokens_per_project: int | None = Field(default=None, ge=1000, le=1_000_000_000)
    max_usd_per_project: float | None = Field(default=None, ge=0.01, le=10_000)


def create_app(settings: Settings | None = None, router: LLMRouter | None = None) -> FastAPI:
    settings = settings or load_settings()
    store = ProjectStore(settings.workspace)
    bus = EventBus()
    router = router or LLMRouter(settings)
    renderer = PlantUMLRenderer(settings.plantuml_url, settings.plantuml_public_fallback)
    orchestrator = Orchestrator(settings, store, bus, router, renderer)

    app = FastAPI(title="Wingman", version=__version__)
    app.state.orchestrator = orchestrator
    orchestrator.recover_interrupted()

    @app.exception_handler(SuggestionError)
    async def suggestion_handler(_: Request, exc: SuggestionError) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.exception_handler(ChangeError)
    async def change_handler(_: Request, exc: ChangeError) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.exception_handler(BusyError)
    async def busy_handler(_: Request, exc: BusyError) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    def project_or_404(project_id: str) -> Project:
        try:
            return store.get(project_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="Project not found") from None

    from .tests_authoring import register as register_test_authoring
    register_test_authoring(app, orchestrator, project_or_404)
    from .api_runtime import register as register_runtime
    register_runtime(app, orchestrator, project_or_404)

    @app.get("/api/health")
    async def health() -> dict:
        return {
            "version": __version__,
            "mock": settings.force_mock,
            "providers": await router.provider_status(),
            "agents": router.agent_models(),
            "plantuml": await renderer.health(),
        }

    @app.get("/api/projects")
    async def list_projects() -> list[dict]:
        return [meta.model_dump() for meta in store.list()]

    @app.post("/api/projects", status_code=201)
    async def create_project(body: CreateProject) -> dict:
        project = store.create(body.name, body.description)
        orchestrator.start_project(project.id)
        return project.meta().model_dump()

    @app.get("/api/projects/{project_id}")
    async def get_project(project_id: str) -> dict:
        project = project_or_404(project_id)
        return {
            "meta": project.meta().model_dump(),
            "busy": orchestrator.is_busy(project_id),
            "pending_questions": orchestrator.pending_questions(project),
            "alignment": orchestrator.alignment_of(project),
        }

    @app.get("/api/projects/{project_id}/chat")
    async def get_chat(project_id: str) -> list[dict]:
        return project_or_404(project_id).chat()

    @app.post("/api/projects/{project_id}/chat", status_code=202)
    async def post_chat(project_id: str, body: ChatIn) -> dict:
        project_or_404(project_id)
        orchestrator.developer_message(project_id, body.text.strip(),
                                       body.context.model_dump() if body.context else None)
        return {"accepted": True}

    @app.get("/api/projects/{project_id}/design/proposals")
    async def get_design_proposals(project_id: str) -> list[dict]:
        return orchestrator.design_proposals(project_or_404(project_id))

    @app.post("/api/projects/{project_id}/design/proposals/{proposal_id}/{decision}", status_code=202)
    async def resolve_design_proposal(project_id: str, proposal_id: str, decision: Literal["accept", "reject"]) -> dict:
        project_or_404(project_id)
        try:
            orchestrator.resolve_design_proposal(project_id, proposal_id, decision == "accept")
        except KeyError:
            raise HTTPException(status_code=404, detail=f"There is no design proposal {proposal_id}.")
        return {"accepted": True}

    @app.post("/api/projects/{project_id}/answers", status_code=202)
    async def post_answers(project_id: str, body: AnswersIn) -> dict:
        project = project_or_404(project_id)
        if not orchestrator.pending_questions(project):
            raise HTTPException(status_code=409, detail="There are no open questions.")
        orchestrator.submit_answers(project_id, [a.model_dump() for a in body.answers])
        return {"accepted": True}

    @app.post("/api/projects/{project_id}/approve", status_code=202)
    async def approve(project_id: str, body: ApproveIn) -> dict:
        project_or_404(project_id)
        orchestrator.approve(project_id, body.phase, body.override_reason)
        return {"accepted": True}

    @app.post("/api/projects/{project_id}/propagate", status_code=202)
    async def propagate(project_id: str) -> dict:
        project_or_404(project_id)
        orchestrator.propagate(project_id)
        return {"accepted": True}

    @app.get("/api/projects/{project_id}/requirements")
    async def get_requirements(project_id: str) -> dict:
        project = project_or_404(project_id)
        doc = project.read("requirements", RequirementsDoc)
        clar = project.read("clarifications", Clarifications)
        version = project.meta().versions.get("requirements", 0)
        suggestions = project.read("suggestions", Suggestions) or Suggestions()
        review = project.read("airreview", AiReview)
        if review and review.status == "in_progress" and not orchestrator.is_busy(project_id):
            review = review.model_copy(update={"status": "failed", "error": "The review was interrupted."})
        return {
            "document": doc.model_dump() if doc else None,
            "clarifications": clar.model_dump() if clar else None,
            "version": version,
            "next_id": f"REQ-{orchestrator.next_requirement_number(project)}",
            # Pending suggestions made against an older version are reported as outdated and cannot be applied.
            "suggestions": [
                {**i.model_dump(), "status": "outdated" if i.status == "pending" and i.base_version != version else i.status}
                for i in suggestions.items
            ],
            "ai_review": review.model_dump() if review else None,
        }

    @app.post("/api/projects/{project_id}/requirements/assist", status_code=202)
    async def requirements_assist(project_id: str, body: AssistIn) -> dict:
        project_or_404(project_id)
        orchestrator.assist(project_id, body.action, body.requirement_id, body.text)
        return {"accepted": True}

    @app.post("/api/projects/{project_id}/requirements/review", status_code=202)
    async def requirements_review(project_id: str) -> dict:
        project_or_404(project_id)
        orchestrator.review_requirements(project_id)
        return {"accepted": True}

    @app.post("/api/projects/{project_id}/requirements/suggestions/{suggestion_id}/{decision}")
    async def resolve_suggestion(project_id: str, suggestion_id: str, decision: str) -> dict:
        project_or_404(project_id)
        if decision not in ("accept", "reject"):
            raise HTTPException(status_code=404, detail="Unknown decision")
        try:
            return {"version": orchestrator.resolve_suggestion(project_id, suggestion_id, decision == "accept")}
        except KeyError:
            raise HTTPException(status_code=404, detail="Suggestion not found") from None

    @app.post("/api/projects/{project_id}/requirements/review/issues/{issue_id}/{decision}")
    async def resolve_issue(project_id: str, issue_id: str, decision: str) -> dict:
        project_or_404(project_id)
        if decision not in ("accept", "dismiss"):
            raise HTTPException(status_code=404, detail="Unknown decision")
        try:
            return {"version": orchestrator.resolve_issue(project_id, issue_id, decision == "accept")}
        except KeyError:
            raise HTTPException(status_code=404, detail="Finding not found") from None

    @app.put("/api/projects/{project_id}/requirements")
    async def put_requirements(project_id: str, doc: RequirementsDoc) -> dict:
        project_or_404(project_id)
        return {"version": orchestrator.edit_requirements(project_id, doc)}

    @app.get("/api/projects/{project_id}/design")
    async def get_design(project_id: str) -> dict:
        project = project_or_404(project_id)
        design = project.read("design", DesignModel)
        review = project.read("review", ReviewReport)
        views = render_views(design) if design else []
        return {
            "model": design.model_dump() if design else None,
            "review": review.model_dump() if review else None,
            "version": project.meta().versions.get("design", 0),
            "views": [{"name": v.name, "title": v.title, "kind": v.kind, "source": v.source} for v in views],
            "quality": quality.model_dump() if (quality := orchestrator.design_quality(project)) else None,
        }

    @app.post("/api/projects/{project_id}/design/repairs", status_code=202)
    async def repair_design(project_id: str, body: RepairIn) -> dict:
        """Apply deterministic repairs (no LLM). Repairs are recomputed on the server; ids that no longer apply 404."""
        project_or_404(project_id)
        try:
            orchestrator.repair_design(project_id, body.repair_ids)
        except KeyError as e:
            raise HTTPException(status_code=404, detail=f"Repair no longer applies: {e}") from None
        return {"accepted": True}

    @app.post("/api/projects/{project_id}/design/rereview", status_code=202)
    async def rereview_design(project_id: str) -> dict:
        """Re-run the AI design review on the current design (one AI call). Read-only for the design itself."""
        project_or_404(project_id)
        try:
            orchestrator.rereview_design(project_id)
        except ValueError as e:
            raise HTTPException(status_code=409, detail=str(e)) from None
        return {"accepted": True}

    @app.post("/api/projects/{project_id}/design/fix", status_code=202)
    async def fix_design(project_id: str, body: FixIssuesIn) -> dict:
        """One targeted Architect revision (an LLM call) for the chosen root causes."""
        project_or_404(project_id)
        try:
            orchestrator.fix_design_issues(project_id, body.group_keys)
        except KeyError:
            raise HTTPException(status_code=404, detail="These problems are no longer reported") from None
        return {"accepted": True}

    @app.post("/api/projects/{project_id}/design/findings/{finding_id}")
    async def set_finding_status(project_id: str, finding_id: str, body: FindingStatusIn) -> dict:
        """Accept an AI-review finding with a reason, or reopen it (no AI call)."""
        project_or_404(project_id)
        try:
            orchestrator.set_finding_status(project_id, finding_id, body.status, body.reason)
        except KeyError:
            raise HTTPException(status_code=404, detail="No such AI-review finding") from None
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from None
        return {"status": body.status}

    @app.get("/api/projects/{project_id}/diagrams/{name}.svg")
    async def get_diagram(project_id: str, name: str) -> Response:
        project = project_or_404(project_id)
        if not re.fullmatch(r"[a-z0-9-]+", name):
            raise HTTPException(status_code=404)
        source = project.read_file(f"design/diagrams/{name}.puml")
        if source is None:
            raise HTTPException(status_code=404, detail="Diagram not found")
        result = await renderer.render(source)
        if result.svg is None:
            raise HTTPException(status_code=503, detail=result.error)
        headers = {"Cache-Control": "no-store"}
        if result.error:
            headers["X-Diagram-Error"] = result.error
        return Response(content=result.svg, media_type="image/svg+xml", headers=headers)

    @app.get("/api/projects/{project_id}/trace")
    async def get_trace(project_id: str) -> dict:
        project = project_or_404(project_id)
        return orchestrator.trace_of(project)

    # --- P4: code ---------------------------------------------------------------------------------

    @app.get("/api/sandbox")
    async def sandbox() -> dict:
        return await orchestrator.sandbox_status()

    @app.post("/api/projects/{project_id}/code/generate", status_code=202)
    async def generate_code(project_id: str, body: GenerateIn) -> dict:
        project_or_404(project_id)
        orchestrator.generate_code(project_id, body.overwrite, body.override_reason, body.replace_repaired)
        return {"accepted": True}

    @app.get("/api/projects/{project_id}/code/regenerate-preview")
    async def code_regenerate_preview(project_id: str) -> dict:
        """What a full regeneration would touch, before any AI call (shown in the confirmation)."""
        return orchestrator.regeneration_preview(project_or_404(project_id))

    @app.get("/api/projects/{project_id}/code")
    async def get_code(project_id: str) -> dict:
        project = project_or_404(project_id)
        manifest = project.read("code", CodeManifest)
        writer = CodeWriter(project)
        hashes = writer.disk_hashes() if manifest else {}
        files = []
        for f in (manifest.files if manifest else []):
            entry = f.model_dump()
            entry["edited"] = hashes.get(f.path) not in (None, f.sha256)
            files.append(entry)
        return {"manifest": manifest.model_dump() if manifest else None, "files": files,
                "version": project.meta().versions.get("code", 0)}

    @app.get("/api/projects/{project_id}/code/file")
    async def get_code_file(project_id: str, path: str) -> dict:
        project = project_or_404(project_id)
        try:
            text = CodeWriter(project).read(path)
        except UnicodeDecodeError:
            raise HTTPException(status_code=415, detail="Binary file") from None
        if text is None:
            raise HTTPException(status_code=404, detail="File not found")
        return {"path": path, "content": text}

    @app.put("/api/projects/{project_id}/code/file")
    async def put_code_file(project_id: str, path: str, body: FileIn) -> dict:
        project_or_404(project_id)
        try:
            orchestrator.save_code_file(project_id, path, body.content)
        except UnsafePathError as e:
            raise HTTPException(status_code=400, detail=str(e)) from None
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="File not found") from None
        return {"saved": True}

    # --- P5: tests --------------------------------------------------------------------------------

    @app.post("/api/projects/{project_id}/tests/generate", status_code=202)
    async def generate_tests(project_id: str, body: GenerateIn) -> dict:
        project_or_404(project_id)
        orchestrator.generate_tests(project_id, body.overwrite, body.override_reason)
        return {"accepted": True}

    @app.get("/api/projects/{project_id}/tests/regenerate-preview")
    async def tests_regenerate_preview(project_id: str) -> dict:
        """Which test files a full regeneration replaces, keeps or retires (deterministic, no AI)."""
        return orchestrator.test_regeneration_preview(project_or_404(project_id))

    @app.post("/api/projects/{project_id}/tests/run", status_code=202)
    async def run_tests(project_id: str, body: RunTestsIn | None = None) -> dict:
        project_or_404(project_id)
        orchestrator.run_tests(project_id, force=bool(body and body.force))
        return {"accepted": True}

    @app.post("/api/projects/{project_id}/tests/preflight", status_code=202)
    async def run_preflight(project_id: str) -> dict:
        project_or_404(project_id)
        orchestrator.run_preflight(project_id)
        return {"accepted": True}

    @app.post("/api/projects/{project_id}/tests/environment", status_code=202)
    async def prepare_environment(project_id: str) -> dict:
        project_or_404(project_id)
        orchestrator.prepare_environment(project_id)
        return {"accepted": True}

    @app.post("/api/projects/{project_id}/tests/dependency", status_code=202)
    async def declare_dependency(project_id: str, body: DeclareIn) -> dict:
        project_or_404(project_id)
        try:
            orchestrator.declare_dependency(project_id, body.distribution, body.code_version)
        except KeyError as e:
            raise HTTPException(status_code=404, detail=str(e).strip("'")) from None
        except ValueError as e:
            raise HTTPException(status_code=409, detail=str(e)) from None
        return {"accepted": True}

    @app.post("/api/projects/{project_id}/tests/fix", status_code=202)
    async def fix_tests(project_id: str, body: FixTestsIn | None = None) -> dict:
        """Fix failing tests with AI: a bounded session, one failure group at a time; only validated improvements are
        offered, and nothing is applied without approval."""
        project_or_404(project_id)
        try:
            orchestrator.fix_failing_tests(project_id, body.group_keys if body else None, body.decision if body else None)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from None
        return {"accepted": True}

    @app.post("/api/projects/{project_id}/tests/fix/stop")
    async def stop_fix_tests(project_id: str) -> dict:
        project_or_404(project_id)
        try:
            orchestrator.stop_repair(project_id)
        except ValueError as e:
            raise HTTPException(status_code=409, detail=str(e)) from None
        return {"accepted": True}

    @app.post("/api/projects/{project_id}/tests/diagnose", status_code=202)
    async def diagnose(project_id: str, body: DiagnoseIn | None = None) -> dict:
        project_or_404(project_id)
        orchestrator.diagnose(project_id, body.group_keys if body else None)
        return {"accepted": True}

    @app.get("/api/projects/{project_id}/tests")
    async def get_tests(project_id: str) -> dict:
        project = project_or_404(project_id)
        report = project.read("testrun", TestReport)
        proposal = project.read("proposal", Proposal)
        analysis = orchestrator.test_analysis(project)
        preflight = project.read("preflight", PreflightReport)
        return {"report": report.model_dump() if report else None,
                "counts": report.counts if report else None,
                "analysis": analysis.model_dump() if analysis else None,
                "preflight": preflight.model_dump() if preflight else None,
                "code_version": project.meta().versions.get("code", 0),
                "proposal": proposal.model_dump() if proposal else None,
                # why "Apply" would be refused right now (the same check the apply endpoint makes); "" = it may apply
                "apply_blocker": (orchestrator._repair_blocker(project, proposal, None)
                                  if proposal is not None and proposal.kind == "test_fix" and not proposal.applied else ""),
                "repair_attempts": project.meta().repair_attempts,
                "repair_session": (s.model_dump() if (s := orchestrator.repair_session(project)) else None)}

    @app.post("/api/projects/{project_id}/proposal/apply", status_code=202)
    async def apply_proposal(project_id: str, body: ApplyIn | None = None) -> dict:
        project = project_or_404(project_id)
        override = (body.override_reason or "").strip() if body else ""
        proposal = project.read("proposal", Proposal)
        if proposal is not None and proposal.kind == "test_fix" and not proposal.applied:
            blocker = orchestrator._repair_blocker(project, proposal, override or None)
            if blocker:
                raise HTTPException(status_code=409, detail=blocker)
        orchestrator.apply_proposal(project_id, override or None)
        return {"accepted": True}

    @app.post("/api/projects/{project_id}/proposal/validate", status_code=202)
    async def validate_proposal(project_id: str) -> dict:
        project_or_404(project_id)
        try:
            orchestrator.revalidate_proposal(project_id)
        except ValueError as e:
            raise HTTPException(status_code=409, detail=str(e)) from None
        return {"accepted": True}

    @app.post("/api/projects/{project_id}/proposal/reject")
    async def reject_proposal(project_id: str) -> dict:
        project_or_404(project_id)
        try:
            orchestrator.reject_proposal(project_id)
        except ValueError as e:
            raise HTTPException(status_code=409, detail=str(e)) from None
        return {"rejected": True}

    @app.get("/api/projects/{project_id}/repairs")
    async def repair_history(project_id: str) -> list[dict]:
        return orchestrator.repair_history(project_or_404(project_id))

    @app.post("/api/projects/{project_id}/repairs/{proposal_id}/restore", status_code=202)
    async def restore_repair(project_id: str, proposal_id: str) -> dict:
        project_or_404(project_id)
        orchestrator.restore_repair(project_id, proposal_id)
        return {"accepted": True}

    # --- P6: deployment ---------------------------------------------------------------------------

    @app.post("/api/projects/{project_id}/deploy/generate", status_code=202)
    async def generate_deploy(project_id: str, body: GenerateIn) -> dict:
        project_or_404(project_id)
        orchestrator.generate_deploy(project_id, body.override_reason)
        return {"accepted": True}

    @app.post("/api/projects/{project_id}/deploy/validate", status_code=202)
    async def validate_deploy(project_id: str) -> dict:
        project_or_404(project_id)
        orchestrator.validate_deploy(project_id)
        return {"accepted": True}

    @app.get("/api/projects/{project_id}/deploy")
    async def get_deploy(project_id: str) -> dict:
        project = project_or_404(project_id)
        report = project.read("deploy", DeployReport)
        if report is not None:
            from .lifecycle import legacy_deploy_report
            legacy_deploy_report(report)
        data = report.model_dump(exclude={"raw"}) if report else None
        if data:
            for h in data.get("repair_history", []):
                h.pop("previous", None)
        return {"report": data, "status": orchestrator.deploy_status(project)}

    @app.post("/api/projects/{project_id}/deploy/repair/{repair_id}", status_code=202)
    async def apply_deploy_repair(project_id: str, repair_id: str) -> dict:
        """Apply the proposed deployment repair (explicit developer action), then rebuild and verify."""
        project_or_404(project_id)
        orchestrator.apply_deploy_repair(project_id, repair_id)
        return {"accepted": True}

    # --- P7: maintenance ----------------------------------------------------------------------------

    @app.get("/api/projects/{project_id}/maintenance")
    async def get_maintenance(project_id: str) -> dict:
        project = project_or_404(project_id)
        drift = project.read("drift", DriftReport)
        proposal = project.read("proposal", Proposal)
        return {"drift": drift.model_dump() if drift else None,
                "alignment": orchestrator.alignment_of(project),
                "proposal": proposal.model_dump() if proposal else None,
                "changes": project._read_jsonl("changes.jsonl")[-100:]}

    @app.post("/api/projects/{project_id}/maintenance/scan", status_code=202)
    async def scan_drift(project_id: str) -> dict:
        project_or_404(project_id)
        orchestrator.scan_drift(project_id)
        return {"accepted": True}

    @app.post("/api/projects/{project_id}/maintenance/reconcile", status_code=202)
    async def reconcile(project_id: str, body: ReconcileIn) -> dict:
        project_or_404(project_id)
        orchestrator.reconcile(project_id, body.direction, body.accept)
        return {"accepted": True}

    @app.post("/api/projects/{project_id}/maintenance/change", status_code=202)
    async def change(project_id: str, body: ChangeIn) -> dict:
        project_or_404(project_id)
        # Requirement changes are never applied directly: this (UI-unused) endpoint opens a Change Studio plan.
        plan = orchestrator.create_change(project_id, "requirement", body.text.strip(), source="maintenance")
        return {"accepted": True, "change_id": plan.id}

    @app.post("/api/projects/{project_id}/maintenance/impact")
    async def impact(project_id: str, body: ImpactIn) -> dict:
        return orchestrator.impact_of(project_or_404(project_id), body.seeds)

    # --- Change Impact Studio ------------------------------------------------------------------------

    def plan_or_404(project: Project, change_id: str):
        try:
            return orchestrator.get_change(project, change_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="Change not found") from None

    @app.get("/api/projects/{project_id}/changes")
    async def list_changes(project_id: str) -> list[dict]:
        project = project_or_404(project_id)
        return [p.model_dump(exclude={"proposed_design", "proposed_requirements", "snapshot", "code_changes"})
                | {"code_files": len(p.code_changes), "blocker": blocker_of(p)} for p in orchestrator.list_changes(project)]

    @app.get("/api/projects/{project_id}/changes/suggest")
    async def suggest_change(project_id: str, text: str = "") -> dict:
        """Which workflow fits a request, and do the files it names exist? Deterministic: no AI call."""
        project_or_404(project_id)
        return orchestrator.suggest_change(project_id, text[:4000])

    @app.post("/api/projects/{project_id}/changes/continue-design")
    async def continue_design(project_id: str) -> dict:
        """Create or reuse the tracked code update for the approved design (deterministic, no AI call)."""
        project = project_or_404(project_id)
        orchestrator.continue_design(project_id)
        await orchestrator.join(project_id)
        return {"pending_change": orchestrator.pending_code_update(project)}

    @app.post("/api/projects/{project_id}/changes", status_code=202)
    async def create_change(project_id: str, body: ChangeCreateIn) -> dict:
        project_or_404(project_id)
        return orchestrator.create_change(project_id, body.kind, body.text, file=body.file).model_dump(exclude={"snapshot"})

    @app.post("/api/projects/{project_id}/changes/{change_id}/retarget", status_code=202)
    async def retarget_change(project_id: str, change_id: str, body: ChangeRetargetIn) -> dict:
        plan_or_404(project_or_404(project_id), change_id)
        orchestrator.retarget_change(project_id, change_id, body.kind, body.file)
        return {"accepted": True}

    @app.get("/api/projects/{project_id}/changes/{change_id}")
    async def get_change(project_id: str, change_id: str) -> dict:
        plan = plan_or_404(project_or_404(project_id), change_id)
        data = plan.model_dump()
        snapshot = data.pop("snapshot", None)
        data["restorable"] = bool(snapshot) and bool(plan.applied) and plan.status in ("completed", "verification_failed", "failed", "rejected", "conflict")
        data["blocker"] = blocker_of(plan)
        data |= orchestrator.change_extras(project_or_404(project_id), plan)
        return data

    @app.post("/api/projects/{project_id}/changes/{change_id}/analyze", status_code=202)
    async def reanalyze_change(project_id: str, change_id: str, body: ReanalyzeIn) -> dict:
        plan_or_404(project_or_404(project_id), change_id)
        orchestrator.reanalyze_change(project_id, change_id, body.fresh)
        return {"accepted": True}

    @app.post("/api/projects/{project_id}/changes/{change_id}/approve", status_code=202)
    async def approve_change(project_id: str, change_id: str, body: ChangeApproveIn) -> dict:
        plan_or_404(project_or_404(project_id), change_id)
        orchestrator.approve_change(project_id, change_id, body.resolution)
        return {"accepted": True}

    @app.post("/api/projects/{project_id}/changes/{change_id}/approve-code", status_code=202)
    async def approve_change_code(project_id: str, change_id: str) -> dict:
        plan_or_404(project_or_404(project_id), change_id)
        orchestrator.approve_change_code(project_id, change_id)
        return {"accepted": True}

    @app.post("/api/projects/{project_id}/changes/{change_id}/reject")
    async def reject_change(project_id: str, change_id: str, body: ChangeRejectIn | None = None) -> dict:
        plan_or_404(project_or_404(project_id), change_id)
        return {"status": orchestrator.reject_change(project_id, change_id, bool(body and body.keep_applied)).status}

    @app.post("/api/projects/{project_id}/changes/{change_id}/restore", status_code=202)
    async def restore_change(project_id: str, change_id: str) -> dict:
        plan_or_404(project_or_404(project_id), change_id)
        orchestrator.restore_change(project_id, change_id)
        return {"accepted": True}

    @app.post("/api/projects/{project_id}/changes/{change_id}/repair", status_code=202)
    async def repair_change(project_id: str, change_id: str) -> dict:
        plan_or_404(project_or_404(project_id), change_id)
        orchestrator.repair_change(project_id, change_id)
        return {"accepted": True}

    # --- Living Blueprint, version comparison, Evidence Lab -----------------------------------------

    @app.get("/api/projects/{project_id}/blueprint")
    async def get_blueprint(project_id: str) -> dict:
        return orchestrator.blueprint_of(project_or_404(project_id))

    @app.get("/api/projects/{project_id}/compare")
    async def compare(project_id: str, artefact: str, a: int, b: int) -> dict:
        project = project_or_404(project_id)
        try:
            return orchestrator.compare_versions(project, artefact, a, b)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from None
        except KeyError:
            raise HTTPException(status_code=404, detail="Version not found") from None

    @app.get("/api/showcases")
    async def get_showcases() -> list[dict]:
        """Recorded showcase runs of the demo projects: global, not evidence for any one project."""
        from .insights import showcase_results
        return showcase_results()

    @app.get("/api/projects/{project_id}/evidence")
    async def get_evidence(project_id: str) -> dict:
        return orchestrator.evidence_of(project_or_404(project_id))

    # --- Verification Engine -----------------------------------------------------------------------

    @app.get("/api/projects/{project_id}/verification")
    async def get_verification(project_id: str) -> dict:
        return orchestrator.verification_of(project_or_404(project_id))

    @app.post("/api/projects/{project_id}/verification/mutation", status_code=202)
    async def run_mutation(project_id: str, body: MutationIn) -> dict:
        project_or_404(project_id)
        orchestrator.run_mutation(project_id, body.limit)
        return {"accepted": True}

    @app.post("/api/projects/{project_id}/verification/mutation/{mutant_id}")
    async def classify_mutant(project_id: str, mutant_id: str, body: MutantVerdictIn) -> dict:
        project_or_404(project_id)
        try:
            orchestrator.classify_mutant(project_id, mutant_id, body.verdict, body.reason)
        except KeyError:
            raise HTTPException(status_code=404, detail="Mutant not found") from None
        except ValueError as e:
            raise HTTPException(status_code=409, detail=str(e)) from None
        return {"saved": True}

    # --- LLM budget and cache ---------------------------------------------------------------------

    async def budget_view(project: Project) -> dict:
        meta = project.meta()
        cache = orchestrator.llm_cache(project)
        return {"limits": orchestrator.budget_limits(project).as_dict(), "defaults": settings.budget.as_dict(),
                "overrides": meta.budget, "usage": meta.cost.model_dump(),
                "cache": {"enabled": cache is not None, "entries": cache.size() if cache else 0},
                "mock": settings.force_mock, "fallback": fallback_view(settings, project),
                "provider": None if settings.force_mock else await router.provider_budget()}

    @app.get("/api/projects/{project_id}/budget")
    async def get_budget(project_id: str) -> dict:
        return await budget_view(project_or_404(project_id))

    @app.put("/api/projects/{project_id}/budget")
    async def put_budget(project_id: str, body: BudgetIn) -> dict:
        project = project_or_404(project_id)
        if orchestrator.is_busy(project_id):
            raise HTTPException(status_code=409, detail="The agents are still working; change the budget afterwards.")
        meta = project.meta()
        meta.budget = {k: v for k, v in body.model_dump().items() if v is not None}
        project.save_meta(meta)
        return await budget_view(project)

    register_observability(app, settings, orchestrator, project_or_404)

    @app.post("/api/projects/{project_id}/llm-cache/clear")
    async def clear_cache(project_id: str) -> dict:
        project = project_or_404(project_id)
        cache = orchestrator.llm_cache(project)
        return {"removed": cache.clear() if cache else 0}

    @app.get("/api/projects/{project_id}/history")
    async def get_history(project_id: str) -> list[dict]:
        return project_or_404(project_id).history()

    @app.get("/api/projects/{project_id}/activity")
    async def get_activity(project_id: str) -> list[dict]:
        from .outcomes import backfill_results
        project = project_or_404(project_id)
        return backfill_results(project.events(), project.history())

    @app.get("/api/projects/{project_id}/events")
    async def events(project_id: str, request: Request) -> StreamingResponse:
        project_or_404(project_id)
        queue = bus.subscribe(project_id)

        async def stream():
            try:
                yield "retry: 2000\n\n"
                while not await request.is_disconnected():
                    try:
                        event = await asyncio.wait_for(queue.get(), timeout=15)
                    except asyncio.TimeoutError:
                        yield ": keep-alive\n\n"
                        continue
                    yield f"data: {json.dumps(event, default=str)}\n\n"
            finally:
                bus.unsubscribe(project_id, queue)

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    dist = REPO_ROOT / "frontend" / "dist"
    if dist.exists():
        app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")

    return app
