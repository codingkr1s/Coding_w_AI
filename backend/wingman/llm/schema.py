"""JSON schema preparation and JSON extraction for structured LLM output."""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel

# Keywords that some providers' structured-output modes reject. Pydantic still
# validates the parsed result, so nothing is lost by stripping them here.
_DROP = {
    "title", "default", "examples", "pattern", "format",
    "minLength", "maxLength", "minimum", "maximum", "minItems", "maxItems", "uniqueItems",
}
_NAME_MAPS = {"properties", "$defs", "patternProperties"}


def strict_schema(model: type[BaseModel]) -> dict:
    """Pydantic model -> self-contained JSON schema for strict structured output.

    Every object gets `additionalProperties: false` and lists all its properties
    as required; `$ref`s are inlined so providers without ref support work too.
    """
    schema = model.model_json_schema()
    defs = schema.pop("$defs", {})
    return _clean(schema, defs)


def _clean(node: Any, defs: dict) -> Any:
    if isinstance(node, list):
        return [_clean(item, defs) for item in node]
    if not isinstance(node, dict):
        return node
    if "$ref" in node:
        resolved = _clean(defs[node["$ref"].rsplit("/", 1)[-1]], defs)
        if isinstance(resolved, dict) and node.get("description"):
            # the field's own description ("Keep its id.") is part of the instruction: keep it next to the inlined type
            resolved = {**resolved, "description": node["description"]}
        return resolved

    out: dict[str, Any] = {}
    for key, value in node.items():
        if key in _DROP:
            continue
        if key in _NAME_MAPS:
            out[key] = {name: _clean(sub, defs) for name, sub in value.items()}
        else:
            out[key] = _clean(value, defs)
    if out.get("type") == "object":
        out["required"] = list(out.get("properties", {}))
        out["additionalProperties"] = False
    return out


def schema_instruction(schema: dict) -> str:
    """Prompt suffix for providers without native schema enforcement."""
    return (
        "\n\nRespond with a single JSON object that conforms to this JSON schema. "
        "Output only the JSON, no prose and no code fences.\n"
        f"<schema>\n{json.dumps(schema)}\n</schema>"
    )


def extract_json(text: str) -> Any:
    """Parse the first JSON object or array in `text` (tolerates code fences and prose)."""
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    decoder = json.JSONDecoder()
    for start, char in enumerate(text):
        if char in "{[":
            try:
                value, _ = decoder.raw_decode(text[start:])
                return value
            except json.JSONDecodeError:
                continue
    raise ValueError("no JSON object found in the model reply")


def minimal_instance(schema: dict) -> Any:
    """Smallest value that satisfies `schema` (used by the mock provider)."""
    if "enum" in schema:
        return schema["enum"][0]
    if "anyOf" in schema:
        return minimal_instance(schema["anyOf"][0])
    kind = schema.get("type")
    if kind == "object":
        return {name: minimal_instance(sub) for name, sub in schema.get("properties", {}).items()}
    if kind == "array":
        return []
    if kind == "boolean":
        return False
    if kind in ("integer", "number"):
        return 0
    if kind == "null":
        return None
    return ""
