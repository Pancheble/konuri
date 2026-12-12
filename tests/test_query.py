"""재료에 읽기 전용 SQL로 묻기. 손으로 만든 작은 재료만 쓴다(실제 시청자 아이디나 닉네임 없음)."""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from mcp.client import Client
from test_runtime import FakeEngine, runtime, wait_done

from konuri.contract.workspace import CHAT_FILE, MEASURES_FILE
from konuri.mcp import build_server
from konuri.runtime import Runtime


def make(tmp_path: Path, sample: Path, limit: int | None = None) -> tuple[Runtime, str]:
    rt = runtime(tmp_path, FakeEngine())
    sid = wait_done(rt, rt.add_source(str(sample)).id).source_id
    if limit:
        rt.query_limit = limit
    chat = [(10.0, "가"), (10.5, "가"), (11.0, "가"), (11.5, "나"), (12.0, "다"), (50.0, "라")]
    rows = [{"time": t, "author": a, "text": "ㅋㅋ" if a != "라" else "안녕"} for t, a in chat]
    folder = tmp_path / "ws" / "sources" / sid
    (folder / CHAT_FILE).write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows))
    return rt, sid


def test_count_distinct_authors(tmp_path: Path, sample: Path) -> None:
    rt, sid = make(tmp_path, sample)
    got = rt.query(sid, "SELECT count(*), count(DISTINCT author) FROM chat WHERE time < 30")
    assert got.columns == ["count(*)", "count(DISTINCT author)"]
    assert got.rows == [[5, 3]] and not got.truncated


def test_top_words_in_range(tmp_path: Path, sample: Path) -> None:
    rt, sid = make(tmp_path, sample)
    got = rt.query(
        sid,
        "SELECT text, count(*) n FROM chat WHERE time BETWEEN 0 AND 30 GROUP BY text ORDER BY n DESC",
    )
    assert got.rows == [["ㅋㅋ", 5]]


def test_transcript_and_median(tmp_path: Path, sample: Path) -> None:
    rt, sid = make(tmp_path, sample)
    assert rt.query(sid, "SELECT count(*) FROM transcript").rows == [[5]]
    assert rt.query(sid, "SELECT median(time) FROM chat").rows == [[11.25]]
    moving = rt.query(
        sid,
        "SELECT median(time) OVER (ORDER BY time ROWS BETWEEN 1 PRECEDING AND CURRENT ROW) FROM chat",
    )
    assert moving.rows[1] == [10.25]


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM chat",
        "UPDATE chat SET text = 'x'",
        "INSERT INTO chat VALUES (1, NULL, 'a', 'b', NULL)",
        "DROP TABLE chat",
        "CREATE TABLE x (a)",
        "ATTACH DATABASE 'other.db' AS other",
        "PRAGMA query_only = OFF",
        "SELECT 1; DELETE FROM chat",
    ],
)
def test_rejects_anything_but_select(tmp_path: Path, sample: Path, sql: str) -> None:
    rt, sid = make(tmp_path, sample)
    with pytest.raises(ValueError):
        rt.query(sid, sql)
    # 파일은 그대로다.
    assert len((tmp_path / "ws" / "sources" / sid / CHAT_FILE).read_text().splitlines()) == 6
    assert rt.query(sid, "SELECT count(*) FROM chat").rows == [[6]]
    assert not (tmp_path / "other.db").exists() and not Path("other.db").exists()


def test_error_is_readable(tmp_path: Path, sample: Path) -> None:
    rt, sid = make(tmp_path, sample)
    with pytest.raises(ValueError, match="no such column: nope"):
        rt.query(sid, "SELECT nope FROM chat")
    with pytest.raises(ValueError, match="읽기 전용"):
        rt.query(sid, "DELETE FROM chat")


def test_row_limit_and_truncated(tmp_path: Path, sample: Path) -> None:
    rt, sid = make(tmp_path, sample, limit=4)
    got = rt.query(sid, "SELECT time FROM chat ORDER BY time")
    assert len(got.rows) == 4 and got.truncated
    assert not rt.query(sid, "SELECT time FROM chat LIMIT 4").truncated


def test_asked_together_and_sees_changed_chat(tmp_path: Path, sample: Path) -> None:
    rt, sid = make(tmp_path, sample)
    # 여러 에이전트가 같이 물어도 올려 둔 표 하나를 다시 쓴다. 재료가 바뀌면 다시 올린다.
    with ThreadPoolExecutor(8) as pool:
        got = list(pool.map(partial(rt.query, sid), ["SELECT count(*) FROM chat"] * 8))
    assert [g.rows for g in got] == [[[6]]] * 8
    chat = tmp_path / "ws" / "sources" / sid / CHAT_FILE
    chat.write_text(chat.read_text() + '\n{"time": 60.0, "author": "마", "text": "ㅋㅋ"}')
    assert rt.query(sid, "SELECT count(*) FROM chat").rows == [[7]]


def test_no_chat_and_measures_only_when_present(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = wait_done(rt, rt.add_source(str(sample)).id).source_id
    assert rt.query(sid, "SELECT count(*) FROM chat").rows == [[0]]
    folder = tmp_path / "ws" / "sources" / sid
    assert rt.query(sid, "SELECT count(*) FROM measures").rows[0][0] > 0  # 작업이 끝나면 남는다
    (folder / MEASURES_FILE).unlink()
    with pytest.raises(ValueError, match="measures"):
        rt.query(sid, "SELECT * FROM measures")
    (folder / MEASURES_FILE).write_text('{"start": 0, "authors": 3}\n{"start": 30, "authors": 1}\n')
    assert rt.query(sid, "SELECT sum(authors) FROM measures").rows == [[4]]


def test_mcp_query_tool(tmp_path: Path, sample: Path) -> None:
    rt, sid = make(tmp_path, sample)

    async def go() -> None:
        async with Client(build_server(rt)) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
            assert "chat" in (tools["query"].description or "")
            ok = await client.call_tool(
                "query", {"source_id": sid, "sql": "SELECT count(*) FROM chat"}
            )
            data: dict[str, Any] = ok.structured_content or {}
            assert data["rows"] == [[6]] and data["truncated"] is False
            bad = await client.call_tool("query", {"source_id": sid, "sql": "DROP TABLE chat"})
            assert bad.is_error

    asyncio.run(go())
