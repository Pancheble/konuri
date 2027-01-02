"""konuri web의 화면: 컴퓨터에 깔린 Chrome을 창 없이 띄워 사람처럼 누르고 치고, 작업 폴더의 파일로 확인한다.

자료가 틀어질 수 있는 동작(저장, 결과 파일로 쓰기, 저장한 filter 열기)과 웹에서 시킨 찾기(가짜 claude)만 본다.
모양은 보지 않는다.
새 의존성 없이 DevTools 프로토콜을 파이프(--remote-debugging-pipe)로 말한다. 내용은 모두 가짜다.
"""

import json
import os
import select
import shutil
import signal
import subprocess
import threading
import time
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from test_capture import RED, make_video
from test_filter import make
from test_memory import person
from test_raw import cand
from test_materials_url import CHZZK
from test_web_find import TITLE, Fake, serve

from konuri.contract import LineRange, MemoryPlace, SummaryNode
from konuri.runtime import Runtime
from konuri.web import find as find_module
from konuri.web.conditions import to_sql
from konuri.web.server import Server, make_server

TIMEOUT = 30.0
NAMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")
MAC = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


class Page:
    """Chrome의 탭 하나. 창 없이, 임시 프로필로 띄운다(쓰는 Chrome은 건드리지 않는다)."""

    def __init__(self, chrome: str, profile: Path) -> None:
        flags = [
            "--headless=new",
            "--remote-debugging-pipe",  # Chrome은 fd 3에서 읽고 fd 4에 쓴다
            f"--user-data-dir={profile}",
            "--no-first-run",
            "--no-default-browser-check",
            "--use-mock-keychain",
            "--password-store=basic",
            "--window-size=1400,900",
        ]
        self.proc = subprocess.Popen(
            ["/bin/sh", "-c", 'exec "$0" "$@" 3<&0 4>&1 0</dev/null 1>/dev/null', chrome, *flags],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            start_new_session=True,  # 끝날 때 자식 프로세스까지 한꺼번에 끝낸다
        )
        self.buffer = b""
        self.last = 0
        self.session: str | None = None
        try:
            target = self.send("Target.createTarget", url="about:blank")["targetId"]
            self.session = self.send("Target.attachToTarget", targetId=target, flatten=True)[
                "sessionId"
            ]
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        try:
            os.killpg(self.proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        self.proc.wait()

    def send(self, method: str, **params: Any) -> Any:
        self.last += 1
        message: dict[str, Any] = {"id": self.last, "method": method, "params": params}
        if self.session:
            message["sessionId"] = self.session
        assert self.proc.stdin and self.proc.stdout
        self.proc.stdin.write(json.dumps(message).encode() + b"\0")
        self.proc.stdin.flush()
        fd = self.proc.stdout.fileno()
        while True:
            while b"\0" in self.buffer:
                raw, self.buffer = self.buffer.split(b"\0", 1)
                got = json.loads(raw)
                if got.get("id") == self.last:  # 그 밖의 것(event)은 버린다
                    assert "error" not in got, (method, got["error"])
                    return got["result"]
            assert select.select([fd], [], [], TIMEOUT)[0], f"Chrome이 답하지 않는다: {method}"
            data = os.read(fd, 1 << 16)
            assert data, f"Chrome이 끝났다: {method}"
            self.buffer += data

    def js(self, expression: str) -> Any:
        got = self.send("Runtime.evaluate", expression=expression, returnByValue=True)
        assert "exceptionDetails" not in got, (expression, got["exceptionDetails"])
        return got["result"].get("value")

    def wait(self, expression: str) -> Any:
        end = time.monotonic() + TIMEOUT
        while True:
            try:
                if value := self.js(expression):
                    return value
            except AssertionError as error:
                # 묻는 사이에 페이지가 바뀌었으면 새 페이지에 다시 묻는다
                if "Inspected target navigated or closed" not in str(error):
                    raise
            assert time.monotonic() < end, f"기다렸지만 안 된다: {expression}"
            time.sleep(0.02)

    def click(self, selector: str, text: str | None = None) -> None:
        """보이고 누를 수 있고 자리가 멈추면 그 가운데를 마우스로 누른다. text는 요소의 글(앞부분).

        움직이는 판(채팅, 200ms) 위의 단추는 두 번 연속 같은 자리일 때만 누른다.
        """
        self.js("window.__at = null")
        at = self.wait(
            f"""(() => {{
              const e = [...document.querySelectorAll({json.dumps(selector)})]
                .find((e) => e.textContent.startsWith({json.dumps(text or "")}));
              if (!e || e.disabled) return null;
              e.scrollIntoView({{ block: "nearest" }});
              const r = e.getBoundingClientRect(), x = r.x + r.width / 2, y = r.y + r.height / 2;
              const now = [r.x, r.y, r.width, r.height].join(), still = window.__at === now;
              window.__at = now;
              return still && r.width && e.contains(document.elementFromPoint(x, y)) ? [x, y] : null;
            }})()"""
        )
        for kind in ("mousePressed", "mouseReleased"):
            self.send(
                "Input.dispatchMouseEvent",
                type=kind,
                x=at[0],
                y=at[1],
                button="left",
                clickCount=1,
            )

    def type(self, selector: str, text: str) -> None:
        """칸의 글을 모두 고르고 새로 친다."""
        self.click(selector)
        self.send("Input.dispatchKeyEvent", type="keyDown", commands=["selectAll"])
        self.send("Input.insertText", text=text)

    def type_sql(self, sql: str) -> None:
        if not self.js("document.querySelector('#fold').open"):  # SQL은 접혀 있다
            self.click("#fold > summary")
        self.type("#sql", sql)

    def text(self, selector: str) -> str:
        """보이는 요소의 글. 없거나 숨었으면 빈 글."""
        return self.js(f"document.querySelector({json.dumps(selector)})?.innerText ?? ''")

    def has(self, selector: str, text: str) -> None:
        """그 글이 보일 때까지 기다린다."""
        find = f"document.querySelector({json.dumps(selector)})?.innerText"
        self.wait(f"!!{find}?.includes({json.dumps(text)})")


@pytest.fixture
def ws(tmp_path: Path, sample: Path) -> tuple[Runtime, str]:
    rt, sid = make(tmp_path, sample)
    rt.write_raw(sid)
    return rt, sid


@contextmanager
def opened(server: Server | str, tmp_path: Path) -> Generator[Page]:
    """서버의 화면이나 주소를 연 탭."""
    chrome = next(filter(None, map(shutil.which, (*NAMES, MAC))), None)
    if chrome is None:
        why = "Chrome이 없어 화면 테스트를 돌릴 수 없어요"
        if os.environ.get("CI"):
            pytest.fail(why)  # CI에서 조용히 건너뛰면 아무것도 지키지 못한다
        pytest.skip(why)
    tab = Page(chrome, tmp_path / "chrome")
    try:
        url = server if isinstance(server, str) else f"http://127.0.0.1:{server.server_address[1]}/"
        tab.send("Page.navigate", url=url)
        yield tab
    finally:
        tab.close()


def wait_raw(page: Page) -> None:
    """raw가 보이고 자리를 잡을 때까지 기다린다. 처음 그린 뒤 number를 붙이고 다시 읽는 사이에
    JSON 위에 안내 줄이 생기면 화면이 밀려, 그때 누른 것은 빗나간다(#223)."""
    page.wait("!window.old && typeof src !== 'undefined' && !!src?.node && !src.growing")


@pytest.fixture
def page(ws: tuple[Runtime, str], tmp_path: Path) -> Iterator[Page]:
    server = make_server(ws[0], 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with opened(server, tmp_path) as tab:
            wait_raw(tab)
            yield tab
    finally:
        server.shutdown()
        server.server_close()


def wait_filter(page: Page) -> None:
    """filter 탭(첫 탭은 raw)에 돌린 결과의 개수가 보일 때까지 기다린다."""
    page.wait("!!document.querySelector('.tab.on:not(:first-child) small')?.textContent")


def open_saved(page: Page, name: str) -> None:
    """저장해 둔 filter를 열고 돌린 결과(탭의 개수)가 보일 때까지 기다린다."""
    page.click("#plus")
    page.click(".mn:popover-open .mi", name)
    wait_filter(page)


def write_result(page: Page) -> None:
    page.js("document.querySelector('#panel').hidePopover()")  # 열려 있으면 바깥의 단추는 안 눌린다
    page.click("#write")
    page.wait("document.querySelector('#write').textContent === '저장했어요'")


def result(ws: tuple[Runtime, str], name: str) -> Any:
    path = ws[0].workspace.filtered_path(ws[1], name)
    return json.loads(path.read_text(encoding="utf-8"))


def used(state: str) -> str:
    cond = {"column": "used", "op": "=", "value": state}
    return to_sql({"where": {"op": "and", "items": [cond]}, "order": [], "columns": None})


def test_typed_sql_is_saved_as_typed(ws: tuple[Runtime, str], page: Page) -> None:
    rt, _ = ws
    typed = "select name,   quote from candidates where used = 1"
    page.click("#plus")  # 저장해 둔 것이 없으니 바로 새 filter 탭이 생긴다
    wait_filter(page)
    assert not page.js(
        "document.querySelector('#panel').matches(':popover-open')"
    )  # 창은 안 열린다
    page.click("#pill")
    page.type_sql(typed)
    write_result(page)  # 반영을 기다리지 않고 바로 누른다
    [name] = rt.list_filters()
    assert rt.read_filter(name) == typed + "\n"
    got = result(ws, name)
    assert got["filter"]["sql"] == typed + "\n"
    assert [c["name"] for c in got["candidates"]] == ["a 벌칙"]


def test_opens_raw_with_titles(ws: tuple[Runtime, str], page: Page) -> None:
    """영상 곁에는 제목이, 없으면 이름이 보인다. 제목을 고르는 filter도 열리고 열 목록에서 이름과 number 다음이다."""
    rt, sid = ws
    title = "이긴 줄 알고 춤추다 벌칙 받은 별이"
    rt.title_candidates(sid, {"a 벌칙": title})
    rt.write_raw(sid)
    rt.write_filter("제목", "SELECT name, title FROM candidates WHERE NOT is_empty(title)")
    page.js("window.old = true")
    page.send("Page.reload")
    wait_raw(page)
    page.click(".cu", "0:00:02")  # 제목이 있는 scene의 자막
    page.has("#name", title)
    page.click(".cu", "0:00:10")  # 제목이 없는 scene의 자막
    page.has("#name", "b 노래")
    open_saved(page, "제목")
    page.click("#json .fold")  # candidate는 접혀 있다
    page.has("#json", title)
    assert page.js("document.querySelector('.tab.on small').textContent").startswith("1")
    page.click("#pill")  # 조건 칸도 열린다
    page.has("#panel", "title")
    page.click('#panel [data-id="0c"]')
    names = "[...document.querySelectorAll('.mn:popover-open .mi span')].map((e) => e.textContent)"
    assert page.wait(names)[:3] == ["상태", "number", "title"]


def test_long_cue_wraps(page: Page) -> None:
    """띄어쓰기 없이 긴 영문자 자막도 칸 안에서 줄을 바꾼다. 옆으로 밀리지 않는다."""
    page.wait("!!document.querySelector('.cu')")
    page.js("document.querySelector('.cu span:last-child').textContent = 'a'.repeat(126)")
    cues = "document.querySelector('#cues')"
    assert page.js(f"{cues}.scrollWidth <= {cues}.clientWidth")


def test_numbers_appear_when_opened(ws: tuple[Runtime, str], page: Page) -> None:
    """다 읽지 않은 source는 다 찾으면 붙는다고 알리고, 다 찾은 옛 source는 열 때 붙는다."""
    rt, sid = ws
    page.has("#unnumbered", "다 찾으면 number가 붙어요")
    assert "#1.1" not in page.text("#json")
    rt.write_node(sid, SummaryNode("p1", "가짜", LineRange(1, 10)))
    page.js("window.old = true")
    page.send("Page.reload")
    wait_raw(page)
    page.has("#json", "#1.4")  # 넷 다, 망설인 것도
    tags = page.js("[...document.querySelectorAll('#json .no')].map((e) => e.textContent)")
    assert tags == ["#1.1", "#1.2", "#1.3", "#1.4"]
    page.wait("document.querySelector('#unnumbered').hidden")


def fold(page: Page) -> None:
    """⌘\\"""
    for kind in ("rawKeyDown", "keyUp"):
        page.send("Input.dispatchKeyEvent", type=kind, key="\\", code="Backslash", modifiers=4)


def test_sidebar(ws: tuple[Runtime, str], page: Page, tmp_path: Path) -> None:
    rt, sid = ws
    other = rt.add_source(str(make_video(tmp_path / "다른 영상.mkv", [RED], seconds_each=1)))
    rt.title_source(other.source_id, "다른 영상")
    rt.title_source(sid, "양말 켤레 온 날")
    page.js("dispatchEvent(new Event('focus'))")  # 창으로 돌아오면 그사이 넣은 것과 제목이 보인다
    page.has("#sources", "다른 영상")
    page.has("#sources [aria-current]", "양말 켤레 온 날")
    page.has("#sources [aria-current]", "#1")
    page.has("#title", "양말 켤레 온 날")
    page.type("#seek", "다른")
    page.wait("document.querySelectorAll('#sources .si').length === 1")
    page.click(".si", "다른 영상")
    page.has("#title", "다른 영상")
    page.has("#number", f"#{rt.label_source(other.source_id)[0]}")

    shown = "getComputedStyle(document.querySelector('#side')).visibility === 'visible'"
    fold(page)
    page.wait(f"!({shown}) && document.activeElement.id === 'unfold'")
    fold(page)
    page.wait(f"{shown} && document.activeElement.id === 'shut'")

    # 좁은 창에서는 접혀 있다가 덮여 열리고, 고르면 닫힌다
    size = {"width": 390, "height": 844, "deviceScaleFactor": 1, "mobile": False}
    page.send("Emulation.setDeviceMetricsOverride", **size)
    page.wait(f"!({shown})")
    page.click("#unfold")
    page.wait(f"{shown} && document.querySelector('#mid').inert")
    page.type("#seek", "양말")
    page.click(".si", "양말")
    page.wait(f"!({shown}) && !document.querySelector('#mid').inert")
    page.has("#title", "양말 켤레 온 날")


def test_closed_candidate_is_one_line(ws: tuple[Runtime, str], page: Page) -> None:
    """접힌 줄은 상태, title(없으면 name), group이고, 펴면 JSON 그대로다. filter가 안 고른 것도 raw에서 찾는다."""
    rt, sid = ws
    rt.title_candidates(sid, {"a 벌칙": "가짜 제목"})
    rt.group_candidates(sid, {"벌칙 받기": ["a 벌칙"]})
    rt.write_raw(sid)
    rt.write_filter("이름만", "SELECT name FROM candidates WHERE used IS NOT NULL")
    page.js("window.old = true")
    page.send("Page.reload")
    page.wait("!window.old && !!document.querySelector('#json .jl')")
    lines = """[...document.querySelectorAll('.jl.cand')].map((e) => [
      e.querySelector('.st').getAttribute('aria-label'), e.querySelector('.say').textContent,
      e.querySelector('small')?.textContent ?? null])"""
    a, b = ["used", "가짜 제목", "벌칙 받기"], ["dropped", "b 노래", None]
    assert page.js(lines) == [["open", "d 인사", None], a, ["open", "c 게임", None], b]
    open_saved(page, "이름만")
    page.wait("document.querySelectorAll('.jl.cand').length === 2")
    assert page.js(lines) == [a, b]
    page.click(".jl.cand .fold")
    page.has("#json", '"name": "a 벌칙"')


def test_changed_condition_is_saved(ws: tuple[Runtime, str], page: Page) -> None:
    rt, _ = ws
    rt.write_filter("씀", used("used"))
    open_saved(page, "씀")
    page.click("#pill")
    page.click('#panel [data-id="0v"]')
    page.click(".mn:popover-open .mi", "dropped")
    write_result(page)  # 반영을 기다리지 않고 바로 누른다
    assert rt.read_filter("씀") == used("dropped") + "\n"
    assert rt.list_filters() == ["씀"]
    got = result(ws, "씀")
    assert got["filter"]["sql"] == used("dropped") + "\n"
    assert [c["name"] for c in got["candidates"]] == ["b 노래"]


def test_condition_panel(ws: tuple[Runtime, str], page: Page) -> None:
    rt, sid = ws
    rt.group_candidates(sid, {"노래 자랑": ["b 노래"], "벌칙 받기": ["a 벌칙", "c 게임"]})
    rt.write_raw(sid)
    page.js("location.reload(); window.old = 1")
    wait_raw(page)
    sql = "document.querySelector('#sql').value"
    opened_menu = "document.querySelector('#panel .mn:popover-open')"
    rows = "document.querySelectorAll('#panel .rw .ic[aria-label=\"조건 지우기\"]').length"

    def pick(cell: str, text: str) -> None:
        page.click(f'#panel [data-id="{cell}"]')
        page.click(".mn:popover-open .mi", text)

    page.click("#plus")
    wait_filter(page)
    page.click("#pill")
    assert not page.js("document.querySelector('#fold').open")  # SQL은 접혀 있다
    page.click('#panel [data-id="add"]')
    assert page.js(rows) == 1 and not page.js(f"!!{opened_menu}")  # 빈 줄만 는다
    assert rt.list_filters() == []  # 거르지 않고 파일도 안 만든다

    pick("0c", "상태")
    pick("0o", "다음 중 하나")
    page.click('#panel [data-id="0v"]')
    page.click(".mn:popover-open .mi", "open")
    page.click(".mn:popover-open .mi", "used")
    page.wait(f"{sql}.includes('(used IS NULL OR used = TRUE)')")

    page.click('#panel [data-id="logic"]')  # 빈 줄 둘이 든 들여쓴 블록
    assert page.js("document.querySelectorAll('#panel .group .rw .ic').length") == 2
    pick("1.0c", "group")
    pick("1.0o", "다음 중 하나")
    page.click('#panel [data-id="1.0v"]')
    page.click(".mn:popover-open .mi", "벌칙 받기")
    page.click(".mn:popover-open .mi", "노래 자랑")
    pick("1.1c", "start")
    pick("1.1j", "또는")  # 첫 줄 말고는 모두 드롭다운이 있다
    page.type('#panel [data-id="1.1v"]', "9")
    assert page.js("document.querySelector('#panel [data-id=\"1.1v\"]').placeholder") == "0~10"
    page.wait(f"{sql}.includes(\"IN ('벌칙 받기', '노래 자랑') OR start >= 9\")")
    page.wait(
        "document.querySelector('.tab.on small').textContent === '2'"
    )  # a, b(판정 뺌)는 빠진다

    def press(key: str, code: int) -> None:
        more = {"text": "\r"} if key == "Enter" else {}
        page.send(
            "Input.dispatchKeyEvent", type="keyDown", key=key, windowsVirtualKeyCode=code, **more
        )
        page.send("Input.dispatchKeyEvent", type="keyUp", key=key, windowsVirtualKeyCode=code)

    # 항목이 많으면 찾기 칸에서 치고, 적으면 바로 목록에서 위아래 키와 Enter로 고른다
    page.click('#panel [data-id="add"]')
    page.click('#panel [data-id="2c"]')
    page.wait(f"!!{opened_menu}?.querySelector('input:focus')")
    press("ArrowDown", 40)
    press("ArrowDown", 40)
    press("Enter", 13)
    page.has('#panel [data-id="2c"]', "number")
    page.click('#panel [data-id="2o"]')
    assert not page.js(f"!!{opened_menu}.querySelector('input')")
    page.wait(f"{opened_menu}.contains(document.activeElement)")
    press("ArrowDown", 40)
    press("Enter", 13)
    page.has('#panel [data-id="2o"]', "≤")  # 고른 것(≥)에서 시작한다

    page.click("#fold > summary")  # 펴면 고칠 수 있다
    page.type_sql("SELECT name FROM candidates WHERE length(name) > 1")
    page.wait("!document.querySelector('#code').hidden")
    page.type_sql("SELECT nope FROM candidates")
    page.has("#sqlerror", "nope")

    page.click(".tab button", "raw")  # 창 바깥: 창만 닫히고 밑의 것은 안 눌린다
    page.wait("!document.querySelector('#panel').matches(':popover-open')")
    assert page.js("at !== null")
    page.click(".tab button", "raw")
    page.wait("at === null")


@pytest.mark.parametrize("width", [1440, 390])
def test_count_of_picked_values_is_not_cut(ws: tuple[Runtime, str], page: Page, width: int) -> None:
    rt, sid = ws
    one = "아주아주 길게 지어낸 첫 번째 묶음의 이름이라 칸에 다 안 들어감"
    two = "이것도 아주 길게 지어낸 두 번째 묶음의 이름"
    rt.group_candidates(sid, {one: ["b 노래"], two: ["a 벌칙", "c 게임"]})
    rt.write_raw(sid)
    rt.write_filter("둘", f"SELECT * FROM candidates WHERE \"group\" IN ('{one}', '{two}')")
    page.send(
        "Emulation.setDeviceMetricsOverride",
        width=width,
        height=844,
        deviceScaleFactor=1,
        mobile=False,
    )
    page.js("location.reload(); window.old = 1")
    wait_raw(page)

    def shows_count() -> None:
        # "외 1"은 제 글이 다 보이고 화살표 앞, 칸 안에 있다. 줄어드는 것은 첫 이름이다
        page.wait("""(() => {
            const b = document.querySelector('#panel [data-id="0v"]');
            const [name, more, arrow] = b?.children ?? [];
            if (!more || more.hidden || more.textContent !== "외 1") return false;
            const box = b.getBoundingClientRect(), m = more.getBoundingClientRect();
            return m.width > 0 && more.scrollWidth <= more.clientWidth && m.left >= box.left
                && m.right <= arrow.getBoundingClientRect().left
                && arrow.getBoundingClientRect().right <= box.right
                && name.scrollWidth > name.clientWidth;
        })()""")

    open_saved(page, "둘")
    page.click("#pill")
    shows_count()  # 저장해 둔 것을 열었을 때
    page.click('#panel [data-id="0v"]')
    page.click(".mn:popover-open .mi", two)  # 끄면 "외 N"이 없다
    page.wait("document.querySelector('#panel [data-id=\\\"0v\\\"] .more').hidden")
    page.click(".mn:popover-open .mi", two)  # 목록에서 켠 채로
    shows_count()
    page.js("document.querySelector('#panel').hidePopover()")
    page.click("#pill")  # 창을 다시 열었을 때
    shows_count()


@pytest.mark.parametrize(
    "sql",
    [
        "select name from candidates where used=1",  # 조건으로 읽힌다(화면이 쓰면 모양이 달라진다)
        "SELECT name FROM candidates WHERE length(name) > 1",  # 조건으로 못 읽는다
    ],
)
def test_opening_does_not_touch_the_file(ws: tuple[Runtime, str], page: Page, sql: str) -> None:
    rt, _ = ws
    path = rt.write_filter("연 것", sql)
    before = (path.read_bytes(), path.stat().st_mtime_ns)
    open_saved(page, "연 것")
    page.click("#pill")  # 조건 칸을 열어 보고
    page.click(".tab button", "raw")  # raw로 갔다가
    page.click(".tab button", "연 것")  # 돌아온다
    write_result(page)  # 결과를 써도 filter 파일은 그대로다
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before
    assert rt.list_filters() == ["연 것"]


def test_wrong_sql_does_not_replace_the_file(ws: tuple[Runtime, str], page: Page) -> None:
    rt, sid = ws
    rt.write_filter("씀", used("used"))
    open_saved(page, "씀")
    page.click("#pill")
    page.type_sql("SELECT nope FROM candidates")
    page.wait("!document.querySelector('#error').hidden")
    assert page.js("document.querySelector('#write').disabled")
    assert rt.read_filter("씀") == used("used") + "\n"
    assert not rt.workspace.filtered_path(sid, "씀").exists()


def test_does_not_overwrite_a_change_made_elsewhere(ws: tuple[Runtime, str], page: Page) -> None:
    rt, sid = ws
    rt.write_filter("씀", used("used"))
    open_saved(page, "씀")
    rt.write_filter("씀", "SELECT quote FROM candidates")  # agent가 고쳤다
    page.click("#pill")
    page.type_sql("SELECT name FROM candidates")
    page.wait("document.querySelector('#note').textContent.includes('다른 곳에서')")
    assert page.js("document.querySelector('#write').disabled")
    assert rt.read_filter("씀") == "SELECT quote FROM candidates\n"
    assert rt.list_filters() == ["씀"]
    assert not rt.workspace.filtered_path(sid, "씀").exists()


# 웹에서 시킨 찾기


@pytest.fixture
def fake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Fake:
    fake = Fake(tmp_path / "bin")
    monkeypatch.setenv("PATH", f"{fake.folder}:/usr/bin:/bin")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(find_module, "TICK", 0.1)
    return fake


@pytest.fixture
def empty(tmp_path: Path, fake: Fake) -> Iterator[Page]:
    """source가 하나도 없는 작업 폴더의 화면."""
    server = serve(tmp_path)
    try:
        with opened(server, tmp_path) as tab:
            yield tab
    finally:
        server.shutdown()
        server.server_close()


def start(page: Page) -> None:
    """링크를 넣고 찾기를 누른다."""
    page.type("#link", CHZZK)
    page.click("#act button", "찾기")
    page.wait("!document.querySelector('#view').hidden")


def wait_count(page: Page, count: int) -> None:
    page.wait(f"document.querySelector('.tab small')?.textContent === '{count}'")


def found(tmp_path: Path) -> tuple[Runtime, str]:
    rt = Runtime(tmp_path / "ws")
    [source] = rt.list_sources()
    return rt, source.id


ROW = "[...document.querySelectorAll('.jl.cand')].find((e) => e.textContent.includes('장면 2'))"


def test_find_grow_stop_resume_done(empty: Page, fake: Fake, tmp_path: Path) -> None:
    page = empty
    page.wait(
        "document.querySelector('#new')?.hidden === false"
    )  # source가 없으면 넣는 화면이 첫 화면이다
    assert page.js("document.querySelector('#view').hidden && !document.querySelector('.big')")
    fake.plan("hang", pieces=2)
    page.type("#link", "https://www.youtube.com/watch?v=1")
    page.has("#badlink", "치지직과 숲의 다시보기 링크만 넣을 수 있어요")
    assert not page.js("document.querySelector('.big')")
    page.type("#link", CHZZK)
    page.has("#card", TITLE)
    page.has("#card", "앰비션 · 치지직 · ")
    page.has("#act", "13~28달러")  # 누르기 전에 드는 양이 보인다
    assert not fake.started()
    page.click("#act button", "찾기")
    page.has("#title", TITLE)
    page.has("#steps", "읽고 고르기 2/5")
    page.has("#sources .si", "읽기 2/5")
    wait_count(page, 2)
    page.click("#flowtab button")
    page.has("#flow", "아직 찾는 중이에요. 다 찾으면 흐름이 나와요.")
    page.click("#tabs .tab button", "raw")

    # 늘어나도 보던 것은 그대로다: 펴 둔 줄(같은 요소), 줄의 높이, 옆의 자리
    rt, sid = found(tmp_path)
    for i in range(40):
        rt.write_candidate(sid, cand(f"뒤 {i:02}", 9, 9))
    wait_count(page, 42)
    page.js(f"window.row = {ROW}; row.scrollIntoView({{ block: 'center' }}); true")
    page.click(".jl.cand .fold[aria-expanded=false]")  # 첫 candidate를 펴서 자리를 어긋나게 해 둔다
    page.js("row.scrollIntoView({ block: 'center' }); row.querySelector('.fold').click(); true")
    x, y = page.js("(({ x, y }) => [x + 200, y + 10])(row.getBoundingClientRect())")
    page.send("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y)
    page.wait("row.matches(':hover')")
    before = page.js("[row.getBoundingClientRect().y, document.querySelector('#at').textContent]")
    rt.write_candidate(sid, cand("맨 앞", 1, 1))
    rt.write_candidate(sid, cand("사이", 2, 2))
    wait_count(page, 44)
    after = page.js("[row.getBoundingClientRect().y, document.querySelector('#at').textContent]")
    assert abs(after[0] - before[0]) < 1 and after[1] == before[1]
    assert page.js("row.isConnected && row.querySelector('.fold').ariaExpanded === 'true'")

    # 창을 닫아도 계속 찾고, 다시 열면 그사이 찾은 것까지 보인다
    url = page.js("location.href")
    page.send("Page.navigate", url="about:blank")
    page.wait("location.href === 'about:blank'")
    rt.write_candidate(sid, cand("그사이", 3, 3))
    raw = rt.workspace.source_dir(sid) / "raw.json"
    end = time.monotonic() + TIMEOUT
    while "그사이" not in raw.read_text(encoding="utf-8"):
        assert time.monotonic() < end
        time.sleep(0.05)
    page.send("Page.navigate", url=url)
    page.has("#steps", "읽고 고르기 2/5")
    wait_count(page, 45)

    pids = fake.seen()["pids"]
    page.click("#findgo", "멈추기")
    page.has("#why", "멈췄어요")
    page.has("#sources .si", "멈춤")
    fake.gone(pids)
    fake.plan("done")
    page.click("#findgo", "이어서 찾기")
    page.wait("document.querySelector('#find').hidden")  # 다 되면 줄이 사라진다
    wait_count(page, 48)
    page.has("#json", "#1.48")  # 다시 열지 않아도 number가 붙는다
    page.click("#flowtab button")
    page.wait("document.querySelectorAll('.fl').length > 0")
    assert len(rt.list_candidates(sid)) == 48


def serve_on(rt: Runtime, port: int) -> Server:
    server = make_server(rt, port)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_offline_says_how_to_start_again(ws: tuple[Runtime, str], tmp_path: Path) -> None:
    server = serve_on(ws[0], 0)
    port = server.server_address[1]
    with opened(server, tmp_path) as page:
        wait_raw(page)
        page.click(
            ".jl.cand .fold[aria-expanded=false]"
        )  # 첫 candidate를 펴서 transcript 줄을 본다
        server.shutdown()
        server.server_close()
        page.click("#json .jl", '"transcript"')
        page.has("#json", "konuri web이 꺼져 있어요")
        page.has("#json", "konuri web을 실행하면")

        back = serve_on(ws[0], port)  # 다시 켜고 접었다 펴면 줄이 나온다
        try:
            page.click("#json .jl", '"transcript"')  # 접기
            page.click("#json .jl", '"transcript"')  # 펴기
            page.has("#json", "말 0")  # 줄이 나오고 오류 글은 사라진다
            assert "꺼져 있어요" not in page.text("#json")
        finally:
            back.shutdown()
            back.server_close()


FLOW = "[...document.querySelectorAll('.fl .to')].map((e) => e.innerText.split('\\n').pop())"
HERE = (
    "[...document.querySelectorAll('.fl.on .to')].map((e) => e.innerText.split('\\n').pop()).join()"
)
TRICK = "<img src=x onerror='window.ran = 1'><script>window.ran = 1</script>"


def test_flow_tab(ws: tuple[Runtime, str], page: Page) -> None:
    """차례로 보이고, 펴면 안의 것이 나오고, 누르면 그 시각이 재생된다. raw 탭의 JSON은 그대로다."""
    rt, sid = ws
    page.click("#flowtab button")
    page.has("#flow", "이 source에는 흐름이 없어요.")
    page.has("#flow", "가짜A")  # source memory는 흐름이 없어도 보인다

    # 한 줄은 2초다: 줄 n은 2(n-1)초에 시작한다
    rt.write_node(sid, SummaryNode("p1", "인사", LineRange(1, 2)))
    rt.write_node(sid, SummaryNode("p2", "벌칙", LineRange(3, 5)))
    rt.write_node(sid, SummaryNode("p3", TRICK, LineRange(6, 8)))
    rt.write_node(sid, SummaryNode("p4", "마무리", LineRange(9, 10)))
    rt.write_node(sid, SummaryNode("a", "앞", LineRange(1, 5), ["p1", "p2"]))
    rt.write_node(sid, SummaryNode("b", "뒤", LineRange(6, 10), ["p3", "p4"]))
    rt.write_memory(sid, MemoryPlace.SOURCE, replace(person("가짜A"), description=TRICK))
    rt.write_memory(sid, MemoryPlace.STREAMER, person("다른 자리"))
    rt.write_raw(sid)
    page.js("window.old = true")
    page.send("Page.reload")
    wait_raw(page)
    text = page.js("src.text")
    json_text = page.text("#json")
    page.click("#flowtab button")
    page.wait(f"{FLOW}.length === 4")
    assert page.js(FLOW) == ["앞", "인사", "벌칙", "뒤"]  # 맨 앞의 덩어리만 펴져 있다
    assert page.js("document.querySelector('#json').offsetParent === null")
    assert "가짜B" in page.text("#flow ul") and "다른 자리" not in page.text("#flow")

    page.js("how = { kind: 'embed', url: 'about:blank?t=' }; true")
    page.click(".fl.kid .to", "0:00:04")
    page.wait("frame()?.src.endsWith('t=4')")
    assert page.text("#at") == "0:00:04" and page.js(HERE) == "벌칙"
    assert page.text(".cu.on").startswith("0:00:04")  # 영상 아래의 대사도 같이 간다
    page.click('.fl .fold[aria-expanded="true"]')
    page.wait(f"{FLOW}.length === 2")
    assert page.js(HERE) == "앞"  # 접으면 그 덩어리가 지금이다
    page.click(".fl:has(.to span:last-child) + div + .fl .fold")
    page.wait(f"{FLOW}.length === 4")
    page.js("now = { t: 17, name: '' }; paintSpot()")  # 재생이 넘어갔다
    assert page.js(HERE) == "마무리"
    assert page.js(FLOW)[2] == TRICK and TRICK in page.text("#flow ul")
    assert page.js("window.ran === undefined && !document.querySelector('#flow :is(img, script)')")

    # raw가 다시 만들어져도 흐름이 그대로면 그 줄이 그대로다
    page.js("window.row = document.querySelector('.fl'); grow(src); true")
    page.wait("!src.growing")
    assert page.js("row.isConnected")
    for width in (1400, 390):
        narrow(page, width)
        assert page.js(NO_SIDEWAYS), width
    assert page.js(
        "document.querySelector('aside').getBoundingClientRect().bottom"
        " <= document.querySelector('#flow').getBoundingClientRect().top"
    )
    narrow(page, 1400)
    page.click("#commenttab button")
    page.wait("document.querySelector('#flow').hidden && !document.querySelector('#talk').hidden")
    page.click("#tabs .tab button", "raw")
    page.wait("!!document.querySelector('#json').offsetParent")
    assert page.text("#json") == json_text and page.js("src.text") == text


@pytest.mark.parametrize("missing", [True, False])
def test_without_claude_code(empty: Page, fake: Fake, missing: bool) -> None:
    claude = fake.folder / "claude"
    if missing:
        claude.rename(fake.folder / "없음")
    else:
        fake.plan(login=False)
    empty.js("window.old = true")
    empty.send("Page.reload")
    empty.wait("!window.old && document.querySelector('#new')?.hidden === false")
    empty.type("#link", CHZZK)
    empty.has("#act", "Claude Code가 필요해요" if missing else "claude auth login")
    empty.has("#card", TITLE)
    assert not empty.js("document.querySelector('.big')")  # 찾기가 없다
    if missing:
        (fake.folder / "없음").rename(claude)
    fake.plan()
    empty.click("#act button", "다시 확인")
    empty.has("#act .big", "찾기")
    assert not fake.started()  # 저절로 시작하지 않는다


def test_filters_while_it_grows(empty: Page, fake: Fake, tmp_path: Path) -> None:
    page = empty
    fake.plan("hang", pieces=2)
    start(page)
    wait_count(page, 2)
    rt, sid = found(tmp_path)
    count = 2

    def grows() -> None:
        nonlocal count
        count += 1
        rt.write_candidate(sid, cand(f"새 {count}", 1, 1))
        wait_count(page, count)

    # "찾기"를 누른 자리의 마우스가 candidate 줄 위에 남으면, 줄이 늘 때 보는 scene이 바뀐다.
    page.send("Input.dispatchMouseEvent", type="mouseMoved", x=1, y=1)
    looked = page.text("#name")  # 보고 있는 scene에 그사이 제목이 붙는다
    rt.title_candidates(sid, {looked: "가짜 제목"})
    grows()
    page.has("#name", "가짜 제목")

    rt.write_filter("씀", used("used"))
    open_saved(page, "씀")
    page.click("#pill")
    wrong = "SELECT nope FROM candidates"
    page.type_sql(wrong)
    page.wait("!document.querySelector('#error').hidden")
    grows()
    assert page.js("document.querySelector('#sql').value") == wrong
    assert page.js("document.querySelector('#write').disabled")
    assert rt.read_filter("씀") == used("used") + "\n"

    typed = "select name,   quote from candidates"
    page.type_sql(typed)
    page.wait("document.querySelector('#error').hidden")
    grows()
    page.wait(f"document.querySelector('.tab.on small')?.textContent === '{count}'")
    assert page.js("document.querySelector('#panel').matches(':popover-open')")
    assert page.js("document.querySelector('#sql').value") == typed
    assert rt.read_filter("씀") == typed + "\n"

    rt.write_filter("씀", "SELECT quote FROM candidates")  # agent가 고쳤다
    page.type_sql("SELECT name FROM candidates")
    page.has("#note", "다른 곳에서")
    grows()
    assert page.js("document.querySelector('#sql').value") == "SELECT name FROM candidates"
    assert rt.read_filter("씀") == "SELECT quote FROM candidates\n"
    assert rt.list_filters() == ["씀"]


def test_candidate_page_closes_and_reopens(ws: tuple[Runtime, str], page: Page) -> None:
    """title을 누르면 candidate의 화면이 열리고, 주소와 뒤로 가기가 통하고, 닫기와 다시 열기가 used에 남는다."""
    rt, sid = ws
    rt.write_node(sid, SummaryNode("p1", "가짜", LineRange(1, 10)))
    rt.group_candidates(sid, {"벌칙 받기": ["a 벌칙"]})
    rt.write_raw(sid)
    page.js("window.old = true")
    page.send("Page.reload")
    wait_raw(page)
    page.has("#json", "#1.4")

    def used_of(name: str) -> bool | None:
        return next(c.used for c in rt.list_candidates(sid) if c.name == name)

    def choose(state: str) -> None:
        page.click("#state")
        page.click(".mn:popover-open .mi", state)
        page.has("#state", state)

    page.click(".jl.cand .go", "#1.3")  # c 게임, 판정 없음
    page.has("#doc h1", "#1.3")
    assert page.js("location.hash") == "#1.3"
    page.has("#parts", "일 c 게임")
    page.has("#parts", "웃김")
    page.has("#parts", "대사 1줄")
    assert page.js("document.querySelector('#view').hidden")
    assert page.js("!!document.querySelector('#one #screen')")  # 영상이 옮겨 온다
    page.has("#state", "open")
    for state, value in (("used", True), ("dropped", False), ("open", None)):
        choose(state)
        assert used_of("c 게임") is value
        assert page.js("document.querySelector('#state .st').getAttribute('aria-label')") == state
    page.click("#parts summary", "JSON")
    page.has("#parts pre", '"used": null')

    page.click("#prev")
    page.has("#doc h1", "#1.2")
    page.has("#info", "벌칙 받기")
    page.js("history.back()")
    page.has("#doc h1", "#1.3")
    page.js("history.back()")
    page.wait("!document.querySelector('#view').hidden && location.hash === '#1'")
    assert page.js("!!document.querySelector('#view aside #screen')")
    page.js("history.forward()")
    page.has("#doc h1", "#1.3")

    page.js("window.old = true")  # 주소로 바로 열린다
    page.send("Page.reload")
    wait_raw(page)
    page.has("#doc h1", "#1.3")
    page.click("#tosource")
    page.wait("!document.querySelector('#view').hidden")
    page.click(".jl.cand .go", "#1.2")
    page.has("#doc h1", "#1.2")


def test_long_title_does_not_split_the_number(ws: tuple[Runtime, str], page: Page) -> None:
    """옆 칸의 이어지는 candidate는 제목이 길어도 number가 한 줄이다."""
    rt, sid = ws
    rt.title_candidates(sid, {"a 벌칙": "아주 긴 가짜 제목 " * 8})
    body = "## 무슨 일\n일\n## 왜 재미있나\n웃김\n## 근거\n채팅\n## 앞뒤\n[[a 벌칙]]"
    rt.write_candidate(sid, replace(cand("c 게임", 5, 5), body=body))
    rt.write_node(sid, SummaryNode("p1", "가짜", LineRange(1, 10)))
    rt.write_raw(sid)
    page.js("window.old = true")
    page.send("Page.reload")
    wait_raw(page)
    page.click(".jl.cand .go", "#1.3")
    page.has("#info", "아주 긴 가짜 제목")
    # b는 flex의 칸이라 높이는 옆 제목만큼 늘어난다. 글이 몇 줄인지는 글의 상자로 센다
    lines = "const r = document.createRange(); r.selectNodeContents(document.querySelector('#info .ref b')); r.getClientRects().length"
    assert page.js(lines) == 1


HOSTILE = """**굵게** `#2`는 그대로 [좋은 곳](https://example.com/a)

<img src=x onerror="window.pwned=1"><script>window.pwned=2</script>
[나쁜 곳](javascript:window.pwned=3) [데이터](data:text/html,x) ![그림](https://example.com/x.png)

- 하나
- 둘

> 인용
"""
NO_SIDEWAYS = """[document.documentElement, ...document.querySelectorAll('#doc, #talk, #flow, .cm, .md')]
  .every((e) => !e.offsetParent && e !== document.documentElement || e.scrollWidth <= e.clientWidth + 1)"""


def narrow(page: Page, width: int) -> None:
    page.send(
        "Emulation.setDeviceMetricsOverride",
        width=width,
        height=800,
        deviceScaleFactor=1,
        mobile=False,
    )


def hover(page: Page, selector: str) -> None:
    """comment의 고치기와 지우기는 마우스를 올려야 보인다."""
    x, y = page.js(
        f"""(() => {{ const e = document.querySelector({selector!r}); e.scrollIntoView({{ block: "center" }});
        const r = e.getBoundingClientRect(); return [r.x + 8, r.y + 8]; }})()"""
    )
    page.send("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y)


def test_comments_on_candidate_and_source(ws: tuple[Runtime, str], page: Page) -> None:
    """comment를 달고 고치고 지우고, 까닭과 함께 닫고 연다. 마크다운의 스크립트와 위험한 링크는 돌지 않는다."""
    rt, sid = ws

    def said() -> list[tuple[str | None, str | None, str | None]]:
        return [(e["on"], e["by"], e.get("md")) for e in rt.read_comments(sid)[2:]]

    rt.write_node(sid, SummaryNode("p1", "가짜", LineRange(1, 10)))  # 다 읽어야 number가 붙는다
    rt.write_raw(sid)
    page.js("window.old = true")
    page.send("Page.reload")
    wait_raw(page)
    page.click(".jl.cand .go", "#1.3")
    page.has("#doc h1", "#1.3")
    page.wait("!!document.querySelector('#onelog .acts .big')?.disabled")  # 빈 글은 못 남긴다
    page.type("#onelog textarea", HOSTILE + "긴글" * 300 + " " + "x" * 600)
    page.click("#onelog .big", "남기기")
    page.has("#onelog .md strong", "굵게")
    assert said()[0][:2] == ("c 게임", "editor")
    assert page.js("[...document.querySelectorAll('#onelog .md a')].map((a) => a.href)") == [
        "https://example.com/a",
        "https://example.com/x.png",
    ]
    assert page.js("!document.querySelector('#onelog .md :is(img, script)') && !window.pwned")
    page.has("#onelog .md", '<img src=x onerror="window.pwned=1">')  # 글자로 보인다
    page.has("#onelog .md code", "#2")
    page.has("#onelog .md ul", "둘")
    page.has("#onelog .md blockquote", "인용")
    page.has("#onelog .cm", "editor")
    for width in (1400, 390):
        narrow(page, width)
        assert page.js(NO_SIDEWAYS), width
    narrow(page, 1400)

    hover(page, "#onelog .cm")
    page.click("#onelog .cm .ad", "고치기")
    page.type('#onelog [aria-label="comment 고치기"]', "고친 글")
    page.click("#onelog .big", "저장")
    page.has("#onelog .cm", "고침")
    page.has("#onelog .md", "고친 글")

    page.type("#onelog .field", "너무 길어서 뺌")  # 까닭을 적고 닫으면 comment로 남는다
    page.click("#onelog .out", "dropped")
    page.has("#state", "dropped")
    page.has("#onelog .ev", "editor dropped로 닫았어요")
    assert said()[1:] == [("c 게임", "editor", "너무 길어서 뺌"), ("c 게임", "editor", None)]
    page.click("#onelog .out", "다시 열기")
    page.has("#state", "open")
    page.has("#onelog", "다시 열었어요")
    page.click("#state")  # 위의 상태로 닫아도 남는다
    page.click(".mn:popover-open .mi", "used")
    page.has("#onelog", "used로 닫았어요")

    page.js("window.confirm = () => true")
    hover(page, "#onelog .cm")
    page.click("#onelog .cm .ad", "지우기")
    page.wait("document.querySelectorAll('#onelog .cm').length === 1")

    page.type("#onelog .field", "적다 만 글")  # 다른 candidate의 칸에 섞이지 않는다
    page.click("#prev")
    page.has("#doc h1", "#1.2")
    assert page.js("document.querySelector('#onelog .field').value") == ""
    page.click("#next")
    assert page.js("document.querySelector('#onelog .field').value") == "적다 만 글"

    page.click("#tosource")
    page.click("#commenttab button")
    page.type("#talk .field", "방송 전체 " + "y" * 600)
    page.click("#talk .big", "남기기")
    page.has("#commenttab", "1")
    assert said()[-1][:2] == (None, "editor")
    assert page.js(
        "!document.querySelector('#talk .out') && document.querySelector('#json').offsetParent === null"
    )
    for width in (1400, 390):
        narrow(page, width)
        assert page.js(NO_SIDEWAYS), width
    narrow(page, 1400)
    page.click("#tabs .tab button", "raw")
    page.wait(
        "document.querySelector('#talk').hidden && !!document.querySelector('#json').offsetParent"
    )


def test_chat_answers_and_opens_a_filter(ws: tuple[Runtime, str], fake: Fake, page: Page) -> None:
    """물어보면 답이 흘러나오고, 거르라고 하면 filter 탭이 열리고, 답의 number를 누르면 candidate가 열린다."""
    rt, sid = ws
    rt.write_node(sid, SummaryNode("p1", "가짜", LineRange(1, 10)))
    page.js("window.old = true; location.reload()")
    wait_raw(page)
    page.click("#fab")
    page.has("#said .hint", "이렇게 말해 보세요")
    page.wait("document.activeElement.id === 'ask' && $('send').disabled")
    page.has("#model", "Sonnet 5.6 중간")

    page.click("#model")
    page.click(".mi", "노력")
    page.click(".mi", "높음")
    page.click("#model")
    page.click(".mi", "Haiku 5.5")
    page.has("#model", "Haiku 5.5 높음")

    sql = "SELECT * FROM candidates WHERE name LIKE '%노래%' ORDER BY start"
    fake.answer(
        {"show": [1, sql]}, {"say": ["하나예요: **#1.4**. ", "#1.99와 `#1.4`는 글자 그대로"]}
    )
    page.type("#ask", "노래만 보여 줘 #1.4")
    page.send("Input.dispatchKeyEvent", type="keyDown", key="Enter", windowsVirtualKeyCode=13)
    page.has("#said .mine", "노래만 보여 줘")
    page.has("#said .md", "글자 그대로")
    args = fake.seen()["args"]
    assert args[args.index("--model") + 1 : args.index("--model") + 4] == [
        *("claude-haiku-5-5", "--effort", "high")
    ]
    page.wait("at?.good?.kept === '1' && !at.edited && $('ask').value === ''")
    page.has(".tab.on", "name: 노래")
    assert [p.stem for p in (rt.workspace.root / "filters").glob("*.sql")] == ["name: 노래"]
    assert page.js("[...document.querySelectorAll('#said .md a')].map((a) => a.textContent)") == [
        "#1.4"
    ]
    page.click("#said .md a")
    page.has("#one h1", "b 노래")
    page.has("#said .md", "글자 그대로")  # 채팅은 그대로 열려 있다
    page.click("#said .shows .link")  # 눌러도 같은 탭이 다시 열린다
    page.wait("src.one === null && tabs.length === 1 && at === tabs[0]")

    # 새 대화를 열었다가 전의 대화로 돌아온다. 화면을 새로 열어도 하던 대화가 있다
    page.click("#newchat")
    page.wait("!document.querySelector('#said .mine')")
    page.click("#chatname")
    page.click("#pastlist .pick", "노래만 보여 줘")
    page.has("#said .mine", "노래만 보여 줘")
    page.js("window.old = true; location.reload()")
    wait_raw(page)
    page.click("#fab")
    page.has("#said .mine", "노래만 보여 줘")
    page.has("#model", "Haiku 5.5 높음")
    assert page.js("tabs.length") == 0  # 지난 답의 filter는 저절로 열지 않는다


def test_chat_stops_and_says_why(ws: tuple[Runtime, str], fake: Fake, page: Page) -> None:
    long = "가" * 600
    page.js("$('ask').scrollIntoView()")  # 숨은 채팅 쪽으로 화면이 밀리지 않는다
    assert page.js("document.scrollingElement.scrollLeft + document.body.scrollLeft") == 0
    page.click("#fab")
    fake.answer({"say": [f"{long}\n\n- {long}\n\n```\n{long}\n```"]}, end="hang")
    page.type("#ask", long)
    page.click("#send")
    page.has("#said .md", long)
    page.type("#ask", "다음에 물을 말")
    assert page.js("$('send').disabled")  # 답이 나오는 동안에는 못 보내고, 적을 수는 있다
    sideways = NO_SIDEWAYS.replace("'#doc,", "'#drawer, #msgs, #said, #doc,")
    for width in (1400, 390):
        narrow(page, width)
        page.wait(f"innerWidth === {width}")
        assert page.js(sideways), width
        assert page.js("$('drawer').getBoundingClientRect().right <= innerWidth")
    page.wait("$('mid').inert")  # 좁은 창에서는 뒤의 것을 못 누른다
    page.click("#stopchat")
    page.has("#said .why", "멈췄어요")
    fake.gone(fake.seen()["pids"])
    assert page.js("$('ask').value") == "다음에 물을 말"

    fake.plan(login=False)
    page.click("#send")
    page.has("#chatneed", "claude auth login")
    assert page.js("$('ask').value") == "다음에 물을 말"  # 거절되면 적은 것이 남는다
    fake.answer({"say": ["조금"]}, end="limit")
    page.click("#chatneed .link")
    page.wait("!$('chatneed').hasChildNodes()")
    page.click("#send")
    page.wait("document.querySelectorAll('#said .why').length === 2")
    assert page.js("$('ask').value") == ""
    page.has("#said > :last-child .why", "사용 한도가 다")
    page.send("Input.dispatchKeyEvent", type="keyDown", key="Escape", windowsVirtualKeyCode=27)
    page.wait("!document.body.classList.contains('chatting') && !$('mid').inert")


def test_chat_fills_the_open_filter(ws: tuple[Runtime, str], fake: Fake, page: Page) -> None:
    page.click("#plus")
    page.click("#pill")
    page.click("#askfilter")
    page.wait("document.body.classList.contains('chatting')")
    assert page.js("$('ask').value") == "이런 것만 보여 주는 filter: "
    assert not fake.started()  # 저절로 보내지 않는다
    fake.answer({"show": [1, "SELECT * FROM candidates WHERE start > 5"]}, {"say": ["됐어요"]})
    page.type("#ask", "이런 것만 보여 주는 filter: 뒤의 것")
    page.click("#send")
    page.wait("tabs.length === 1 && at.good?.kept === '2' && at.tree.where.items.length === 1")
    page.has(".tab.on", "start > 5")


def test_chat_closes_and_undoes(ws: tuple[Runtime, str], fake: Fake, page: Page) -> None:
    """말로 닫으면 보던 화면이 바로 바뀌고, 되돌리기를 누르면 돌아온다. 그 뒤에 고친 것은 덮지 않는다."""
    rt, sid = ws
    rt.write_node(sid, SummaryNode("p1", "가짜", LineRange(1, 10)))
    assert rt.number_candidates(sid, unsifted=True)
    rt.write_raw(sid)
    page.js("window.old = true; history.replaceState(null, '', '#1.3'); location.reload()")
    page.has("#one h1", "c 게임")
    page.click("#fab")
    page.has("#said .try", "#1.3 안 쓸래, 너무 길어서")
    page.click("#said .try")
    close = {"source": 1, "numbers": [3], "state": "dropped", "why": "너무 길어서"}
    fake.answer({"call": ["close_candidates", close]}, {"say": ["#1.3을 닫았어요."]})
    page.click("#send")
    page.has("#said .chg", "#1.3: dropped로 닫았어요")
    line = "getComputedStyle(document.querySelector('#said .chg > span')).textDecorationLine"
    assert page.js(line) == "none"  # 다 한 할 일의 취소선이 옮겨 붙지 않는다
    page.has("#state", "dropped")
    page.has("#onelog .cm", "너무 길어서")
    page.click("#said .chg .link", "되돌리기")
    page.has("#said .chg", "되돌렸어요")
    page.has("#state", "open")
    page.wait("!document.querySelector('#onelog .cm')")

    page.type("#ask", "다시 닫아 줘")
    page.click("#send")
    page.wait("document.querySelectorAll('#said .chg .link').length === 1")
    page.has("#state", "dropped")
    rt.mark_used(sid, used=["c 게임"], by="editor")
    page.click("#said .chg .link", "되돌리기")
    page.has("#said [role=alert]", "또 바뀌어서 되돌리지 않았어요")
    assert rt.read_comments(sid)[-1]["used"] is True


def test_chat_writes_on_the_open_page(ws: tuple[Runtime, str], fake: Fake, page: Page) -> None:
    """page를 연 채로 적어 달라고 하면 그 자리에 보인다. 치던 글은 먼저 저장되고, 되돌리기가 그 글을 덮지 않는다."""
    rt, sid = ws
    rt.write_node(sid, SummaryNode("p1", "가짜", LineRange(1, 10)))
    assert rt.number_candidates(sid, unsifted=True)
    rt.write_raw(sid)
    rt.add_page(None, "영상", "내가 쓴 글")
    page.js(
        "window.old = true; history.replaceState(null, '', '#/' + encodeURIComponent('영상'));"
        "location.reload()"
    )
    page.wait("!window.old && typeof doc !== 'undefined' && doc?.text === '내가 쓴 글'")
    page.click("#fab")
    page.has("#said .hint", "이렇게 말해 보세요")
    fake.answer(
        {"call": ["add_to_page", {"page": "영상", "md": "- #1.3"}]},
        {"call": ["add_page", {"name": "새 것", "md": "- #1.4"}]},
        {"say": ["적었어요."]},
    )
    page.type("#ask", "게임 장면 여기 넣어 줘")
    page.click("#send")
    page.wait("doc.text === '내가 쓴 글\\n\\n- #1.3' && !$('running').checkVisibility()")
    page.has("#lines", "c 게임")
    page.wait("document.querySelectorAll('#said .chg').length === 2")
    page.has("#pages", "새 것")

    page.click("#lines .bl", "내가 쓴 글")
    page.type("#lines textarea", "내가 더 쓴 글")
    page.click("#said .chg .link", "되돌리기")
    page.has("#said [role=alert]", "page가 또 바뀌어서 되돌리지 않았어요")
    assert rt.read_page("영상")[0] == "내가 더 쓴 글\n\n- #1.3"

    page.click("#said .chg .link", "열기")  # page마다 대화가 따로다
    page.wait("doc?.page === '새 것' && !document.querySelector('#said .mine')")
    page.js("history.back()")
    page.has("#said .mine", "게임 장면 여기 넣어 줘")


def test_past_chats_are_found_and_tidied(ws: tuple[Runtime, str], fake: Fake, page: Page) -> None:
    """지난 대화를 채팅 안에서 찾고, 옮겨 가며 열고, 고정하고 폴더에 넣고 지웠다 되돌린다."""
    rt, _ = ws
    rt.add_page(None, "영상")
    page.js(
        "window.old = true; history.replaceState(null, '', '#/' + encodeURIComponent('영상'));"
        "location.reload()"
    )
    page.wait("!window.old && typeof doc !== 'undefined' && doc?.text === ''")

    def say(text: str) -> None:
        fake.answer({"say": ["답"]})
        page.type("#ask", text)
        page.click("#send")
        page.wait("!$('running').checkVisibility() && document.querySelector('#said .md') !== null")

    page.click("#fab")
    say("page에서 한 말")
    page.js("location.hash = '#1'")
    page.wait("doc === null && src?.number === 1")
    say("source에서 한 말")

    rows = "[...document.querySelectorAll('#pastlist .psec, #pastlist .pick > span')].map(e => e.textContent)"
    page.click("#chatname")
    page.wait(
        f"{rows}.join('|') === '폴더|여기서 한 대화|source에서 한 말|다른 곳에서 한 대화|page에서 한 말'"
    )
    assert page.js("!$('ask').checkVisibility()")
    page.type("#pastfind", "영상")  # page 이름으로도 찾는다
    page.wait(f"{rows}.includes('page에서 한 말') && !{rows}.includes('source에서 한 말')")
    page.type("#pastfind", "")
    page.wait(f"{rows}.includes('source에서 한 말')")

    def menu(name: str, choice: str) -> None:
        page.click(f"""#pastlist .prow > .ic[aria-label="'{name}' 메뉴"]""")
        page.click(".mn:popover-open .mi", choice)

    menu("page에서 한 말", "고정하기")
    page.wait(f"{rows}.slice(0, 2).join('|') === '고정|page에서 한 말'")
    menu("page에서 한 말", "고정 풀기")
    page.wait(f"{rows}[0] === '폴더'")

    menu("source에서 한 말", "이름 바꾸기")
    page.wait("document.activeElement?.className === 'pin'")
    page.type("#pastlist .pin", "순서 짜기")
    page.send(
        "Input.dispatchKeyEvent",
        type="keyDown",
        key="Enter",
        code="Enter",
        windowsVirtualKeyCode=13,
        text="\\r",
    )
    page.wait(f"{rows}.includes('순서 짜기')")

    menu("순서 짜기", "폴더로 옮기기")
    page.click(".mn:popover-open .mi", "새 폴더")
    page.wait("document.activeElement?.className === 'pin'")
    page.type("#pastlist .pin", "모음")
    page.click("#pastlist .psec", "폴더")  # 밖을 누르면 저장된다
    page.wait(f"{rows}.join('|') === '폴더|모음|순서 짜기|다른 곳에서 한 대화|page에서 한 말'")

    # 폴더 안의 줄이 다른 칸의 class를 물려받아 눌리지 않는다
    assert page.js(
        "[...document.querySelectorAll('#pastlist .prow')].every(e => e.scrollHeight <= e.clientHeight)"
    )
    menu("순서 짜기", "지우기")
    page.wait(f"!{rows}.includes('순서 짜기')")
    page.click("#toast .link", "되돌리기")
    page.wait(f"{rows}.includes('순서 짜기')")
    page.click("""#pastlist .prow > .ic[aria-label="'모음' 폴더 메뉴"]""")
    page.click(".mn:popover-open .mi", "지우기")
    page.wait(
        f"{rows}.join('|') === '폴더|여기서 한 대화|순서 짜기|다른 곳에서 한 대화|page에서 한 말'"
    )

    page.click("#pastlist .pick", "page에서 한 말")  # 그곳으로 옮겨 가며 열린다
    page.wait("doc?.page === '영상' && !$('past').checkVisibility()")
    page.has("#said .mine", "page에서 한 말")
    page.click("#chatname")
    page.click("#pastlist .pick", "순서 짜기")
    page.wait("doc === null && src?.number === 1")
    page.has("#said .mine", "source에서 한 말")
