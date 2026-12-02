"""V-B22: the copilot reaches data only through the API (R137, ADR-029).

Nothing under app/copilot/ imports the data layer (app.db), the services, SQLAlchemy or the database driver,
directly or through anything it imports. Checked on the import graph of a fresh interpreter, which loads every
copilot module and lists what that pulled in, and on each module's own import lines.
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

COPILOT = Path(__file__).resolve().parents[1] / "app" / "copilot"
BACKEND = COPILOT.parents[1]
FORBIDDEN = ("app.db", "app.services", "sqlalchemy", "pg8000", "sqlite3", "app.errors", "app.auth")


def _forbidden(name: str) -> bool:
    return any(name == f or name.startswith(f"{f}.") for f in FORBIDDEN)


def _modules() -> list[str]:
    return sorted(f"app.copilot.{p.stem}" for p in COPILOT.glob("*.py") if p.stem != "__init__")


def test_R137_ADR029_importing_the_copilot_loads_no_data_layer_service_or_driver() -> None:
    modules = _modules()
    assert {"app.copilot.api", "app.copilot.tools", "app.copilot.changes", "app.copilot.conversation"} <= set(modules)
    code = (
        "import importlib, json, sys\n"
        f"sys.path.insert(0, {str(BACKEND)!r})\n"
        f"for m in {modules!r}: importlib.import_module(m)\n"
        "print(json.dumps(sorted(sys.modules)))\n"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True, timeout=30)
    loaded = json.loads(result.stdout)
    assert "app.copilot.conversation" in loaded
    assert [name for name in loaded if _forbidden(name)] == []


def test_R137_no_copilot_module_names_the_data_layer_in_its_imports() -> None:
    for path in COPILOT.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert text.strip(), path  # a module that's empty would pass for the wrong reason
        names: list[str] = []
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Import):
                names += [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names.append(node.module)
        assert [n for n in names if _forbidden(n)] == [], path.name
