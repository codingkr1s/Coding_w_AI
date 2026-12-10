"""Regression tests for the dependency preflight and local test helper modules.

Defect (Battleships showcase): tests/integration/_api.py is imported by its bare name (`from _api import ...`), because
pytest and tests/conftest.py put that folder on sys.path. The preflight only knew the first path component of a file as
a local name, reported `_api` as an unresolved third-party import, and the change verification refused to run the tests
("Tests not run: ... imports '_api', no declared dependency provides it"). All 35 recorded preflight runs of that
showcase contain exactly this issue.
"""
from pathlib import Path

from wingman.tools import preflight

PROBE = {"python": "3.12", "modules": {"fastapi": ["fastapi"], "pytest": ["pytest"], "httpx": ["httpx"]},
         "dists": ["fastapi", "pytest", "httpx"]}
APP = "from fastapi import FastAPI\nimport sqlite3\nfrom battleships.models import Game\napp = FastAPI()\n"
CONFTEST = ("import pathlib\nimport sys\n"
            "sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))\n"
            "sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / 'integration'))\n")
HELPER = "def sunk_cells(payload):\n    return [c for c in payload['cells'] if c['sunk']]\n"
TEST = "from _api import sunk_cells\n\n\ndef test_helper():\n    assert sunk_cells({'cells': []}) == []\n"
FILES = ["battleships/__init__.py", "battleships/models.py", "main.py", "tests/conftest.py",
         "tests/integration/_api.py", "tests/integration/test_req10.py"]
SOURCES = {"main.py": APP, "battleships/models.py": "class Game: ...\n", "battleships/__init__.py": "",
           "tests/conftest.py": CONFTEST, "tests/integration/_api.py": HELPER, "tests/integration/test_req10.py": TEST}


def analyse(sources=None, files=None, requirements="fastapi\n", probe=PROBE):
    return preflight.analyse(sources or SOURCES, files or FILES, requirements, probe, "img", "base")


def modules(report):
    return sorted(i.module or i.distribution for i in report.blocking)


# B1: a local helper module in the tests folder is resolved
def test_b1_a_local_test_helper_is_not_an_unresolved_dependency():
    report = analyse()
    assert modules(report) == []
    assert report.ok
    assert "_api" not in [i.module for i in report.issues]


def test_b1_helper_packages_and_helpers_directly_under_tests_are_resolved_too():
    files = [*FILES, "tests/helpers/__init__.py", "tests/shared.py"]
    sources = {**SOURCES, "tests/helpers/__init__.py": "", "tests/shared.py": "X = 1\n",
               "tests/integration/test_req10.py": TEST + "import helpers\nimport shared\n"}
    assert modules(analyse(sources, files)) == []


# B2: a normal installed dependency is recognised
def test_b2_a_declared_and_installed_dependency_is_fine():
    report = analyse()
    assert report.ok and report.issues == []
    assert "fastapi" in report.third_party


# B3: genuinely missing dependencies are still reported
def test_b3_an_unknown_module_is_still_blocking():
    sources = {**SOURCES, "tests/integration/test_req10.py": TEST + "import totally_unknown_pkg\n"}
    report = analyse(sources)
    assert modules(report) == ["totally_unknown_pkg"]
    assert [i.kind for i in report.blocking] == ["unresolved"]


def test_b3_a_declared_but_not_installed_dependency_is_still_blocking():
    report = analyse(requirements="fastapi\njinja2\n", probe=PROBE)
    assert any(i.kind == "not_installed" and i.distribution == "jinja2" for i in report.blocking)


def test_b3_an_underscore_name_is_not_local_by_itself():
    sources = {**SOURCES, "main.py": APP + "import _not_a_project_file\n"}
    assert "_not_a_project_file" in modules(analyse(sources))


def test_b3_the_helper_exemption_does_not_apply_to_application_code():
    sources = {**SOURCES, "main.py": APP + "import _api\n"}   # the app imports a name that only the tests folder provides
    assert "_api" in modules(analyse(sources))


# B4: a local helper must not hide a real dependency of the same name
def test_b4_a_helper_named_like_a_declared_missing_dependency_does_not_hide_it():
    files = [*FILES, "tests/requests.py"]
    sources = {**SOURCES, "tests/requests.py": "def get(url): ...\n",
               "tests/integration/test_req10.py": TEST + "import requests\n"}
    report = analyse(sources, files, requirements="fastapi\nrequests\n")
    assert any(i.module == "requests" and i.kind == "not_installed" and i.severity == "blocking" for i in report.issues)


def test_b4_a_helper_named_like_an_installed_distribution_is_still_checked_as_that_distribution():
    files = [*FILES, "tests/httpx.py"]
    sources = {**SOURCES, "tests/httpx.py": "x = 1\n", "tests/integration/test_req10.py": TEST + "import httpx\n"}
    report = analyse(sources, files)
    # still a third-party import (listed as such), not silently treated as the project's own module
    assert "httpx" in report.third_party
    assert modules(report) == []


# B5: ordinary project imports behave as before
def test_b5_standard_project_imports_are_unchanged():
    report = analyse()
    assert report.third_party == {"fastapi": ["main.py"], "pytest": []} or "fastapi" in report.third_party
    assert not [i for i in report.issues if i.severity in ("blocking", "warning")]


def test_b5_without_a_probe_an_unknown_import_is_still_reported():
    sources = {**SOURCES, "main.py": APP + "import some_missing_lib\n"}
    report = preflight.analyse(sources, FILES, "fastapi\n", None, "", "unknown")
    assert any(i.module == "some_missing_lib" and i.kind == "unresolved" for i in report.issues)
    assert "_api" not in [i.module for i in report.issues]


# The actual Battleships showcase: its recorded sources must no longer produce the `_api` issue
def test_the_real_battleships_sources_no_longer_report_the_helper():
    root = Path(__file__).resolve().parents[2] / "showcases" / "02-battleships" / "project" / "app"
    assert root.is_dir(), f"showcase sources not found at {root}"
    files = [p.relative_to(root).as_posix() for p in root.rglob("*")
             if p.is_file() and p.suffix in (".py", ".txt") and "__pycache__" not in p.parts]
    sources = {f: (root / f).read_text(encoding="utf-8") for f in files if f.endswith(".py")}
    assert "tests/integration/_api.py" in files
    report = preflight.analyse(sources, files, (root / "requirements.txt").read_text(encoding="utf-8"), None, "", "unknown")
    assert "_api" not in [i.module for i in report.issues]
