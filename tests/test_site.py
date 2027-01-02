"""site/: 소개 페이지와 체험판을 만들어 GitHub Pages처럼 /konuri/ 아래에 띄워 본다.

브라우저 안에서 도는 파이썬은 깔린 패키지가 하나도 없는 보통 파이썬에서 본다. Pyodide는 받지 않는다.
"""

import json
import subprocess
import sys
import threading
import zipfile
from collections.abc import Iterator
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from test_web_page import opened

REPO = Path(__file__).parent.parent
FUN = 'SELECT name, "group"\nFROM candidates\nWHERE "group" = \'다 같이 노래\''


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("site") / "konuri"
    subprocess.run([sys.executable, REPO / "site/build.py", out], check=True, cwd=out.parent)
    return out


@pytest.fixture(scope="module")
def url(built: Path) -> Iterator[str]:
    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            pass

    handler = partial(Quiet, directory=str(built.parent))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield f"http://127.0.0.1:{server.server_address[1]}/konuri/"
        server.shutdown()


def test_no_path_of_this_computer(built: Path) -> None:
    whole = [p.read_bytes() for p in built.rglob("*") if p.is_file()]
    with zipfile.ZipFile(built / "demo/app.zip") as z:
        whole += [n.encode() + z.read(n) for n in z.namelist()]
        assert not [n for n in z.namelist() if n.endswith("job.json")]
    for path in (Path.home(), REPO, built.parent):
        assert not any(str(path).encode() in data for data in whole), path


def test_candidates_follow_the_title_rules(built: Path) -> None:
    raw = json.loads((built / "demo/raw.json").read_text(encoding="utf-8"))
    names = [c["name"] for c in raw["candidates"]]
    assert 25 <= len(names) <= 35
    assert not [n for n in names if len(n) > 30 or "ㅋ" in n]  # docs/bench/titles.md의 "정한 것"


def test_python_side_without_packages(built: Path, tmp_path: Path) -> None:
    """-I -S: 표준 라이브러리만 보인다. 빈 껍데기 목록에 없는 의존성이 늘면 여기서 걸린다."""
    with zipfile.ZipFile(built / "demo/app.zip") as z:
        z.extractall(tmp_path)
    [source] = [p.name for p in (tmp_path / "ws/sources").iterdir() if p.is_dir()]
    show = {"source": source, "name": "케미"}
    asked: list[tuple[str, str, Any]] = [
        ("POST", "/api/tree", {"sql": FUN}),
        ("POST", "/api/preview", {**show, "sql": FUN}),
        ("POST", "/api/preview", {**show, "sql": "SELECT nope FROM candidates"}),
        ("POST", "/api/filter", {"name": "케미", "sql": FUN}),
        ("GET", "/api/filters", {}),
        ("POST", "/api/filter", {"name": "케미", "sql": FUN, "from": "케미", "base": "다른 것"}),
    ]
    code = (built / "demo/boot.py").read_text(encoding="utf-8") + (
        "\nfor method, path, body in json.loads(sys.stdin.read()):"
        "\n    print(ask(method, path, json.dumps(body)))"
    )

    def run(asked: list[tuple[str, str, Any]]) -> list[tuple[int, Any]]:
        got = subprocess.run(
            [sys.executable, "-I", "-S", "-X", "utf8", "-c", code],
            input=json.dumps(asked),
            capture_output=True,
            text=True,
            cwd=tmp_path,
        )
        assert got.returncode == 0, got.stderr
        lines = [json.loads(line) for line in got.stdout.splitlines()]
        return [(status, json.loads(text)) for status, text in lines]

    tree, kept, wrong, _, names, clash = run(asked)
    [cond] = tree[1]["tree"]["where"]["items"]
    assert cond == {"column": "group", "op": "=", "value": "다 같이 노래"}
    assert run([("POST", "/api/sql", tree[1])]) == [(200, {"sql": FUN})]
    assert kept[0] == 200 and 0 < kept[1]["counts"]["kept"] < kept[1]["counts"]["total"]
    assert set(kept[1]["candidates"][0]) == {"name", "group"}
    assert wrong[0] == 400 and "nope" in wrong[1]["error"]
    assert names == (200, ["케미"])
    assert clash[0] == 409 and clash[1]["sql"].strip() == FUN


def test_home_shows_the_demo(url: str, tmp_path: Path) -> None:
    with opened(url, tmp_path) as page:
        page.wait("!!document.querySelector('iframe').contentDocument?.querySelector('#json .jl')")
        assert page.js("document.querySelectorAll('.cmd button').length") == 4


def test_demo_views_and_sends_to_install(url: str, tmp_path: Path) -> None:
    with opened(url + "demo/", tmp_path) as page:
        page.has("#json", "두부")
        page.has("#sources", "지어낸 방송")
        page.has("#cues", "오늘 진짜 할 말이 많아요")
        page.has("#videonote", "지어낸 방송이라 영상은 없어요.")
        assert not page.js(
            "!!document.querySelector('script[src*=pyodide]')"
        )  # 보기만으로는 안 받는다
        page.click(".jl.cand .fold")
        page.has("#json", '"start"')

        page.click("#add")
        page.click(".mn:popover-open .mi", "source 넣기")
        page.has("#demoask", "찾기는 내 컴퓨터에서 해요")
        page.click("#demoask a", "설치 방법")
        page.wait("location.pathname === '/konuri/' && location.hash === '#install'")


def test_demo_without_pyodide(url: str, tmp_path: Path) -> None:
    with opened(url + "demo/", tmp_path) as page:
        page.has("#json", "두부")
        page.send("Network.enable")
        page.send("Network.setBlockedURLs", urls=["*://cdn.jsdelivr.net/*"])
        page.click("#plus")
        page.click("#pill")
        page.has("#sqlerror", "filter를 준비하지 못했어요")
        page.js("document.querySelector('#panel').hidePopover()")
        page.has("#error", "인터넷 연결을 확인해 주세요")
        assert page.js("document.querySelector('#demowait').hidden")
        page.click(".tab button", "raw")
        page.has("#json", "두부")
        assert page.js(
            "document.querySelector('#error').hidden || !document.querySelector('#error').offsetHeight"
        )
