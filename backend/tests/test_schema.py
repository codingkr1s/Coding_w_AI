import pytest

from wingman.llm.schema import extract_json, minimal_instance, strict_schema
from wingman.models.design import DesignModel
from wingman.models.requirements import Requirement, RequirementsDoc


def _objects(node):
    if isinstance(node, dict):
        if node.get("type") == "object":
            yield node
        for value in node.values():
            yield from _objects(value)
    elif isinstance(node, list):
        for item in node:
            yield from _objects(item)


def test_strict_schema_is_self_contained_and_closed():
    schema = strict_schema(DesignModel)
    assert "$defs" not in schema and "$ref" not in str(schema)
    for obj in _objects(schema):
        assert obj["additionalProperties"] is False
        assert set(obj["required"]) == set(obj["properties"])


def test_strict_schema_keeps_properties_named_like_dropped_keywords():
    # Requirement has a property called "title", which is also a dropped JSON-schema keyword.
    assert "title" in strict_schema(Requirement)["properties"]
    assert "title" in strict_schema(RequirementsDoc)["properties"]["requirements"]["items"]["properties"]


@pytest.mark.parametrize("text", [
    '{"a": 1}',
    'Here you go:\n```json\n{"a": 1}\n```',
    'prefix {"a": 1} suffix',
])
def test_extract_json(text):
    assert extract_json(text) == {"a": 1}


def test_extract_json_rejects_prose():
    with pytest.raises(ValueError):
        extract_json("no json here")


def test_minimal_instance_validates():
    RequirementsDoc.model_validate(minimal_instance(strict_schema(RequirementsDoc)))
    DesignModel.model_validate(minimal_instance(strict_schema(DesignModel)))
