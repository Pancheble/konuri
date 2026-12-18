"""raw: 원고 하나에서 찾은 것을 담은 JSON 하나. 런타임의 공개 인터페이스에서 넣고 나온 파일을 본다.

내용은 모두 가짜다(실제 시청자, 스트리머, 받아쓰기·채팅의 글을 넣지 않는다).
"""

import asyncio
import dataclasses
import json
from pathlib import Path
from typing import Any

from mcp.client import Client
from test_memory import person, source
from test_runtime import FakeEngine, runtime

from konuri.contract import (
    CONTRACT_VERSION,
    Candidate,
    ChatMessage,
    LineRange,
    MemoryPlace,
    SummaryNode,
)
from konuri.contract.workspace import CHAT_FILE
from konuri.mcp import build_server
from konuri.runtime import Runtime

# 가짜 엔진의 받아쓰기: 줄 n은 "말 {n-1}", 시각 2(n-1)초 ~ 2(n-1)+1.5초.


def cand(name: str, first: int, last: int, why: str = "웃김", **kw: Any) -> Candidate:
    body = f"## 무슨 일\n일 {name}\n## 왜 재미있나\n{why}\n## 근거\n채팅\n## 앞뒤\n없음"
    return Candidate(name, LineRange(first, last), body, **kw)


def raw(rt: Runtime, sid: str) -> dict[str, Any]:
    return json.loads(rt.write_raw(sid).path.read_text(encoding="utf-8"))


def test_raw_holds_everything_found(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine(count=10))
    sid = source(rt, sample)
    folder = tmp_path / "ws" / "sources" / sid
    chat = [
        ChatMessage(30.0, "가짜1", "늦은 반응"),  # 장면 시각 5초: a 안
        ChatMessage(3.0, "가짜2", "후원", 1000),  # 후원은 당기지 않는다: a 안
        ChatMessage(3.0, "가짜3", "이른 채팅"),  # 장면 시각 -22초: 어디에도 없다
        ChatMessage(35.5, "가짜1", "또 반응"),  # 장면 시각 10.5초: b 안
    ]
    (folder / CHAT_FILE).write_text(
        "".join(json.dumps(dataclasses.asdict(m), ensure_ascii=False) + "\n" for m in chat),
        encoding="utf-8",
    )
    rt.write_memory(sid, MemoryPlace.SOURCE, person("가짜A"))
    rt.write_memory(sid, MemoryPlace.STREAMER, person("곰 습관"))
    rt.write_memory(sid, MemoryPlace.EDITOR, person("편집 기준"))
    rt.write_memory(sid, MemoryPlace.SOURCE, person("안 가리킴"))
    why = "[[가짜A]]와 [[곰 습관]], [[편집 기준]], [[없는 문서]], [[c]]"
    rt.write_candidate(
        sid,
        cand(
            "a", 2, 3, why, tags=["벌칙"], scores={"웃김/수위": 2}, people=["가짜A"], quote="말 1"
        ),
    )
    rt.write_candidate(sid, cand("b", 6, 6, "[[가짜A]]", scores={"케미/합방 티키타카": 1}))
    rt.write_candidate(sid, cand("c", 5, 5, tags=["벌칙", "노래"], no_match="맞는 것 없음"))
    rt.write_candidate(sid, cand("d", 1, 1, "모름"))  # 까닭 모름
    rt.mark_used(sid, used=["a"], dropped=["b"])
    rt.rank_candidates(sid, ["a"])
    (folder / "candidates" / "깨진.md").write_text("머리가 없는 파일\n", encoding="utf-8")
    rt.write_node(sid, SummaryNode("p1", "앞", LineRange(1, 5)))
    rt.write_node(sid, SummaryNode("p2", "뒤", LineRange(6, 10)))
    rt.write_node(sid, SummaryNode("root", "전체", LineRange(1, 10), ["p1", "p2"]))

    made = rt.write_raw(sid)
    assert (made.path, made.candidates, made.highlights) == (folder / "raw.json", 4, 1)
    got = raw(rt, sid)

    assert got["version"] == CONTRACT_VERSION
    assert got["made_at"].endswith("+00:00")
    assert got["source"]["id"] == sid and got["source"]["streamer"] == "곰"
    assert got["source"]["kind"] == "file" and got["source"]["duration"] == 0.5  # 소리 파일 길이
    assert got["counts"] == {"candidates": 4, "highlights": 1, "unknown": 1}
    assert got["tags"] == {"벌칙": 2, "노래": 1}
    assert got["broken"] == ["깨진.md"]

    item = next(i for i in got["rubric"] if i["name"] == "수위")
    assert item["category"] == "웃김" and item["meaning"]
    assert list(item["levels"]) == ["0", "1", "2", "3"]

    assert got["flow"]["top"] == ["root"]
    assert [n["id"] for n in got["flow"]["nodes"]] == ["root", "p1", "p2"]
    assert got["flow"]["nodes"][1] == {
        "id": "p1",
        "summary": "앞",
        "lines": {"first": 1, "last": 5},
        "children": [],
        "start": 0.0,
        "end": 9.5,
    }

    # 후보 전부가 시작 시각 순이다(1점, 맞는 항목 없음, 까닭 모름도).
    by = {c["name"]: c for c in got["candidates"]}
    assert [c["name"] for c in got["candidates"]] == ["d", "a", "c", "b"]
    a = by["a"]
    assert (a["start"], a["end"], a["lines"]) == (2.0, 5.5, {"first": 2, "last": 3})
    assert (a["tags"], a["scores"], a["quote"], a["people"]) == (
        ["벌칙"],
        {"웃김/수위": 2},
        "말 1",
        ["가짜A"],
    )
    assert (a["rank"], a["used"], by["b"]["used"]) == (1, True, False)
    assert a["sections"] == {"무슨 일": "일 a", "왜 재미있나": why, "근거": "채팅", "앞뒤": "없음"}
    assert (a["categories"], a["highlight"], a["unknown"]) == ({"웃김": 2}, True, False)
    assert (by["b"]["categories"], by["b"]["highlight"]) == ({"케미": 1}, False)
    assert (by["c"]["no_match"], by["d"]["unknown"]) == ("맞는 것 없음", True)
    assert a["node"] == "p1" and by["b"]["node"] == "p2"
    assert [x["number"] for x in a["transcript"]] == [2, 3]
    assert a["transcript"][0] == {
        "number": 2,
        "start": 2.0,
        "end": 3.5,
        "text": "말 1",
        "speaker": None,
        "uncertain": False,
    }
    assert [w["start"] for w in a["windows"]] == [0.0]
    assert a["measures"] == rt.read_candidate(sid, "a").measures  # 구간 전체에서 잰 숫자
    assert [m["text"] for m in a["chat"]] == ["늦은 반응", "후원"]  # 시각은 원문 그대로
    assert a["chat"][0]["time"] == 30.0 and a["chat"][1]["amount"] == 1000
    assert [m["text"] for m in by["b"]["chat"]] == ["또 반응"]
    assert by["d"]["chat"] == []
    assert a["memory"] == ["가짜A", "곰 습관", "없는 문서", "편집 기준"]
    assert a["candidate_links"] == ["c"]

    # 가리키는 메모리 문서는 어느 자리에 있든 한 번씩만 들어간다. 찾지 못한 이름은 따로 적는다.
    assert sorted((m["place"], m["name"]) for m in got["memory"]) == [
        ("editor", "편집 기준"),
        ("source", "가짜A"),
        ("streamer", "곰 습관"),
    ]
    doc = next(m for m in got["memory"] if m["name"] == "가짜A")
    assert set(doc) == {"place", "name", "kind", "description", "body", "source"}
    assert doc["kind"] == "person" and doc["body"].startswith("## 누구인가")
    assert got["missing_memory"] == ["없는 문서"]

    # 후보를 고치거나 템플릿의 칸을 바꾸면 다시 만든 raw가 따라 바뀐다. 직접 고친 raw는 통째로 덮어쓴다.
    made.path.write_text("{}", encoding="utf-8")
    rt.write_candidate(sid, cand("a", 2, 4, scores={"웃김/수위": 3}))
    template = tmp_path / "ws" / "templates" / "candidate.md"
    template.write_text(template.read_text(encoding="utf-8") + "## 한 줄\n", encoding="utf-8")
    again = {c["name"]: c for c in raw(rt, sid)["candidates"]}
    assert again["a"]["scores"] == {"웃김/수위": 3} and again["a"]["lines"]["last"] == 4
    assert list(again["a"]["sections"]) == ["무슨 일", "왜 재미있나", "근거", "앞뒤", "한 줄"]
    assert again["a"]["sections"]["한 줄"] == ""


def test_raw_from_a_stage_1_workspace(tmp_path: Path, sample: Path) -> None:
    """1단계에서 만든 작업 폴더: 나오는 사람이 없는 옛 후보, 채팅·요약 나무·메모리가 없는 원고."""
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample, streamer=None)
    old = "---\nname: 옛 후보\nlines: 2~2\nscores: 웃김/수위=2\n---\n\n## 무슨 일\n일\n"
    folder = tmp_path / "ws" / "sources" / sid / "candidates"
    folder.mkdir(parents=True)
    (folder / "옛 후보.md").write_text(old, encoding="utf-8")

    got = raw(rt, sid)
    assert got["source"]["streamer"] is None
    assert got["flow"] == {"top": [], "nodes": []}
    (c,) = got["candidates"]
    assert (c["name"], c["people"], c["chat"], c["node"]) == ("옛 후보", [], [], None)
    assert c["sections"]["무슨 일"] == "일" and c["sections"]["왜 재미있나"] == ""
    assert c["transcript"][0]["number"] == 2
    assert (got["memory"], got["missing_memory"], got["broken"]) == ([], [], [])


def test_mcp_write_raw_gives_only_place_and_counts(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    rt.write_candidate(sid, cand("a", 1, 1, scores={"웃김/수위": 2}))

    async def go() -> dict[str, Any]:
        async with Client(build_server(rt)) as client:
            result = await client.call_tool("write_raw", {"source_id": sid})
            assert not result.is_error, result
            return result.structured_content or {}

    got = asyncio.run(go())
    assert set(got) == {"path", "candidates", "highlights"}
    assert (got["candidates"], got["highlights"]) == (1, 1)
    assert Path(got["path"]).name == "raw.json"
