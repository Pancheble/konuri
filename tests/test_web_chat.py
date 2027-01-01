"""웹의 채팅(docs/web-chat.md): 가짜 claude를 띄워 묻기, 흘러나오는 답, 잇기, 멈추기, 같이 꺼지기, 한도, 안전을 본다.

도구는 진짜 MCP 서버를 테스트 안에서 부른다. 내용은 모두 가짜다.
"""

import asyncio
import itertools
import json
import os
import signal
import subprocess
import sys
import threading
from collections.abc import Iterator
from datetime import datetime, tzinfo
from pathlib import Path
from typing import Any

import pytest
from mcp.client import Client
from test_filter import make
from test_web import call, read
from test_web_find import Fake, post, until

from konuri.contract import LineRange, SummaryNode
from konuri.mcp.chat import GUIDE, LONGEST, build_chat_server
from konuri.runtime import Runtime
from konuri.runtime.changes import Changes
from konuri.web import chat as chat_module
from konuri.web.server import Server, make_server

SQL = "SELECT * FROM candidates WHERE name LIKE '%노래%'"
SONNET = {"model": "claude-sonnet-5-6", "effort": "medium"}


@pytest.fixture
def fake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Fake:
    fake = Fake(tmp_path / "bin")
    monkeypatch.setenv("PATH", f"{fake.folder}:/usr/bin:/bin")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "가짜 키")
    return fake


@pytest.fixture
def ws(tmp_path: Path, sample: Path) -> tuple[Runtime, str]:
    rt, sid = make(tmp_path, sample)
    rt.title_source(sid, "가짜 방송")
    rt.write_node(sid, SummaryNode("p1", "가짜 줄거리", LineRange(1, 10)))
    assert rt.number_candidates(sid, unsifted=True)
    rt.write_raw(sid)
    return rt, sid


def serve(rt: Runtime) -> tuple[Server, int]:
    server = make_server(rt, 0)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    return server, server.server_address[1]


def shut(server: Server) -> None:
    server.shutdown()
    server.server_close()


@pytest.fixture
def port(ws: tuple[Runtime, str], fake: Fake) -> Iterator[int]:
    server, port = serve(ws[0])
    yield port
    shut(server)


def ask(port: int, sid: str, text: str, chat: str | None = None, **more: Any) -> dict[str, Any]:
    body = {"id": chat, "source": sid, "text": text, **SONNET, **more}
    status, got = post(port, "/api/chat/send", **body)
    assert status == 200, got
    return got


def ended(port: int, chat: str) -> dict[str, Any]:
    v = ""

    def get() -> dict[str, Any] | None:
        nonlocal v
        status, got = call(port, "GET", f"/api/chat?id={chat}&v={v}")
        assert status == 200, got
        v = got["v"]
        return got if got["messages"][-1]["state"] != "running" else None

    return until(get, "답이 끝난다")


def test_answer_with_a_filter_and_command(
    port: int, fake: Fake, ws: tuple[Runtime, str], tmp_path: Path
) -> None:
    rt, sid = ws
    fake.answer(
        {"say": ["찾아", "볼게요"]},
        {"show": [1, "SELECT nope"], "bad": True},
        {"show": [1, SQL]},
        {"say": ["1개예요: ", "#1.3"]},
    )
    text = "노래만 $(touch x) --model opus @/etc/hosts"
    got = ask(port, sid, text, candidate=3, filter="SELECT * FROM candidates")
    assert got["name"] == text and got["messages"][-1]["state"] == "running"
    done = ended(port, got["id"])
    mine, answer = done["messages"]
    assert (mine["by"], mine["text"]) == ("editor", text)
    assert (answer["state"], answer["text"]) == ("done", "찾아볼게요\n\n1개예요: #1.3")
    assert answer["filters"] == [{"source": 1, "sql": SQL}]  # 틀린 것은 열지 않는다
    assert not list((rt.workspace.root / "filters").glob("*"))  # 저장은 화면이 한다

    seen = fake.seen()
    # 화면이 보낸 글은 표준 입력에만 있다. @는 파일을 끌어오지 않게 바뀐다
    assert "touch" not in json.dumps(seen["args"]) and "opus" not in json.dumps(seen["args"])
    assert "노래만 $(touch x) --model opus ＠/etc/hosts" in seen["prompt"]
    assert "@" not in seen["prompt"]
    for here in ("source #1 (가짜 방송)", "candidate #1.3", "filter: SELECT * FROM candidates"):
        assert here in seen["prompt"]
    args = seen["args"]
    config = json.loads(args.pop(args.index("--mcp-config") + 1))
    assert args == [
        *("-p", "--model", "claude-sonnet-5-6", "--effort", "medium"),
        *("--output-format", "stream-json", "--verbose", "--include-partial-messages"),
        *("--setting-sources", "", "--tools", "", "--permission-mode", "dontAsk"),
        *("--strict-mcp-config", "--mcp-config", "--allowedTools", "mcp__konuri"),
        *("--disable-slash-commands", "--system-prompt", GUIDE, "--no-session-persistence"),
    ]
    root = str(rt.workspace.root.resolve())
    assert config == {
        "mcpServers": {
            "konuri": {
                "command": sys.executable,
                "args": [
                    *("-P", "-c", "from konuri.mcp.chat import main; main()"),
                    *("--workspace", root, "--chat", got["id"], "--turn", "1"),
                ],
            }
        }
    }
    assert "ANTHROPIC_API_KEY" not in seen["env"]
    assert seen["env"]["CLAUDE_CODE_SKIP_PROMPT_HISTORY"] == "1"
    fake.gone(seen["pids"])


def test_text_flows_and_stops(port: int, fake: Fake, ws: tuple[Runtime, str]) -> None:
    fake.answer({"say": ["하나 ", "둘 ", "셋"], "cut": True}, end="hang", slow=0.2)
    chat = ask(port, ws[1], "길게 말해 줘")
    seen: list[str] = []
    v = ""

    def flows() -> bool:
        nonlocal v
        _, got = call(port, "GET", f"/api/chat?id={chat['id']}&v={v}")
        v = got["v"]
        seen.append(got["messages"][-1]["text"])
        return seen[-1] == "하나 둘 셋"

    until(flows, "글이 흘러나온다")
    assert "하나 " in seen  # 다 나오기 전에도 보였다
    status, got = post(
        port, "/api/chat/send", id=chat["id"], source=ws[1], text="또", **SONNET
    )  # 한 대화에서 답은 한 번에 하나
    assert (status, got["code"]) == (409, "busy")
    other = ask(port, ws[1], "다른 대화")  # 다른 대화는 같이 된다
    assert other["id"] != chat["id"]

    pids = fake.seen()["pids"]
    for one in (chat, other):
        status, got = post(port, "/api/chat/stop", id=one["id"])
        assert status == 200
        assert (got["messages"][-1]["state"], got["messages"][-1]["reason"]) == ("stopped", "user")
    assert got["messages"][-1]["text"] in ("", "하나 ", "하나 둘 ", "하나 둘 셋")
    fake.gone(pids)
    assert post(port, "/api/chat/stop", id=chat["id"])[1]["code"] == "not_running"


def test_goes_on_after_restart(fake: Fake, ws: tuple[Runtime, str]) -> None:
    rt, sid = ws
    server, port = serve(rt)
    fake.answer({"show": [1, SQL]}, {"say": ["노래는 하나예요"]})
    first = ended(port, ask(port, sid, "노래만 보여 줘")["id"])
    fake.answer({"say": ["도는 중"]}, end="hang")
    other = ask(port, sid, "다른 대화", model="claude-opus-5-6", effort="high")
    pids = fake.seen()["pids"]
    shut(server)  # konuri web을 끄면 나오던 답도 꺼진다
    fake.gone(pids)

    server, port = serve(rt)
    status, got = call(port, "GET", "/api/chats")
    assert status == 200 and [c["id"] for c in got["chats"]] == [other["id"], first["id"]]
    assert got["first"] == SONNET and not any(c["running"] for c in got["chats"])
    _, kept = call(port, "GET", f"/api/chat?id={other['id']}")
    assert (kept["model"], kept["effort"]) == ("claude-opus-5-6", "high")  # 대화마다 기억한다
    assert kept["messages"][-1]["reason"] == "closed"

    fake.answer({"say": ["비교했어요"]})
    done = ended(port, ask(port, sid, "아까 그거랑 비교해 줘", first["id"])["id"])
    assert [m["text"] for m in done["messages"]] == [
        *("노래만 보여 줘", "노래는 하나예요", "아까 그거랑 비교해 줘", "비교했어요")
    ]
    prompt = fake.seen()["prompt"]
    past, now = prompt.split("<editor의 말>")
    assert "editor: 노래만 보여 줘" in past and "너: 노래는 하나예요" in past and SQL in past
    assert now.startswith("\n아까 그거랑 비교해 줘\n") and "다른 대화" not in prompt
    shut(server)


def test_same_second_keeps_the_order(
    port: int, fake: Fake, ws: tuple[Runtime, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """같은 초에 한 대화들도 최근 것이 먼저다."""
    ticks = itertools.count()

    class Clock(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> datetime:
            return datetime(2026, 1, 1, microsecond=next(ticks), tzinfo=tz)

    monkeypatch.setattr(chat_module, "datetime", Clock)
    fake.answer({"say": ["답"]})
    ids = [ended(port, ask(port, ws[1], f"말 {n}")["id"])["id"] for n in range(6)]
    chats = call(port, "GET", "/api/chats")[1]["chats"]
    assert {c["at"][:19] for c in chats} == {"2026-01-01T00:00:00"}
    assert [c["id"] for c in chats] == ids[::-1]


def test_long_past_is_cut_from_the_front(
    port: int, fake: Fake, ws: tuple[Runtime, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(chat_module, "PAST", 60)
    fake.answer({"say": ["답" * 20]})
    chat = ended(port, ask(port, ws[1], "맨 처음 말" * 5)["id"])["id"]
    ended(port, ask(port, ws[1], "둘째 말", chat)["id"])
    fake.answer({"say": ["끝"]})
    ended(port, ask(port, ws[1], "셋째 말", chat)["id"])
    prompt = fake.seen()["prompt"]
    assert "맨 처음 말" not in prompt and "editor: 둘째 말" in prompt and "길어서 뺐다" in prompt


def test_dies_with_a_killed_server(fake: Fake, ws: tuple[Runtime, str], tmp_path: Path) -> None:
    """konuri web이 강제로 죽어도 띄운 것이 남지 않고, 다시 켜면 멈춘 것으로 보인다."""
    rt, sid = ws
    fake.answer({"say": ["도는 중"]}, end="hang")
    code = (
        "import sys; from pathlib import Path; from konuri.runtime import Runtime;"
        "from konuri.web.server import make_server; s = make_server(Runtime(Path(sys.argv[1])), 0);"
        "print(s.server_address[1], flush=True); s.serve_forever()"
    )
    web = subprocess.Popen(
        [sys.executable, "-c", code, str(rt.workspace.root)], stdout=subprocess.PIPE, text=True
    )
    assert web.stdout
    chat = ask(int(web.stdout.readline()), sid, "길게")
    pids = fake.seen()["pids"]
    os.kill(web.pid, signal.SIGKILL)
    web.wait()
    web.stdout.close()
    fake.gone(pids)
    server, port = serve(rt)
    _, got = call(port, "GET", f"/api/chat?id={chat['id']}")
    assert (got["messages"][-1]["state"], got["messages"][-1]["reason"]) == ("stopped", "closed")
    shut(server)


@pytest.mark.parametrize(
    ("end", "want"),
    [
        ("limit", {"reason": "limit", "resets_at": 1798102800}),
        ("fail", {"reason": "failed", "error": "가짜 실패"}),
        ("die", {"reason": "failed", "error": "Claude Code가 도중에 꺼졌어요(끝값 3)."}),
    ],
)
def test_why_it_stopped(
    port: int, fake: Fake, ws: tuple[Runtime, str], end: str, want: dict[str, Any]
) -> None:
    fake.answer({"say": ["조금"]}, end=end)
    last = ended(port, ask(port, ws[1], "물음")["id"])["messages"][-1]
    assert (
        last.items() >= {"state": "stopped", "text": "조금", **want}.items()
    )  # 오류의 글은 답이 아니다


def test_not_ready_keeps_nothing(port: int, fake: Fake, ws: tuple[Runtime, str]) -> None:
    body = {"source": ws[1], "text": "물음", **SONNET}
    fake.plan(login=False)
    assert post(port, "/api/chat/send", **body)[1]["code"] == "logged_out"
    (fake.folder / "claude").unlink()
    assert post(port, "/api/chat/send", **body)[1]["code"] == "missing"
    assert call(port, "GET", "/api/chats")[1]["chats"] == []


@pytest.mark.parametrize(
    "wrong",
    [
        *({"text": ""}, {"text": " \n"}, {"text": None}, {"text": ["가"]}, {"text": "가" * 20_001}),
        *({"text": "\ud800"}, {"model": "opus"}, {"model": "--help"}, {"model": None}),
        *({"effort": "아주"}, {"effort": ["medium"]}, {"source": "없음"}, {"source": "../x"}),
        *({"id": "a" * 32}, {"id": "../../x"}, {"candidate": "3"}, {"filter": ["x"]}),
        *({"page": "없음"}, {"page": "../x"}, {"page": ["x"]}),
    ],
)
def test_refuses_odd_values(
    port: int, fake: Fake, ws: tuple[Runtime, str], wrong: dict[str, Any]
) -> None:
    body = {"source": ws[1], "text": "물음", **SONNET, **wrong}
    assert post(port, "/api/chat/send", **body)[0] == 400
    assert not fake.started() and not list((ws[0].workspace.root / "chats").glob("*.json"))


def test_only_this_page(port: int, fake: Fake, ws: tuple[Runtime, str]) -> None:
    body = {"id": "a" * 32, "source": ws[1], "text": "물음", **SONNET}
    for name in ("send", "stop", "undo", "edit", "delete", "restore", "folders"):
        assert read(port, f"/api/chat/{name}", body, {"Origin": "https://evil.example"})[0] == 403
        assert read(port, f"/api/chat/{name}", body, {"Content-Type": "text/plain"})[0] == 415
        assert call(port, "GET", f"/api/chat/{name}")[0] == 404
    for path in ("/api/chats", f"/api/chat?id={'a' * 32}"):
        assert call(port, "GET", path, headers={"Host": "evil.example"})[0] == 403
    assert call(port, "GET", "/api/chat?id=../../x")[0] == 400
    assert not fake.started()


def test_tidies_past_chats(port: int, fake: Fake, ws: tuple[Runtime, str]) -> None:
    rt, sid = ws
    rt.add_page(None, "영상")
    fake.answer({"say": ["답"]})
    first = ended(port, ask(port, sid, "처음 말")["id"])["id"]
    body = {"page": "영상", "text": "page에서 한 말", **SONNET}
    on_page = ended(port, post(port, "/api/chat/send", **body)[1]["id"])["id"]

    def listed() -> dict[str, Any]:
        return call(port, "GET", "/api/chats")[1]

    def one(chat: str) -> dict[str, Any]:
        return next(c for c in listed()["chats"] if c["id"] == chat)

    assert [c["id"] for c in listed()["chats"]] == [on_page, first]  # 보낸 것만 있다
    assert one(on_page)["page"] == "영상" and one(first)["source"] == sid
    folders = post(port, "/api/chat/folders", folders=[{"name": " 순서 "}, {"name": "둘"}])[1]
    a, b = folders["folders"]
    assert a["name"] == "순서"
    assert (
        post(port, "/api/chat/edit", id=first, name="새  이름", pinned=True, folder=a["id"])[0]
        == 200
    )
    got = one(first)
    assert (got["name"], got["pinned"], got["folder"]) == ("새 이름", True, a["id"])
    for wrong in ({"name": " "}, {"pinned": "yes"}, {"folder": "x"}):
        assert post(port, "/api/chat/edit", id=first, **wrong)[0] == 400
    assert post(port, "/api/chat/folders", folders=[b, a])[1]["folders"] == [b, a]  # 차례
    assert post(port, "/api/chat/folders", folders=[b])[0] == 200
    assert [c["id"] for c in listed()["chats"]] == [on_page, first]  # 폴더를 지워도 남는다

    changes = rt.workspace.changes_path(first)
    changes.write_text("")
    assert post(port, "/api/chat/delete", id=first)[0] == 200
    assert [c["id"] for c in listed()["chats"]] == [on_page] and not changes.exists()
    assert call(port, "GET", f"/api/chat?id={first}")[0] == 400
    assert post(port, "/api/chat/restore", id=first)[0] == 200
    assert one(first)["name"] == "새 이름" and changes.exists()
    for wrong in (first, "a" * 32, "../x"):
        assert post(port, "/api/chat/restore", id=wrong)[0] == 400


def test_renaming_a_running_chat_stays(port: int, fake: Fake, ws: tuple[Runtime, str]) -> None:
    fake.answer({"say": ["가", "나"]}, slow=0.5)
    chat = ask(port, ws[1], "물음")["id"]
    assert post(port, "/api/chat/delete", id=chat)[1]["code"] == "busy"
    assert post(port, "/api/chat/edit", id=chat, name="바꾼 이름")[0] == 200
    assert ended(port, chat)["name"] == "바꾼 이름"


def test_chat_tools_that_read_do_not_write(ws: tuple[Runtime, str]) -> None:
    rt, sid = ws
    rt.add_comment(sid, "a 벌칙", "가짜 comment", by="editor")
    folder = rt.workspace.root

    def files() -> dict[str, bytes]:
        return {str(p): p.read_bytes() for p in folder.rglob("*") if p.is_file()}

    before = files()

    async def go() -> None:
        async with Client(build_chat_server(rt, Changes(rt, "a" * 32))) as client:

            async def use(name: str, **args: Any) -> str:
                got: Any = await client.call_tool(name, args)
                text = got.content[0].text
                return f"오류: {text}" if got.is_error else text

            tools = {t.name for t in (await client.list_tools()).tools}
            assert tools == {
                *("list_sources", "list_candidates", "read_candidate"),
                *("query", "read_flow", "show_filter"),
                *("close_candidates", "raise_highlights", "edit_title", "edit_text"),
                *("add_comment", "list_pages", "read_page", "add_page", "add_to_page"),
                "edit_page",
            }
            assert json.loads(await use("list_sources"))["title"] == "가짜 방송"
            rows = [json.loads(r) for r in (await use("list_candidates", source=1)).split("\n")]
            assert [r["name"] for r in rows] == ["d 인사", "a 벌칙", "c 게임", "b 노래"]
            one = await use("read_candidate", source=1, number=rows[1]["number"])
            for part in ("a 벌칙", "왜 재미있나", "가짜 comment", "말 1", '"name": "가짜A"'):
                assert part in one
            assert "2" in await use("query", source=1, sql="SELECT count(*) AS n FROM chat")
            said = await use("show_filter", source=1, sql=SQL)
            assert "4개 가운데 1개" in said and f"#1.{rows[3]['number']}" in said
            assert "가짜 줄거리" in await use("read_flow", source=1)
            assert await use("list_pages") == "page가 없어요"
            for name, args in (
                ("list_candidates", {"source": 9}),
                ("read_candidate", {"source": 1, "number": 99}),
                ("query", {"source": 1, "sql": "DELETE FROM candidates"}),
                ("show_filter", {"source": 1, "sql": "SELECT nope FROM candidates"}),
                ("show_filter", {"source": 1, "sql": "SELECT text FROM chat"}),
                ("read_flow", {"source": 1, "node": "../x"}),
            ):
                assert (await use(name, **args)).startswith("오류"), name
            # 길면 자른다. 5만 자를 넘으면 Claude Code가 ~/.claude에 파일로 남긴다
            long = "WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM r WHERE n < 9000)"
            cut = await use("query", source=1, sql=f"{long} SELECT n, '가나다라' AS t FROM r")
            assert LONGEST < len(cut) < LONGEST + 100 and "잘랐어요" in cut

    asyncio.run(go())
    assert files() == before
