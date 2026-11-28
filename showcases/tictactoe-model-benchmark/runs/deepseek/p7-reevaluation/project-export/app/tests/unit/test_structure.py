"""Structural requirements for the game-rules modules: REQ-16."""

import ast
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.requirement("REQ-16")
@pytest.mark.criterion("REQ-16", 1)
def test_game_rules_modules_are_small_and_framework_free():
    import tic_tac_toe_web_game.models as models
    import tic_tac_toe_web_game.services as services

    for module in (models, services):
        source = Path(module.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)

        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                imported.add(node.module.split(".")[0])
        assert "flask" not in imported, f"{module.__name__} must not import a web framework"

        classes = [node for node in tree.body if isinstance(node, ast.ClassDef)]
        assert len(classes) <= 3


@pytest.mark.requirement("REQ-16")
@pytest.mark.criterion("REQ-16", 2)
def test_game_rules_import_without_a_running_server():
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import tic_tac_toe_web_game.models, tic_tac_toe_web_game.services",
        ],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stderr
