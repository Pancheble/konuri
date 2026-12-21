"""konuri web: 서버를 테스트 안에서 띄워 주소마다 runtime의 결과와 같은 것을 돌려주는지, 다른 곳에서 온 요청을
거절하는지 본다. 화면(자바스크립트)은 테스트하지 않는다. 내용은 모두 가짜다.
"""

import json
import threading
from collections.abc import Iterator
from http.client import HTTPConnection
from pathlib import Path
from typing import Any

import pytest
from test_filter import make

from konuri.runtime import Runtime
from konuri.web.conditions import columns, to_sql
from konuri.web.server import make_server

URL = "https://chzzk.naver.com/video/1"


@pytest.fixture
def web(tmp_path: Path, sample: Path) -> Iterator[tuple[Runtime, str, int]]:
    rt, sid = make(tmp_path, sample)
    path = (
        tmp_path / "ws" / "sources" / sid / "source.json"
    )  # 시각 링크를 보려고 플랫폼 주소로 바꾼다
    path.write_text(json.dumps({**json.loads(path.read_text()), "kind": "url", "location": URL}))
    server = make_server(rt, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield rt, sid, server.server_address[1]
    server.shutdown()
    server.server_close()


def call(
    port: int, method: str, path: str, body: Any = None, headers: dict[str, str] | None = None
) -> tuple[int, Any]:
    conn = HTTPConnection("127.0.0.1", port)
    sent = {"Content-Type": "application/json", **(headers or {})}
    conn.request(method, path, None if body is None else json.dumps(body), sent)
    res = conn.getresponse()
    data = res.read()
    conn.close()
    kind = res.getheader("Content-Type") or ""
    return res.status, json.loads(data) if kind.startswith("application/json") else data


def test_page_and_sources(web: tuple[Runtime, str, int]) -> None:
    rt, sid, port = web
    status, page = call(port, "GET", "/")
    assert status == 200 and b"<title>konuri</title>" in page  # 패키지에 실린 페이지
    assert call(port, "GET", "/api/sources") == (
        200,
        [
            {
                "id": sid,
                "streamer": rt.read_source(sid).streamer,
                "location": URL,
                "kind": "url",
                "raw": False,  # raw가 아직 없다
                "duration": None,
                "candidates": None,
            }
        ],
    )
    raw = rt.write_raw(sid)
    _, [got] = call(port, "GET", "/api/sources")
    assert (got["raw"], got["candidates"]) == (True, raw.candidates)
    assert got["duration"] == json.loads(raw.path.read_text())["source"]["duration"]


def test_filters_preview_and_run(web: tuple[Runtime, str, int]) -> None:
    rt, sid, port = web
    sql = 'SELECT quote, name, start, "end", link FROM candidates WHERE used = 1'
    assert call(port, "POST", "/api/filter", {"name": "씀", "sql": sql})[0] == 200
    assert rt.read_filter("씀") == sql + "\n"  # agent가 쓰는 것과 같은 파일
    rt.write_filter("agent가 쓴 것", "SELECT name FROM candidates")
    assert call(port, "GET", "/api/filters") == (200, rt.list_filters())
    assert call(port, "GET", "/api/filter?name=%EC%94%80") == (
        200,
        {"name": "씀", "sql": sql + "\n"},
    )

    status, got = call(port, "POST", "/api/preview", {"source": sid, "sql": sql})
    expected = rt.filter_candidates(sid, sql)
    assert status == 200
    assert (got["candidates"], got["total"]) == (expected.candidates, expected.total)
    assert list(got["candidates"][0]) == ["quote", "name", "start", "end", "link"]  # SELECT의 순서
    [row] = got["candidates"]
    assert got["links"] == [{"start": row["link"], "end": f"{URL}?currentTime={int(row['end'])}"}]

    status, made = call(port, "POST", "/api/run", {"source": sid, "name": "씀"})
    path = Path(made["path"])
    assert (status, made["candidates"], made["total"]) == (200, 1, expected.total)
    assert json.loads(path.read_text())["candidates"] == expected.candidates


def test_columns_and_conditions(web: tuple[Runtime, str, int]) -> None:
    rt, sid, port = web
    status, got = call(port, "GET", f"/api/columns?source={sid}")
    raw = json.loads((rt.workspace.source_dir(sid) / "raw.json").read_text())
    assert status == 200 and got == columns(raw)
    tree: dict[str, Any] = {"where": {"op": "and", "items": []}, "order": [], "columns": ["name"]}
    status, made = call(port, "POST", "/api/sql", {"tree": tree})
    assert (status, made) == (200, {"sql": to_sql(tree)})
    assert call(port, "POST", "/api/tree", {"sql": made["sql"]}) == (200, {"tree": tree})
    assert call(port, "POST", "/api/tree", {"sql": "SELECT count(*) FROM candidates"}) == (
        200,
        {"tree": None},  # 코드로만 고치는 filter
    )
    assert call(port, "POST", "/api/sql", {"tree": tree | {"columns": []}})[0] == 400


def test_errors_are_runtimes_words(web: tuple[Runtime, str, int]) -> None:
    rt, sid, port = web
    sql = "SELECT nope FROM candidates"
    with pytest.raises(ValueError) as e:
        rt.filter_candidates(sid, sql)
    assert call(port, "POST", "/api/preview", {"source": sid, "sql": sql}) == (
        400,
        {"error": str(e.value)},
    )
    assert call(port, "GET", "/api/filter?name=%EC%97%86%EC%9D%8C")[0] == 400
    assert call(port, "POST", "/api/filter", {"name": "../x", "sql": "SELECT 1"})[0] == 400
    assert call(port, "GET", "/api/nope")[0] == 404


@pytest.mark.parametrize(
    "headers",
    [
        {"Host": "evil.example"},  # DNS rebinding
        {"Host": "127.0.0.1"},  # 포트가 다르다
        {"Origin": "https://evil.example"},  # 다른 사이트의 페이지
        {"Origin": "null"},
    ],
)
def test_rejects_other_places(web: tuple[Runtime, str, int], headers: dict[str, str]) -> None:
    rt, _, port = web
    for method, path, body in [
        ("GET", "/", None),
        ("GET", "/api/sources", None),
        ("POST", "/api/filter", {"name": "몰래", "sql": "SELECT 1"}),
    ]:
        assert call(port, method, path, body, headers)[0] == 403
    assert rt.list_filters() == []


def test_post_needs_json_and_accepts_own_origin(web: tuple[Runtime, str, int]) -> None:
    rt, _, port = web
    form = {
        "Content-Type": "application/x-www-form-urlencoded"
    }  # 다른 사이트의 form도 보낼 수 있는 모양
    assert call(port, "POST", "/api/filter", {"name": "a", "sql": "SELECT 1"}, form)[0] == 415
    for origin in [f"http://127.0.0.1:{port}", f"http://localhost:{port}"]:
        headers = {"Origin": origin, "Host": origin.removeprefix("http://")}
        assert (
            call(port, "POST", "/api/filter", {"name": "a", "sql": "SELECT 1"}, headers)[0] == 200
        )
    assert rt.list_filters() == ["a"]


def test_konuri_web_command(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[list[str]] = []
    monkeypatch.setattr("konuri.web.server.main", lambda argv: seen.append(list(argv)))  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
    from konuri.mcp import main

    main(["web", "--workspace", "/tmp/ws"])
    assert seen == [["--workspace", "/tmp/ws"]]
