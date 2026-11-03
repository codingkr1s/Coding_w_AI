import zlib

import httpx
import pytest

from wingman.models.design import SequenceStep
from wingman.tools.plantuml import PlantUMLRenderer, encode
from wingman.tools.uml import render_views, sequence_diagram

PLANTUML = "http://localhost:18080"


def plantuml_available() -> bool:
    try:
        return httpx.get(PLANTUML, timeout=1).status_code < 500
    except httpx.HTTPError:
        return False


def test_views_cover_all_diagram_types(design):
    views = render_views(design)
    kinds = [v.kind for v in views]
    assert kinds.count("sequence") == len(design.sequences)
    assert {"use-case", "class", "component", "deployment"} <= set(kinds)
    for view in views:
        assert view.source.startswith("@startuml") and view.source.endswith("@enduml")


def test_elements_link_back_to_the_model(design):
    classes = next(v for v in render_views(design) if v.kind == "class").source
    assert "[[#wm:class:TaskService]]" in classes
    components = next(v for v in render_views(design) if v.kind == "component").source
    assert "[[#wm:component:Task%20API]]" in components


def test_sequence_repairs_unbalanced_fragments(design):
    seq = design.sequences[0]
    seq.steps = [
        SequenceStep(kind="loop", source="", target="", text="each task"),
        SequenceStep(kind="else", source="", target="", text="invalid in a loop"),
        SequenceStep(kind="call", source="User", target="TaskController", text="get_tasks(status)"),
        SequenceStep(kind="end", source="", target="", text=""),
        SequenceStep(kind="end", source="", target="", text=""),
        SequenceStep(kind="alt", source="", target="", text="never closed"),
    ]
    source = sequence_diagram(design, seq)
    assert "else invalid" not in source
    assert source.count("\nend") == 2  # one closes the loop, one auto-closes the alt


def test_encode_round_trips():
    alphabet = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz-_"
    source = "@startuml\nAlice -> Bob : hello ünïcode\n@enduml"
    encoded = encode(source)
    data = bytearray()
    for i in range(0, len(encoded), 4):
        a, b, c, d = (alphabet.index(ch) for ch in encoded[i:i + 4])
        data += bytes([(a << 2) | (b >> 4), ((b & 0xF) << 4) | (c >> 2), ((c & 0x3) << 6) | d])
    assert zlib.decompressobj(-15).decompress(bytes(data)).decode() == source


@pytest.mark.plantuml
@pytest.mark.skipif(not plantuml_available(), reason="PlantUML server not running")
def test_encoded_url_is_accepted_by_the_server():
    response = httpx.get(f"{PLANTUML}/svg/{encode('@startuml' + chr(10) + 'Alice -> Bob : hi' + chr(10) + '@enduml')}")
    assert response.status_code == 200 and "Alice" in response.text


@pytest.mark.plantuml
@pytest.mark.skipif(not plantuml_available(), reason="PlantUML server not running")
async def test_every_view_renders_without_syntax_errors(design):
    renderer = PlantUMLRenderer(PLANTUML, public_fallback=False)
    for view in render_views(design):
        result = await renderer.render(view.source)
        assert result.ok, f"{view.name}: {result.error} (line {result.error_line})"
        assert "#wm:" in result.svg or view.kind == "deployment"


@pytest.mark.plantuml
@pytest.mark.skipif(not plantuml_available(), reason="PlantUML server not running")
async def test_syntax_errors_are_reported_with_line():
    renderer = PlantUMLRenderer(PLANTUML, public_fallback=False)
    result = await renderer.render("@startuml\nclass A {\n  +x: int\n\nUser -->> \n@enduml")
    assert not result.ok and result.error and result.error_line
    unrecognised = await renderer.render("@startuml\nclass A {\n@enduml")
    assert not unrecognised.ok and unrecognised.error and unrecognised.svg
