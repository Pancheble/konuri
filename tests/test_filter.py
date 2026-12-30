"""filter: raw에서 원하는 candidate와 key만 받기. 런타임의 공개 인터페이스에서 넣고 나온 것을 본다.

내용은 모두 가짜다(실제 시청자, 스트리머, 받아쓰기·채팅의 글을 넣지 않는다).
"""

import asyncio
import dataclasses
import importlib
import json
from pathlib import Path
from typing import Any

import pytest
from mcp.client import Client
from test_memory import person, source
from test_raw import cand
from test_runtime import FakeEngine, runtime

from konuri.contract import CONTRACT_VERSION, ChatMessage, MemoryPlace
from konuri.contract.workspace import CHAT_FILE
from konuri.mcp import build_server
from konuri.runtime import Runtime

# 가짜 엔진의 받아쓰기: 줄 n은 "말 {n-1}", 시각 2(n-1)초 ~ 2(n-1)+1.5초.


def make(tmp_path: Path, sample: Path) -> tuple[Runtime, str]:
    """candidate 넷: a(씀), b(뺌), c(판정 없음), d(까닭 모름, 망설임)."""
    rt = runtime(tmp_path, FakeEngine(count=10))
    sid = source(rt, sample)
    folder = tmp_path / "ws" / "sources" / sid
    chat = [ChatMessage(30.0, "가짜1", "반응"), ChatMessage(31.0, "가짜2", "반응")]
    (folder / CHAT_FILE).write_text(
        "".join(json.dumps(dataclasses.asdict(m), ensure_ascii=False) + "\n" for m in chat),
        encoding="utf-8",
    )
    rt.write_memory(sid, MemoryPlace.SOURCE, person("가짜A"))
    rt.write_memory(sid, MemoryPlace.SOURCE, person("가짜B"))
    rt.write_candidate(
        sid,
        cand("a 벌칙", 2, 3, "[[가짜A]]", people=["가짜A"], quote="말 1"),
    )
    rt.write_candidate(
        sid,
        cand("b 노래", 6, 8, people=["가짜A", "가짜B"], quote="말 6"),
    )
    rt.write_candidate(sid, cand("c 게임", 5, 5))
    rt.write_candidate(sid, cand("d 인사", 1, 1, "모름", unsure=True))
    rt.mark_used(sid, used=["a 벌칙"], dropped=["b 노래"])
    return rt, sid


def names(rt: Runtime, sid: str, where: str, order: str = "start") -> list[str]:
    got = rt.filter_candidates(sid, f"SELECT name FROM candidates WHERE {where} ORDER BY {order}")
    return [c["name"] for c in got.candidates]


def test_save_read_list_and_names(tmp_path: Path) -> None:
    rt = Runtime(tmp_path / "ws")
    assert rt.list_filters() == []  # 1·2단계의 작업 폴더에는 filters/가 없다
    path = rt.write_filter("케미 2점", "SELECT name FROM candidates")
    assert path == tmp_path / "ws" / "filters" / "케미 2점.sql"
    rt.write_filter("케미 2점", "SELECT name, quote FROM candidates\n")  # 같은 이름은 덮어쓴다
    rt.write_filter("시간순", "SELECT * FROM candidates ORDER BY start")
    assert rt.read_filter("케미 2점") == "SELECT name, quote FROM candidates\n"
    assert rt.list_filters() == ["시간순", "케미 2점"]
    for bad in ["a/b", "a\\b", "..", "a..b", "../x", ""]:
        with pytest.raises(ValueError):
            rt.write_filter(bad, "SELECT 1")
    with pytest.raises(ValueError, match="없는 filter"):
        rt.read_filter("없음")
    with pytest.raises(ValueError, match="빈 filter"):
        rt.write_filter("빈", "  ")


def test_run_writes_result_file(tmp_path: Path, sample: Path) -> None:
    rt, sid = make(tmp_path, sample)
    sql = 'SELECT name, start, "end", link, quote FROM candidates WHERE used IS NOT NULL ORDER BY start DESC'
    rt.write_filter("고른 것", sql)
    made = rt.run_filter(sid, "고른 것")
    folder = tmp_path / "ws" / "sources" / sid
    assert (made.path, made.candidates, made.total) == (folder / "filtered" / "고른 것.json", 2, 4)
    text = made.path.read_text(encoding="utf-8")
    assert text.startswith('{\n  "version"')  # 2칸 들여쓴다
    got = json.loads(text)
    raw = json.loads((folder / "raw.json").read_text(encoding="utf-8"))  # raw도 다시 만들었다
    assert got["version"] == CONTRACT_VERSION == 10
    assert got["made_at"].endswith("+00:00")
    assert got["source"] == raw["source"]
    assert got["filter"] == {"name": "고른 것", "sql": sql + "\n"}
    assert got["counts"] == {"kept": 2, "total": 4}
    # SELECT가 고른 열만, SELECT가 정한 순서로.
    assert got["candidates"] == [
        {"name": "b 노래", "start": 10.0, "end": 15.5, "link": None, "quote": "말 6"},
        {"name": "a 벌칙", "start": 2.0, "end": 5.5, "link": None, "quote": "말 1"},
    ]
    assert list(got) == ["version", "made_at", "source", "filter", "counts", "candidates"]


def test_title_in_raw_and_filter(tmp_path: Path, sample: Path) -> None:
    rt, sid = make(tmp_path, sample)
    rt.title_candidates(sid, {"a 벌칙": "이긴 줄 알고 춤추다 벌칙 받은 별이"})
    raw = json.loads(rt.write_raw(sid).path.read_text(encoding="utf-8"))
    titles = {c["name"]: c["title"] for c in raw["candidates"]}
    title = "이긴 줄 알고 춤추다 벌칙 받은 별이"
    assert titles == {"a 벌칙": title, "b 노래": None, "c 게임": None, "d 인사": None}
    assert names(rt, sid, "title LIKE '%벌칙%'") == ["a 벌칙"]
    assert names(rt, sid, "is_empty(title)") == ["d 인사", "c 게임", "b 노래"]
    got = rt.filter_candidates(sid, "SELECT title, name FROM candidates WHERE title IS NOT NULL")
    assert got.candidates == [{"title": title, "name": "a 벌칙"}]


def test_group_in_filter(tmp_path: Path, sample: Path) -> None:
    rt, sid = make(tmp_path, sample)
    rt.group_candidates(sid, {"벌칙 받기": ["a 벌칙", "b 노래"]})
    assert names(rt, sid, "\"group\" = '벌칙 받기'") == ["a 벌칙", "b 노래"]
    got = rt.filter_candidates(sid, 'SELECT "group" FROM candidates WHERE is_empty("group")')
    assert got.candidates == [{"group": None}, {"group": None}]


@pytest.mark.parametrize(
    ("where", "expected"),
    [
        # 글: 같다, 같지 않다, 들어 있다, 들어 있지 않다, 시작한다, 끝난다
        ("name = 'a 벌칙'", ["a 벌칙"]),
        ("name != 'a 벌칙'", ["d 인사", "c 게임", "b 노래"]),
        ("name LIKE '%노%'", ["b 노래"]),
        ("name NOT LIKE '%노%'", ["d 인사", "a 벌칙", "c 게임"]),
        ("name LIKE 'c%'", ["c 게임"]),
        ("name LIKE '%인사'", ["d 인사"]),
        ("instr(quote, '말 ') > 0", ["a 벌칙", "b 노래"]),
        # 숫자: 같다, 같지 않다, 크다, 작다, 크거나 같다, 작거나 같다
        ('"lines.last" = 3', ["a 벌칙"]),
        ('"lines.last" != 3', ["d 인사", "c 게임", "b 노래"]),
        ("start > 8", ["b 노래"]),
        ("start < 2", ["d 인사"]),
        ('"lines.first" >= 5', ["c 게임", "b 노래"]),
        ('"end" <= 5.5', ["d 인사", "a 벌칙"]),
        ('"lines.last" - "lines.first" >= 1', ["a 벌칙", "b 노래"]),
        # 참·거짓과 판정
        ("used = 1", ["a 벌칙"]),
        ("used = 0", ["b 노래"]),
        ("used IS NULL", ["d 인사", "c 게임"]),
        ("used IS NOT 0", ["d 인사", "a 벌칙", "c 게임"]),
        ("highlight = 1", ["a 벌칙", "c 게임", "b 노래"]),
        ("highlight = 0", ["d 인사"]),
        ("unknown = 1", ["d 인사"]),
        # 여러 값: 들어 있다, 들어 있지 않다
        ("has(people, '가짜A')", ["a 벌칙", "b 노래"]),
        ("NOT has(people, '가짜A')", ["d 인사", "c 게임"]),
        ("has(people, '가짜B')", ["b 노래"]),
        ("has(memory, '가짜A')", ["a 벌칙"]),
        # 비어 있다, 비어 있지 않다
        ("is_empty(people)", ["d 인사", "c 게임"]),
        ("NOT is_empty(people)", ["a 벌칙", "b 노래"]),
        ("is_empty(quote)", ["d 인사", "c 게임"]),
        # 그리고·또는 묶음을 겹쳐 쓰기
        (
            "(has(people, '가짜A') AND used = 1) OR (is_empty(people) AND NOT name LIKE '%게임%')",
            ["d 인사", "a 벌칙"],
        ),
        (
            "has(people, '가짜A') AND (used = 0 OR (start = 2 AND highlight = 1))",
            ["a 벌칙", "b 노래"],
        ),
    ],
)
def test_conditions(tmp_path: Path, sample: Path, where: str, expected: list[str]) -> None:
    rt, sid = make(tmp_path, sample)
    assert names(rt, sid, where) == expected


def test_order_by_many_columns(tmp_path: Path, sample: Path) -> None:
    rt, sid = make(tmp_path, sample)
    assert names(rt, sid, "1", "has(people, '가짜A') DESC, used IS NULL, used, start DESC") == [
        "b 노래",
        "a 벌칙",
        "c 게임",
        "d 인사",
    ]


def test_values_are_raw_values(tmp_path: Path, sample: Path) -> None:
    rt, sid = make(tmp_path, sample)
    raw = {
        c["name"]: c
        for c in json.loads(rt.write_raw(sid).path.read_text(encoding="utf-8"))["candidates"]
    }
    # SELECT *: raw의 key는 raw의 값 그대로다(목록은 목록, 묶음은 묶음, 참·거짓은 참·거짓).
    every = rt.filter_candidates(sid, "SELECT * FROM candidates").candidates
    assert len(every) == 4
    for got in every:
        want = raw[got["name"]]
        assert {k: got[k] for k in want} == want
    picked = rt.filter_candidates(
        sid,
        "SELECT name, people, used, highlight, lines, sections, measures, chat FROM candidates WHERE name = 'b 노래'",
    ).candidates
    b = raw["b 노래"]
    assert picked == [{k: b[k] for k in picked[0]}]
    assert picked[0]["people"] == ["가짜A", "가짜B"] and picked[0]["used"] is False


def test_dotted_and_computed_columns(tmp_path: Path, sample: Path) -> None:
    rt, sid = make(tmp_path, sample)
    got = rt.filter_candidates(
        sid,
        """SELECT c.name, "lines.first", "measures.chatters",
                  "sections.무슨 일", "end" - start AS length,
                  (SELECT count(*) FROM chat WHERE time - 25 BETWEEN c.start AND c."end") AS chat_count,
                  (SELECT count(*) FROM transcript t WHERE t.number BETWEEN "lines.first" AND "lines.last") AS said
           FROM candidates c WHERE name IN ('a 벌칙', 'b 노래') ORDER BY start""",
    ).candidates
    assert got == [
        {
            "name": "a 벌칙",
            "lines": {"first": 2},
            "measures": {"chatters": 2},
            "sections": {"무슨 일": "일 a 벌칙"},
            "length": 3.5,
            "chat_count": 1,
            "said": 2,
        },
        {
            "name": "b 노래",
            "lines": {"first": 6},
            "measures": {"chatters": 2},  # 0~30초 창이 b의 구간에도 걸친다
            "sections": {"무슨 일": "일 b 노래"},
            "length": 5.5,
            "chat_count": 0,
            "said": 3,
        },
    ]


def test_columns_follow_template(tmp_path: Path, sample: Path) -> None:
    rt, sid = make(tmp_path, sample)
    template = rt.workspace.candidate_template_path()
    template.write_text(template.read_text(encoding="utf-8") + "\n## 새 칸\n", encoding="utf-8")
    got = rt.filter_candidates(sid, 'SELECT "sections.새 칸" FROM candidates LIMIT 1')
    assert got.candidates == [{"sections": {"새 칸": ""}}]


def test_follows_edits_without_write_raw(tmp_path: Path, sample: Path) -> None:
    rt, sid = make(tmp_path, sample)
    rt.write_filter("쓴 것", "SELECT name FROM candidates WHERE used = 1 ORDER BY name")
    rt.run_filter(sid, "쓴 것")
    rt.mark_used(sid, used=["c 게임"])
    rt.write_candidate(sid, dataclasses.replace(rt.read_candidate(sid, "d 인사"), used=None))
    made = rt.run_filter(sid, "쓴 것")
    got = json.loads(made.path.read_text(encoding="utf-8"))
    assert [c["name"] for c in got["candidates"]] == ["a 벌칙", "c 게임"]
    raw = json.loads((made.path.parent.parent / "raw.json").read_text(encoding="utf-8"))
    assert {c["name"]: c["used"] for c in raw["candidates"]}["c 게임"] is True


@pytest.mark.parametrize(
    ("sql", "message"),
    [
        ("DELETE FROM candidates", "읽기 전용"),
        ("INSERT INTO chat VALUES (1, 'a', 'b', NULL)", "읽기 전용"),
        ("DROP TABLE candidates", "읽기 전용"),
        ("ATTACH DATABASE 'other.db' AS other", "읽기 전용"),
        ("PRAGMA query_only = OFF", "읽기 전용"),
        ("SELECT 1; DELETE FROM candidates", "SQL 오류"),
        ("SELECT nope FROM candidates", "no such column: nope"),
        ('SELECT "sections.tags" FROM candidates', 'no such column: "sections.tags"'),
        ("SELEC name FROM candidates", "syntax error"),
    ],
)
def test_rejects_and_explains(tmp_path: Path, sample: Path, sql: str, message: str) -> None:
    rt, sid = make(tmp_path, sample)
    rt.write_filter("틀림", sql)
    with pytest.raises(ValueError, match=message):
        rt.run_filter(sid, "틀림")
    assert not (tmp_path / "ws" / "sources" / sid / "filtered").exists()
    assert len(rt.filter_candidates(sid, "SELECT name FROM candidates").candidates) == 4
    assert not Path("other.db").exists()


@pytest.mark.parametrize(
    ("column", "instead", "sql"),
    [
        ("tags", "group", "SELECT name FROM candidates WHERE has(tags, '벌칙')"),
        ("tags", "group", "SELECT c.name FROM candidates c WHERE has(c.tags, '벌칙')"),
        ("tags", "group", 'SELECT "tags" FROM candidates'),
        ("scores", "highlight", 'SELECT name FROM candidates WHERE "scores.웃김/수위" >= 2'),
        ("categories", "highlight", 'SELECT name FROM candidates WHERE "categories.케미" >= 2'),
        ("categories", "highlight", 'SELECT c."categories.케미" FROM candidates c'),
        ("no_match", "unknown", "SELECT name FROM candidates WHERE no_match IS NOT NULL"),
        ("rank", "start", "SELECT name FROM candidates ORDER BY rank"),
    ],
)
def test_gone_columns_stop_and_tell_what_to_use(
    tmp_path: Path, sample: Path, column: str, instead: str, sql: str
) -> None:
    """점수와 tag를 부르는 옛 filter: 0개를 내지 않고 멈추고, 파일은 그대로 둔다(CONTRACT_VERSION 9)."""
    rt, sid = make(tmp_path, sample)
    rt.write_filter("옛 것", sql)
    for run in (lambda: rt.run_filter(sid, "옛 것"), lambda: rt.filter_candidates(sid, sql)):
        with pytest.raises(ValueError, match=f"없는 열이에요: {column}. 대신 쓸 것: .*{instead}"):
            run()
    assert rt.read_filter("옛 것") == sql + "\n"
    assert not (tmp_path / "ws" / "sources" / sid / "filtered").exists()


def test_endless_sql_is_cut(tmp_path: Path, sample: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rt, sid = make(tmp_path, sample)
    monkeypatch.setattr(importlib.import_module("konuri.runtime.query"), "TIME_LIMIT", 0.2)
    with pytest.raises(ValueError, match="끝나지 않았어요"):
        rt.filter_candidates(
            sid,
            "WITH RECURSIVE r(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM r) SELECT count(*) FROM r",
        )


def test_old_candidates_and_no_chat(tmp_path: Path, sample: Path) -> None:
    # 나오는 사람 칸이 없던 옛 candidate, chat이 없는 source, candidate가 없는 source에서도 돈다.
    rt = runtime(tmp_path, FakeEngine(count=10))
    sid = source(rt, sample, streamer=None)
    empty = rt.filter_candidates(sid, 'SELECT name, "sections.무슨 일" FROM candidates')
    assert (empty.candidates, empty.total) == ([], 0)
    rt.write_candidate(sid, cand("옛 것", 2, 3))
    path = rt.workspace.candidate_path(sid, "옛 것")
    assert "people:" not in path.read_text(encoding="utf-8")
    got = rt.filter_candidates(
        sid,
        "SELECT name, people, (SELECT count(*) FROM chat) AS chat_count FROM candidates WHERE is_empty(people)",
    )
    assert got.candidates == [{"name": "옛 것", "people": [], "chat_count": 0}]


def test_mcp_filter_tools(tmp_path: Path, sample: Path) -> None:
    rt, sid = make(tmp_path, sample)

    def content(result: Any) -> Any:
        assert not result.is_error, result
        return result.structured_content

    async def go() -> None:
        async with Client(build_server(rt)) as client:
            sql = "SELECT name, quote FROM candidates WHERE has(people, '가짜A')"
            await client.call_tool("write_filter", {"name": "벌칙", "sql": sql})
            assert content(await client.call_tool("list_filters", {})) == {"result": ["벌칙"]}
            read = content(await client.call_tool("read_filter", {"name": "벌칙"}))
            assert read == {"result": sql + "\n"}
            # 돌리는 도구는 결과 파일의 자리와 개수만 돌려준다.
            ran = content(await client.call_tool("run_filter", {"source_id": sid, "name": "벌칙"}))
            assert set(ran) == {"path", "candidates", "total"}
            assert (ran["candidates"], ran["total"]) == (2, 4)
            assert ran["path"].endswith("filtered/벌칙.json")
            await client.call_tool(
                "write_filter", {"name": "틀림", "sql": "SELECT nope FROM candidates"}
            )
            wrong = await client.call_tool("run_filter", {"source_id": sid, "name": "틀림"})
            assert wrong.is_error and "no such column: nope" in str(wrong.content)

    asyncio.run(go())


def test_rename_filter(tmp_path: Path) -> None:
    rt = Runtime(tmp_path / "ws")
    rt.write_filter("a", "SELECT 1")
    rt.write_filter("b", "SELECT 2")
    rt.rename_filter("a", "c")
    assert rt.list_filters() == ["b", "c"] and rt.read_filter("c") == "SELECT 1\n"
    for old, new in [("c", "b"), ("없음", "d"), ("c", "../d"), ("../c", "d")]:
        with pytest.raises(ValueError):
            rt.rename_filter(old, new)
    assert rt.read_filter("b") == "SELECT 2\n"
