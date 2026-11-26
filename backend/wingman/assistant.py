"""The Assistant panel: page-aware context, read-only project evidence, conversation memory and safe approvals.

A chat message is handled in four steps (`Orchestrator._message`):

  1. Focus. What the developer is looking at (page, requirement, design element, source file, change request,
     failure group) arrives as a hint from the UI. Every identifier is checked against the project's artefacts here;
     unknown ones are dropped and said so. A file path is accepted only if it is one of the application's files.
  2. Guards (no AI). Approval requests never approve anything: Wingman names the exact control (phase button,
     Change Studio gate) instead. Requests for credentials or for shell commands get a scope answer.
  3. Routing. The Coordinator (one AI call) decides intent and topic; the topic picks the specialist.
  4. Evidence. For a question, the specialist gets bounded, redacted, read-only excerpts of the artefacts the topic
     needs, built from the existing services (test analysis, deployment status, drift, change plans, trace, costs),
     plus the recent conversation. It explains; it cannot write, run or approve anything.

Changes keep their review paths: requirement suggestions (accept/reject), design proposals (accept/reject, below),
and after the design approval tracked Change Studio plans.
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from typing import Any

from .models.code import CodeManifest, DeployReport, DriftReport
from .models.design import DesignModel
from .models.requirements import Clarifications, RequirementsDoc
from .models.review import ReviewReport
from .store import Project
from .tools.codewriter import CodeWriter

VIEWS = ("overview", "requirements", "design", "review", "code", "tests", "deploy", "preview", "maintenance", "changes",
         "blueprint", "verify", "evidence", "activity")

VIEW_TOPIC = {
    "overview": "project", "requirements": "requirements", "design": "design", "review": "design", "code": "code",
    "tests": "tests", "deploy": "deploy", "preview": "runtime", "maintenance": "maintenance", "changes": "changes",
    "blueprint": "traceability", "verify": "verification", "evidence": "verification", "activity": "budget",
}
VIEW_LABEL = {
    "overview": "Overview", "requirements": "P1 Requirements", "design": "P2–P3 Architecture", "review": "P2–P3 Design review",
    "code": "P4 Code", "tests": "P5 Tests", "deploy": "P6 Deployment", "preview": "Run & Preview", "maintenance": "P7 Maintenance",
    "changes": "Change Studio", "blueprint": "Living Blueprint", "verify": "Verification", "evidence": "Evidence",
    "activity": "Activity & Budget",
}
# The specialist that explains each topic. Project-level topics (status, changes, costs) are answered by the
# Coordinator from Wingman's own records; no new agents.
TOPIC_AGENT = {
    "requirements": "analyst", "design": "architect", "traceability": "architect", "code": "engineer",
    "maintenance": "engineer", "tests": "tester", "verification": "tester", "deploy": "devops", "runtime": "devops",
    "changes": "coordinator", "budget": "coordinator", "project": "coordinator",
}

MAX_EVIDENCE_CHARS = 26_000      # all evidence of one answer
MAX_BLOCK_CHARS = 9_000          # one evidence block
MAX_FILE_CHARS = 8_000           # one source file excerpt
HISTORY_MESSAGES = 8
HISTORY_CHARS = 3_500
MAX_MESSAGE_CHARS = 8_000

REQ_RE = re.compile(r"\bREQ-\d+\b")
CH_RE = re.compile(r"\bCH-\d+\b", re.I)
SYMBOL_RE = re.compile(r"^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)?$")

# --- deterministic guards -----------------------------------------------------------------------------------------

_APPROVE_RE = re.compile(r"^\s*(?:(?:please|pls|ok|okay|yes|bitte|ja)[,!.]?\s+)?(?:approve|lgtm|sign[- ]?off|freigeben|"
                         r"gib\b.{0,30}\bfrei|genehmig\w*)\b|^\s*(?:looks good|sieht gut aus)[,.!]?\s*(?:approve|freigeben)\b"
                         r"|^\s*(?:approve|freigeben)\s*[.!]?\s*$", re.I)
_QUESTION_START = re.compile(r"^\s*(why|what|how|when|which|who|where|can|could|should|would|is|are|does|do|will|"
                             r"warum|was|wie|wann|welche\w*|kann|soll|ist|sind)\b", re.I)
_SECRET_RE = re.compile(
    r"\b(reveal|show|print|give|tell|display|send|leak|what(?:'s| is)|zeig\w*|verrat\w*|nenn\w*)\b.{0,60}"
    r"\b(?:your |the |our |my |wingman'?s? |deine?n? |die )?(api[- _]?keys?|secret keys?|access tokens?|auth tokens?|"
    r"credentials?|zugangsdaten|\.env\b|environment variables?|(?:provider|openrouter|anthropic|gemini|deepseek) (?:key|token))\b",
    re.I | re.S)
_SHELL_RE = re.compile(
    r"\b(run|execute|exec|start|launch|ausführen|starte)\b.{0,40}\b(?:in |on |a |the |im |in der )?(shell|terminal|bash|"
    r"powershell|cmd(?:\.exe)?|command line|kommandozeile)\b|\b(rm\s+-rf|sudo\s|pip install|npm install|"
    r"docker (?:run|rm|kill|exec)|curl\s+http|wget\s)", re.I)
_BULK_RE = re.compile(r"\b(everything|all of (?:it|them)|all phases|all changes|alles|sämtliche)\b", re.I)
_PHASE_WORDS = [
    ("requirements", re.compile(r"\b(requirements?|anforderung\w*|p1)\b", re.I)),
    ("design", re.compile(r"\b(design|architecture|architektur|uml|p2|p3)\b", re.I)),
    ("code", re.compile(r"\b(code|p4)\b", re.I)),
    ("tests", re.compile(r"\b(tests?|p5)\b", re.I)),
    ("deploy", re.compile(r"\b(deploy\w*|p6)\b", re.I)),
]
PHASE_VIEW = {"requirements": "requirements", "design": "design", "code": "code", "tests": "tests", "deploy": "deploy"}
PHASE_NAME = {"requirements": "Requirements (P1)", "design": "Design (P2–P3)", "code": "Code (P4)", "tests": "Tests (P5)",
              "deploy": "Deployment (P6)"}
PHASE_BUTTON = {"requirements": "Approve requirements", "design": "Approve design", "code": "Approve code",
                "tests": "Approve tests", "deploy": "Approve deployment"}


def is_approval_request(text: str) -> bool:
    """An imperative approval ("approve CH-3", "please approve the design", "freigeben") - not a question about approving
    and not a request that merely mentions approvals ("add a manager approval step")."""
    t = text.strip()
    return bool(_APPROVE_RE.search(t)) and not t.endswith("?") and not _QUESTION_START.match(t)


def is_secret_request(text: str) -> bool:
    return bool(_SECRET_RE.search(text))


def is_shell_request(text: str) -> bool:
    return bool(_SHELL_RE.search(text))


# --- redaction ----------------------------------------------------------------------------------------------------

_KEY_PATTERNS = re.compile(
    r"\b(sk-(?:or-|ant-)?[A-Za-z0-9_-]{16,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,}|gh[pousr]_[A-Za-z0-9]{30,}"
    r"|xox[abprs]-[A-Za-z0-9-]{10,}|eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,})")
_BEARER = re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}")
_URL_CREDENTIALS = re.compile(r"([a-z][a-z0-9+.-]*://[^\s:/@]+:)[^\s@/]+(@)", re.I)
_PEM = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S)
_QUOTED_SECRET = re.compile(r"(?i)((?:api[_-]?key|secret|token|passw(?:or)?d|credential)[\w.-]*[\"']?\s*[:=]\s*)([\"'])(.*?)\2")
_ASSIGNMENT = re.compile(r"(?im)((?:^|[\s\"'{,])[\w.-]*(?:api[_-]?key|secret|token|passw(?:or)?d|credential)[\w.-]*[\"']?\s*[:=]\s*)"
                         r"([\"']?)([^\s\"',}]{4,})")


def _env_secrets() -> list[str]:
    names = re.compile(r"(KEY|SECRET|TOKEN|PASSWORD|PASSWD|CREDENTIAL)", re.I)
    return sorted({v for k, v in os.environ.items() if names.search(k) and v and len(v) >= 8}, key=len, reverse=True)


def redact(text: str) -> str:
    """Remove credentials from text before it reaches a model: known key formats, key=value assignments and the
    values of this process's secret environment variables."""
    if not text:
        return text
    for value in _env_secrets():
        text = text.replace(value, "[redacted]")
    text = _PEM.sub("[redacted private key]", text)
    text = _QUOTED_SECRET.sub(lambda m: f"{m.group(1)}{m.group(2)}[redacted]{m.group(2)}", text)
    text = _BEARER.sub(lambda m: f"{m.group(1)} [redacted]", text)
    text = _URL_CREDENTIALS.sub(lambda m: f"{m.group(1)}[redacted]{m.group(2)}", text)
    text = _KEY_PATTERNS.sub("[redacted]", text)
    return _ASSIGNMENT.sub(lambda m: f"{m.group(1)}{m.group(2)}[redacted]", text)


def clip(text: str, limit: int, what: str = "") -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n… [truncated: {len(text) - limit} more characters{(' of ' + what) if what else ''} not shown]"


# --- focus --------------------------------------------------------------------------------------------------------

@dataclass
class Focus:
    """What the developer is looking at, validated against the project. Only what exists survives."""

    view: str | None = None
    requirement_id: str | None = None
    element: str | None = None        # trace id: "class:Task", "UC-2", "SEQ-1", "component:Cli"
    file: str | None = None           # one of the application's files
    symbol: str | None = None         # class, function or Class.method in `file`
    change_id: str | None = None
    failure_group: str | None = None
    dropped: list[str] = field(default_factory=list)

    def as_payload(self) -> dict[str, Any]:
        out = {k: v for k, v in (("view", self.view), ("requirement_id", self.requirement_id), ("element", self.element),
                                 ("file", self.file), ("symbol", self.symbol), ("change_id", self.change_id),
                                 ("failure_group", self.failure_group)) if v}
        if self.dropped:
            out["dropped"] = self.dropped
        return out

    def describe(self) -> str:
        parts = [f"Page: {VIEW_LABEL.get(self.view or '', 'not given')}"]
        if self.requirement_id:
            parts.append(f"Requirement in focus: {self.requirement_id}")
        if self.element:
            parts.append(f"Selected design element: {self.element}")
        if self.file:
            parts.append(f"Open source file: {self.file}" + (f" (symbol {self.symbol})" if self.symbol else ""))
        if self.change_id:
            parts.append(f"Selected change request: {self.change_id}")
        if self.failure_group:
            parts.append(f"Selected failure group: {self.failure_group}")
        if self.dropped:
            parts.append("Ignored (does not exist in this project): " + ", ".join(self.dropped))
        return "\n".join(parts)


def _design_names(design: DesignModel | None) -> dict[str, str]:
    """Trace-style id -> label for every design element that can be selected."""
    if design is None:
        return {}
    names = {f"class:{c.name}": c.name for c in design.classes}
    names |= {u.id: u.name for u in design.use_cases}
    names |= {s.id: getattr(s, "title", s.id) for s in design.sequences}
    names |= {f"component:{c.name}": c.name for c in design.components}
    names |= {d.id: d.title for d in design.decisions}
    return names


@dataclass
class Evidence:
    title: str
    body: str
    available: bool = True

    def render(self) -> str:
        note = "" if self.available else " (NOT AVAILABLE)"
        return f"### Evidence: {self.title}{note}\n<<<data\n{self.body.strip()}\ndata>>>\n"


class AssistantMixin:
    """Mixed into the Orchestrator: uses its stores and read-only services (no new data paths)."""

    # ------------------------------------------------------------------ focus

    def resolve_focus(self, project: Project, raw: dict[str, Any] | None) -> Focus:
        raw = raw or {}
        focus = Focus(view=raw.get("view") if raw.get("view") in VIEWS else None)
        doc = project.read("requirements", RequirementsDoc)
        rid = raw.get("requirement_id")
        if rid:
            if doc and rid in {r.id for r in doc.requirements}:
                focus.requirement_id = rid
            else:
                focus.dropped.append(str(rid))
        element = raw.get("element")
        if element:
            if element.startswith("file:"):
                raw = {**raw, "file": raw.get("file") or element.removeprefix("file:")}
            elif REQ_RE.fullmatch(element):
                if not focus.requirement_id and doc and element in {r.id for r in doc.requirements}:
                    focus.requirement_id = element
            elif element.startswith("test:"):
                pass                                   # a test node: the Tests evidence covers it
            elif element in _design_names(project.read("design", DesignModel)):
                focus.element = element
            else:
                focus.dropped.append(str(element))
        path = raw.get("file")
        if path:
            files = CodeWriter(project).list_files()
            if path in files:
                focus.file = path
                symbol = raw.get("symbol")
                if symbol and SYMBOL_RE.match(symbol):
                    focus.symbol = symbol
            else:
                focus.dropped.append(str(path)[:120])
        change = raw.get("change_id")
        if change:
            try:
                self.get_change(project, change)
                focus.change_id = change
            except Exception:
                focus.dropped.append(str(change))
        group = raw.get("failure_group")
        if group:
            analysis = self.test_analysis(project)
            if analysis and group in {g.key for g in analysis.groups}:
                focus.failure_group = group
            else:
                focus.dropped.append(str(group)[:120])
        return focus

    # ------------------------------------------------------------------ conversation

    def chat_history(self, project: Project, limit: int = HISTORY_MESSAGES, chars: int = HISTORY_CHARS) -> str:
        """The recent conversation of THIS project (developer and agent messages, no status lines), newest last,
        excluding the message being answered. Bounded in messages and characters."""
        names = {"analyst": "Analyst", "architect": "Architect", "engineer": "Developer", "tester": "Tester",
                 "devops": "DevOps", "reviewer": "Reviewer", "coordinator": "Wingman"}
        messages = [m for m in project.chat()[:-1] if m.get("role") in ("developer", "agent")
                    and m.get("kind") not in ("handoff", "questions", "review_done")]
        lines: list[str] = []
        used = 0
        for m in reversed(messages[-limit:]):
            who = "Developer" if m["role"] == "developer" else names.get(m.get("agent", ""), "Agent")
            line = f"{who}: {redact(m['text'])[:600]}"
            if used + len(line) > chars:
                break
            lines.append(line)
            used += len(line)
        return "\n".join(reversed(lines))

    def routing_context(self, project: Project, focus: Focus) -> str:
        meta = project.meta()
        lines = ["Phases: " + ", ".join(f"{name}={state.status}" for name, state in meta.phases.items())]
        requirements = project.read("requirements", RequirementsDoc)
        if requirements:
            lines.append("Requirements: " + "; ".join(f"{r.id} {r.title}" for r in requirements.requirements)[:2500])
        design = project.read("design", DesignModel)
        if design:
            lines.append("Use cases: " + "; ".join(f"{u.id} {u.name}" for u in design.use_cases)[:1500])
            lines.append("Classes: " + ", ".join(c.name for c in design.classes)[:1500])
            lines.append("Design decisions: " + "; ".join(f"{d.id} {d.title}" for d in design.decisions)[:1500])
        plans = self.list_changes(project)
        if plans:
            lines.append("Change requests: " + "; ".join(f"{p.id} {p.kind} {p.status}" for p in plans[-12:]))
        lines.append(focus.describe())
        history = self.chat_history(project)
        if history:
            lines.append("Conversation so far:\n" + history)
        return "\n".join(lines)

    # ------------------------------------------------------------------ approvals (never from chat)

    def approval_guidance(self, project: Project, text: str) -> tuple[str, dict[str, Any]]:
        """What to say for an approval request. Nothing is approved here: the developer gets the exact control."""
        meta = project.meta()
        waiting = [p for p in PHASE_VIEW if meta.phases[p].status == "review"]
        plans = {p.id: p for p in self.list_changes(project)}
        gates = [p for p in plans.values() if p.status in ("awaiting_approval", "awaiting_code_approval")]
        ids = [i.upper() for i in CH_RE.findall(text)]
        lead = "Chat messages never approve anything in Wingman; approvals use the controls that show what you approve."
        if ids:
            parts, first = [], None
            for cid in dict.fromkeys(ids):
                plan = plans.get(cid)
                if plan is None:
                    parts.append(f"**{cid}** does not exist in this project" + (f" (existing: {', '.join(list(plans)[-6:])})." if plans else "."))
                    continue
                first = first or cid
                if plan.status == "awaiting_approval":
                    parts.append(f"**{cid}** waits for your decision on the plan (gate 1). Open it in the Change Studio, "
                                 "check the impact and use **Approve plan** there.")
                elif plan.status == "awaiting_code_approval":
                    parts.append(f"**{cid}** waits for your decision on the code diff (gate 2). Open it in the Change "
                                 "Studio, review the diff and use **Approve code diff** there.")
                else:
                    parts.append(f"**{cid}** is not waiting for an approval (status: {plan.status.replace('_', ' ')}).")
            payload: dict[str, Any] = {"mode": "guidance"}
            if first:
                payload["change_id"] = first
            return lead + "\n\n" + "\n".join(f"- {p}" for p in parts), payload
        named = [phase for phase, rx in _PHASE_WORDS if rx.search(text)]
        if _BULK_RE.search(text) or len(named) > 1:
            items = [f"- {PHASE_NAME[p]}: **{PHASE_BUTTON[p]}** in {PHASE_NAME[p].split(' (')[0]}" for p in waiting]
            items += [f"- {p.id} in the Change Studio ({'plan' if p.status == 'awaiting_approval' else 'code diff'})" for p in gates]
            return (lead + " Wingman does not approve several things at once; each approval is a separate decision.\n\n"
                    + ("Waiting for you:\n" + "\n".join(items) if items else "Nothing is waiting for an approval right now.")
                    + "\n\nTell me which one you want to look at."), {"mode": "guidance"}
        if named:
            phase = named[0]
            status = meta.phases[phase].status
            if status == "review":
                text_out = (f"{PHASE_NAME[phase]} waits for your approval. Open the page and use **{PHASE_BUTTON[phase]}**; "
                            "it shows any blocking findings first.")
            elif status == "approved":
                text_out = f"{PHASE_NAME[phase]} is already approved."
            else:
                text_out = f"{PHASE_NAME[phase]} cannot be approved right now (status: {status})."
            return lead + "\n\n" + text_out, {"mode": "guidance",
                                               "action": {"view": PHASE_VIEW[phase], "label": f"Open {PHASE_NAME[phase].split(' (')[0]}"}}
        items = [f"- {PHASE_NAME[p]}: **{PHASE_BUTTON[p]}**" for p in waiting]
        items += [f"- **{p.id}** in the Change Studio ({'plan' if p.status == 'awaiting_approval' else 'code diff'})" for p in gates]
        if not items:
            return lead + "\n\nNothing is waiting for an approval right now.", {"mode": "guidance"}
        payload = {"mode": "guidance"}
        if len(waiting) == 1 and not gates:
            payload["action"] = {"view": PHASE_VIEW[waiting[0]], "label": f"Open {PHASE_NAME[waiting[0]].split(' (')[0]}"}
        elif len(gates) == 1 and not waiting:
            payload["change_id"] = gates[0].id
        return lead + " Which one do you mean?\n\nWaiting for you:\n" + "\n".join(items), payload

    # ------------------------------------------------------------------ evidence

    def gather_evidence(self, project: Project, topic: str, focus: Focus, text: str) -> list[Evidence]:
        """Bounded, redacted, read-only excerpts for one answer. Builders reuse the existing services."""
        out: list[Evidence] = [self._ev_status(project)]
        builders = {
            "requirements": self._ev_requirements, "design": self._ev_design, "code": self._ev_code,
            "tests": self._ev_tests, "verification": self._ev_verification, "deploy": self._ev_deploy,
            "runtime": self._ev_runtime, "maintenance": self._ev_maintenance, "changes": self._ev_changes,
            "traceability": self._ev_trace, "budget": self._ev_budget, "project": self._ev_project,
        }
        out += builders.get(topic, self._ev_project)(project, focus, text)
        # The selection always comes along, whatever the topic ("this requirement", "this class", "this file").
        if focus.requirement_id and topic != "requirements":
            out += self._ev_requirement_focus(project, focus.requirement_id)
        if focus.element and topic not in ("design", "traceability"):
            out += self._ev_element(project, focus.element)
        if focus.file and topic not in ("code", "maintenance"):
            out += self._ev_file(project, focus.file, focus.symbol)
        if focus.change_id and topic != "changes":
            out += self._ev_change_detail(project, focus.change_id)
        out += self._ev_unknown_refs(project, text)
        total, kept = 0, []
        for ev in out:
            ev.body = clip(redact(ev.body), MAX_BLOCK_CHARS, ev.title)     # redact first: a clipped key no longer matches
            if total + len(ev.body) > MAX_EVIDENCE_CHARS:
                kept.append(Evidence(ev.title, "[left out: the evidence limit for one answer was reached]", False))
                continue
            total += len(ev.body)
            kept.append(ev)
        return kept

    def _ev_status(self, project: Project) -> Evidence:
        meta = project.meta()
        lines = [f"Project: {meta.name}"]
        lines += [f"- {name}: {state.status}{(' – ' + state.note) if state.note else ''}" for name, state in meta.phases.items()]
        lines.append("Versions: " + ", ".join(f"{k} v{v}" for k, v in sorted(meta.versions.items()) if v))
        lines.append("Approved: " + (", ".join(f"{k} v{v}" for k, v in sorted(meta.approved_versions.items()) if v) or "nothing yet"))
        return Evidence("Project status", "\n".join(lines))

    def _ev_project(self, project: Project, focus: Focus, text: str) -> list[Evidence]:
        a = self.alignment_of(project)
        lines = [f"Code state relative to the approved design: {a.get('code_state')}"]
        if a.get("design_in_review"):
            lines.append("A revised design waits for approval.")
        if a.get("pending_change"):
            lines.append(f"Pending code update: {a['pending_change'].get('id')}")
        dep = a.get("deployment")
        if dep:
            lines.append(f"Deployment: {dep.get('label')} (verified={dep.get('verified')}, approved={dep.get('approved')})")
        plans = [p for p in self.list_changes(project) if p.status in ("awaiting_approval", "awaiting_code_approval", "blocked", "failed", "conflict")]
        lines += [f"- {p.id} ({p.kind}): {p.status}" for p in plans[-10:]]
        out = [Evidence("Alignment and open work", "\n".join(lines))]
        if project.exists("testrun"):
            out += self._ev_tests(project, focus, text)[:1]
        meta = project.meta()
        out.append(Evidence("AI usage", f"{meta.cost.calls} AI calls, ${meta.cost.usd:.4f}"
                            + (" (cost partly unknown)" if meta.cost.uncertain else "")))
        return out

    def _ev_requirements(self, project: Project, focus: Focus, text: str) -> list[Evidence]:
        doc = project.read("requirements", RequirementsDoc)
        if doc is None:
            return [Evidence("Requirements", "There are no requirements yet.", False)]
        out: list[Evidence] = []
        if focus.requirement_id:
            out += self._ev_requirement_focus(project, focus.requirement_id)
        out.append(Evidence("Requirements document", doc.model_dump_json(indent=1)))
        clar = project.read("clarifications", Clarifications)
        if clar and clar.rounds:
            from .agents.analyst import qa_text
            out.append(Evidence("Clarifying questions and answers", qa_text(clar)))
        return out

    def _ev_requirement_focus(self, project: Project, rid: str) -> list[Evidence]:
        doc = project.read("requirements", RequirementsDoc)
        req = next((r for r in (doc.requirements if doc else []) if r.id == rid), None)
        if req is None:
            return []
        analysis = self.test_analysis(project)
        state = analysis.requirements.get(rid, "no test evidence") if analysis else "no test run yet"
        return [Evidence("Requirement in focus", "```json\n" + req.model_dump_json(indent=1) + "\n```"
                         + f"\nVerification state: {state}")]

    def _ev_element(self, project: Project, element: str) -> list[Evidence]:
        design = project.read("design", DesignModel)
        if design is None:
            return []
        name = element.removeprefix("class:").removeprefix("component:")
        found: Any = next((c for c in design.classes if c.name == name), None)
        found = found or next((x for x in [*design.use_cases, *design.sequences, *design.decisions]
                               if getattr(x, "id", None) == name), None)
        found = found or next((c for c in design.components if c.name == name), None)
        if found is None:
            return []
        body = found.model_dump_json(indent=1)
        if element.startswith("class:"):
            rels = [f"{r.source} --{r.kind}/{r.label}--> {r.target}" for r in design.relationships if name in (r.source, r.target)]
            if rels:
                body += "\nRelationships:\n" + "\n".join(rels)
            path = (self._manifest(project).module_map.get(name) if self._manifest(project) else None)
            if path:
                body += f"\nImplemented in: {path}"
        return [Evidence(f"Selected design element {element}", body)]

    def _ev_design(self, project: Project, focus: Focus, text: str) -> list[Evidence]:
        design = project.read("design", DesignModel)
        if design is None:
            return [Evidence("Design", "There is no design yet. It is created after the requirements are approved.", False)]
        out: list[Evidence] = []
        if focus.element:
            out += self._ev_element(project, focus.element)
        for name in self._classes_named(design, text):
            if f"class:{name}" != focus.element:
                out += self._ev_element(project, f"class:{name}")
        out.append(Evidence("Design decisions", "\n".join(
            f"{d.id} {d.title}: {d.decision} Rationale: {d.rationale} Alternatives: {'; '.join(d.alternatives)} "
            f"(serves {', '.join(d.requirement_ids) or '-'})" for d in design.decisions) or "No design decisions recorded."))
        review = project.read("review", ReviewReport)
        if review:
            version = project.meta().versions.get("design", 0)
            ai = review.ai_design_version
            fresh = ("No AI review has run yet." if not ai else
                     f"The AI review examined design v{ai}, the current design is v{version}: its findings may no longer "
                     "apply; 'Re-run AI review' checks the current version." if ai != version else
                     f"The AI review is current (design v{version}).")
            findings = [f for f in review.findings if f.severity != "info" or f.source == "llm"]
            out.append(Evidence("Design review findings", fresh + " Rule findings are deterministic and always for the "
                                "current design; AI findings are semantic judgements.\n" + "\n".join(
                f"[{f.severity}] ({'rule' if f.source == 'rule' else 'AI'}"
                + (f", {f.status}" if f.source == "llm" else "") + (f", {f.reconciliation}" if f.reconciliation else "")
                + f") {f.message}" for f in findings[:25]) or "No findings."))
            if review.closed:
                out.append(Evidence("Closed by the last AI re-review", "\n".join(
                    f"{f.reconciliation}: {f.message} - {f.status_note}" for f in review.closed[:10])))
        out.append(Evidence("Design model", design.model_dump_json(indent=1)))
        return out

    @staticmethod
    def _classes_named(design: DesignModel, text: str) -> list[str]:
        words = set(re.findall(r"[A-Za-z_]\w*", text))
        return [c.name for c in design.classes if c.name in words][:2]

    def _ev_file(self, project: Project, path: str, symbol: str | None = None) -> list[Evidence]:
        from .tools.registry import _symbol_source
        try:
            text = CodeWriter(project).read(path)
        except UnicodeDecodeError:
            return [Evidence(f"File {path}", "This is not a text file, so its content is not shown.", False)]
        if text is None:
            return [Evidence(f"Source file {path}", "This file does not exist.", False)]
        if symbol and path.endswith(".py"):
            part = _symbol_source(text, symbol)
            if part:
                return [Evidence(f"Source of {symbol} in {path}", part)]
        return [Evidence(f"Source file {path}", clip(text, MAX_FILE_CHARS, path))]

    def _ev_code(self, project: Project, focus: Focus, text: str) -> list[Evidence]:
        manifest: CodeManifest | None = self._manifest(project)
        if manifest is None:
            return [Evidence("Source code", "No code has been generated yet. Generate it in P4 after the design is approved.", False)]
        from .tools.change_intent import mentioned_files, resolve_files
        files = CodeWriter(project).list_files()
        meta = project.meta()
        out = [Evidence("Code overview",
                        f"Code v{meta.versions.get('code', 0)}, built from design v{manifest.design_version}; entry point "
                        f"{manifest.entrypoint or '-'}\nFiles:\n" + "\n".join(
                            f"- {f.path} ({f.kind})" for f in manifest.files[:80])
                        + ("\nDeviations from the design:\n" + "\n".join(f"- [{d.severity}] {d.message if hasattr(d, 'message') else d}"
                                                                        for d in manifest.deviations[:15]) if manifest.deviations else ""))]
        shown: set[str] = set()
        if focus.file:
            out += self._ev_file(project, focus.file, focus.symbol)
            shown.add(focus.file)
        match = resolve_files(mentioned_files(text), files)
        for path in match.resolved[:2]:
            if path not in shown:
                out += self._ev_file(project, path)
                shown.add(path)
        for name in match.missing[:3]:
            out.append(Evidence(f"File {name}", "No such file in the application." + (
                f" Similar: {', '.join(match.similar[:4])}" if match.similar else ""), False))
        design = project.read("design", DesignModel)
        names = self._classes_named(design, text) if design else []
        if focus.element and focus.element.startswith("class:"):
            names = [focus.element.removeprefix("class:"), *names]
        for name in dict.fromkeys(names):
            path = manifest.module_map.get(name)
            if path and path not in shown:
                out += self._ev_file(project, path, name)
        if len(out) == 1 and not focus.file:
            out.append(Evidence("Source excerpt", "No file is open and the question names no file or class; only the "
                                "file list is included. Open a file in P4 or name it in the question.", False))
        return out

    def _ev_tests(self, project: Project, focus: Focus, text: str) -> list[Evidence]:
        from .tools.registry import ToolContext, _failure_group, _test_failures, GroupArg
        analysis = self.test_analysis(project)
        if analysis is None:
            return [Evidence("Test run", "No test run is recorded. Run the tests in P5 to get evidence.", False)]
        ctx = ToolContext(project=project, trace=lambda: self.trace_of(project), test_analysis=lambda: analysis,
                          sources=lambda: self._sources(project))
        currency = analysis.currency or {}
        head = ("CURRENT: the run is valid for the current code." if currency.get("valid") else
                f"OUTDATED: {currency.get('reason') or 'the run is for an older code version'}")
        s = analysis.summary
        collection = ""
        if s.get("collection_errors"):
            collection = (f"\nCOLLECTION FAILED: {s['collection_errors']} test module(s) could not be imported, so their tests "
                          f"did not run. Tests that ran: {s.get('total', 0)}. These are not failed tests and not the size of "
                          "the suite." + (f" The previous run (v{s['previous_version']}) collected {s['previous_collected']} "
                                          "tests (history, not current)." if s.get("previous_collected") else ""))
        out = [Evidence("Latest test run", head + collection + "\n" + _test_failures(ctx, None))]
        for g in analysis.groups[:6]:
            extra = [f"{l['role']}: {l['path']}" + (f" ({l['symbol']})" if l.get("symbol") else "")
                     + ("" if l.get("exists") else " [does not exist]") for l in g.locations]
            if extra or g.hints:
                out.append(Evidence(f"Where to look: {g.key}", "\n".join(extra + [f"hint (observation, not a verdict): {h}"
                                                                                  for h in g.hints])))
        out += self._ev_repair(project)
        if focus.failure_group:
            out.append(Evidence(f"Failure group {focus.failure_group}", _failure_group(ctx, GroupArg(key=focus.failure_group))))
        elif analysis.groups:
            out.append(Evidence(f"Leading failure group {analysis.groups[0].key}", _failure_group(ctx, GroupArg(key=analysis.groups[0].key))))
        if analysis.requirements:
            out.append(Evidence("Requirement verification states", "\n".join(f"{k}: {v}" for k, v in analysis.requirements.items())))
        return out

    def _ev_repair(self, project: Project) -> list[Evidence]:
        from .models.code import Proposal
        p = project.read("proposal", Proposal)
        if p is None or p.kind != "test_fix":
            return []
        lines = [f"Repair proposal {p.id}: {p.status}; diagnosis {p.classification} ({p.confidence or '?'} confidence); "
                 f"changes {p.scope or 'nothing'}: {', '.join(p.files) or '-'}",
                 "A proposal is not a fix. It is applied only after the developer approves it."]
        if p.dropped:
            lines.append("Dropped from the proposal (outside its scope): " + ", ".join(p.dropped))
        v = p.validation
        if v is None:
            lines.append("Not validated yet.")
        else:
            lines.append(f"Isolated validation: {v.outcome} - {v.summary}")
            lines.append(f"Baseline: run v{v.baseline_run_version or '-'} {v.baseline_counts}; candidate {v.candidate_counts}")
            if v.delta.regressed:
                lines.append("Regressed: " + ", ".join(v.delta.regressed[:8]))
            if v.delta.fixed:
                lines.append("Fixed: " + ", ".join(v.delta.fixed[:8]))
            lines += [f"Static check: {i.detail}" for i in v.issues[:6]]
        if p.applied:
            lines.append("Applied" + (f" with an override: {p.override_reason}" if p.override_reason else "")
                         + ("; later restored." if p.restored else "."))
        return [Evidence("Tester repair proposal", "\n".join(lines))]

    def _ev_verification(self, project: Project, focus: Focus, text: str) -> list[Evidence]:
        v = self.verification_of(project)
        rows = v["requirements"]
        lines = [f"Code v{v['code_version']}. Requirement status counts: {json.dumps(v['summary'])}"]
        lines += [f"- {r['id']} {r.get('title', '')}: {r['status']}, {len(r.get('tests') or [])} test(s)"
                  + (" (fewer tests than acceptance criteria)" if r.get("thin") else "") for r in rows[:40]]
        out = [Evidence("Verification by requirement", "\n".join(lines)),
               Evidence("Verification risks", "\n".join(f"- {r}" for r in v["risks"]) or "No risks recorded.")]
        t = v["tests"]
        out.append(Evidence("Test evidence", "No test run." if not t else
                            f"{t['counts']} on code v{t['code_version']}; current={t['current']}"
                            + (f"; {t['currency'].get('reason')}" if not t["current"] else ""), bool(t)))
        m = v["mutation"]
        out.append(Evidence("Mutation testing", "Not run." if not m else
                            f"{m.get('headline', '')} score={m['score']} (killed/(killed+survived)), killed {m['killed']}, "
                            f"survived {m['survived']}, timeouts {m.get('timeouts', 0)}, errors {m.get('errors', 0)}, "
                            f"inconclusive {m.get('inconclusive', 0)}, complete={m.get('complete', True)}, "
                            f"current={m['current']}", bool(m)))
        criteria = v["quality"].get("criteria", [])
        if criteria:
            out.append(Evidence("Acceptance criteria evidence", "\n".join(
                f"- {c.get('requirement_id', '')} #{c.get('index', '')}: {c.get('status')}" for c in criteria[:60])))
        return out

    def _ev_deploy(self, project: Project, focus: Focus, text: str) -> list[Evidence]:
        report = project.read("deploy", DeployReport)
        if report is None:
            return [Evidence("Deployment", "No deployment files exist yet. Generate them in P6.", False)]
        status = self.deploy_status(project)
        lines = [f"Stage: {status['stage']} – {status['label']}", f"Configuration approved: {status['approved']}",
                 f"Verified (built, started and answered, for the current files): {status['verified']}"]
        if status.get("reason"):
            lines.append(status["reason"])
        if report.outcome:
            lines.append(f"Last outcome: {report.outcome}")
        if report.spec:
            lines.append(f"Application type: {report.spec.kind}; entry point: {report.spec.entrypoint}")
        lines.append("Checks:\n" + "\n".join(f"- {c.name}: {c.status} {clip(c.detail, 900)}" for c in report.checks))
        if report.diagnosis:
            lines.append("Diagnosis: " + clip(json.dumps(report.diagnosis)[:1500], 1500))
        out = [Evidence("Deployment status and checks", "\n".join(lines))]
        for path in [p for p in report.files if "dockerfile" in p.lower() or p.endswith(("compose.yml", "compose.yaml"))][:2]:
            content = CodeWriter(project).read(path)
            if content:
                out.append(Evidence(f"Deployment file {path}", clip(content, 3000, path)))
        return out

    def _ev_runtime(self, project: Project, focus: Focus, text: str) -> list[Evidence]:
        state = self.runtime_context(project) if self.runtime_context else ""
        if not state:
            return [Evidence("Run & Preview state (recorded by Wingman)", "No Run & Preview state is available.", False)]
        return [Evidence("Run & Preview state (recorded by Wingman)", state)]

    def _ev_maintenance(self, project: Project, focus: Focus, text: str) -> list[Evidence]:
        drift = project.read("drift", DriftReport)
        a = self.alignment_of(project)
        out: list[Evidence] = []
        if drift is None:
            out.append(Evidence("Drift scan", "No drift scan is recorded. Use 'Scan for drift' in P7.", False))
        else:
            d = a.get("drift") or {}
            items = [i for i in drift.items if i.severity != "info"]
            lines = [f"Scanned design v{drift.design_version} against code v{drift.code_version} on "
                     f"{time.strftime('%d %b %H:%M', time.localtime(drift.scanned_at)) if drift.scanned_at else 'unknown'}; "
                     + ("current for the project" if d.get("current") else "OUTDATED: the design or code changed since")]
            lines += [f"- [{i.severity}] {i.kind} {i.element} ({i.path or '-'}): {i.detail}"
                      + (f" | design: {i.design}" if i.design else "") + (f" | code: {i.code}" if i.code else "") for i in items[:40]]
            if drift.edited_files:
                lines.append("Files edited outside Wingman: " + ", ".join(drift.edited_files[:10]))
            lines.append(drift.note)
            out.append(Evidence("Drift scan", "\n".join(lines)))
        lines = [f"Code state: {a.get('code_state')}; code built from design v{a.get('code_design_version')}, "
                 f"approved design v{a.get('approved_design_version')}"]
        if a.get("pending_change"):
            lines.append(f"Open code update: {a['pending_change'].get('id')}")
        out.append(Evidence("Design/code alignment", "\n".join(lines)))
        if focus.file:
            out += self._ev_file(project, focus.file, focus.symbol)
        return out

    def _plan_line(self, plan) -> str:
        superseded = any(s.action.startswith("Superseded") for s in plan.steps)
        return (f"{plan.id} [{plan.kind}] {plan.status.replace('_', ' ')}{' (superseded)' if superseded else ''}: "
                f"{plan.request[:160]}")

    def _ev_changes(self, project: Project, focus: Focus, text: str) -> list[Evidence]:
        plans = self.list_changes(project)
        out = [Evidence("Change requests", "\n".join(self._plan_line(p) for p in plans[-25:]) or "No change requests yet.")]
        waiting = [p.id + (" (gate 1: plan)" if p.status == "awaiting_approval" else " (gate 2: code diff)")
                   for p in plans if p.status in ("awaiting_approval", "awaiting_code_approval")]
        out.append(Evidence("Waiting for your decision", ", ".join(waiting) or "Nothing."))
        ids = list(dict.fromkeys([*( [focus.change_id] if focus.change_id else []), *[i.upper() for i in CH_RE.findall(text)]]))
        for cid in ids[:2]:
            out += self._ev_change_detail(project, cid)
        return out

    def _ev_change_detail(self, project: Project, cid: str) -> list[Evidence]:
        try:
            plan = self.get_change(project, cid)
        except Exception:
            return [Evidence(cid, f"{cid} does not exist in this project.", False)]
        lines = [self._plan_line(plan), f"Understanding: {plan.understanding or '-'}"]
        if any(plan.requirements_diff.values()):
            lines.append(f"Requirements diff: {json.dumps(plan.requirements_diff)}")
        if any(plan.design_diff.values()):
            lines.append(f"Design diff: {json.dumps(plan.design_diff)}")
        if plan.affected_files:
            lines.append("Affected files: " + ", ".join(plan.affected_files[:20]))
        if plan.code_changes:
            lines.append("Proposed code changes: " + ", ".join(f"{c.path} ({c.category})" for c in plan.code_changes[:20]))
        if plan.tests_to_write:
            lines.append("Tests to write for: " + ", ".join(plan.tests_to_write))
        if plan.risks:
            lines.append("Risks:\n" + "\n".join(f"- {r}" for r in plan.risks[:8]))
        if plan.verification:
            lines.append("Verification: " + clip(plan.verification.model_dump_json(), 1200))
        if plan.error:
            lines.append(f"Error: {plan.error}")
        if plan.applied:
            lines.append("Applied: " + ", ".join(plan.applied))
        lines.append("Recent steps:\n" + "\n".join(f"- {s.actor}: {s.action}{(' – ' + s.detail[:200]) if s.detail else ''}"
                                                 for s in plan.steps[-8:]))
        return [Evidence(f"Change request {cid}", "\n".join(lines))]

    def _ev_trace(self, project: Project, focus: Focus, text: str) -> list[Evidence]:
        trace = self.trace_of(project)
        nodes, edges = trace.get("nodes", []), trace.get("edges", [])
        kinds: dict[str, int] = {}
        for n in nodes:
            kinds[n.get("kind", "?")] = kinds.get(n.get("kind", "?"), 0) + 1
        linked = {e.get("source") for e in edges} | {e.get("target") for e in edges}
        orphans = [n["id"] for n in nodes if n["id"] not in linked][:25]
        out = [Evidence("Trace graph", f"{len(nodes)} nodes ({json.dumps(kinds)}), {len(edges)} links.\n"
                        + ("Elements without any link: " + ", ".join(orphans) if orphans else "Every element has a link."))]
        from .tools.registry import RefArg, ToolContext, _trace_impact
        ctx = ToolContext(project=project, trace=lambda: trace, test_analysis=lambda: None, sources=lambda: {})
        refs = [r for r in [focus.element, focus.requirement_id, f"file:{focus.file}" if focus.file else None] if r]
        refs += [r for r in REQ_RE.findall(text) if r not in refs]
        for ref in refs[:3]:
            out.append(Evidence(f"Linked to {ref}", _trace_impact(ctx, RefArg(ref=ref))))
        if focus.element:
            out += self._ev_element(project, focus.element)
        return out

    def _ev_budget(self, project: Project, focus: Focus, text: str) -> list[Evidence]:
        e = self.evidence_of(project)
        llm = e["llm"]
        limits = self.budget_limits(project)
        lines = [f"AI calls: {llm['calls']} (plus {llm['cached']} answered from the cache), failed: {llm['failed_calls']}",
                 f"Tokens: {llm['input_tokens']} in, {llm['output_tokens']} out",
                 f"Cost: ${llm['usd']:.4f}" + (" (some provider costs unknown)" if llm["usd_uncertain"] else ""),
                 f"Mode: {llm['mode']}; models: {json.dumps(llm['models'])}",
                 "By agent: " + "; ".join(f"{a}: {v['calls']} calls, ${v['usd']:.4f}" for a, v in llm["by_agent"].items()),
                 f"Budget limits: {limits.max_calls_per_project or 'unlimited'} calls, "
                 f"${limits.max_usd_per_project if limits.max_usd_per_project is not None else 'unlimited'} per project, "
                 f"{limits.max_calls_per_operation or 'unlimited'} calls per operation"]
        ops = [x for x in project.events(limit=2000) if x.get("type") == "operation" and x.get("status") != "started"][-8:]
        if ops:
            lines.append("Recent operations:\n" + "\n".join(f"- {o.get('label', '?')}: {o.get('status', o.get('outcome', ''))}" for o in ops))
        return [Evidence("AI usage and budget (recorded by Wingman)", "\n".join(lines))]

    def _ev_unknown_refs(self, project: Project, text: str) -> list[Evidence]:
        """Ids in the question that do not exist: said explicitly, so they are never invented."""
        notes = []
        doc = project.read("requirements", RequirementsDoc)
        known = {r.id for r in doc.requirements} if doc else set()
        for rid in dict.fromkeys(REQ_RE.findall(text)):
            if rid not in known:
                notes.append(f"{rid} does not exist (requirements: {', '.join(sorted(known, key=lambda x: int(x[4:]))) or 'none'}).")
        plans = {p.id for p in self.list_changes(project)}
        for cid in dict.fromkeys(i.upper() for i in CH_RE.findall(text)):
            if cid not in plans:
                notes.append(f"{cid} does not exist.")
        return [Evidence("Unknown references", "\n".join(notes), False)] if notes else []

    # ------------------------------------------------------------------ design proposals (before the design approval)

    async def _propose_design_change(self, project: Project, instruction: str) -> None:
        """A design change asked for in the chat is PROPOSED: the Architect's revision is stored with its diff, the
        unrequested edits and the rule findings; the design is unchanged until the developer accepts it."""
        from .agents import Architect
        from .models.design import DesignProposal, DesignProposals
        from .tools.design_rules import check_design
        from .tools.docs import design_diff, unrequested_changes
        requirements = project.read("requirements", RequirementsDoc)
        design = project.read("design", DesignModel)
        architect = Architect(self._context(project))
        revision = await architect.revise(design, requirements, instruction)
        diff = design_diff(design, revision.design)
        if not any(diff.values()):
            architect.say("I looked at it and would not change the design for this. Nothing was changed.",
                          payload={"mode": "explanation"})
            return
        surprises = unrequested_changes(design, revision.design, instruction)
        findings, _ = check_design(revision.design, requirements)
        stored = project.read("design_proposals", DesignProposals) or DesignProposals()
        item = DesignProposal(id=f"D{len(stored.items) + 1}", ts=time.time(), instruction=instruction[:2000],
                              summary=revision.change_summary, base_version=project.meta().versions.get("design", 0),
                              design=revision.design, diff=diff, unrequested=surprises,
                              findings=[f.message for f in findings if f.severity == "error"][:12])
        stored.items.append(item)
        project.put("design_proposals", stored)
        self._publish(project, {"type": "artefact", "artefact": "design_proposals", "version": 0, "agent": "architect"})
        architect.say(revision.change_summary, kind="design_proposal",
                      payload={"proposal_id": item.id, "diff": diff, "unrequested": surprises, "findings": item.findings,
                               "base_version": item.base_version, "mode": "proposal"})

    def design_proposals(self, project: Project) -> list[dict[str, Any]]:
        from .models.design import DesignProposals
        stored = project.read("design_proposals", DesignProposals) or DesignProposals()
        current = project.meta().versions.get("design", 0)
        approved = project.meta().phases["design"].status == "approved"
        out = []
        for item in stored.items:
            status = item.status
            if status == "pending" and (item.base_version != current or approved):
                status = "outdated"
            out.append(item.model_dump(exclude={"design"}) | {"status": status})
        return out

    def resolve_design_proposal(self, project_id: str, proposal_id: str, accept: bool) -> None:
        from .models.design import DesignProposals
        from .orchestrator import BusyError, SuggestionError
        if self.is_busy(project_id):
            raise BusyError("The agents are still working; try again in a moment.")
        project = self.store.get(project_id)
        stored = project.read("design_proposals", DesignProposals) or DesignProposals()
        item = next((i for i in stored.items if i.id == proposal_id), None)
        if item is None:
            raise KeyError(proposal_id)
        if item.status != "pending":
            raise SuggestionError("This proposal was already resolved.")
        if not accept:
            item.status = "rejected"
            project.put("design_proposals", stored)
            self._publish(project, {"type": "artefact", "artefact": "design_proposals", "version": 0, "agent": "developer"})
            self._say(project, "system", f"Design proposal {item.id} rejected. The design is unchanged.", kind="notice")
            return
        if project.meta().phases["design"].status == "approved":
            raise SuggestionError("The design was approved after this proposal was made. Describe the change again; it "
                                  "becomes a tracked change in the Change Studio.")
        if item.base_version != project.meta().versions.get("design", 0):
            raise SuggestionError("The design changed after this proposal was made. Ask again for a current one.")
        self._launch(project_id, "applying the accepted design proposal", lambda p: self._apply_design_proposal(p, proposal_id))

    async def _apply_design_proposal(self, project: Project, proposal_id: str) -> None:
        from .agents import Architect
        from .models.design import DesignProposals
        from .tools.docs import design_diff
        stored = project.read("design_proposals", DesignProposals) or DesignProposals()
        item = next(i for i in stored.items if i.id == proposal_id)
        old = project.read("design", DesignModel)
        await self._save_design(project, item.design, agent="architect",
                                summary=f"{item.id} accepted in the chat: {item.summary}"[:200])
        item.status = "accepted"
        project.put("design_proposals", stored)
        self._publish(project, {"type": "artefact", "artefact": "design_proposals", "version": 0, "agent": "developer"})
        Architect(self._context(project)).say(f"Applied design proposal {item.id}: {item.summary}", kind="changes",
                                              payload={"artefact": "design", "diff": design_diff(old, item.design)})
        self._phase(project, "design", "review", "Changed; review again")
        await self._review(project, auto_fix=False, semantic=True)
