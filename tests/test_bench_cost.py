"""bench/digest/cost.py가 만든 기록에서 턴, 도구, 컴팩트를 제대로 세는지 본다."""

import json
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

SCRIPT = Path(__file__).parents[1] / "bench" / "digest" / "cost.py"


def _assistant(mid: str, ts: str, tool: str, args: Mapping[str, Any], read: int, write: int) -> str:
    usage = {
        "input_tokens": 2,
        "cache_read_input_tokens": read,
        "cache_creation_input_tokens": write,
        "output_tokens": 1,
    }
    block = {"type": "tool_use", "id": mid, "name": f"mcp__konuri__{tool}", "input": args}
    event = {
        "type": "assistant",
        "timestamp": ts,
        "message": {"id": mid, "content": [block], "usage": usage},
    }
    return json.dumps(event)


def _result(mid: str, ts: str, text: str) -> str:
    block = {"type": "tool_result", "tool_use_id": mid, "content": text}
    return json.dumps({"type": "user", "timestamp": ts, "message": {"content": [block]}})


def test_counts_turns_tools_and_compact(tmp_path: Path) -> None:
    node: dict[str, Any] = {"node": {"id": "p1", "children": []}}
    lines = [
        _assistant("a", "2026-12-12T00:00:00Z", "read_piece", {}, 0, 1000),
        _result("a", "2026-12-12T00:00:02Z", "x" * 100),
        _assistant("b", "2026-12-12T00:00:12Z", "write_node", node, 1000, 500),
        _result("b", "2026-12-12T00:00:12Z", "{}"),
        json.dumps({"type": "system", "subtype": "compact_boundary", "written_at": "2026-12-12T00:00:20Z",
                    "compact_metadata": {"pre_tokens": 1500, "post_tokens": 100, "duration_ms": 8000}}),
        _assistant("c", "2026-12-12T00:00:30Z", "write_digest", {}, 14000, 300),
        _result("c", "2026-12-12T00:00:30Z", "{}"),
        json.dumps({"type": "result", "duration_ms": 30000, "usage": {"output_tokens": 90}}),
    ]  # fmt: skip
    path = tmp_path / "run.jsonl"
    path.write_text("\n".join(lines), encoding="utf-8")
    out = subprocess.run(
        [sys.executable, str(SCRIPT), str(path)], capture_output=True, text=True, check=True
    ).stdout
    assert "턴(API 호출) 3번, 도구 호출 3번, 컴팩트 1번" in out
    assert "read_piece | 1 |" in out
    assert (
        "컴팩트: 2번째 턴 뒤, 앞 1,500 → 뒤 100 토큰, 8초, 다음 턴 캐시 쓰기 300, 캐시 읽기 14,000"
        in out
    )
