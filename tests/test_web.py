"""konuri web: 서버를 테스트 안에서 띄워 주소마다 runtime의 결과와 같은 것을 돌려주는지, 다른 곳에서 온 요청을
거절하는지 본다. 화면(자바스크립트)의 동작은 test_web_page.py에서 본다. 내용은 모두 가짜다.
"""

import json
import re
import threading
from collections.abc import Iterator
from http.client import HTTPConnection
from pathlib import Path
from typing import Any

import pytest
from test_filter import make
from test_materials_url import replay

from konuri.contract import Source
from konuri.contract.plugins import Fetched, LocatedVideo, SourceFetcher
from konuri.contract.workspace import source_id
from konuri.runtime import NOT_A_REPLAY, Runtime
from konuri.web.conditions import columns, to_sql
from konuri.web.server import make_server

URL = "https://chzzk.naver.com/video/1"


@pytest.fixture
def web(tmp_path: Path, sample: Path) -> Iterator[tuple[Runtime, str, int]]:
    rt, sid = make(tmp_path, sample)
    set_source(rt, sid, location=URL)  # 시각 링크를 보려고 플랫폼 주소로 바꾼다
    rt.fetchers = [replay()]
    server = make_server(rt, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield rt, sid, server.server_address[1]
    server.shutdown()
    server.server_close()


def set_source(rt: Runtime, sid: str, **more: str) -> None:
    path = rt.workspace.source_dir(sid) / "source.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), **more}))


def read(
    port: int, path: str, body: Any = None, headers: dict[str, str] | None = None
) -> tuple[int, bytes]:
    """온 글자 그대로. body가 있으면 POST다."""
    conn = HTTPConnection("127.0.0.1", port)
    sent = {"Content-Type": "application/json", **(headers or {})}
    conn.request("POST" if body else "GET", path, json.dumps(body) if body else None, sent)
    res = conn.getresponse()
    data = res.read()
    conn.close()
    return res.status, data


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
                "number": 1,
                "title": None,
                "streamer": rt.read_source(sid).streamer,
                "location": URL,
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


def test_raw_is_the_file(web: tuple[Runtime, str, int]) -> None:
    rt, sid, port = web
    status, got = call(port, "GET", f"/api/raw?source={sid}")
    assert (status, got) == (400, {"error": "이 source는 raw가 아직 없어요"})
    path = rt.write_raw(sid).path
    # JSON으로 읽고 다시 쓰면 달라지는 것: 5.0, 숫자처럼 생긴 key의 차례
    path.write_text('{\n  "10": 5.0,\n  "2": "가"\n}\n', encoding="utf-8")
    assert read(port, f"/api/raw?source={sid}") == (200, path.read_bytes())
    assert path.read_text(encoding="utf-8").startswith('{\n  "10": 5.0')  # 보기만 해서는 안 바뀐다


def test_preview_is_the_result_file(web: tuple[Runtime, str, int]) -> None:
    rt, sid, port = web
    sql = 'SELECT quote, name, start, "end", "group" FROM candidates WHERE used = 1'
    assert call(port, "POST", "/api/filter", {"name": "씀", "sql": sql})[0] == 200
    assert rt.read_filter("씀") == sql + "\n"  # agent가 쓰는 것과 같은 파일
    rt.write_filter("agent가 쓴 것", "SELECT name FROM candidates")
    assert call(port, "GET", "/api/filters") == (200, rt.list_filters())
    assert call(port, "GET", "/api/filter?name=%EC%94%80") == (
        200,
        {"name": "씀", "sql": sql + "\n"},
    )
    folder = rt.workspace.source_dir(sid)
    status, shown = read(port, "/api/preview", {"source": sid, "name": "씀", "sql": sql})
    assert status == 200 and not (folder / "raw.json").exists()  # 돌려 보기는 파일을 쓰지 않는다
    status, made = call(port, "POST", "/api/run", {"source": sid, "name": "씀", "sql": sql})
    path = Path(made["path"])
    assert (status, made["candidates"], made["total"]) == (200, 1, 4)
    assert no_time(shown) == no_time(path.read_bytes())  # 글자까지 같다

    # 파일이 화면에 보이는 것과 다르면 결과를 쓰지 않는다
    rt.write_filter("씀", "SELECT name FROM candidates")
    status, got = call(port, "POST", "/api/run", {"source": sid, "name": "씀", "sql": sql})
    assert (status, got["sql"]) == (409, "SELECT name FROM candidates\n")


def no_time(result: bytes) -> bytes:
    return re.sub(rb'"made_at": "[^"]*"', b"", result)


def test_save_never_overwrites_unseen(web: tuple[Runtime, str, int]) -> None:
    rt, _, port = web

    def save(name: str, sql: str, **more: Any) -> tuple[int, Any]:
        return call(port, "POST", "/api/filter", {"name": name, "sql": sql, **more})

    rt.write_filter("케미", "SELECT 1")
    assert save("케미", "SELECT 2")[0] == 400  # 새 filter가 있던 이름을 덮지 않는다
    status, got = save("케미", "SELECT 2", unique=True)
    assert (status, got) == (200, {"name": "케미 2", "sql": "SELECT 2\n"})
    # 이름이 바뀌면 파일도 옮긴다
    status, got = save("웃김", "SELECT 3", **{"from": "케미 2", "base": "SELECT 2\n"})
    assert (status, got["name"]) == (200, "웃김")
    assert rt.list_filters() == ["웃김", "케미"]
    assert save("케미", "SELECT 3", **{"from": "웃김", "base": "SELECT 3"})[0] == 400
    # 화면이 본 뒤에 agent가 고쳤으면 덮지 않고 지금 SQL을 알려 준다
    rt.write_filter("웃김", "SELECT 4")
    status, got = save("웃김", "SELECT 5", **{"from": "웃김", "base": "SELECT 3"})
    assert (status, got["sql"]) == (409, "SELECT 4\n")
    assert [rt.read_filter(n) for n in rt.list_filters()] == ["SELECT 4\n", "SELECT 1\n"]


def test_lines_come_only_from_the_two_files(web: tuple[Runtime, str, int]) -> None:
    rt, sid, port = web
    folder = rt.workspace.source_dir(sid)
    at = f"/api/lines?source={sid}&file="
    for name in ("transcript", "chat"):
        rows = [json.loads(x) for x in (folder / f"{name}.jsonl").read_text().splitlines()]
        assert call(port, "GET", at + name) == (200, rows)
        assert call(port, "GET", f"{at}{name}&ranges=1-1,2-2") == (200, rows[:2])
    raw = json.loads(rt.write_raw(sid).path.read_text())
    [r] = raw["candidates"][1]["transcript"]  # raw가 가리키는 줄
    _, got = call(port, "GET", f"{at}transcript&ranges={r['first']}-{r['last']}")
    assert [x["number"] for x in got] == list(range(r["first"], r["last"] + 1))
    for bad in ("source.json", "../transcript", "", "chat.jsonl"):
        assert call(port, "GET", at + bad)[0] == 400
    for bad in ("..", "../../templates", "%2Fetc", ""):
        assert call(port, "GET", f"/api/lines?source={bad}&file=chat")[0] == 400
        assert call(port, "GET", f"/api/raw?source={bad}")[0] == 400


def test_old_files_and_youtube_are_hidden_but_kept(
    web: tuple[Runtime, str, int], tmp_path: Path
) -> None:
    """전에 넣은 영상 파일과 유튜브는 목록에만 안 나온다. 작업 폴더의 파일은 그대로다(ADR-0027)."""
    rt, sid, port = web
    video = tmp_path / "가짜.mp4"
    video.write_bytes(b"x")
    old = {"file": str(video), "url": "https://www.youtube.com/watch?v=abcdefghijk"}
    for kind, location in old.items():
        folder = rt.workspace.source_dir(source_id(location))
        folder.mkdir(parents=True)
        row = {"id": folder.name, "kind": kind, "location": location, "streamer": "가짜 곰"}
        (folder / "source.json").write_text(json.dumps(row))
        rt.workspace.find_path(folder.name).parent.mkdir(exist_ok=True)
        find = {"source": folder.name, "state": "done", "title": "가짜", "started_at": "1"}
        find |= {"kind": kind, "location": location}
        rt.workspace.find_path(folder.name).write_text(json.dumps(find))
    before = {p: p.read_bytes() for p in rt.workspace.root.rglob("*.json")}
    assert [s["id"] for s in call(port, "GET", "/api/sources")[1]] == [sid]
    assert call(port, "GET", "/api/finds") == (200, [])
    for location in old.values():
        body = {"source": source_id(location)}
        status, got = call(port, "POST", "/api/find/resume", body)
        assert (status, got["error"]) == (400, NOT_A_REPLAY)
    assert {p: p.read_bytes() for p in rt.workspace.root.rglob("*.json")} == before
    assert len(rt.list_sources()) == 3  # MCP로는 계속 읽는다


@pytest.mark.parametrize(
    ("location", "expected"),
    [
        ("https://www.youtube.com/watch?v=abcdefghijk&t=3", None),  # 전에 넣은 것
        (
            "https://vod.sooplive.com/player/123",
            "https://vod.sooplive.com/player/123/embed?change_second=",
        ),
        ("https://example.com/v/1", None),
    ],
)
def test_how_to_play(web: tuple[Runtime, str, int], location: str, expected: str | None) -> None:
    rt, sid, port = web
    set_source(rt, sid, location=location)
    got = {"kind": "embed", "url": expected} if expected else {"kind": "link"}
    assert call(port, "GET", f"/api/video?source={sid}") == (200, got)


def test_chzzk_video_and_link(web: tuple[Runtime, str, int]) -> None:
    class Fake:
        def can_fetch(self, location: str) -> bool:
            return location == URL

        def fetch(self, source: Source, folder: Path) -> Fetched:
            raise NotImplementedError

        def locate_video(self, source: Source, start: float) -> LocatedVideo:
            return LocatedVideo("https://example.com/signed.mp4")

    rt, sid, port = web
    at = f"/api/video?source={sid}"
    assert call(port, "GET", at)[1]["kind"] == "link"  # 못 찾으면 새 탭
    fake: list[SourceFetcher] = [Fake()]
    rt.fetchers = fake
    assert call(port, "GET", at) == (
        200,
        {"kind": "video", "url": "https://example.com/signed.mp4"},
    )
    assert call(port, "GET", f"/api/link?source={sid}&at=12.7") == (
        200,
        {"url": f"{URL}?currentTime=12"},
    )


def test_columns_and_conditions(web: tuple[Runtime, str, int]) -> None:
    rt, sid, port = web
    path = rt.write_raw(sid).path
    before = path.read_bytes()
    status, got = call(port, "GET", f"/api/columns?source={sid}")
    raw = json.loads(before)
    assert path.read_bytes() == before  # 보기만 해서는 raw를 다시 만들지 않는다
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
    assert call(port, "POST", "/api/preview", {"source": sid, "name": "a", "sql": sql}) == (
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
        body = {"name": "a", "sql": "SELECT 1", "from": "a", "base": "SELECT 1"}
        assert call(port, "POST", "/api/filter", body, headers)[0] == 200
    assert rt.list_filters() == ["a"]


def test_konuri_web_command(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[list[str]] = []
    monkeypatch.setattr("konuri.web.server.main", lambda argv: seen.append(list(argv)))  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
    from konuri.mcp import main

    main(["web", "--workspace", "/tmp/ws"])
    assert seen == [["--workspace", "/tmp/ws"]]


def test_closes_and_reopens_a_candidate(web: tuple[Runtime, str, int]) -> None:
    rt, sid, port = web
    rt.write_raw(sid)
    for mark in (True, False, None):
        body = {"source": sid, "name": "c 게임", "used": mark}
        assert call(port, "POST", "/api/used", body, {"Content-Type": "application/json"})[0] == 200
        status, raw = call(port, "GET", f"/api/raw?source={sid}")
        [got] = [c for c in raw["candidates"] if c["name"] == "c 게임"]
        assert status == 200 and got["used"] is mark
    assert call(port, "POST", "/api/used", {"source": sid, "name": "c 게임", "used": 0})[0] == 400
    assert call(port, "POST", "/api/used", {"source": sid, "name": "없음", "used": True})[0] == 400
