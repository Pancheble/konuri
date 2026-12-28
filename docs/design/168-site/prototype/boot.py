# 브라우저 안의 파이썬에서 konuri web의 주소들을 그대로 부른다. 체험판에 필요 없는 무거운 것은 빈 껍데기로 둔다.
import json
import sys
from importlib.machinery import ModuleSpec
from pathlib import Path
from unittest.mock import MagicMock


class Empty:
    names = {"av", "numpy", "mcp", "fcntl", "yt_dlp", "faster_whisper"}

    def find_spec(self, name, path=None, target=None):
        return ModuleSpec(name, self, is_package=True) if name.split(".")[0] in self.names else None

    def create_module(self, spec):
        got = MagicMock(name=spec.name)
        got.__path__, got.__spec__ = [], spec
        return got

    def exec_module(self, module):
        pass


sys.meta_path.insert(0, Empty())
sys.path.insert(0, "src")
from konuri.runtime import Runtime
from konuri.web.server import ROUTES, Conflict

runtime = Runtime(Path("ws"))


def ask(method, path, body):
    try:
        got = ROUTES[method, path](runtime, json.loads(body))
        return json.dumps([200, got.decode() if isinstance(got, bytes) else json.dumps(got, ensure_ascii=False)])
    except Conflict as e:
        return json.dumps([409, json.dumps({"error": str(e), "sql": e.sql})])
    except (ValueError, KeyError, TypeError, OSError) as e:
        return json.dumps([400, json.dumps({"error": str(e)})])
