"""설정의 streamer memory와 editor memory, 소개하는 글(ADR-0028, #233): 주소가 주는 것과 화면의 동작.

파일로 확인한다. 모양은 보지 않는다. 이름과 글은 모두 가짜다.
"""

import json
import threading
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from test_filter import make
from test_materials_url import replay
from test_memory import EDITOR, SOURCE, STREAMER, person, term
from test_raw import cand
from test_web import call, set_source
from test_page_editor import press
from test_web_chat import Fake
from test_web_chat import fake as fake  # fixture
from test_web_page import Page, narrow, opened

from konuri.contract import LineRange, MemoryDoc, MemoryKind, SummaryNode
from konuri.runtime import Runtime
from konuri.web.claude import hold
from konuri.web.server import make_server

KEY = "chzzk-c1"
URL = "https://chzzk.naver.com/video/1"
EVIL = "<img src=x onerror='window.evil=1'><script>window.evil=1</script>"


@pytest.fixture
def ws(tmp_path: Path, sample: Path) -> tuple[Runtime, str]:
    rt, sid = make(tmp_path, sample)
    set_source(rt, sid, location=URL)
    rt.fetchers = [replay()]
    rt.write_memory(sid, STREAMER, term("떡볶이 빚"))
    rt.write_memory(sid, STREAMER, person("콩"))
    rt.write_candidate(sid, replace(cand("빚 이야기", 9, 9), people=["콩"]))
    rt.write_memory(
        sid,
        EDITOR,
        MemoryDoc(
            "소리 없는 것은 뺀다",
            MemoryKind.CRITERIA,
            "자막만으로는 심심하다",
            "## 무엇을 넣거나 빼나\n소리가 없으면 뺀다\n## 왜\n심심하다\n## 본보기가 된 장면\n모름",
        ),
    )
    rt.write_node(sid, SummaryNode("p1", "가짜", LineRange(1, 10)))
    assert rt.number_candidates(sid, unsifted=True)
    rt.write_raw(sid)
    return rt, sid


@pytest.fixture
def port(ws: tuple[Runtime, str]) -> Iterator[int]:
    server = make_server(ws[0], 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()


@pytest.fixture
def page(port: int, tmp_path: Path) -> Iterator[Page]:
    with opened(f"http://127.0.0.1:{port}/#settings/{KEY}", tmp_path) as tab:
        tab.has("#setup h1", "곰")
        yield tab


def place(port: int, key: str = KEY) -> Any:
    status, got = call(port, "GET", f"/api/memory?key={key}")
    assert status == 200, got
    return got


def one(got: Any, name: str) -> Any:
    return next(d for d in got["docs"] if d["name"] == name)


def rename(port: int, name: str, to: str) -> Any:
    d = one(place(port), name)
    body = {k: d[k] for k in ("stem", "kind", "description", "body")}
    status, got = call(
        port, "POST", "/api/memory", {**body, "key": KEY, "name": to, "was": d["version"]}
    )
    assert status == 200, got
    return got


def test_places_and_scenes(ws: tuple[Runtime, str], port: int) -> None:
    rt, sid = ws
    _, got = call(port, "GET", "/api/memories")
    assert got == {
        "editor": 1,
        "streamers": [{"key": KEY, "name": "곰", "platform": "chzzk", "count": 2}],
    }
    here = place(port)
    assert here["about"] is None and here["gone"] == []
    number = next(c for c in json.loads(raw(rt, sid))["candidates"] if c["name"] == "빚 이야기")
    scene = {"source": 1, "number": number["number"], "used": None}
    assert one(here, "콩")["scenes"] == [scene]
    assert one(place(port, "editor"), "소리 없는 것은 뺀다")["scenes"] == []
    for key in ("chzzk-nobody", "../editor", ""):
        assert call(port, "GET", f"/api/memory?key={key}")[0] == 400
    assert not (rt.workspace.root / "streamers/chzzk-nobody").exists()


def raw(rt: Runtime, sid: str) -> str:
    return (rt.workspace.source_dir(sid) / "raw.json").read_text()


def test_renamed_doc_is_found_by_its_old_name(ws: tuple[Runtime, str], port: int) -> None:
    rename(port, "콩", "콩님")
    got = rename(port, "콩님", "콩자반")
    assert got["moved"] == {"콩": "콩님", "콩님": "콩자반"} and got["gone"] == []
    assert got["stem"] == "콩자반"
    doc = one(got, "콩자반")
    assert len(doc["scenes"]) == 1  # candidate에는 옛 이름이 적혀 있다
    undo = {"key": KEY, "stem": "콩자반", "change": doc["undo"]}
    _, got = call(port, "POST", "/api/memory/undo", undo)
    assert one(got, "콩님")["scenes"] and got["moved"] == {"콩": "콩님", "콩자반": "콩님"}
    # 옛 이름으로 다시 적으면 그것이 그 이름의 문서다
    new = {"key": KEY, "stem": None, "name": "콩", "kind": "person", "description": "", "body": ""}
    _, got = call(port, "POST", "/api/memory", new)
    assert "콩" not in got["moved"] and not one(got, "콩님")["scenes"]


def test_unseen_change_is_not_overwritten(ws: tuple[Runtime, str], port: int) -> None:
    rt, sid = ws
    old = one(place(port), "콩")
    rt.write_memory(sid, STREAMER, person("콩", person("콩").body.replace("말싸움", "말다툼")))
    gone = {"key": KEY, "stem": "콩", "was": old["version"]}
    for path, body in (
        (
            "/api/memory",
            {**gone, "name": "콩", "kind": "person", "description": "", "body": "새 글"},
        ),
        ("/api/memory/remove", gone),
    ):
        status, got = call(port, "POST", path, body)
        assert status == 409 and got["code"] == "memory_changed"
    assert "말다툼" in rt.see_memory(STREAMER, KEY, "콩")["body"]


def test_one_broken_doc_does_not_hide_the_rest(ws: tuple[Runtime, str], port: int) -> None:
    (ws[0].workspace.streamer_folder(KEY) / "memory/깨짐.md").write_text("머리가 없다")
    got = place(port)
    assert got["broken"] == ["깨짐"] and len(got["docs"]) == 2


def field(name: str) -> str:
    return f'[id="f:{name}"]'


def test_edit_undo_remove_restore(ws: tuple[Runtime, str], page: Page) -> None:
    rt, sid = ws
    page.click(".mh", "콩")
    page.has(".mb", "말싸움")
    page.has(".mfoot", "Claude가 적었어요")
    page.click(".mfoot .ad", "고치기")
    page.type(field("콩:## 같이 나오면 뭐가 웃긴가"), "내기하면 진다")
    page.click(".acts .big", "저장")
    page.has("#toast", "고쳤어요")
    seen = rt.see_memory(STREAMER, KEY, "콩")
    assert seen["mine"] == {"## 같이 나오면 뭐가 웃긴가": "내기하면 진다"}  # 안 고친 칸은 그대로다

    # agent가 덧붙인 글은 갈려 보인다
    rt.read_memory(sid, STREAMER, "콩")
    more = seen["body"].replace(
        "내기하면 진다", f"내기하면 진다\n[[떡볶이 빚]]이 있다. {EVIL} [[없는 말]]"
    )
    rt.write_memory(sid, STREAMER, person("콩", more))
    page.js("window.dispatchEvent(new Event('focus'))")
    page.has(".plus", "Claude가 덧붙였어요")
    page.has(".plus", "<script>window.evil=1</script> 없는 말")
    assert page.js("document.querySelectorAll('.plus .mm').length") == 1  # 없는 이름은 글자다
    assert page.js("window.evil") is None and not page.js("!!document.querySelector('.plus img')")
    page.has(".mfoot", "나와 Claude가 적었어요")
    page.click(".plus .mm")
    page.wait("document.activeElement.id === 'm:떡볶이 빚'")
    page.has(".mrow.open:has([id='m:떡볶이 빚'])", "밥 먹으러 간다는 말")

    page.click(".mrow:has([id='m:떡볶이 빚']) .ad", "지우기")
    page.has("#toast", "떡볶이 빚을 지웠어요")
    page.click("#toast .link", "되돌리기")
    page.has("#toast", "되돌렸어요")
    assert rt.see_memory(STREAMER, KEY, "떡볶이 빚")
    page.click(".mrow:has([id='m:떡볶이 빚']) .ad", "지우기")
    page.click("#gone summary")
    page.has("#gone", "떡볶이 빚")
    with pytest.raises(ValueError, match="없는 문서"):
        rt.see_memory(STREAMER, KEY, "떡볶이 빚")
    page.click("#gone .ad", "되돌리기")
    page.wait("!document.querySelector('#gone')")
    assert rt.see_memory(STREAMER, KEY, "떡볶이 빚")


def test_changed_while_editing(ws: tuple[Runtime, str], page: Page) -> None:
    rt, sid = ws
    page.click(".mh", "콩")
    page.click(".mfoot .ad", "고치기")
    page.type(field("콩:## 누구인가"), "내가 쓴 글")
    body = person("콩").body.replace("고정 시청자", "단골").replace("말싸움", "말다툼")
    rt.write_memory(sid, STREAMER, person("콩", body))
    page.click(".acts .big", "저장")
    page.has(".clash", "Claude가 이 글을 바꿨어요. 아직 저장하지 않았어요.")
    page.has(".clash .now", "단골")
    assert rt.see_memory(STREAMER, KEY, "콩")["body"] == body
    page.click(".acts .big", "내 글로 저장")
    page.has("#toast", "고쳤어요")
    now = rt.see_memory(STREAMER, KEY, "콩")
    assert now["mine"] == {"## 누구인가": "내가 쓴 글"}
    assert "말다툼" in now["body"]  # 내가 안 고친 칸은 agent가 바꾼 그대로다

    # 고치는 사이에 지워져도 적던 글은 남는다
    page.click(".mfoot .ad", "고치기")
    page.type(field("콩:## 누구인가"), "또 쓴 글")
    rt.remove_memory(STREAMER, KEY, "콩", now["version"])
    page.click(".acts .big", "저장")
    page.has(".clash", "이 글이 지워졌어요")
    page.click(".acts .big", "내 글로 저장")
    page.wait("!document.querySelector('.clash')")
    assert "또 쓴 글" in rt.see_memory(STREAMER, KEY, "콩")["body"]


def test_about(ws: tuple[Runtime, str], page: Page) -> None:
    rt, sid = ws
    page.has(".wiki", "곰이 어떤 사람인지 적힌 글이 아직 없어요.")
    rt.mark_used(sid, used=["빚 이야기"], by="editor")
    rt.write_raw(sid)
    number = next(c for c in json.loads(raw(rt, sid))["candidates"] if c["name"] == "빚 이야기")
    key = f"#1.{number['number']}"
    rt.write_about(
        KEY, f"곰은 방송한다. {EVIL}\n\n## 내기\n[[콩]]에게 졌다. {key}", None, by="agent"
    )
    page.js("window.dispatchEvent(new Event('focus'))")
    page.has(".wiki h3", "내기")
    assert page.js("window.evil") is None and not page.js("!!document.querySelector('.wiki img')")

    page.click(".wiki .ad", "고치기")
    text = page.js("document.querySelector('.wiki textarea').value")
    page.type(".wiki textarea", text.replace("에게 졌다", "에게 늘 진다"))
    page.click(".wiki .big", "저장")
    page.has(".wiki .mfoot", "나와 Claude가 적었어요")
    seen = rt.see_about(KEY)
    assert seen and list(seen["mine"]) == ["## 내기"]
    page.click(".wiki .mfoot .link", "고친 것 되돌리기")
    page.has(".wiki .mfoot", "Claude가 적었어요")
    page.has(".wiki", "에게 졌다")

    page.click(".wiki .mm", "콩")
    page.has(".mrow.open", "고정 시청자")
    page.click(".wiki .num", key)  # scene으로 간다
    page.wait(f"location.hash === '{key}' && document.body.classList.contains('one')")
    page.js("history.back()")
    page.has("#setup h1", "곰")
    assert page.js(
        "document.querySelector('#one').hidden && document.querySelector('#view').hidden"
    )


def test_settings_from_the_sidebar(ws: tuple[Runtime, str], page: Page) -> None:
    page.click("#toset")
    page.has("#setup", "내 취향. 모든 streamer에 같이 써요")
    page.click(".mgo", "editor memory")
    page.has("#setup .kind", "소리 없는 것은 뺀다")
    page.click("#setcrumb a", "설정")
    page.click(".mgo", "곰")
    page.has("#setup h1", "곰")
    page.click("#sources .si")
    page.wait("document.querySelector('#setup').hidden && !document.querySelector('#view').hidden")
    assert page.js("location.hash") == "#1"


def test_popup(ws: tuple[Runtime, str], page: Page) -> None:
    rt, sid = ws
    rt.write_memory(sid, SOURCE, person("콩", person("콩").body.replace("고정 시청자", "손님")))
    rt.write_memory(sid, SOURCE, person("얼음"))
    rt.write_candidate(
        sid, replace(cand("빚 이야기", 9, 9, "[[떡볶이 빚]] [[없는 말]]"), people=["콩"])
    )
    rt.write_raw(sid)
    number = next(c for c in json.loads(raw(rt, sid))["candidates"] if c["name"] == "빚 이야기")
    page.js(f"location.hash = '#1.{number['number']}'")
    page.has("#parts", "없는 말")
    page.wait("!!document.querySelector('#parts .mm')")
    assert page.js("document.querySelectorAll('#parts .mm').length") == 1  # 없는 이름은 글자다

    page.click("#parts .mm", "떡볶이 빚")
    page.has("#pop", "곰 memory")
    page.has("#pop", "밥 먹으러 간다는 말")
    press(page, "Escape")
    page.wait("!document.querySelector('#pop:popover-open')")
    assert page.js("document.activeElement.textContent") == "떡볶이 빚"  # 포커스가 돌아온다

    press(page, "Enter")  # 키보드로 연다
    page.wait("!!document.querySelector('#pop:popover-open')")
    page.click("#pop [aria-label=닫기]")

    page.click("#info .mm", "콩")
    page.has("#pop .where", "source memory")
    page.has("#pop", "고정 시청자")
    page.click("#pop .where button", "source memory")
    page.has("#pop", "손님")
    assert page.js("!document.querySelector('#pop').textContent.includes('다 보기')")

    page.click("#pop .mfoot .ad", "고치기")
    page.type('[id="f:콩:## 누구인가"]', "새 손님")
    page.js("document.body.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true}))")
    page.wait("!!document.querySelector('#pop:popover-open')")  # 고치는 중에는 안 닫힌다
    page.click("#add")
    page.wait("!!document.querySelector('.mn:popover-open')")
    press(page, "Escape")  # 위에 뜬 왼쪽 목록의 메뉴가 먼저 닫힌다
    page.wait("!document.querySelector('.mn:popover-open')")
    assert page.js("!!document.querySelector('#pop:popover-open')")
    page.click("#pop .big", "저장")
    page.has("#toast", "고쳤어요")
    assert "새 손님" in rt.see_memory(SOURCE, sid, "콩")["body"]
    page.has("#pop", "새 손님")

    page.click("#pop .mfoot .ad", "지우기")
    page.has("#toast", "지웠어요")
    page.wait("!document.querySelector('#pop:popover-open')")
    page.click("#toast .link", "되돌리기")
    page.has("#toast", "되돌렸어요")
    assert rt.see_memory(SOURCE, sid, "콩")

    page.click("#info .mm", "콩")
    page.click("#pop .mfoot .ad", "다 보기")
    page.has("#setup .mrow.open", "고정 시청자")
    assert page.js("!document.querySelector('#pop:popover-open')")


def test_cards_unknown_source(port: int) -> None:
    for key in ("source:nope", "source:../x"):
        assert call(port, "GET", f"/api/memory?key={key}")[0] == 400


def notices(port: int) -> Any:
    status, got = call(port, "GET", "/api/notices")
    assert status == 200, got
    return got


def test_new_memory_is_listed_and_turned_back(ws: tuple[Runtime, str], port: int) -> None:
    rt, sid = ws
    got = notices(port)
    mine = next(b for b in got["batches"] if b["key"] == KEY)
    assert mine["who"] == "곰" and {r["name"] for r in mine["rows"]} == {"떡볶이 빚", "콩"}
    assert [r["kind"] for r in mine["rows"]] == ["새로", "새로"]
    assert {n["key"] for n in got["notices"]} == {KEY, "editor"} and got["dot"]

    # editor가 고친 것과 source memory는 알리지 않는다
    d = one(place(port), "콩")
    body = {k: d[k] for k in ("stem", "name", "kind", "description", "body")}
    call(port, "POST", "/api/memory", {**body, "body": "내 글", "key": KEY, "was": d["version"]})
    rt.write_memory(sid, SOURCE, person("얼음"))
    got = notices(port)
    assert {r["name"] for b in got["batches"] for r in b["rows"]} == {
        "떡볶이 빚",
        "콩",
        "소리 없는 것은 뺀다",
    }

    # 덧붙인 것은 갈리고, 한꺼번에 되돌렸다가 다시 적는다
    rt.read_memory(sid, STREAMER, "떡볶이 빚")
    seen = rt.see_memory(STREAMER, KEY, "떡볶이 빚")
    rt.write_memory(sid, STREAMER, term("떡볶이 빚", seen["body"] + "\n덧붙인 말"))
    row = next(r for b in notices(port)["batches"] for r in b["rows"] if r["name"] == "떡볶이 빚")
    assert row["state"] == "can" and row["kind"] == "새로"  # 같은 묶음의 첫 글부터다
    q = {"key": KEY, "stem": "떡볶이 빚", "change": row["change"], "since": row["since"]}
    assert call(port, "POST", "/api/memory/undo", q)[0] == 200
    with pytest.raises(ValueError, match="없는 문서"):
        rt.see_memory(STREAMER, KEY, "떡볶이 빚")
    row = next(r for b in notices(port)["batches"] for r in b["rows"] if r["name"] == "떡볶이 빚")
    assert row["state"] == "undone"
    q = {"key": KEY, "stem": "떡볶이 빚", "change": row["redo"]}
    assert call(port, "POST", "/api/memory/undo", q)[0] == 200
    assert "덧붙인 말" in rt.see_memory(STREAMER, KEY, "떡볶이 빚")["body"]


def test_seen_and_closed(port: int) -> None:
    upto = notices(port)["upto"]
    assert call(port, "POST", "/api/notices/seen", {"upto": upto})[0] == 200
    got = notices(port)
    assert got["notices"] == [] and got["dot"]  # 닫기만 하면 점은 남는다
    call(port, "POST", "/api/notices/seen", {"upto": upto, "seen": True})
    assert not notices(port)["dot"]


def test_no_notice_while_finding(ws: tuple[Runtime, str], port: int) -> None:
    ws[0].workspace.find_path(ws[1]).parent.mkdir(parents=True, exist_ok=True)
    record = {"source": ws[1], "location": URL, "state": "running", "title": "가짜 방송"}
    record |= {"started_at": "2000-01-01T00:00:00+00:00", "ended_at": None}
    ws[0].workspace.find_path(ws[1]).write_text(json.dumps(record))
    held = hold(ws[0].workspace.find_path(ws[1]).parent / ".lock")
    assert held
    with held:
        got = notices(port)
        assert got["notices"] == [] and got["batches"][0]["title"] == "가짜 방송"
    assert notices(port)["notices"]  # 멈춘 찾기도 그때까지의 것을 알린다


def test_notice_on_screen(ws: tuple[Runtime, str], page: Page) -> None:
    rt = ws[0]
    page.has("#notes", "곰에 대해 새로 2개를 알았어요")
    page.has("#notes", "취향을 하나 적었어요")
    page.wait("document.querySelector('#toset').classList.contains('news')")
    page.click("#notes .note:has(span) button", "보기")
    page.wait("location.hash === '#settings/new' || location.hash.startsWith('#settings/editor')")
    page.js("location.hash = '#settings/new'")
    page.has("#setup h1", "새로 적은 것")
    page.has("#setup", "떡볶이 빚")
    page.wait("!document.querySelector('#toset').classList.contains('news')")
    page.click('[aria-label="떡볶이 빚 되돌리기"]')
    page.has("#toast", "되돌렸어요")
    page.click('[aria-label="떡볶이 빚 다시 적기"]')
    page.has("#toast", "다시 적었어요")
    assert rt.see_memory(STREAMER, KEY, "떡볶이 빚")


def test_notice_undo_keeps_what_the_editor_wrote(ws: tuple[Runtime, str], port: int) -> None:
    rt, sid = ws  # agent가 적은 콩에 editor가 고치고 agent가 덧붙인다
    first = rt.memory_changes(STREAMER, KEY)
    first = next(c for c in first if c["name"] == "콩")
    d = one(place(port), "콩")
    mine = d["body"].replace("말싸움", "내가 고친 글")
    body = {k: d[k] for k in ("stem", "name", "kind", "description")}
    call(port, "POST", "/api/memory", {**body, "body": mine, "key": KEY, "was": d["version"]})
    rt.read_memory(sid, STREAMER, "콩")
    more = mine.replace("내가 고친 글", "내가 고친 글\n덧붙인 말")
    rt.write_memory(sid, STREAMER, person("콩", more))

    row = next(r for b in notices(port)["batches"] for r in b["rows"] if r["name"] == "콩")
    assert row["state"] == "can" and row["kind"] == "덧붙임"
    q = {"key": KEY, "stem": "콩", "change": row["change"], "since": row["since"]}
    # 예전 것부터 되돌리라고 해도 editor의 글을 넘어가지 않는다
    assert call(port, "POST", "/api/memory/undo", {**q, "since": first["id"]})[0] == 409
    assert call(port, "POST", "/api/memory/undo", q)[0] == 200
    seen = rt.see_memory(STREAMER, KEY, "콩")
    assert "내가 고친 글" in seen["body"] and "덧붙인 말" not in seen["body"]
    assert "내가 고친 글" in seen["mine"]["## 같이 나오면 뭐가 웃긴가"]
    row = next(r for b in notices(port)["batches"] for r in b["rows"] if r["name"] == "콩")
    assert row["state"] == "undone"
    q = {"key": KEY, "stem": "콩", "change": row["redo"]}
    assert call(port, "POST", "/api/memory/undo", q)[0] == 200
    assert "덧붙인 말" in rt.see_memory(STREAMER, KEY, "콩")["body"]


SHOWN = (
    "['view', 'one', 'paper', 'new', 'setup']"
    ".filter((id) => !document.getElementById(id).hidden).join()"
)


def test_settings_is_the_only_screen_and_has_no_chat(
    fake: Fake,  # noqa: F811  # 채팅을 열 때 진짜 Claude Code를 부르지 않게
    ws: tuple[Runtime, str],
    page: Page,
) -> None:
    def shows(screen: str) -> None:
        page.wait(f"{SHOWN} === '{screen}'")
        page.wait(f"document.querySelector('#fab').hidden === {str(screen == 'setup').lower()}")

    def there_and_back(screen: str) -> None:
        shows(screen)
        page.click("#toset")
        shows("setup")
        page.js("history.back()")
        shows(screen)

    shows("setup")
    page.click("#sources .si")
    there_and_back("view")
    page.click("#tabs .tab button", "흐름")
    there_and_back("view")
    page.js("location.hash = '#1.1'; route()")
    there_and_back("one")
    page.click("#addpage")
    page.click(".mn:popover-open .mi", "새 page")
    page.has("#start", "시작하기")
    there_and_back("paper")  # 템플릿을 고르는 화면도 page 안에 있다
    page.has("#start", "시작하기")
    assert page.js("!!document.querySelector('#pagecopy').offsetParent")
    page.click("#toset")
    shows("setup")
    assert not page.js("!!document.querySelector('#pagecopy').offsetParent")

    page.click("#sources .si")
    page.click("#fab")
    page.wait("document.body.classList.contains('chatting')")
    page.click("#toset")  # 설정을 열면 채팅이 닫힌다
    shows("setup")
    assert not page.js("document.body.classList.contains('chatting')")


def test_notices_and_toast_keep_off_the_chat(
    fake: Fake,  # noqa: F811
    page: Page,
) -> None:
    def box(selector: str) -> Any:
        return f"document.querySelector('{selector}').getBoundingClientRect()"

    page.click("#sources .si")
    page.click("#fab")
    page.wait("!!document.querySelector('#notes .note')")
    page.js("toast('대화를 지웠어요', '되돌리기', () => {})")
    narrow(page, 1000)
    for e in ("#notes", "#toast"):
        page.wait(f"{box(e)}.right <= {box('#drawer')}.left")
    narrow(page, 400)
    page.wait(f"{box('#toast')}.bottom <= {box('#ask')}.top")
