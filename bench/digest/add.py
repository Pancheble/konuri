"""원고를 주소로 넣고 재료가 다 뽑힐 때까지 기다린다. 단계가 바뀔 때마다 걸린 시간을 적는다.

    uv run --locked python bench/digest/add.py <작업 폴더> <원고 주소> [konuri 서버 옵션...]

konuri MCP 서버를 띄워 `add_source`와 `job_status`를 부른다. 에이전트가 하는 것과 같은 길이다. 옵션을 안 주면 기본 설정이다.
`--captions`를 주면 유튜브 자막을 받아쓰기로 쓴다(서버에는 넘기지 않는다). 작업 폴더는 새 폴더를 쓴다. `templates/rubric/`이 이미 있으면 기본 채점 항목이 다시 들어가지 않는다.

받아쓰기만 다른 설정으로 다시 하려면(#17) 복사한 작업 폴더의 원고 폴더에서 `transcript.jsonl`, `measures.jsonl`,
`job.json`을 지우고 `--speakers`나 `--hints`를 붙여 돌린다. 받아 둔 소리와 채팅, 지난 클립은 그대로 쓴다.
"""

import asyncio
import json
import sys
import time
from pathlib import Path

from mcp.client import Client
from mcp.client.stdio import StdioServerParameters

REPO = str(Path(__file__).parents[2])


async def main(workspace: str, url: str, *options: str) -> None:
    captions = "--captions" in options  # 서버 옵션이 아니다: 자막을 받아쓰기로 쓰게 넣는다(#70)
    options = tuple(o for o in options if o != "--captions")
    extra = ["--extra", "speakers"] if "--speakers" in options else []
    params = StdioServerParameters(
        command="uv",
        args=[
            "run",
            "--locked",
            *extra,
            "--directory",
            REPO,
            "konuri",
            "--workspace",
            workspace,
            *options,
        ],
    )
    began = time.time()
    async with Client(params) as client:
        job = (await client.call_tool("add_source", {"location": url, "captions_as_transcript": captions})).structured_content
        last = ""
        while True:
            status = (
                await client.call_tool("job_status", {"job_id": job["id"]})
            ).structured_content
            running = status["state"] == "running"
            head = status["step"].split(" ")[0] if running else status["state"]
            if head != last:
                last = head
                print(f"{time.time() - began:8.1f}s {status['state']} {status['step']}", flush=True)
            if status["state"] in ("done", "failed"):
                print(json.dumps(status, ensure_ascii=False), flush=True)
                break
            await asyncio.sleep(5)


asyncio.run(main(*sys.argv[1:]))
