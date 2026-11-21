"""Read-only tools an agent may call while investigating. Bounded, scoped to one project, and logged.

Agents never get a shell. They can look at generated files and structure, nothing else.
"""

from __future__ import annotations

from typing import Any, Callable, Literal

from pydantic import BaseModel, Field

from ..store import Project
from .codewriter import CodeWriter
from .pyast import parse_module

MAX_STEPS = 4
MAX_RESULT_CHARS = 6000


class ToolCall(BaseModel):
    tool: Literal["read_file", "list_files", "symbols", "done"]
    path: str = Field(description="Path relative to the application root; empty for list_files and done.")


class ProjectTools:
    def __init__(self, project: Project, emit: Callable[[dict[str, Any]], None], agent: str):
        self.writer = CodeWriter(project)
        self.emit = emit
        self.agent = agent
        self.log: list[dict[str, str]] = []

    def run(self, call: ToolCall) -> str:
        if call.tool == "read_file":
            text = self.writer.read(call.path)
            result = text[:MAX_RESULT_CHARS] if text is not None else f"(no such file: {call.path})"
        elif call.tool == "list_files":
            result = "\n".join(self.writer.list_files())
        elif call.tool == "symbols":
            text = self.writer.read(call.path)
            if text is None:
                result = f"(no such file: {call.path})"
            else:
                module = parse_module(call.path, text)
                result = module.error or "\n".join(
                    f"class {c.name}({', '.join(c.bases)}): " + ", ".join(c.methods) for c in module.classes.values()
                ) or "(no classes)"
        else:
            result = "done"
        self.log.append({"tool": call.tool, "path": call.path})
        self.emit({"type": "activity", "agent": self.agent, "text": f"Tool {call.tool} {call.path}".strip()})
        self.emit({"type": "tool", "agent": self.agent, "tool": call.tool, "path": call.path, "chars": len(result)})
        return result
