"""후보 저장소: 템플릿 검사, 줄 범위와 인용, 채점 기준과 점수, 태그, 잰 숫자, 목록. 런타임의 공개 인터페이스에서 본다.

이름은 모두 가짜다(실제 시청자 아이디나 닉네임을 넣지 않는다).
"""

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from mcp.client import Client
from test_memory import person, source
from test_runtime import FakeEngine, runtime

from konuri.contract import Candidate, LineRange, MemoryPlace, TagCount
from konuri.contract.workspace import MEASURES_FILE
from konuri.mcp import build_server
from konuri.runtime import Runtime

BODY = """## 무슨 일
벌칙으로 노래를 부름
## 왜 재미있나
[[가짜A]]가 계속 놀림
## 근거
채팅이 몰림
## 앞뒤
[[내기]]에서 이어짐"""


def cand(name: str = "벌칙 노래", first: int = 2, last: int = 3, **kw: Any) -> Candidate:
    return Candidate(name, LineRange(first, last), kw.pop("body", BODY), **kw)


def test_write_and_read_candidate(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    rt.write_memory(sid, MemoryPlace.SOURCE, person("가짜A"))
    got = rt.write_candidate(
        sid, cand(tags=["벌칙"], scores={"웃김/수위": 1, "웃김/리액션·귀여움": 2}, quote="말 1")
    )
    assert (got.start, got.end) == (2.0, 5.5)  # 줄 번호를 시각으로 바꾼다
    assert got.categories == {"웃김": 2}  # 큰 갈래는 작은 항목 가운데 가장 높은 것
    assert got.missing_links == ["내기"]  # 없는 문서는 받되 알려 준다
    path = tmp_path / "ws" / "sources" / sid / "candidates" / "벌칙 노래.md"
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\nname: 벌칙 노래\nlines: 2~3\ntime: 0:00:02~0:00:06\n")
    assert "scores: 웃김/수위=1, 웃김/리액션·귀여움=2" in text
    assert rt.read_candidate(sid, "벌칙 노래") == got
    # 다른 후보를 가리키는 것도 연결이다.
    other = rt.write_candidate(sid, cand("내기", 4, 4))
    assert rt.read_candidate(sid, "벌칙 노래").missing_links == []
    assert other.missing_links == []


def test_candidate_is_checked(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    with pytest.raises(ValueError) as e:
        rt.write_candidate(
            sid,
            cand(
                body="## 무슨 일\n노래\n## 왜 재미있나\n\n## 근거\n채팅",
                last=9,
                scores={"웃김/없는 항목": 2, "사건/방송 사고·버그": 4},
            ),
        )
    told = str(e.value)
    assert "'## 왜 재미있나'" in told and "'## 앞뒤'" in told and "'## 무슨 일'" not in told
    assert "줄은 1~5번까지" in told
    assert "채점 기준에 없는 항목이에요: 웃김/없는 항목" in told
    assert "점수는 0~3이에요: 사건/방송 사고·버그 4" in told
    with pytest.raises(ValueError, match="인용이 줄 2~3 원문에 없어요: 말 4. 그 말은 줄 5에"):
        rt.write_candidate(sid, cand(quote="말 4"))
    with pytest.raises(ValueError, match="점수를 비워"):
        rt.write_candidate(sid, cand(scores={"웃김/수위": 1}, no_match="노래 실력"))
    with pytest.raises(ValueError, match="태그"):
        rt.write_candidate(sid, cand(tags=["벌칙, 노래"]))
    assert rt.list_candidates(sid) == []
    # "모름"이면 받고, 까닭 모름은 점수 없이, 맞는 항목이 없으면 그 말을 적는다.
    unknown = BODY.replace("[[가짜A]]가 계속 놀림", "모름")
    assert rt.write_candidate(sid, cand("a", body=unknown)).categories == {}
    assert rt.write_candidate(sid, cand("b", no_match="노래 실력")).no_match == "노래 실력"


def test_template_and_rubric_are_files_the_editor_changes(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    templates = tmp_path / "ws" / "templates"
    assert (templates / "candidate.md").read_text(encoding="utf-8").count("\n## ") == 4
    (templates / "candidate.md").write_text("## 한 줄\n", encoding="utf-8")
    rt.write_candidate(sid, cand(body="## 한 줄\n노래"))
    with pytest.raises(ValueError, match="'## 한 줄'"):
        rt.write_candidate(sid, cand("x"))
    # 기본 채점 기준: 큰 갈래 넷 아래 항목마다 파일 하나. 편집자가 더하면 항목이 는다.
    rubric = rt.read_rubric()
    assert {i.category for i in rubric} == {"웃김", "사건", "케미", "이야기"}
    수위 = (templates / "rubric" / "웃김" / "수위.md").read_text(encoding="utf-8")
    assert all(f"## {n}" in 수위 for n in range(4))
    # 0~3 단계의 문장은 항목마다 다르다
    리액션 = (templates / "rubric" / "웃김" / "리액션·귀여움.md").read_text(encoding="utf-8")
    assert 수위.split("## 2")[1] != 리액션.split("## 2")[1]
    (templates / "rubric" / "웃김" / "벌칙.md").write_text("# 벌칙\n", encoding="utf-8")
    (templates / "rubric" / "사건" / "방송 사고·버그.md").unlink()
    rt.write_candidate(sid, cand("y", body="## 한 줄\n노래", scores={"웃김/벌칙": 3}))
    with pytest.raises(ValueError, match="채점 기준에 없는 항목"):
        rt.write_candidate(sid, cand("z", body="## 한 줄\n노래", scores={"사건/방송 사고·버그": 1}))
    assert "웃김/벌칙" in {f"{i.category}/{i.name}" for i in Runtime(tmp_path / "ws").read_rubric()}


def test_list_filters_and_orders(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    # 잰 숫자: 30초 창마다. 후보 구간과 겹치는 창을 모은다.
    rows = [
        {"start": 0, "end": 30, "chatters": 30, "chatters_usual": 10.0, "donations": 1,
         "donations_usual": 0.0, "donation_amount": 1000, "donation_size_usual": None,
         "loudness": -10.0, "loudness_usual": -20.0},
    ]  # fmt: skip
    (tmp_path / "ws" / "sources" / sid / MEASURES_FILE).write_text(
        "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8"
    )
    a = rt.write_candidate(sid, cand("a", 1, 1, tags=["노래"], scores={"웃김/수위": 2}))
    assert a.measures == {
        "chatters": 30, "chat_surge": 3.0, "donations": 1, "donation_amount": 1000,
        "loudness": -10.0, "loudness_surge": 10.0,
    }  # fmt: skip
    rt.write_candidate(sid, cand("b", 2, 2, tags=["벌칙"], scores={"케미/합방 티키타카": 3}))
    rt.write_candidate(
        sid, cand("c", 3, 3, tags=["벌칙", "노래"], scores={"웃김/리액션·귀여움": 2})
    )
    rt.write_candidate(sid, cand("d", 4, 4, tags=["벌칙"]))  # 까닭 모름

    def names(**kw: Any) -> list[str]:
        return [c.name for c in rt.list_candidates(sid, **kw)]

    assert names() == ["b", "a", "c", "d"]  # 큰 갈래 점수 순, 점수 없는 것은 뒤
    assert names(tag="벌칙") == ["b", "c", "d"]
    assert names(item="웃김") == ["a", "c"]
    assert names(item="웃김/리액션·귀여움") == ["c"]
    assert names(min_score=3) == ["b"]
    with pytest.raises(ValueError, match="잰 숫자는"):
        rt.list_candidates(sid, by="없음")


def test_tags_count_here_and_past_sources(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    old = source(rt, sample)
    rt.write_candidate(old, cand("a", tags=["벌칙", "마크"]))
    copy = tmp_path / f"copy{sample.suffix}"
    copy.write_bytes(sample.read_bytes())
    sid = source(rt, copy)
    rt.write_candidate(sid, cand("b", tags=["벌칙"]))
    rt.write_candidate(sid, cand("c", tags=["벌칙", "노래"]))
    assert rt.read_tags(sid) == [
        TagCount("벌칙", 2, 1),
        TagCount("노래", 1, 0),
        TagCount("마크", 0, 1),
    ]
    copy2 = tmp_path / f"copy2{sample.suffix}"
    copy2.write_bytes(sample.read_bytes())
    stranger = source(rt, copy2, "다른 사람")  # 다른 스트리머의 태그는 안 센다
    assert rt.read_tags(stranger) == []


def test_editor_edits_are_not_overwritten(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    rt.write_candidate(sid, cand(tags=["벌칙"]))
    path = tmp_path / "ws" / "sources" / sid / "candidates" / "벌칙 노래.md"
    path.write_text(
        path.read_text(encoding="utf-8").replace("tags: 벌칙", "tags: 벌칙, 편집자"),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="직접 고쳤어요.*read_candidate"):
        rt.write_candidate(sid, cand())
    with pytest.raises(ValueError, match="직접 고쳤어요"):
        rt.delete_candidate(sid, "벌칙 노래")
    got = rt.read_candidate(sid, "벌칙 노래")
    assert got.tags == ["벌칙", "편집자"]
    rt.write_candidate(sid, got)  # 다시 읽은 뒤에는 쓸 수 있다
    rt.delete_candidate(sid, "벌칙 노래")
    with pytest.raises(ValueError, match="없는 후보"):
        rt.read_candidate(sid, "벌칙 노래")


def test_candidates_through_mcp(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)

    async def go() -> None:
        async with Client(build_server(rt)) as client:
            c = {"name": "a", "lines": {"first": 2, "last": 3}, "body": BODY}
            c["scores"] = {"웃김/수위": 2}
            got = await client.call_tool("write_candidate", {"source_id": sid, "candidate": c})
            assert not got.is_error, got
            bad = await client.call_tool(
                "write_candidate", {"source_id": sid, "candidate": {**c, "scores": {"x/y": 1}}}
            )
            assert bad.is_error and "채점 기준에 없는 항목" in str(bad.content)
            listed = await client.call_tool("list_candidates", {"source_id": sid, "item": "웃김"})
            assert not listed.is_error and '"categories"' in str(listed.content)
            for tool in ("read_rubric", "read_tags", "read_candidate", "delete_candidate"):
                args: dict[str, Any] = {} if tool == "read_rubric" else {"source_id": sid}
                if tool in ("read_candidate", "delete_candidate"):
                    args["name"] = "a"
                assert not (await client.call_tool(tool, args)).is_error, tool

    asyncio.run(go())
