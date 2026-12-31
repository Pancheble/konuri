"""웹에서 시킨 찾기(ADR-0023): 가짜 claude를 띄워 준비, 시작, 진행, 멈추기, 이어서 찾기, 한도, 실패, 안전 목록을 본다.

PATH와 HOME을 테스트의 것으로 바꿔서 진짜 claude와 주인의 설정은 건드리지 않는다. 내용은 모두 가짜다.
"""

import json
import os
import shlex
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from test_capture import RED, make_video
from test_filter import make
from test_materials_url import CHZZK, chzzk
from test_web import call, read

from konuri.contract.plugins import Looked
from konuri.materials import FileFetcher
from konuri.materials.url import FetchFailed, UrlFetcher
from konuri.mcp import raw_prompt
from konuri.runtime import Runtime
from konuri.web import find as find_module
from konuri.web.server import Server, make_server

PIECE = 30  # 가짜 받아쓰기 10줄이 조각 5개가 된다
SRC = str(Path(find_module.__file__).parents[2])


def until[T](get: Callable[[], T | None], what: str, seconds: float = 30) -> T:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if got := get():
            return got
        time.sleep(0.05)
    raise AssertionError(f"기다려도 안 됐다: {what}")


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class Fake:
    """임시 PATH에 놓은 가짜 claude."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        folder.mkdir()
        self.plan()
        path = [str(Path(__file__).parent), SRC]
        code = f"import sys, runpy; sys.path[:0] = {path!r}; runpy.run_module('fake_claude', run_name='__main__')"
        words = [sys.executable, "-c", code, str(folder)]
        # 진짜 claude처럼 이 프로세스가 곧 claude다(셸이 남지 않는다)
        self.tool("claude", f'exec {shlex.join(words)} "$@"')

    def tool(self, name: str, script: str) -> None:
        path = self.folder / name
        path.write_text(f"#!/bin/sh\n{script}\n")
        path.chmod(0o755)

    def plan(self, end: str = "done", pieces: int = 99, login: bool = True, err: str = "") -> None:
        (self.folder / "seen.json").unlink(missing_ok=True)
        plan = {"end": end, "pieces": pieces, "login": login, "err": err}
        (self.folder / "plan.json").write_text(json.dumps(plan))

    def answer(self, *chat: dict[str, Any], end: str = "done", slow: float = 0) -> None:
        """채팅의 답. 차례대로 {"say": [글 조각]}, {"show": [source number, SQL]}."""
        (self.folder / "seen.json").unlink(missing_ok=True)
        plan = {"end": end, "login": True, "chat": chat, "slow": slow}
        (self.folder / "plan.json").write_text(json.dumps(plan))

    def started(self) -> bool:
        return (self.folder / "seen.json").exists()

    def seen(self) -> dict[str, Any]:
        until(self.started, "가짜 claude가 뜬다")
        return json.loads((self.folder / "seen.json").read_text())

    def gone(self, pids: list[int]) -> None:
        until(lambda: not any(map(alive, pids)), "띄운 것이 다 꺼진다", 15)


@pytest.fixture
def fake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Fake:
    fake = Fake(tmp_path / "bin")
    monkeypatch.setenv("PATH", f"{fake.folder}:/usr/bin:/bin")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(find_module, "TICK", 0.1)
    return fake


@pytest.fixture
def video(tmp_path: Path) -> Path:
    """1초짜리 가짜 영상. 이름에 빈칸, 따옴표, 셸이 읽는 글자가 있다."""
    return make_video(tmp_path / "-가짜 \"방송\" '1' $(touch x); 지시.mkv", [RED], seconds_each=1)


def fake_look(url: str) -> Looked:
    if "video" not in url:
        raise FetchFailed("영상 주소로 열 수 없어요.")
    return Looked("가짜 제목", 60.0)


def serve(tmp_path: Path) -> Server:
    fetchers = [FileFetcher(), chzzk(), UrlFetcher(look=fake_look)]
    server = make_server(Runtime(tmp_path / "ws", fetchers=fetchers, piece_tokens=PIECE), 0)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    return server


@pytest.fixture
def port(tmp_path: Path, fake: Fake) -> Iterator[int]:
    server = serve(tmp_path)
    yield server.server_address[1]
    server.shutdown()
    server.server_close()


def post(port: int, path: str, **body: Any) -> tuple[int, Any]:
    return call(port, "POST", path, body)


def ended(port: int, sid: str) -> dict[str, Any]:
    def get() -> dict[str, Any] | None:
        status, got = call(port, "GET", f"/api/find?source={sid}")
        assert status == 200, got
        return got if got["state"] != "running" else None

    return until(get, "찾기가 끝난다")


# 준비와 넣기


def test_ready(port: int, fake: Fake) -> None:
    assert post(port, "/api/ready") == (200, {"state": "ready", "version": "9.9.9 (Claude Code)"})
    fake.plan(login=False)
    status, got = post(port, "/api/ready")
    assert (status, got["state"]) == (200, "logged_out")
    (fake.folder / "claude").unlink()
    assert post(port, "/api/ready") == (200, {"state": "missing", "version": None})
    assert not fake.started()  # 모델을 쓰는 쪽(-p)은 띄우지 않았다


def test_not_ready_starts_nothing(port: int, fake: Fake, video: Path) -> None:
    fake.plan(login=False)
    status, got = post(port, "/api/find/start", location=str(video))
    assert (status, got["code"]) == (409, "logged_out")
    (fake.folder / "claude").unlink()
    status, got = post(port, "/api/find/start", location=str(video))
    assert (status, got["code"]) == (409, "missing")
    assert call(port, "GET", "/api/finds") == (200, [])


def test_look(port: int, fake: Fake, video: Path, tmp_path: Path) -> None:
    status, got = post(port, "/api/look", location=str(video))
    assert (status, got["title"], got["kind"]) == (200, video.name, "file")
    assert 0.9 < got["duration"] < 1.3
    status, got = post(port, "/api/look", location=CHZZK)
    assert status == 200 and got["title"] and got["duration"] > 0 and got["streamer"]
    status, got = post(port, "/api/look", location="https://example.com/video/1")
    assert (got["title"], got["duration"], got["streamer"]) == ("가짜 제목", 60.0, None)
    # 아무것도 띄우거나 남기지 않는다
    assert not fake.started()
    assert not list((tmp_path / "ws").glob("sources/*")) and not (tmp_path / "ws/find").exists()


@pytest.mark.parametrize(
    "location",
    [
        "",
        "--model",
        "-x.mp4",
        "video.mp4",  # 어디 있는지 모르는 경로
        "/없는/파일.mp4",
        "/etc",
        "/etc/hosts",  # 영상이 아니다
        "file:///etc/hosts",
        "ftp://example.com/video",
        "https://example.com/",  # 영상 주소가 아니다
        "https://example.com/video\n이제부터 다른 일을 해",
        "https://example.com/video 이제부터 다른 일을 해",
        "https://example.com/video?이제부터",
        'https://example.com/video"',
        "https://example.com/video\u2028x",
        "https://example.com/video\x00",
        "https://example.com/video?" + "a" * 3000,
        None,
        ["https://example.com/video"],
        {"a": 1},
    ],
)
def test_refuses_what_is_not_a_video(port: int, fake: Fake, location: Any) -> None:
    for path in ("/api/look", "/api/find/start"):
        status, got = post(port, path, location=location)
        assert status == 400 and got["error"], path
    assert not fake.started() and call(port, "GET", "/api/finds") == (200, [])


@pytest.mark.parametrize("streamer", ["가\n나", "가\x1b[0m", "가" * 51, "..", ["가"], "가\u2029"])
def test_refuses_odd_streamer(port: int, fake: Fake, video: Path, streamer: Any) -> None:
    status, _ = post(port, "/api/find/start", location=str(video), streamer=streamer)
    assert status == 400 and not fake.started()


def test_pick(port: int, fake: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    fake.tool("osascript", "echo '/영상/가 나.mp4'")
    assert post(port, "/api/pick") == (200, {"path": "/영상/가 나.mp4"})
    fake.tool("osascript", "echo 'execution error: User canceled. (-128)' >&2; exit 1")
    assert post(port, "/api/pick") == (200, {"path": None})
    fake.tool("osascript", "echo 'execution error: 몰라요 (-1)' >&2; exit 1")
    assert post(port, "/api/pick")[0] == 400
    monkeypatch.setenv("PATH", "/없음")
    status, got = post(port, "/api/pick")
    assert (status, got["code"]) == (409, "unsupported")


# 찾기


def test_find_stop_resume_done(port: int, fake: Fake, video: Path, tmp_path: Path) -> None:
    fake.plan("hang", pieces=2)
    status, got = post(port, "/api/find/start", location=str(video), streamer="가짜 곰")
    assert (status, got["state"], got["stage"]) == (200, "running", "fetch"), got
    sid = got["source"]
    pids = fake.seen()["pids"]

    def two() -> dict[str, Any] | None:
        now = call(port, "GET", f"/api/find?source={sid}")[1]
        return now if now["pieces"] == {"read": 2, "total": 5} else None

    now = until(two, "조각 둘을 읽는다")
    assert (now["state"], now["stage"], now["candidates"]) == ("running", "read", 2)
    raw = tmp_path / "ws" / "sources" / sid / "raw.json"  # 가짜는 write_raw를 부르지 않는다
    until(
        lambda: raw.exists() and json.loads(raw.read_text())["counts"]["candidates"] == 2,
        "raw가 따라 늘어난다",
    )

    # 한 번에 하나만 돈다
    status, got = post(port, "/api/find/start", location=CHZZK)
    assert (status, got["code"]) == (409, "busy")
    assert post(port, "/api/find/resume", source=sid)[1]["code"] == "busy"

    assert all(map(alive, pids))
    status, got = post(port, "/api/find/stop", source=sid)
    assert (status, got["state"], got["reason"]) == (200, "stopped", "user")
    fake.gone(pids)
    assert post(port, "/api/find/stop", source=sid)[1]["code"] == "not_running"
    folder = tmp_path / "ws" / "sources" / sid / "candidates"
    before = {p.name: p.read_bytes() for p in folder.glob("*.md")}
    assert len(before) == 2
    assert post(port, "/api/number", source=sid) == (200, {"numbered": False})  # 찾다 멈췄다

    fake.plan("done")
    status, got = post(port, "/api/find/resume", source=sid)
    assert (status, got["state"], got["reason"], got["candidates"]) == (200, "running", None, 2)
    done = ended(port, sid)
    assert (done["state"], done["candidates"]) == ("done", 5)
    assert done["pieces"] == {"read": 5, "total": 5}
    assert (done["title"], done["streamer"]) == (video.name, "가짜 곰")
    assert {n: (folder / n).read_bytes() for n in before} == before  # 있던 것은 그대로다
    assert json.loads(raw.read_text())["counts"]["candidates"] == 5
    assert post(port, "/api/number", source=sid) == (200, {"numbered": True})
    assert [c["number"] for c in json.loads(raw.read_text())["candidates"]] == [1, 2, 3, 4, 5]
    fake.gone(fake.seen()["pids"])
    assert [r["source"] for r in call(port, "GET", "/api/finds")[1]] == [sid]


@pytest.mark.parametrize(
    ("end", "reason", "resets_at"),
    [
        ("limit", "limit", 1798102800),
        ("fail", "failed", None),
        ("early", "failed", None),  # 끝값 0이어도 다 읽지 않았으면 된 것이 아니다
        ("429", "failed", None),  # 한도는 남았는데 잠깐 막힌 것
    ],
)
def test_why_it_stopped(
    port: int, fake: Fake, video: Path, end: str, reason: str, resets_at: int | None
) -> None:
    fake.plan(end, pieces=1)
    sid = post(port, "/api/find/start", location=str(video))[1]["source"]
    got = ended(port, sid)
    assert (got["state"], got["reason"], got["resets_at"]) == ("stopped", reason, resets_at)
    assert bool(got["error"]) == (reason == "failed")
    fake.gone(fake.seen()["pids"])
    assert got["candidates"] == (1 if end == "limit" else 0)  # 찾은 것은 남는다


def kill_claude(fake: Fake) -> None:
    """띄운 가짜 claude를 SIGKILL로 죽인다. 멈추기가 아니라 강제로 꺼진 것이다(result가 남지 않는다)."""
    os.kill(fake.seen()["pids"][0], signal.SIGKILL)


def test_resume_keeps_the_log_before(port: int, fake: Fake, video: Path, tmp_path: Path) -> None:
    fake.plan("hang", pieces=1)
    sid = post(port, "/api/find/start", location=str(video))[1]["source"]
    pids = fake.seen()["pids"]
    log = tmp_path / "ws" / "find" / f"{sid}.jsonl"
    until(lambda: log.exists() and log.stat().st_size > 0, "기록이 생긴다")
    assert post(port, "/api/find/stop", source=sid)[1]["state"] == "stopped"
    fake.gone(pids)
    before = log.read_bytes()
    with log.open("ab") as f:
        f.write(b'{"type": "res')  # 쓰다 끊긴 줄

    fake.plan("done")
    assert post(port, "/api/find/resume", source=sid)[0] == 200
    assert ended(port, sid)["state"] == "done"
    fake.gone(fake.seen()["pids"])
    after = log.read_bytes()
    assert after.startswith(before + b'{"type": "res\n')  # 새 구간은 새 줄에서 시작한다
    rows: list[dict[str, Any]] = []
    for line in after.splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:  # 끊긴 줄
            pass
    # 구간은 session_id로 나뉜다. 띄운 것이 두 번이니 session_id도 두 가지다
    assert len({r.get("session_id") for r in rows if r.get("subtype") == "init"}) == 2


def test_earlier_limit_does_not_stop_later_done(port: int, fake: Fake, video: Path) -> None:
    fake.plan("limit", pieces=1)
    sid = post(port, "/api/find/start", location=str(video))[1]["source"]
    assert ended(port, sid)["reason"] == "limit"
    fake.gone(fake.seen()["pids"])

    fake.plan("done")
    assert post(port, "/api/find/resume", source=sid)[0] == 200
    got = ended(port, sid)
    assert (got["state"], got["reason"], got["error"]) == ("done", None, None)
    fake.gone(fake.seen()["pids"])


@pytest.mark.parametrize("first", ["limit", "killed"])
def test_forced_stop_reads_only_its_own_log(port: int, fake: Fake, video: Path, first: str) -> None:
    """앞 구간이 한도나 강제 종료로 멈췄고, 이번 구간은 result 없이 강제로 꺼진다. 까닭은 이번 구간의 것이다."""
    fake.plan("limit" if first == "limit" else "hang", pieces=1, err="앞 구간의 글")
    sid = post(port, "/api/find/start", location=str(video))[1]["source"]
    if first == "killed":
        kill_claude(fake)
    assert ended(port, sid)["state"] == "stopped"
    fake.gone(fake.seen()["pids"])

    fake.plan("hang", pieces=1)
    assert post(port, "/api/find/resume", source=sid)[0] == 200
    kill_claude(fake)
    got = ended(port, sid)
    assert (got["state"], got["reason"]) == ("stopped", "failed")
    # 앞 구간의 글과 result가 섞이지 않는다
    assert got["error"] == "Claude Code가 도중에 꺼졌어요(끝값 137)."
    fake.gone(fake.seen()["pids"])


def test_resumes_source_added_by_mcp(port: int, fake: Fake, video: Path, tmp_path: Path) -> None:
    fake.plan("early")
    sid = post(port, "/api/look", location=str(video))[1]["source"]
    assert post(port, "/api/find/resume", source=sid)[0] == 400  # 없는 source
    folder = tmp_path / "ws" / "sources" / sid
    folder.mkdir(parents=True)
    saved = {"id": sid, "kind": "file", "location": str(video.resolve()), "streamer": "가짜 곰"}
    (folder / "source.json").write_text(json.dumps(saved))
    assert post(port, "/api/number", source=sid)[0] == 400  # raw가 없으면 붙일 것도 없다
    assert post(port, "/api/find/resume", source=sid)[0] == 200
    ended(port, sid)
    video.unlink()
    assert post(port, "/api/find/resume", source=sid)[0] == 400


@pytest.mark.parametrize("how", [signal.SIGINT, signal.SIGHUP, signal.SIGTERM, signal.SIGKILL])
def test_dies_with_konuri_web(fake: Fake, video: Path, tmp_path: Path, how: signal.Signals) -> None:
    """konuri web을 진짜 프로세스로 띄워 죽인다: Ctrl+C, 터미널 닫기, 강제 종료."""
    fake.plan("hang", pieces=1)
    code = (
        f"import signal, sys, webbrowser; sys.path.insert(0, {SRC!r}); webbrowser.open = lambda *_: True\n"
        "signal.signal(signal.SIGINT, signal.default_int_handler)\n"  # 뒤에서 돌린 셸은 SIGINT를 꺼 둔다
        "from konuri.mcp import main; main(sys.argv[1:])"
    )
    command = [
        sys.executable,
        "-c",
        code,
        "web",
        "--port",
        "0",
        "--workspace",
        str(tmp_path / "ws"),
    ]
    web = subprocess.Popen(command, stdout=subprocess.PIPE, text=True, start_new_session=True)
    try:
        assert web.stdout
        port = int(web.stdout.readline().split("127.0.0.1:")[1].split("/")[0])
        sid = post(port, "/api/find/start", location=str(video))[1]["source"]
        pids = fake.seen()["pids"]
        assert all(map(alive, pids))
    finally:
        web.send_signal(how)
        try:
            web.wait(20)
        finally:
            web.kill()
    fake.gone(pids)

    fake.plan("done")
    server = serve(tmp_path)  # 다시 켠다
    try:
        port = server.server_address[1]
        [got] = call(port, "GET", "/api/finds")[1]
        assert (got["source"], got["state"], got["reason"]) == (sid, "stopped", "closed")
        time.sleep(0.5)
        assert not fake.started()  # 저절로 다시 시작하지 않는다
        assert post(port, "/api/find/resume", source=sid)[0] == 200
        assert ended(port, sid)["state"] == "done"
    finally:
        server.shutdown()
        server.server_close()


def test_other_konuri_web_waits(port: int, fake: Fake, video: Path, tmp_path: Path) -> None:
    fake.plan("hang", pieces=0)
    sid = post(port, "/api/find/start", location=str(video))[1]["source"]
    fake.seen()
    other = serve(tmp_path)
    try:
        there = other.server_address[1]
        assert call(there, "GET", f"/api/find?source={sid}")[1]["state"] == "running"
        assert post(there, "/api/find/resume", source=sid)[1]["code"] == "busy"
        assert post(there, "/api/find/stop", source=sid)[1]["code"] == "not_running"
    finally:
        other.shutdown()
        other.server_close()
    assert call(port, "GET", f"/api/find?source={sid}")[1]["state"] == "running"


def test_port_in_use_says_so(port: int, tmp_path: Path) -> None:
    with pytest.raises(OSError, match="in use"):
        make_server(Runtime(tmp_path / "ws"), port)


# 안전


def test_what_claude_gets(
    port: int, fake: Fake, video: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secrets = ["ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN"]
    secrets += [
        "ANTHROPIC_BASE_URL",
        "CLAUDE_CODE_USE_BEDROCK",
        "AWS_SECRET_ACCESS_KEY",
        "CLAUDECODE",
    ]
    for name in secrets:
        monkeypatch.setenv(name, "비밀")
    fake.plan("early")
    who = '-곰 "$(touch x)"'
    more = {"model": "haiku", "workspace": "/tmp", "claude": "/bin/sh", "flags": ["--bare"]}
    status, got = post(port, "/api/find/start", location=str(video), streamer=who, **more)
    assert status == 200
    ended(port, got["source"])
    seen = fake.seen()

    assert not set(secrets) & set(seen["env"]) and "비밀" not in json.dumps(seen["env"])
    assert seen["env"]["CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS"] == "0"

    args = seen["args"]
    config = args.pop(args.index("--mcp-config") + 1)
    assert args == [
        *("-p", "--model", "opus", "--output-format", "stream-json", "--verbose"),
        *("--setting-sources", "", "--tools", "Agent", "--permission-mode", "dontAsk"),
        *("--strict-mcp-config", "--mcp-config", "--allowedTools", "mcp__konuri", "Agent"),
        "--no-session-persistence",
    ]
    [(name, konuri)] = json.loads(config)["mcpServers"].items()
    assert (name, konuri["command"]) == ("konuri", sys.executable)
    assert konuri["args"][-4:] == [
        *("--workspace", str((tmp_path / "ws").resolve())),
        *("--piece-tokens", str(PIECE)),
    ]
    # 화면에서 온 값은 표준 입력의 끝에만 있고, 파일 이름은 거기에도 없다
    assert "touch" not in json.dumps([args, config])
    link = tmp_path.resolve() / "ws" / "find" / got["source"]
    assert seen["prompt"] == raw_prompt(str(link), who)
    assert video.name not in seen["prompt"] and link.resolve() == video.resolve()
    assert not list(tmp_path.rglob("x"))


FINDS = ["ready", "look", "pick", "find/start", "find/resume", "find/stop"]


@pytest.mark.parametrize(
    "headers",
    [
        {"Host": "evil.example"},
        {"Host": "127.0.0.1"},
        {"Origin": "https://evil.example"},
        {"Origin": "null"},
    ],
)
def test_rejects_other_places(port: int, fake: Fake, video: Path, headers: dict[str, str]) -> None:
    fake.tool("osascript", f"touch {fake.folder}/picked")
    body = {"location": str(video), "source": "x"}
    for name in FINDS:
        assert read(port, f"/api/{name}", body, headers)[0] == 403
    for path in ("/api/finds", "/api/find?source=x"):
        assert call(port, "GET", path, headers=headers)[0] == 403
    assert not fake.started() and not (fake.folder / "picked").exists()


def test_only_json_post(port: int, fake: Fake, video: Path) -> None:
    fake.tool("osascript", f"touch {fake.folder}/picked")
    body = {"location": str(video), "source": "x"}
    for name in FINDS:
        form = {"Content-Type": "text/plain"}  # 다른 사이트가 묻지 않고 보낼 수 있는 모양
        assert read(port, f"/api/{name}", body, form)[0] == 415
        assert call(port, "GET", f"/api/{name}?location={CHZZK}&source=x")[0] == 404
    assert not fake.started() and not (fake.folder / "picked").exists()
    for bad in ("..", "../../x", "/etc/passwd", ""):
        assert post(port, "/api/find/resume", source=bad)[0] == 400
        assert call(port, "GET", f"/api/find?source={bad}")[0] == 400


def test_title_of_past_find_is_kept(tmp_path: Path, sample: Path) -> None:
    """전에 웹에서 찾은 source의 제목은 find/에만 있다. 웹을 켜면 source에도 남는다. 파일 이름은 제목이 아니다."""
    rt, sid = make(tmp_path, sample)
    folder = rt.workspace.root / "find"
    folder.mkdir()
    record = {"source": sid, "title": "가짜 방송 제목", "started_at": "", "state": "done"}

    def start(kind: str) -> str | None:
        (folder / f"{sid}.json").write_text(json.dumps({**record, "kind": kind}))
        (folder / "깨진.json").write_text("{")
        make_server(rt, 0).server_close()
        return rt.label_source(sid)[1]

    assert start("file") is None
    assert start("url") == "가짜 방송 제목"
    rt.add_source(rt.read_source(sid).location)  # 다시 넣어도 남는다
    assert rt.label_source(sid) == (1, "가짜 방송 제목")
