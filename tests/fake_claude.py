"""가짜 Claude Code. test_web_find.py가 임시 PATH에 `claude`로 놓는다. 모델도 네트워크도 쓰지 않는다.

옆의 plan.json대로 움직이고, 받은 인자, 표준 입력, 환경을 옆의 seen.json에 적는다. 찾기는 진짜 konuri runtime으로
하되 받아쓰기 엔진은 test_runtime의 것이다.
"""

import asyncio
import json
import os
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any


SESSION = uuid.uuid4().hex
"""띄울 때마다 새로 정한다. 진짜 Claude Code처럼 한 구간의 모든 줄이 같은 session_id를 가진다."""


def say(row: dict[str, Any]) -> None:
    print(json.dumps({"session_id": SESSION, **row}), flush=True)


def limit(status: str) -> None:
    # 평소에도 overageStatus는 rejected로 온다(2026-12-24 기록)
    info = {"status": status, "resetsAt": 1798102800, "overageStatus": "rejected"}
    say({"type": "rate_limit_event", "rate_limit_info": info})


def use(config: list[str], name: str, args: dict[str, Any]) -> tuple[str, bool]:
    """받은 설정대로 진짜 채팅 도구를 부른다. (글, 오류인가)"""
    from mcp.client import Client

    from konuri.mcp.chat import build_chat_server
    from konuri.runtime import Runtime
    from konuri.runtime.changes import Changes

    def given(key: str) -> str:
        return config[config.index(key) + 1]

    rt = Runtime(Path(given("--workspace")))
    server = build_chat_server(rt, Changes(rt, given("--chat"), int(given("--turn"))))

    async def go() -> tuple[str, bool]:
        async with Client(server) as client:
            got: Any = await client.call_tool(name, args)
            return got.content[0].text, bool(got.is_error)

    return asyncio.run(go())


def talk(plan: dict[str, Any], config: list[str]) -> int:
    """채팅의 답 하나. plan["chat"]의 차례대로 말하고 도구를 부른다."""
    for i, step in enumerate(plan["chat"]):
        if "say" in step:
            for part in step["say"]:
                delta = {"type": "text_delta", "text": part}
                say(
                    {
                        "type": "stream_event",
                        "event": {"type": "content_block_delta", "delta": delta},
                    }
                )
                time.sleep(plan.get("slow", 0))
            if step.get("cut"):  # 말하던 도중
                break
            block: dict[str, Any] = {"type": "text", "text": "".join(step["say"])}
            say({"type": "assistant", "message": {"model": "fake", "content": [block]}})
        if "show" in step:
            source, sql = step["show"]
            block = {
                "type": "tool_use",
                "id": f"t{i}",
                "name": "mcp__konuri__show_filter",
                "input": {"source": source, "sql": sql},
            }
            say({"type": "assistant", "message": {"model": "fake", "content": [block]}})
            back = {"type": "tool_result", "tool_use_id": f"t{i}", "is_error": "bad" in step}
            say({"type": "user", "message": {"content": [back]}})
        if "call" in step:
            name, args = step["call"]
            block = {
                "type": "tool_use",
                "id": f"t{i}",
                "name": f"mcp__konuri__{name}",
                "input": args,
            }
            say({"type": "assistant", "message": {"model": "fake", "content": [block]}})
            text, failed = use(config, name, args)
            back = {
                "type": "tool_result",
                "tool_use_id": f"t{i}",
                "is_error": failed,
                "content": text,
            }
            say({"type": "user", "message": {"content": [back]}})
    if plan["end"] == "hang":
        time.sleep(600)
    if plan["end"] == "limit":
        limit("rejected")
        block = {"type": "text", "text": "가짜 한도의 글"}
        say({"type": "assistant", "message": {"model": "<synthetic>", "content": [block]}})
        say({"type": "result", "is_error": True, "api_error_status": 429, "result": "가짜 한도"})
        return 1
    if plan["end"] == "fail":
        say({"type": "result", "is_error": True, "result": "가짜 실패"})
        return 1
    if plan["end"] == "die":
        return 3
    say({"type": "result", "is_error": False, "result": "됐어요"})
    return 0


def main(here: Path) -> int:
    plan = json.loads((here / "plan.json").read_text())
    args = sys.argv[1:]
    if args == ["--version"]:
        print("9.9.9 (Claude Code)")
        return 0
    if args == ["auth", "status"]:
        print(json.dumps({"loggedIn": plan["login"], "email": "fake@example.com"}))
        return 0 if plan["login"] else 1

    if plan.get("err"):  # 까닭의 글(.err)로 남는 것
        print(plan["err"], file=sys.stderr, flush=True)
    prompt = sys.stdin.read()
    config = json.loads(args[args.index("--mcp-config") + 1])["mcpServers"]["konuri"]["args"]
    # SIGTERM을 듣지 않는 자식
    deaf = "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(600)"
    child = subprocess.Popen([sys.executable, "-c", deaf])
    seen = {
        "args": args,
        "prompt": prompt,
        "env": dict(os.environ),
        "pids": [os.getpid(), os.getppid(), child.pid],
    }
    (here / "seen.part").write_text(json.dumps(seen))
    (here / "seen.part").replace(here / "seen.json")

    say({"type": "system", "subtype": "init"})
    limit("allowed")
    if "--system-prompt" in args:
        return talk(plan, config)
    if plan["end"] == "early":
        say({"type": "result", "is_error": False, "result": "됐어요"})
        return 0
    if plan["end"] == "fail":
        say({"type": "result", "is_error": True, "result": "가짜 실패"})
        return 1
    if plan["end"] == "429":
        say({"type": "result", "is_error": True, "api_error_status": 429, "result": "x"})
        return 1

    from local import LinkFetcher
    from test_raw import cand
    from test_runtime import FakeEngine, wait_done

    from konuri.contract import LineRange, SummaryNode
    from konuri.runtime import Runtime

    rt = Runtime(
        Path(config[config.index("--workspace") + 1]),
        fetchers=[LinkFetcher(here / "소리.wav")],
        extractor=FakeEngine(count=10),
        piece_tokens=int(config[config.index("--piece-tokens") + 1]),
    )
    location = prompt.rsplit("이 원고로 raw를 만들어 줘: ", 1)[1].split(" 스트리머는 ")[0]
    sid = wait_done(rt, rt.add_source(location).id).source_id
    # 읽다 끊긴 조각부터 넘겨받는다(절차의 0장). 안 그러면 맡은 채로 남아 끝까지 읽은 것이 되지 않는다
    left = [r.piece for r in rt.read_progress(sid).reading]
    for _ in range(plan["pieces"]):
        claim = rt.claim_piece(sid, "가짜", left.pop() if left else None)
        if claim.piece is None:
            break
        lines = LineRange(claim.piece.lines[0].number, claim.piece.lines[-1].number)
        rt.write_candidate(sid, cand(f"장면 {claim.piece.number}", lines.first, lines.first))
        rt.write_node(sid, SummaryNode(f"p{claim.piece.number}", "가짜", lines))
    if plan["end"] == "hang":
        time.sleep(600)
    if plan["end"] == "limit":
        limit("rejected")
        say({"type": "result", "is_error": True, "api_error_status": 429, "result": "가짜 한도"})
        return 1
    say({"type": "result", "is_error": True, "result": "앞의 result"})  # 마지막 것만 본다
    say({"type": "result", "is_error": False, "result": "됐어요"})
    return 0


if __name__ == "__main__":
    signal.alarm(120)  # 테스트가 죽어도 남지 않는다
    sys.exit(main(Path(sys.argv.pop(1))))
