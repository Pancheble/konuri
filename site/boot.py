"""브라우저 안의 파이썬(Pyodide)에서 konuri web의 주소들을 그대로 부른다(ADR-0024). demo.js가 읽어서 돌린다.

옆에 app.zip을 푼 src/와 ws/가 있어야 한다. 체험판에서 쓰지 않는 무거운 것은 빈 껍데기로 둔다.
"""

import json
import sys
from collections.abc import Sequence
from importlib.abc import Loader, MetaPathFinder
from importlib.machinery import ModuleSpec
from pathlib import Path
from types import ModuleType
from unittest.mock import MagicMock

EMPTY = {"av", "numpy", "mcp", "fcntl", "yt_dlp", "faster_whisper"}


class Empty(MetaPathFinder, Loader):
    def find_spec(
        self, fullname: str, path: Sequence[str] | None, target: ModuleType | None = None
    ) -> ModuleSpec | None:
        return ModuleSpec(fullname, self) if fullname.split(".")[0] in EMPTY else None

    def create_module(self, spec: ModuleSpec) -> ModuleType:
        return MagicMock(name=spec.name, __path__=[], __spec__=spec)

    def exec_module(self, module: ModuleType) -> None:
        pass


sys.meta_path.insert(0, Empty())
sys.path.insert(0, "src")

from konuri.runtime import Runtime  # noqa: E402
from konuri.web.server import ROUTES, Conflict  # noqa: E402

runtime = Runtime(Path("ws"))


def ask(method: str, path: str, body: str) -> str:
    """서버의 _handle처럼 답한다: [status, 글]을 JSON으로."""
    status = 200
    try:
        got = ROUTES[method, path](runtime, json.loads(body))
        text = got.decode() if isinstance(got, bytes) else json.dumps(got, ensure_ascii=False)
    except Conflict as e:
        status, text = 409, json.dumps({"error": str(e), "sql": e.sql})
    except (ValueError, KeyError, TypeError, OSError) as e:
        status, text = 400, json.dumps({"error": str(e)})
    return json.dumps([status, text])
