"""사이드바에서 폴더를 만들고, 끌기와 메뉴와 키보드로 옮긴다. 작업 폴더에 남은 것으로 확인한다. 내용은 모두 가짜다."""

import shutil
from pathlib import Path
from typing import Any

import pytest
from test_capture import RED, make_video
from test_page_editor import press, put, reload, saved
from test_pages import put as write
from test_web_chat import Fake
from test_web_page import Page, fake, hover, narrow, page, ws

from konuri.runtime import Runtime

__all__ = ["fake", "page", "ws"]

ALT = 1
LINES = """[...document.querySelectorAll('%s .si, %s .none')].map((r) => r.matches('.none') ? '-' :
  '  '.repeat(r.style.getPropertyValue('--d') || 0) + r.querySelector('.cut').textContent)"""


def lines(page: Page, part: str, *want: str) -> None:
    """목록에 보이는 줄. 들여쓰기는 깊이, -는 빈 폴더의 안내."""
    page.wait(f"JSON.stringify({LINES % (part, part)}) === JSON.stringify({list(want)!r})")


def at(page: Page, part: str, name: str, where: float = 0.5) -> tuple[float, float]:
    """그 이름의 줄에서 위부터 where만큼 내려온 곳."""
    return page.wait(
        f"""(() => {{ const r = [...document.querySelectorAll('{part} .si, {part} .none')]
          .find((r) => (r.querySelector('.cut') ?? r).textContent.startsWith({name!r}))?.getBoundingClientRect();
          return r && [r.x + 60, r.y + r.height * {where}]; }})()"""
    )


def drag(page: Page, part: str, name: str, to: str, where: float, mark: str | None) -> None:
    """마우스로 끌어다 놓는다. mark는 놓기 전에 보이는 자리의 표시이고, None이면 놓을 수 없는 곳이다."""
    page.send("Input.setInterceptDrags", enabled=True)
    (x, y), (a, b) = at(page, part, name), at(page, part, to, where)
    mouse: dict[str, Any] = {"button": "left", "buttons": 1, "clickCount": 1}
    page.send("Input.dispatchMouseEvent", type="mousePressed", x=x, y=y, **mouse)
    for step in (4, 12):
        page.send("Input.dispatchMouseEvent", type="mouseMoved", x=x + step, y=y, **mouse)
    page.wait("!!document.querySelector('.lift')")
    data = {
        "items": [{"mimeType": "application/x-konuri", "data": ""}],
        "dragOperationsMask": 16,
    }
    for kind in ("dragEnter", "dragOver"):
        page.send("Input.dispatchDragEvent", type=kind, x=a, y=b, data=data)
    shown = "[...document.querySelectorAll('.bef, .aft, .over')].map((r) => r.classList.item(r.classList.length - 1)).join()"
    assert page.js(shown) == (mark or "")
    page.send("Input.dispatchDragEvent", type="drop" if mark else "dragCancel", x=a, y=b, data=data)
    page.send("Input.dispatchMouseEvent", type="mouseReleased", x=a, y=b, **mouse)
    page.wait("!document.querySelector('.lift')")


def menu(page: Page, part: str, name: str, *items: str) -> None:
    """줄을 오른쪽 클릭해서 메뉴를 고른다."""
    x, y = at(page, part, name)
    for kind in ("mousePressed", "mouseReleased"):
        page.send("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="right", clickCount=1)
    for item in items:
        page.click(".mn:popover-open .mi", item)


@pytest.fixture
def full(ws: tuple[Runtime, str], page: Page, tmp_path: Path) -> tuple[Runtime, str, str]:
    """source 둘(양말, 산책)과 page 넷(가, 가/나, 다, 라)."""
    rt, sid = ws
    rt.title_source(sid, "양말")
    other = rt.add_source(str(make_video(tmp_path / "다른 영상.mkv", [RED], seconds_each=1)))
    rt.title_source(other.source_id, "산책")
    for under, name in ((None, "가"), ("가", "나"), (None, "다"), (None, "라")):
        write(rt, rt.rename_page(rt.add_page(under), name), f"{name}의 글")
    reload(page)
    lines(page, "#pages", "가", "  나", "다", "라")
    return rt, sid, other.source_id


def test_folders_by_mouse(full: tuple[Runtime, str, str], page: Page) -> None:
    rt, sid, other = full
    numbers = {s: rt.label_source(s)[0] for s in (sid, other)}
    first, second = page.js(LINES % ("#sources", "#sources"))
    page.click("#add")
    page.click(".mn:popover-open .mi", "새 폴더")
    page.wait("document.activeElement.matches('#sources input')")
    put(page, "노래")
    press(page, "Enter")
    lines(page, "#sources", "노래", "-", first, second)
    drag(page, "#sources", first, "비어", 0.5, "over")
    lines(page, "#sources", "노래", f"  {first}", second)
    drag(page, "#sources", second, first, 0.2, "bef")
    lines(page, "#sources", "노래", f"  {second}", f"  {first}")
    drag(page, "#sources", first, second, 0.2, "bef")
    lines(page, "#sources", "노래", f"  {first}", f"  {second}")

    page.click("#sources .nm", "노래")  # 접은 것은 다시 열어도 그대로다
    lines(page, "#sources", "노래")
    reload(page)
    lines(page, "#sources", "노래")
    page.type("#seek", second)  # 접은 폴더 안의 것도 찾는다
    lines(page, "#sources", second)
    page.js("$('seek').value = ''; $('seek').oninput()")

    menu(page, "#sources", "노래", "이름 바꾸기")
    page.wait("document.activeElement.matches('#sources input')")
    put(page, "노래 모음")
    press(page, "Enter")
    lines(page, "#sources", "노래 모음")
    menu(page, "#sources", "노래 모음", "지우기")
    lines(page, "#sources", first, second)
    assert numbers == {s: rt.label_source(s)[0] for s in (sid, other)}


def test_pages_by_mouse(full: tuple[Runtime, str, str], page: Page) -> None:
    rt, *_ = full
    page.click("#pages .nm", "가")
    page.has("#lines", "가의 글")
    drag(page, "#pages", "라", "가", 0.1, "bef")
    lines(page, "#pages", "라", "가", "  나", "다")
    drag(page, "#pages", "가", "나", 0.5, None)  # 자기 아래로는 못 넣는다
    page.click("#lines .bl")
    put(page, "!")  # 저장하기 전에 옮겨도 쓴 글이 따라간다
    drag(page, "#pages", "가", "다", 0.5, "over")
    lines(page, "#pages", "라", "다", "  가", "    나")
    saved(page, rt, "다/가", "가의 글!")
    page.has("#pagecrumb", "다")
    drag(page, "#pages", "나", "라", 0.9, "aft")
    lines(page, "#pages", "라", "나", "다", "  가")
    assert rt.list_pages() == ["나", "다", "다/가", "라"]

    write(rt, rt.rename_page(rt.add_page(), "가"), "다른 가")  # 같은 이름이 있으면 둘 다 그대로다
    page.js("dispatchEvent(new Event('focus'))")
    lines(page, "#pages", "라", "나", "다", "  가", "가")
    drag(page, "#pages", "가", "라", 0.1, "bef")
    page.has("#pagenote", "이미 있는 page 이름이에요: 가")
    assert rt.read_page("가")[0] == "다른 가" and rt.read_page("다/가")[0] == "가의 글!"


def test_menu_and_keyboard(full: tuple[Runtime, str, str], page: Page) -> None:
    rt, *_ = full
    menu(page, "#pages", "다", "폴더로 옮기기", "새 폴더")
    page.wait("document.activeElement.matches('#pages input')")
    put(page, "12월")
    press(page, "Enter")
    lines(page, "#pages", "12월", "  다", "가", "  나", "라")
    menu(page, "#pages", "나", "폴더로 옮기기", "12월")
    lines(page, "#pages", "12월", "  다", "  나", "가", "라")
    menu(page, "#pages", "나", "위로")
    lines(page, "#pages", "12월", "  나", "  다", "가", "라")
    menu(page, "#pages", "다", "폴더로 옮기기", "폴더 밖으로")
    lines(page, "#pages", "12월", "  나", "가", "라", "다")
    menu(page, "#pages", "라", "page 아래로 옮기기", "가")
    lines(page, "#pages", "12월", "  나", "가", "  라", "다")
    menu(page, "#pages", "라", "page 아래로 옮기기", "page 밖으로")
    lines(page, "#pages", "12월", "  나", "가", "다", "라")

    page.js("[...$('pages').children].find((r) => r.key === '라').querySelector('.nm').focus()")
    press(page, "ArrowUp", ALT)
    press(page, "ArrowUp", ALT)  # 이어서 눌러도 하나씩 간다
    lines(page, "#pages", "12월", "  나", "라", "가", "다")
    press(page, "ArrowDown", ALT)
    lines(page, "#pages", "12월", "  나", "가", "라", "다")
    page.wait("document.activeElement.closest('.si').key === '라'")
    hover(page, "#pages .pi")
    page.click("#pages .pi .ic")
    page.click(".mn:popover-open .mi", "지우기")
    lines(page, "#pages", "나", "가", "라", "다")
    assert rt.list_pages() == ["가", "나", "다", "라"]


def test_list_shows_when_files_are_gone(full: tuple[Runtime, str, str], page: Page) -> None:
    rt, sid, other = full
    for kind, keys in (("source", [sid, other]), ("page", ["다", "라"])):
        [f] = rt.save_side_folders(kind, [{"name": "폴더"}])[kind]["folders"]
        for key in keys:
            rt.arrange_side(kind, key, f["id"], keys)
    shutil.rmtree(rt.workspace.source_dir(sid))
    rt.workspace.page_path("다").unlink()
    reload(page)
    lines(page, "#sources", "폴더", "  산책")
    lines(page, "#pages", "폴더", "  라", "가", "  나")


def test_past_chats_open_from_shut_folders(
    full: tuple[Runtime, str, str],
    fake: Fake,  # noqa: F811
    page: Page,
) -> None:
    """지난 대화를 펴 둔 채 page를 옮겨도 따라가고, 접힌 폴더 안의 것도 눌러서 연다."""
    rt, sid, _ = full

    def say(text: str) -> None:
        fake.answer({"say": ["답"]})
        page.type("#ask", text)
        page.click("#send")
        page.has("#said .mine", text)
        page.wait("!$('running').checkVisibility() && !!document.querySelector('#said .md')")

    page.click("#sources .si", "양말")
    page.click("#fab")
    say("source에서 한 말")
    page.click("#pages .nm", "라")
    page.wait("doc?.page === '라'")
    say("page에서 한 말")
    page.click("#chatname")
    page.has("#pastlist", "여기서 한 대화")
    drag(page, "#pages", "라", "가", 0.5, "over")
    lines(page, "#pages", "가", "  나", "  라", "다")
    page.has("#pastlist", "여기서 한 대화")  # 보던 page의 대화인 채다
    menu(page, "#pages", "가", "폴더로 옮기기", "새 폴더")
    page.wait("document.activeElement.matches('#pages input')")
    press(page, "Escape")  # 이름을 적다 그만둬도 채팅은 안 닫힌다
    lines(page, "#pages", "새 폴더", "  가", "    나", "    라", "다")
    assert page.js("document.body.classList.contains('chatting')")
    [f] = rt.save_side_folders("source", [{"name": "방송"}])["source"]["folders"]
    rt.arrange_side("source", sid, f["id"], [sid])
    page.js("dispatchEvent(new Event('focus'))")
    lines(page, "#sources", "방송", "  양말", "산책")
    page.click("#sources .nm", "방송")
    page.click("#pages .nm", "새 폴더")
    lines(page, "#pages", "새 폴더", "다")
    lines(page, "#sources", "방송", "산책")

    page.click("#pastlist .pick", "source에서 한 말")
    page.wait(f"doc === null && src.id === '{sid}' && !$('view').hidden && $('paper').hidden")
    page.click("#chatname")
    page.click("#pastlist .pick", "page에서 한 말")
    page.wait("doc?.page === '가/라' && $('view').hidden && !$('paper').hidden")
    page.has("#said .mine", "page에서 한 말")
    page.has("#lines", "라의 글")

    menu(page, "#sources", "산책")  # Esc는 위에 뜬 메뉴, 채팅의 차례로 닫는다
    page.wait("!!document.querySelector('.mn:popover-open')")
    press(page, "Escape")
    page.wait("!document.querySelector('.mn:popover-open')")
    assert page.js("document.body.classList.contains('chatting')")
    press(page, "Escape")
    page.wait("!document.body.classList.contains('chatting')")


def test_settings_stay_below_a_long_list(full: tuple[Runtime, str, str], page: Page) -> None:
    rt, *_ = full
    rt.save_side_folders("source", [{"name": f"폴더 {i}"} for i in range(60)])
    reload(page)
    page.wait("document.querySelectorAll('#sources .si').length === 62")
    for width in (1400, 390):
        narrow(page, width)
        page.wait("$('side').getAnimations().length === 0")
        if width == 390:
            page.click("#unfold")
            page.wait("$('side').getAnimations().length === 0")
        box = page.js(
            "(() => { const a = $('toset').getBoundingClientRect(), b = $('list').getBoundingClientRect();"
            " return [b.bottom <= a.top, a.bottom <= innerHeight, $('list').scrollHeight > $('list').clientHeight]; })()"
        )
        assert box == [True, True, True]
    menu(page, "#sources", "폴더 0")
    page.wait("!!document.querySelector('.mn:popover-open')")
    press(page, "Escape")  # 좁은 창에서 메뉴만 닫히고 목록은 그대로다
    page.wait("!document.querySelector('.mn:popover-open')")
    assert page.js("sideOpen()")
    press(page, "Escape")
    page.wait("!sideOpen()")
    page.click("#unfold")
    page.click("#toset")
    page.wait(
        "!$('setup').hidden && !sideOpen() && !document.querySelector('#sources [aria-current]')"
    )
