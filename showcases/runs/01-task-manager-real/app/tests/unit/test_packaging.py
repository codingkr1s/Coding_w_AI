import ast
import pathlib
import sys

import pytest


@pytest.mark.requirement("REQ-13")
def test_package_imports_only_standard_library():
    package_root = pathlib.Path(__file__).resolve().parents[2] / "wingman_task_cli"
    assert package_root.is_dir()

    allowed = set(sys.stdlib_module_names) | {"wingman_task_cli"}
    offenders = []

    for path in package_root.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    if top not in allowed:
                        offenders.append((str(path), alias.name))
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    continue
                if node.module:
                    top = node.module.split(".")[0]
                    if top not in allowed:
                        offenders.append((str(path), node.module))

    assert offenders == []
