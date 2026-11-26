"""Common agent plumbing: prompts, LLM calls, chat messages and activity events."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, ClassVar

from pydantic import BaseModel

from ..llm import BudgetExceededError, CallScope, LLMRouter, LLMUnavailableError, ProviderQuotaError
from ..store import Project

if TYPE_CHECKING:
    from ..tools.registry import Toolbox

PROMPTS = Path(__file__).parent / "prompts"
TOOL_CHOICE_MAX_TOKENS = 4000


@dataclass
class AgentContext:
    project: Project
    router: LLMRouter
    emit: Callable[[dict[str, Any]], None]
    say: Callable[..., None]
    on_llm_event: Callable[[dict[str, Any]], None]
    scope: CallScope | None = None


class Agent:
    name: ClassVar[str] = "agent"
    title: ClassVar[str] = "Agent"

    def __init__(self, ctx: AgentContext):
        self.ctx = ctx

    def activity(self, text: str) -> None:
        """Tell the developer what this agent is doing right now."""
        self.ctx.emit({"type": "activity", "agent": self.name, "text": text})

    def say(self, text: str, *, kind: str = "text", payload: dict[str, Any] | None = None) -> None:
        self.ctx.say(self.name, text, kind=kind, payload=payload)

    async def ask(
        self, task: str, system: str, content: str,
        schema: type[BaseModel] | None = None, max_tokens: int = 16000,
    ) -> Any:
        result = await self.ctx.router.complete(
            agent=self.name, task=task, system=system,
            messages=[{"role": "user", "content": content}],
            schema=schema, max_tokens=max_tokens, on_event=self.ctx.on_llm_event, scope=self.ctx.scope,
        )
        return result.value


    async def answer_with_evidence(self, question: str, evidence: str, history: str, focus: str) -> str:
        """The Assistant panel: answer one question from evidence Wingman retrieved (read-only), with the conversation."""
        self.activity("Reading the project evidence")
        content = "\n".join([
            block("Conversation so far (oldest first, shortened)", history or "(no earlier messages)"),
            block("What the developer is looking at", focus),
            evidence,
            block("Developer's question", f'"""\n{question}\n"""'),
        ])
        system = prompt("assistant_answer").replace("{role}", self.title)
        return await self.ask(f"{self.name}.assistant", system, content, max_tokens=3000)

    async def investigate(self, goal: str, toolbox: "Toolbox", max_steps: int | None = None) -> str:
        """Bounded evidence gathering: the model chooses among this agent's permitted read-only tools, one per step,
        and stops with "done". Returns the observations for the agent's actual task ("" when it looked at nothing)."""
        from ..tools.registry import choice_model, describe
        model = choice_model(self.name)
        seen: list[str] = []
        for _ in range(max_steps or toolbox.max_steps):
            content = "\n".join([block("Goal", goal), block("Tools you may use", describe(self.name)),
                                  block("Observations so far", "\n\n".join(seen) or "(none)")])
            # The answer is tiny, but reasoning models spend hidden reasoning tokens inside the same limit: a tight cap
            # cuts the answer off and triggers paid repair attempts. The cap is a bound, not a target.
            try:
                choice = await self.ask(f"{self.name}.tools", prompt("tool_use"), content, model,
                                        max_tokens=TOOL_CHOICE_MAX_TOKENS)
            except LLMUnavailableError as e:
                # A selection the model never got into the required shape ends the investigation, not the agent's
                # task: it continues with what it has seen. Budget and quota stops are not swallowed.
                from ..llm.fallback import FallbackConsentRequired
                if isinstance(e, (BudgetExceededError, ProviderQuotaError, FallbackConsentRequired)) or "no valid" not in str(e):
                    raise   # a stop the developer must see (budget, quota, a fallback offer) is never swallowed
                self.ctx.emit({"type": "tool", "agent": self.name, "tool": "(selection)", "status": "rejected",
                               "selected_by": "model", "args": {}, "chars": 0, "path": "",
                               "error": "the model's tool choice did not match the schema; investigation stopped"})
                break
            if choice.tool == "done":
                break
            seen.append(f"#### {choice.tool} {choice.args_json}\n{toolbox.run(choice.tool, choice.args_json)}")
        return "\n\n".join(seen)


@lru_cache(maxsize=None)
def prompt(name: str) -> str:
    return (PROMPTS / f"{name}.md").read_text(encoding="utf-8").strip()


def block(title: str, body: str) -> str:
    """A delimited input section, keeping instructions and data apart."""
    return f"### {title}\n{body.strip()}\n"


def as_json(model: BaseModel) -> str:
    return "```json\n" + model.model_dump_json(indent=1) + "\n```"
