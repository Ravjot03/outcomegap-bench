"""Required test 4: evaluator modules cannot import the label generator."""

import ast
import pkgutil
import subprocess
import sys
from pathlib import Path

import outcomegap.evaluators

MODULES = ["outcomegap.evaluators"] + [
    f"outcomegap.evaluators.{m.name}"
    for m in pkgutil.iter_modules(outcomegap.evaluators.__path__)
]


def test_no_cases_import_in_source():
    for path in Path(outcomegap.evaluators.__path__[0]).rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                assert node.level == 0, f"{path}: use absolute imports"
                names = [f"{node.module}.{a.name}" for a in node.names]
            else:
                continue
            assert not any(n.startswith("outcomegap.cases") for n in names), path


def test_no_transitive_import():
    """Import every evaluator in a clean interpreter and inspect what got loaded."""
    code = ("import sys, importlib\n"
            f"[importlib.import_module(m) for m in {MODULES!r}]\n"
            "print([m for m in sys.modules if m.startswith('outcomegap.cases')])")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"
