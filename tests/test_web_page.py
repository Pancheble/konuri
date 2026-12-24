"""konuri web의 화면: 컴퓨터에 깔린 Chrome을 창 없이 띄워 사람처럼 누르고 치고, 작업 폴더의 파일로 확인한다.

자료가 틀어질 수 있는 동작(저장, 결과 파일로 쓰기, 저장한 filter 열기)만 본다. 모양은 보지 않는다.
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
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from test_filter import make

from konuri.runtime import Runtime
from konuri.web.conditions import to_sql
from konuri.web.server import make_server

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
        while not (value := self.js(expression)):
            assert time.monotonic() < end, f"기다렸지만 안 된다: {expression}"
            time.sleep(0.02)
        return value

    def click(self, selector: str, text: str | None = None) -> None:
        """보이고 누를 수 있게 되면 그 가운데를 마우스로 누른다. text는 요소의 글(앞부분)."""
        at = self.wait(
            f"""(() => {{
              const e = [...document.querySelectorAll({json.dumps(selector)})]
                .find((e) => e.textContent.startsWith({json.dumps(text or "")}));
              if (!e || e.disabled) return null;
              e.scrollIntoView({{ block: "nearest" }});
              const r = e.getBoundingClientRect(), x = r.x + r.width / 2, y = r.y + r.height / 2;
              return r.width && e.contains(document.elementFromPoint(x, y)) ? [x, y] : null;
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

    def type_sql(self, sql: str) -> None:
        """SQL 칸의 글을 모두 고르고 새로 친다."""
        self.click("#sql")
        self.send("Input.dispatchKeyEvent", type="keyDown", commands=["selectAll"])
        self.send("Input.insertText", text=sql)


@pytest.fixture
def ws(tmp_path: Path, sample: Path) -> tuple[Runtime, str]:
    rt, sid = make(tmp_path, sample)
    rt.write_raw(sid)
    return rt, sid


@pytest.fixture
def page(ws: tuple[Runtime, str], tmp_path: Path) -> Iterator[Page]:
    chrome = next(filter(None, map(shutil.which, (*NAMES, MAC))), None)
    if chrome is None:
        why = "Chrome이 없어 화면 테스트를 돌릴 수 없어요"
        if os.environ.get("CI"):
            pytest.fail(why)  # CI에서 조용히 건너뛰면 아무것도 지키지 못한다
        pytest.skip(why)
    server = make_server(ws[0], 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        tab = Page(chrome, tmp_path / "chrome")
        try:
            tab.send("Page.navigate", url=f"http://127.0.0.1:{server.server_address[1]}/")
            tab.wait("!!document.querySelector('#json .jl')")  # raw가 보인다
            yield tab
        finally:
            tab.close()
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
    page.click("#write")
    page.wait("document.querySelector('#write').textContent === '저장했어요'")


def result(ws: tuple[Runtime, str], name: str) -> Any:
    path = ws[0].workspace.filtered_path(ws[1], name)
    return json.loads(path.read_text(encoding="utf-8"))


def used(value: bool) -> str:
    cond = {"column": "used", "op": "=", "value": value}
    return to_sql({"where": {"op": "and", "items": [cond]}, "order": [], "columns": None})


def test_typed_sql_is_saved_as_typed(ws: tuple[Runtime, str], page: Page) -> None:
    rt, _ = ws
    typed = "select name,   quote from candidates where used = 1"
    page.click("#plus")  # 저장해 둔 것이 없으니 바로 새 filter와 조건 칸이 뜬다
    wait_filter(page)
    page.type_sql(typed)
    write_result(page)  # 반영을 기다리지 않고 바로 누른다
    [name] = rt.list_filters()
    assert rt.read_filter(name) == typed + "\n"
    got = result(ws, name)
    assert got["filter"]["sql"] == typed + "\n"
    assert [c["name"] for c in got["candidates"]] == ["a 벌칙"]


def test_changed_condition_is_saved(ws: tuple[Runtime, str], page: Page) -> None:
    rt, _ = ws
    rt.write_filter("씀", used(True))
    open_saved(page, "씀")
    page.click("#pill")
    page.click('#panel [data-id="0v"]')
    page.click(".mn:popover-open .mi", "false")
    write_result(page)  # 반영을 기다리지 않고 바로 누른다
    assert rt.read_filter("씀") == used(False) + "\n"
    assert rt.list_filters() == ["씀"]
    got = result(ws, "씀")
    assert got["filter"]["sql"] == used(False) + "\n"
    assert [c["name"] for c in got["candidates"]] == ["b 노래"]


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
    rt.write_filter("씀", used(True))
    open_saved(page, "씀")
    page.click("#pill")
    page.type_sql("SELECT nope FROM candidates")
    page.wait("!document.querySelector('#error').hidden")
    assert page.js("document.querySelector('#write').disabled")
    assert rt.read_filter("씀") == used(True) + "\n"
    assert not rt.workspace.filtered_path(sid, "씀").exists()


def test_does_not_overwrite_a_change_made_elsewhere(ws: tuple[Runtime, str], page: Page) -> None:
    rt, sid = ws
    rt.write_filter("씀", used(True))
    open_saved(page, "씀")
    rt.write_filter("씀", "SELECT quote FROM candidates")  # agent가 고쳤다
    page.click("#pill")
    page.type_sql("SELECT name FROM candidates")
    page.wait("document.querySelector('#note').textContent.includes('다른 곳에서')")
    assert page.js("document.querySelector('#write').disabled")
    assert rt.read_filter("씀") == "SELECT quote FROM candidates\n"
    assert rt.list_filters() == ["씀"]
    assert not rt.workspace.filtered_path(sid, "씀").exists()
