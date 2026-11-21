"""Common agent plumbing: prompts, LLM calls, chat messages and activity events."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, ClassVar

from pydantic import BaseModel

from ..llm import CallScope, LLMRouter
from ..store import Project

PROMPTS = Path(__file__).parent / "prompts"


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


@lru_cache(maxsize=None)
def prompt(name: str) -> str:
    return (PROMPTS / f"{name}.md").read_text(encoding="utf-8").strip()


def block(title: str, body: str) -> str:
    """A delimited input section, keeping instructions and data apart."""
    return f"### {title}\n{body.strip()}\n"


def as_json(model: BaseModel) -> str:
    return "```json\n" + model.model_dump_json(indent=1) + "\n```"
