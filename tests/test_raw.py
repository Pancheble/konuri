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
from konuri.contract.workspace import CAPTURES_DIR, CHAT_FILE
from konuri.mcp import build_server
from konuri.runtime import Runtime

# 가짜 엔진의 받아쓰기: 줄 n은 "말 {n-1}", 시각 2(n-1)초 ~ 2(n-1)+1.5초.


def cand(name: str, first: int, last: int, why: str = "웃김", **kw: Any) -> Candidate:
    body = f"## 무슨 일\n일 {name}\n## 왜 재미있나\n{why}\n## 근거\n채팅\n## 앞뒤\n없음"
    return Candidate(name, LineRange(first, last), body, **kw)


def raw(rt: Runtime, sid: str) -> dict[str, Any]:
    return json.loads(rt.write_raw(sid).path.read_text(encoding="utf-8"))


def follow(folder: Path, path: str, ranges: list[dict[str, int]]) -> list[dict[str, Any]]:
    """raw가 가리키는 줄 번호 범위를 따라 원고 폴더의 파일에서 그 줄을 읽는다."""
    rows = (folder / path).read_text(encoding="utf-8").splitlines()
    return [json.loads(rows[n - 1]) for r in ranges for n in range(r["first"], r["last"] + 1)]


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
    rt.write_candidate(sid, cand("d", 1, 1, "모름", unsure=True))  # 까닭 모름
    rt.mark_used(sid, used=["a"], dropped=["b"])
    rt.rank_candidates(sid, ["a"])
    rt.group_candidates(sid, {"벌칙 받기": ["a", "c"]})
    (folder / "candidates" / "깨진.md").write_text("머리가 없는 파일\n", encoding="utf-8")
    rt.write_node(sid, SummaryNode("p1", "앞", LineRange(1, 5)))
    rt.write_node(sid, SummaryNode("p2", "뒤", LineRange(6, 10)))
    rt.write_node(sid, SummaryNode("root", "전체", LineRange(1, 10), ["p1", "p2"]))
    (folder / CAPTURES_DIR).mkdir()
    for name in ["4-5-12", "2-3-12", "딴 그림"]:
        (folder / CAPTURES_DIR / f"{name}.png").write_bytes(b"")

    made = rt.write_raw(sid)
    assert (made.path, made.candidates) == (folder / "raw.json", 4)
    assert (made.highlights, made.unsure) == (3, 1)
    text = made.path.read_text(encoding="utf-8")
    assert text.startswith('{\n  "version"')  # 사람이 열어 보게 들여쓴다
    got = json.loads(text)

    assert got["version"] == CONTRACT_VERSION
    assert got["made_at"].endswith("+00:00")
    assert got["source"]["id"] == sid and got["source"]["streamer"] == "곰"
    assert got["source"]["kind"] == "file" and got["source"]["duration"] == 0.5  # 소리 파일 길이
    assert got["counts"] == {"candidates": 4, "highlights": 3, "unknown": 1}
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
    assert (by["b"]["categories"], by["b"]["highlight"]) == ({"케미": 1}, True)
    assert (by["d"]["highlight"], by["d"]["unknown"]) == (False, True)
    # editor가 넣어 달라고 하면 표시를 지운다.
    rt.accept_candidates(sid, ["d"])
    made = rt.write_raw(sid)
    assert (made.highlights, made.unsure) == (4, 0)
    assert [by[n]["group"] for n in "abcd"] == ["벌칙 받기", None, "벌칙 받기", None]
    assert (by["c"]["no_match"], by["d"]["unknown"]) == ("맞는 것 없음", True)
    assert a["node"] == "p1" and by["b"]["node"] == "p2"
    assert a["file"] == "candidates/a.md" and "body" not in a
    assert (folder / a["file"]).read_text(encoding="utf-8").endswith(a["sections"]["앞뒤"] + "\n")

    # 원고 폴더의 파일은 베끼지 않고 줄 번호 범위로 가리킨다. 따라가면 구간의 줄이 나온다.
    files = got["files"]
    assert files["transcript"] == {"path": "transcript.jsonl", "count": 10}
    assert files["chat"] == {"path": "chat.jsonl", "count": 4}
    assert files["measures"] == {"path": "measures.jsonl", "count": 1}
    assert files["audio"] == {"path": "media/audio.wav", "count": None}
    assert (files["clips"], files["captions"]) == (None, None)
    assert files["captures"] == [
        {
            "lines": {"first": first, "last": last},
            "image": f"captures/{first}-{last}-12.png",
            "times": f"captures/{first}-{last}-12.json",
        }
        for first, last in [(2, 3), (4, 5)]
    ]
    assert a["transcript"] == [{"first": 2, "last": 3}]
    said = follow(folder, files["transcript"]["path"], a["transcript"])
    assert [x["text"] for x in said] == ["말 1", "말 2"]
    assert follow(folder, files["measures"]["path"], a["windows"])[0]["start"] == 0.0
    assert a["measures"] == rt.read_candidate(sid, "a").measures  # 구간 전체에서 잰 숫자
    # 채팅은 25초 당긴 장면 시각, 후원은 시각 그대로로 런타임이 고른 줄이다. 이어지지 않으면 범위가 여럿이다.
    assert a["chat"] == [{"first": 1, "last": 2}]
    assert [m["text"] for m in follow(folder, CHAT_FILE, a["chat"])] == ["늦은 반응", "후원"]
    assert by["b"]["chat"] == [{"first": 4, "last": 4}]
    assert by["d"]["chat"] == [] and by["d"]["transcript"] == [{"first": 1, "last": 1}]
    assert a["memory"] == ["가짜A", "곰 습관", "없는 문서", "편집 기준"]
    assert a["candidate_links"] == ["c"]

    # 메모리 문서는 가리켜지지 않은 것까지 자리마다 다 들어간다. 찾지 못한 이름은 따로 적는다.
    assert sorted((m["place"], m["name"]) for m in got["memory"]) == [
        ("editor", "편집 기준"),
        ("source", "가짜A"),
        ("source", "안 가리킴"),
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

    # 구간 안의 채팅이 파일에서 이어지지 않으면(사이에 이른 채팅) 범위가 여럿이다.
    e = cand("e", 2, 6)
    rt.write_candidate(sid, dataclasses.replace(e, body=e.body + "\n## 한 줄\n가짜"))
    e = next(c for c in raw(rt, sid)["candidates"] if c["name"] == "e")
    assert e["chat"] == [{"first": 1, "last": 2}, {"first": 4, "last": 4}]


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
    assert (c["highlight"], c["group"], c["title"]) == (True, None, None)
    assert c["scores"] == {"웃김/수위": 2}
    assert c["sections"]["무슨 일"] == "일" and c["sections"]["왜 재미있나"] == ""
    assert c["transcript"] == [{"first": 2, "last": 2}]
    assert (got["files"]["chat"], got["files"]["captures"]) == (None, [])
    assert (got["memory"], got["missing_memory"], got["broken"]) == ([], [], [])


def test_raw_points_nowhere_for_a_candidate_outside_the_transcript(
    tmp_path: Path, sample: Path
) -> None:
    rt = runtime(tmp_path, FakeEngine(count=3))
    sid = source(rt, sample)
    folder = tmp_path / "ws" / "sources" / sid / "candidates"
    folder.mkdir(parents=True)
    old = "---\nname: 밖\nlines: 8~9\nscores: 웃김/수위=2\n---\n\n## 무슨 일\n일\n"
    (folder / "밖.md").write_text(old, encoding="utf-8")

    (c,) = raw(rt, sid)["candidates"]
    assert (c["start"], c["transcript"], c["windows"], c["chat"]) == (None, [], [], [])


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
    assert set(got) == {"path", "candidates", "highlights", "unsure"}
    assert (got["candidates"], got["highlights"], got["unsure"]) == (1, 1, 0)
    assert Path(got["path"]).name == "raw.json"
