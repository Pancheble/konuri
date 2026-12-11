"""원고를 주소로 넣고 재료가 다 뽑힐 때까지 기다린다. 단계가 바뀔 때마다 걸린 시간을 적는다.

    uv run --locked python bench/digest/add.py <작업 폴더> <원고 주소>

konuri MCP 서버를 기본 설정으로 띄워 `add_source`와 `job_status`를 부른다. 에이전트가 하는 것과 같은 길이다.
작업 폴더는 새 폴더를 쓴다. `templates/rubric/`이 이미 있으면 기본 채점 항목이 다시 들어가지 않는다.
"""

import asyncio
import json
import sys
import time
from pathlib import Path

from mcp.client import Client
from mcp.client.stdio import StdioServerParameters

REPO = str(Path(__file__).parents[2])


async def main(workspace: str, url: str) -> None:
    params = StdioServerParameters(
        command="uv", args=["run", "--locked", "--directory", REPO, "konuri", "--workspace", workspace]
    )
    began = time.time()
    async with Client(params) as client:
        job = (await client.call_tool("add_source", {"location": url})).structured_content
        last = ""
        while True:
            status = (await client.call_tool("job_status", {"job_id": job["id"]})).structured_content
            running = status["state"] == "running"
            head = status["step"].split(" ")[0] if running else status["state"]
            if head != last:
                last = head
                print(f"{time.time() - began:8.1f}s {status['state']} {status['step']}", flush=True)
            if status["state"] in ("done", "failed"):
                print(json.dumps(status, ensure_ascii=False), flush=True)
                break
            await asyncio.sleep(5)


asyncio.run(main(sys.argv[1], sys.argv[2]))
