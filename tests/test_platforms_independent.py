"""platforms는 konuri의 다른 코드를 불러오지 않는다(ADR-0004)."""

import ast
from pathlib import Path

import konuri_platforms


def test_platforms_does_not_import_konuri() -> None:
    root = Path(konuri_platforms.__file__).parent
    found: list[str] = []
    for path in root.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(), str(path))):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names = [node.module]
            found += [f"{path.name}: {n}" for n in names if n.split(".")[0] == "konuri"]
    assert found == []
