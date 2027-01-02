"""page의 화면: 쓰고, number를 고르고, 만들고 지운다. 파일에 남은 글로 확인한다. 내용은 모두 가짜다."""

import json
from pathlib import Path
from typing import Any

import pytest
from test_capture import RED, make_video
from test_web import URL, set_source
from test_web_page import HOSTILE, Page, hover, narrow, page, wait_raw, ws

from konuri.contract import LineRange, SummaryNode
from konuri.runtime import Runtime

__all__ = ["page", "ws"]

KEYS = {
    "Enter": 13,
    "Backspace": 8,
    "Escape": 27,
    "Tab": 9,
    "ArrowUp": 38,
    "ArrowDown": 40,
    "z": 90,
}
SHIFT, CMD = 8, 4


def press(page: Page, key: str, modifiers: int = 0) -> None:
    more: dict[str, Any] = {"key": key, "windowsVirtualKeyCode": KEYS[key], "modifiers": modifiers}
    if key == "Enter":
        more["text"] = "\r"
    page.send("Input.dispatchKeyEvent", type="keyDown" if key == "Enter" else "rawKeyDown", **more)
    page.send("Input.dispatchKeyEvent", type="keyUp", **{**more, "text": ""})


def put(page: Page, text: str) -> None:
    """고르는 칸에 이어서 친다."""
    page.send("Input.insertText", text=text)


def reload(page: Page) -> None:
    page.js("window.old = true")
    page.send("Page.reload")
    page.wait("!window.old && document.readyState === 'complete'")


def saved(page: Page, rt: Runtime, name: str, md: str) -> None:
    """파일에 그 글이 남을 때까지 기다린다."""
    file = rt.workspace.page_path(name)
    page.wait("!paper.unsaved()")
    assert file.read_text(encoding="utf-8") == md


def new(page: Page, name: str) -> None:
    page.click("#addpage")
    page.click(".mn:popover-open .mi", "새 page")
    page.wait("document.activeElement.id === 'pagename'")
    put(page, name)
    press(page, "Enter")  # 이름을 적고 Enter를 누르면 글로 간다
    page.has("#pages [aria-current]", name)
    page.wait("document.activeElement.matches('textarea.bl')")


@pytest.fixture
def two(ws: tuple[Runtime, str], page: Page, tmp_path: Path) -> tuple[Runtime, str]:
    """number가 붙은 source 둘. #1에는 넷(#1.2만 used, #1.4는 dropped), #2에는 열두 개."""
    rt, sid = ws
    rt.write_node(sid, SummaryNode("p1", "가짜", LineRange(1, 10)))
    rt.title_source(sid, "양말 켤레 온 날")
    other = rt.add_source(str(make_video(tmp_path / "다른 영상.mkv", [RED], seconds_each=1)))
    rt.title_source(other.source_id, "밤 산책")
    found = [
        {"name": f"n{i}", "number": i, "title": f"산책 {i}번째", "group": None, "used": None}
        for i in range(1, 13)
    ]
    raw = rt.workspace.source_dir(other.source_id) / "raw.json"
    shown = {"source": {"duration": 60}, "counts": {"candidates": 12}, "candidates": found}
    raw.write_text(json.dumps(shown, ensure_ascii=False))
    page.js("history.replaceState(null, '', '#1')")  # #2의 raw는 목록에 보일 것만 있어 열지 않는다
    reload(page)
    wait_raw(page)
    page.has("#json", "#1.4")
    page.has("#sources", "밤 산책")
    return ws


def test_write_and_number(two: tuple[Runtime, str], page: Page) -> None:
    rt, _ = two
    new(page, "영상 1")
    put(page, "- 먼저 ")
    put(page, "#")
    page.wait("document.querySelectorAll('#numbers:popover-open .mi').length > 10")
    put(page, "2.10")
    page.has("#numbers", "산책 10번째")
    press(page, "Escape")
    put(page, " 다음")
    press(page, "Enter")  # 목록이 이어진다
    put(page, "#벌칙")
    page.has("#numbers", "#1.2")
    press(page, "Enter")
    page.wait("!document.querySelector('#numbers:popover-open')")
    press(page, "Enter")
    press(page, "Enter")  # 빈 항목이면 끝난다
    put(page, "#1 0:00:05 여기. #2 끝 #1.2.")
    press(page, "Enter")
    put(page, "#1.99 #7 `#1.1`")
    press(page, "Escape")
    md = "- 먼저 #2.10 다음\n- #1.2 \n#1 0:00:05 여기. #2 끝 #1.2.\n#1.99 #7 `#1.1`"  # number만 남는다
    saved(page, rt, "영상 1", md)

    links = page.js(
        "[...document.querySelectorAll('#lines a')].map((a) => [a.getAttribute('href'), a.innerText])"
    )
    assert [h for h, _ in links] == ["#2.10", "#1.2", "#1/0:00:05", "#2", "#1.2"]
    shown = [t for _, t in links]
    assert "산책 10번째" in shown[0] and "a 벌칙" in shown[1]
    assert shown[2].startswith("#1 0:00:05") and "양말 켤레 온 날" in shown[2]
    assert "밤 산책" in shown[3] and "12개 중 0개 closed" in shown[3]
    dots = page.js(
        "[...document.querySelectorAll('#lines a .st')].map((e) => e.getAttribute('class'))"
    )
    assert ["open" in dots[0], "used" in dots[1]] == [True, True]
    page.has("#lines", "#1.99 #7 #1.1")

    page.click('#lines a[href="#1/0:00:05"]')  # 그 시각이 열린다
    page.wait("location.hash === '#1' && !document.querySelector('#view').hidden && now.t === 5")
    page.js("history.back()")
    page.has("#lines", "산책 10번째")
    page.click('#lines a[href="#1.2"]')
    page.has("#doc h1", "#1.2")


def test_keys_join_undo_and_paste(two: tuple[Runtime, str], page: Page) -> None:
    rt, _ = two
    new(page, "글")
    put(page, "하나둘")
    press(page, "Enter")
    put(page, "셋")
    page.js("document.activeElement.setSelectionRange(0, 0)")
    press(page, "Backspace")
    saved(page, rt, "글", "하나둘셋")
    press(page, "z", CMD)
    saved(page, rt, "글", "하나둘\n셋")
    press(page, "z", CMD | SHIFT)
    saved(page, rt, "글", "하나둘셋")
    page.js("document.activeElement.setSelectionRange(4, 4)")
    put(page, "\n```\n#1.1\n\n가\n```\n- [ ] 할 일")  # 여러 줄을 붙여 넣는다
    assert page.wait("document.querySelectorAll('#lines .bl').length === 3")  # 코드 칸은 한 칸
    press(page, "Escape")
    page.has("#lines pre", "#1.1")
    assert not page.js("!!document.querySelector('#lines a')")
    page.click("#lines .todo input")
    saved(page, rt, "글", "하나둘셋\n```\n#1.1\n\n가\n```\n- [x] 할 일")
    page.click("#lines .bl", "하나둘셋")
    page.wait("document.activeElement.value === '하나둘셋'")
    press(page, "ArrowDown")
    page.wait("document.activeElement.value.startsWith('```')")
    page.click("#tail")  # 글 아래를 누르면 새 줄
    page.wait("document.activeElement.value === ''")


def test_does_not_overwrite(two: tuple[Runtime, str], page: Page) -> None:
    """다른 데서 바뀐 파일은 덮지 않고 알린다. 고른 대로 하고, 밀려난 내 글은 되돌릴 수 있다."""
    rt, _ = two
    new(page, "글")
    put(page, "처음")
    saved(page, rt, "글", "처음")
    file = rt.workspace.page_path("글")
    file.write_text("남이 쓴 글")
    put(page, " 내 글")
    page.has("#pagenote", "다른 곳에서 바뀌었어요")
    assert file.read_text() == "남이 쓴 글"
    page.click("#pagenote button", "바뀐 것 열기")
    page.wait("document.querySelector('#pagenote').hidden")
    assert "남이 쓴 글" in page.js(
        "document.querySelector('#lines textarea')?.value ?? document.querySelector('#lines').innerText"
    )
    page.click("#lines .bl")
    press(page, "z", CMD)
    saved(page, rt, "글", "처음 내 글")

    file.write_text("또 남이 쓴 글")
    page.js("dispatchEvent(new Event('focus'))")  # 고치지 않았으면 돌아왔을 때 새 글이 보인다
    page.wait("document.querySelector('#lines textarea')?.value === '또 남이 쓴 글'")
    file.unlink()
    put(page, "!")
    page.has("#pagenote", "없어졌어요")
    assert not file.exists()
    page.click("#pagenote button", "지금 글로")
    page.wait("document.querySelector('#pagenote').hidden && !paper.unsaved()")
    assert file.read_text() == "또 남이 쓴! 글"


def test_make_under_rename_delete_restore(two: tuple[Runtime, str], page: Page) -> None:
    rt, _ = two
    new(page, "모음")
    put(page, "모음의 글")
    page.click("#pagemore")
    page.click(".mn:popover-open .mi", "아래에 page 만들기")
    page.wait("document.activeElement.id === 'pagename'")
    put(page, "1편")
    press(page, "Enter")
    page.has("#pagecrumb", "모음")
    page.has("#pages [aria-current]", "1편")
    page.wait("document.activeElement.matches('textarea.bl')")
    put(page, "1편의 글")
    saved(page, rt, "모음/1편", "1편의 글")

    hover(page, "#pages .pi")
    page.click("#pages .pi .ic")
    page.click(".mn:popover-open .mi", "이름 바꾸기")
    page.wait("document.activeElement.matches('#pages input')")
    put(page, "새 모음")
    press(page, "Enter")
    page.has("#pages", "새 모음")
    page.has("#pagecrumb", "새 모음")
    assert rt.list_pages() == ["새 모음", "새 모음/1편"]
    page.click("#lines .bl")
    put(page, "!")  # 열어 둔 채 위 page의 이름이 바뀌어도 새 자리에 저장한다
    page.wait("!paper.unsaved()")
    assert rt.read_page("새 모음/1편")[0] == "1편의 글!"

    page.click("#pages .ch")  # 접으면 아래 page가 안 보이고 다시 열어도 그대로다
    page.wait("document.querySelectorAll('#pages .pi').length === 1")
    reload(page)
    page.has("#pagecrumb", "1편")  # 마지막에 보던 것이 열린다
    page.has("#lines", "1편의 글!")
    assert page.js("document.querySelectorAll('#pages .pi').length") == 1

    hover(page, "#pages .pi")
    page.click("#pages .pi .ic")
    page.click(".mn:popover-open .mi", "지우기")
    page.has("#toast", "아래 page까지 2개를 지웠어요")
    page.wait("!document.querySelector('#pages .pi') && !document.querySelector('#view').hidden")
    assert rt.list_pages() == []
    page.click("#toast button")
    page.wait("!document.querySelector('#paper').hidden")
    page.has("#lines", "1편의 글!")
    assert rt.list_pages() == ["새 모음", "새 모음/1편"]
    assert rt.read_page("새 모음")[0] == "모음의 글"


def test_hostile_and_long_text(two: tuple[Runtime, str], page: Page) -> None:
    """글 안의 스크립트와 위험한 링크는 돌지 않고, 띄어쓰기 없는 긴 글과 이름에도 옆으로 밀리지 않는다."""
    rt, _ = two
    name = "긴이름" * 20
    rt.rename_page(rt.add_page(), name)
    rt.add_page(name)
    long = "x" * 600
    md = f"{HOSTILE}\n{'긴글' * 300}\n- {long}\n#1.2 {long}\n#2 {long}\n```\n{long}\n```\n"
    rt.write_page(name, md, rt.read_page(name)[1])
    page.js("dispatchEvent(new Event('focus'))")
    page.click("#pages .nm", name)
    page.has("#lines strong", "굵게")
    page.has("#lines", '<img src=x onerror="window.pwned=1">')
    assert page.js("!document.querySelector('#lines :is(img, script)') && !window.pwned")
    hrefs = page.js("[...document.querySelectorAll('#lines a')].map((a) => a.getAttribute('href'))")
    assert hrefs == ["https://example.com/a", "https://example.com/x.png", "#1.2", "#2"]
    wide = """[document.documentElement, ...document.querySelectorAll('#paper, #paper article, #lines .bl, #kids, #side, header')]
      .filter((e) => e.scrollWidth > e.clientWidth + 1).map((e) => e.id || e.className || e.tagName)"""
    for width in (1400, 390):
        narrow(page, width)
        assert page.js(wide) == [], width
        page.click("#lines .bl", "긴글")
        page.wait("document.activeElement.matches('textarea.bl')")
        assert page.js(wide) == [], width
        press(page, "Escape")
    assert rt.read_page(name)[0] == md  # 보고 누르기만 해서는 바뀌지 않는다


def test_short_number_where_a_source_is_open(two: tuple[Runtime, str], page: Page) -> None:
    """source를 열어 둔 자리에서는 #3만 쳐도 그 source의 3번이 된다."""
    rt, sid = two
    page.click(".jl.cand .go", "#1.2")
    page.has("#doc h1", "#1.2")
    page.click("#onelog .field")
    put(page, "#3")
    page.has('#numbers [aria-selected="true"]', "#1.3")
    press(page, "Enter")
    put(page, "과 이어짐")
    page.click("#onelog .big", "남기기")
    page.has("#onelog .md", "과 이어짐")
    assert rt.read_comments(sid)[-1]["md"] == "#1.3 과 이어짐"


def slow(page: Page) -> None:
    """page의 글을 읽는 답이 1초 늦게 온다."""
    page.js("""{ const real = window.fetch; window.fetch = async (url, more) => {
      if (/^\\/api\\/page\\?/.test(url)) await new Promise((r) => setTimeout(r, 1000));
      return real(url, more);
    }; 0 }""")


def test_typing_before_the_page_is_read(two: tuple[Runtime, str], page: Page) -> None:
    """글을 아직 못 읽었어도 이름을 적고 Enter를 누르면 이름이 바뀌고 글로 간다. 그사이 친 글도 남는다."""
    rt, _ = two
    slow(page)
    page.click("#addpage")
    page.click(".mn:popover-open .mi", "새 page")
    page.wait("document.activeElement.id === 'pagename'")
    put(page, "글")
    press(page, "Enter")
    put(page, "바로 친 글")
    page.has("#pages [aria-current]", "글")
    saved(page, rt, "글", "바로 친 글")

    rt.rename_page(rt.add_page(), "있던 것")  # 처음 여는 page는 읽은 뒤에야 글로 간다
    rt.write_page("있던 것", "있던 글", rt.read_page("있던 것")[1])
    page.js("dispatchEvent(new Event('focus'))")
    page.click("#pages .nm", "있던 것")
    page.type("#pagename", "새 이름")
    press(page, "Enter")
    page.has("#pages [aria-current]", "새 이름")
    page.wait("document.activeElement.matches('textarea.bl')")
    assert page.js("document.activeElement.value") == "있던 글"
    assert rt.list_pages() == ["글", "새 이름"]


def test_flow_tab_and_page(two: tuple[Runtime, str], page: Page) -> None:
    """흐름 탭을 보다가 page를 열고 돌아와도 그대로고, 시각을 적은 number는 흐름에서도 그 줄을 보여 준다."""
    rt, sid = two
    # 한 줄은 2초다. 요약에 적힌 number는 글자 그대로다
    rt.write_node(sid, SummaryNode("q1", "인사", LineRange(1, 5)))
    rt.write_node(sid, SummaryNode("q2", "벌칙 #1.2 " + "긴 요약 " * 400, LineRange(6, 8)))
    rt.write_node(sid, SummaryNode("q3", "마무리", LineRange(9, 10)))
    rt.write_node(sid, SummaryNode("p1", "전체", LineRange(1, 10), ["q1", "q2", "q3"]))
    rt.write_raw(sid)
    reload(page)
    wait_raw(page)
    flowing = (
        "!document.querySelector('#flow').hidden && !!document.querySelector('#flow').offsetParent"
    )
    here = "document.querySelector('.fl.on .to')?.innerText"
    page.click("#flowtab button")
    page.wait("document.querySelectorAll('.fl').length === 4")
    page.has("#flow", "벌칙 #1.2")
    assert not page.js("!!document.querySelector('#flow a')")

    new(page, "글")
    put(page, "#1 0:00:17 마지막. #1.3 도")
    press(page, "Escape")
    saved(page, rt, "글", "#1 0:00:17 마지막. #1.3 도")
    assert not page.js(flowing)
    page.click("#sources .si", "양말 켤레")
    page.wait(f"location.hash === '#1' && {flowing}")
    page.js("history.back()")
    page.click('#lines a[href="#1/0:00:17"]')
    page.wait(f"{flowing} && now.t === 17 && {here}?.includes('마무리')")
    seen = """(() => { const a = document.querySelector('.fl.on').getBoundingClientRect(),
      b = document.querySelector('#flow').getBoundingClientRect(); return a.top >= b.top - 1 && a.top < b.bottom; })()"""
    page.wait(seen)  # 화면 밖에 있던 줄이면 보이게 온다

    page.js("history.back()")
    page.click('#lines a[href="#1.3"]')  # candidate를 열었다 source로 가면 흐름이 그대로다
    page.has("#doc h1", "#1.3")
    page.click("#tosource")
    page.wait(flowing)
    page.click("#tabs .tab button", "raw")
    page.wait("!!document.querySelector('#json').offsetParent")


def test_start_from_a_template_copy_and_find_it_from_the_candidate(
    two: tuple[Runtime, str], page: Page
) -> None:
    rt, sid = two
    page.click("#addpage")
    page.click(".mn:popover-open .mi", "새 page")
    page.has("#start", "시작하기")
    page.click("#lines .bl")
    put(page, "그냥")  # 쓰기 시작하면 사라진다
    page.wait("document.querySelector('#start').hidden")
    press(page, "z", CMD)
    page.has("#start", "source 하나 정리")

    page.click("#start button", "영상 기획")
    page.has("#pagecrumb", "영상 기획")
    page.wait("document.querySelector('#start').hidden && !paper.unsaved()")
    text = rt.read_page("영상 기획")[0]
    assert text == rt.page_templates()[0]["md"].rstrip("\n")

    page.click("#tail")
    put(page, "#1.2")
    saved(page, rt, "영상 기획", text + "\n#1.2")
    set_source(rt, sid, location=URL)
    page.js("navigator.clipboard.writeText = async (t) => { window.copied = t; }")
    page.click("#pagecopy")
    page.has("#pagecopy", "복사했어요")
    assert f"]({URL}?currentTime=" in page.js("window.copied")
    assert rt.read_page("영상 기획")[0] == text + "\n#1.2"

    press(page, "Escape")
    page.click('#lines a[href="#1.2"]')
    page.has("#info", "적힌 page")
    page.click("#info a.ref", "영상 기획")
    page.has("#lines", "남은 일")


SHOWN = "['view', 'one', 'paper', 'new'].filter((id) => !document.getElementById(id).hidden).join()"


def test_number_links_show_one_screen(two: tuple[Runtime, str], page: Page) -> None:
    rt, sid = two
    name = next(c.name for c in rt.list_candidates(sid) if c.name.startswith("a "))
    rt.add_comment(sid, name, "#1.3 이랑 #1 0:00:05 그리고 #2", by="editor")
    reload(page)
    wait_raw(page)
    page.js("location.hash = '#1.2'; route()")
    page.has("#onelog", "이랑")

    def shows(screen: str, hash_: str) -> None:
        page.wait(f"location.hash === {json.dumps(hash_)}")
        page.wait(f"{SHOWN} === {json.dumps(screen)}")

    shows("one", "#1.2")
    page.click('#onelog a[href="#1.3"]')  # 같은 source의 다른 candidate
    page.has("#doc h1", "#1.3")
    shows("one", "#1.3")
    page.js("history.back()")
    page.has("#doc h1", "#1.2")
    shows("one", "#1.2")

    page.has("#onelog", "이랑")
    page.click('#onelog a[href="#1/0:00:05"]')  # 같은 source의 시각
    shows("view", "#1")
    page.js("history.back()")
    shows("one", "#1.2")

    page.has("#onelog", "이랑")
    page.click('#onelog a[href="#2"]')  # 다른 source
    page.wait("src.number === 2")
    shows("view", "#2")
    page.js("history.back()")
    shows("one", "#1.2")

    page.click("#addpage")  # page에 다녀온다
    page.click(".mn:popover-open .mi", "새 page")
    page.wait(f"{SHOWN} === 'paper'")
    page.js("history.back()")
    shows("one", "#1.2")

    page.click("#tosource")  # source의 흐름 탭에 다녀온다
    shows("view", "#1")
    page.click("#flowtab button")
    page.js("history.back()")
    shows("one", "#1.2")
    page.js("history.forward()")
    shows("view", "#1")
