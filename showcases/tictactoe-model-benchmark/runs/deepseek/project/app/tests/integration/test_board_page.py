"""Board page rendering: REQ-1, REQ-9 (restart control), REQ-11 (form controls), REQ-14."""

import html as html_lib
import re

import pytest

from tic_tac_toe_web_game.controllers import create_app

CELL_NAME_RE = re.compile(r"name=[\"']cell[\"']")
MARK_RE = re.compile(r">\s*([XO])\s*<")


def board_path(app):
    """Path of the board page (the index view)."""
    for rule in app.url_map.iter_rules():
        if rule.endpoint.endswith("index"):
            return rule.rule
    return "/"


def make_client():
    app = create_app()
    return app, app.test_client()


def cell_regions(page):
    """Split the page into one chunk per cell submit control, in document order."""
    positions = [m.start() for m in CELL_NAME_RE.finditer(page)]
    starts = []
    for pos in positions:
        start = page.rfind("<", 0, pos)
        starts.append(start if start != -1 else pos)
    regions = []
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else len(page)
        regions.append(page[start:end])
    return regions


def cell_marks(page):
    marks = []
    for region in cell_regions(page):
        match = MARK_RE.search(region)
        marks.append(match.group(1) if match else "")
    return marks


def winning_class_count(page):
    """Number of elements whose class list contains the token 'winning'."""
    cleaned = re.sub(r"<style.*?</style>", "", page, flags=re.S | re.I)
    count = 0
    for match in re.finditer(r"class=[\"']([^\"']*)[\"']", cleaned):
        if "winning" in match.group(1).split():
            count += 1
    return count


@pytest.mark.requirement("REQ-1")
@pytest.mark.criterion("REQ-1", 1)
def test_board_renders_nine_cells_in_row_major_order():
    app, client = make_client()
    response = client.get(board_path(app))
    assert response.status_code == 200
    page = response.get_data(as_text=True)

    regions = cell_regions(page)
    assert len(regions) == 9

    values = []
    for region in regions:
        match = re.search(r"value=[\"'](\d+)[\"']", region)
        assert match is not None, "each cell control must carry its cell identifier"
        values.append(match.group(1))
    assert values == [str(index) for index in range(9)]


@pytest.mark.requirement("REQ-1")
@pytest.mark.criterion("REQ-1", 2)
def test_new_board_is_empty_and_x_moves_first():
    app, client = make_client()
    response = client.get(board_path(app))
    assert response.status_code == 200
    page = response.get_data(as_text=True)

    assert cell_marks(page) == [""] * 9
    assert "X's turn" in html_lib.unescape(page)


@pytest.mark.requirement("REQ-9")
@pytest.mark.criterion("REQ-9", 3)
def test_restart_control_present_on_new_game():
    app, client = make_client()
    page = client.get(board_path(app)).get_data(as_text=True)
    assert "restart" in page.lower()


@pytest.mark.requirement("REQ-11")
@pytest.mark.criterion("REQ-11", 3)
def test_cells_are_submit_controls_inside_forms_without_javascript():
    app, client = make_client()
    page = client.get(board_path(app)).get_data(as_text=True)

    forms = re.findall(r"<form\b.*?</form>", page, flags=re.S | re.I)
    cell_forms = [form for form in forms if CELL_NAME_RE.search(form)]
    assert len(cell_forms) == 9
    for form in cell_forms:
        assert re.search(r"<button\b", form, re.I) or re.search(
            r'<input[^>]+type=["\']submit["\']', form, re.I
        ), "each cell form must contain a submit control"

    assert page.lower().count("<form") >= 9
    assert "<script" not in page.lower()


@pytest.mark.requirement("REQ-14")
@pytest.mark.criterion("REQ-14", 1)
def test_no_external_resource_urls():
    app, client = make_client()
    page = client.get(board_path(app)).get_data(as_text=True)

    external = re.findall(r'(?:href|src)=["\'](https?://[^"\']+)["\']', page, flags=re.I)
    assert external == []


@pytest.mark.requirement("REQ-14")
@pytest.mark.criterion("REQ-14", 2)
def test_page_is_styled_from_its_own_origin():
    app, client = make_client()
    page = client.get(board_path(app)).get_data(as_text=True)

    has_inline_style = "<style" in page.lower()
    has_local_stylesheet = re.search(
        r'<link[^>]+rel=["\']stylesheet["\'][^>]*>', page, flags=re.I
    ) is not None
    assert has_inline_style or has_local_stylesheet
