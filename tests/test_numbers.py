"""number(ADR-0026): 언제 어떤 순서로 붙고, 무엇을 해도 바뀌지 않는지. 내용은 모두 가짜다."""

import asyncio
import dataclasses
import json
import os
from pathlib import Path
from typing import Any

import pytest
from mcp.client import Client
from test_memory import source
from test_raw import cand
from test_runtime import FakeEngine, runtime

from konuri.contract import LineRange, SummaryNode
from konuri.mcp import build_server
from konuri.runtime import Runtime


def make(tmp_path: Path, sample: Path) -> tuple[Runtime, str]:
    """시간 순으로 c, a, b(망설임). 아직 다 읽지 않았다."""
    rt = runtime(tmp_path, FakeEngine(count=10))
    sid = source(rt, sample)
    for name, line, unsure in [("a", 4, False), ("b", 6, True), ("c", 1, False)]:
        rt.write_candidate(sid, cand(name, line, line, unsure=unsure))
    return rt, sid


def read_all(rt: Runtime, sid: str) -> None:
    rt.write_node(sid, SummaryNode("p1", "가짜", LineRange(1, 10)))


def raw(rt: Runtime, sid: str) -> dict[str, Any]:
    return json.loads(rt.write_raw(sid).path.read_text(encoding="utf-8"))


def numbers(rt: Runtime, sid: str) -> dict[str, int | None]:
    return {c["name"]: c["number"] for c in raw(rt, sid)["candidates"]}


def sift(rt: Runtime, sid: str) -> None:
    rt.sift_candidates(sid, ["a", "c"], {"b": "겹침"})


def test_numbered_in_time_order_once_all_read_and_sifted(tmp_path: Path, sample: Path) -> None:
    rt, sid = make(tmp_path, sample)
    sift(rt, sid)  # 다 거르기는 했지만 읽지 않은 piece가 있다
    assert numbers(rt, sid) == {"a": None, "b": None, "c": None}
    read_all(rt, sid)
    rt.write_candidate(sid, cand("d", 8, 8))
    assert not rt.number_candidates(sid)  # d를 거르지 않았다
    rt.sift_candidates(sid, ["d"], {})
    assert numbers(rt, sid) == {"c": 1, "a": 2, "b": 3, "d": 4}
    got = rt.filter_candidates(sid, "SELECT name FROM candidates WHERE number >= 3 ORDER BY number")
    assert got.candidates == [{"name": "b"}, {"name": "d"}]


def test_number_never_changes_or_comes_back(tmp_path: Path, sample: Path) -> None:
    rt, sid = make(tmp_path, sample)
    read_all(rt, sid)
    sift(rt, sid)
    rt.write_candidate(sid, cand("맨 앞", 1, 1))  # 다 찾은 뒤에 더했다
    want = {"c": 1, "a": 2, "b": 3, "맨 앞": 4}
    assert numbers(rt, sid) == want

    rt.write_candidate(sid, cand("a", 3, 5, quote="말 3"))
    rt.title_candidates(sid, {"a": "가짜 제목"})
    rt.group_candidates(sid, {"벌칙": ["a", "b"]})
    rt.mark_used(sid, used=["a"], dropped=["c"])
    rt.accept_candidates(sid, ["b"])
    rt.sift_candidates(sid, ["맨 앞"], {})
    assert numbers(rt, sid) == want

    rt.delete_candidate(sid, "맨 앞")  # 가장 큰 것을 지워도 다시 쓰지 않는다
    again = runtime(tmp_path, FakeEngine(count=10))
    again.write_candidate(sid, cand("맨 앞", 1, 1))
    assert numbers(again, sid) == {"c": 1, "a": 2, "b": 3, "맨 앞": 5}


def test_old_source_gets_numbers_without_touching_the_rest(tmp_path: Path, sample: Path) -> None:
    """거르기가 없던 때 찾은 것: 편집자가 고친 글도 number 한 줄 말고는 그대로다. 붙이다 끊겨도 이어 붙인다."""
    rt, sid = make(tmp_path, sample)
    folder = rt.workspace.source_dir(sid)
    path = folder / "candidates" / "a.md"
    path.write_text(path.read_text(encoding="utf-8") + "\n편집자의 말\nnumber: 9\n", "utf-8")
    before = {p.name: p.read_text(encoding="utf-8") for p in (folder / "candidates").glob("*.md")}
    assert not rt.number_candidates(sid, unsifted=True)  # 다 읽지 않았다
    read_all(rt, sid)
    assert not rt.number_candidates(sid)
    assert rt.number_candidates(sid, unsifted=True)
    for name, n in {"c.md": 1, "a.md": 2, "b.md": 3}.items():
        now = (folder / "candidates" / name).read_text(encoding="utf-8")
        assert now == before[name].replace("\n---\n", f"\nnumber: {n}\n---\n", 1)
    with pytest.raises(ValueError):  # 편집자가 고친 것은 여전히 덮어쓰지 않는다
        rt.write_candidate(sid, cand("a", 4, 4))

    (folder / "last_number").unlink()  # c까지만 붙이고 꺼졌다
    for name in ("a.md", "b.md"):
        (folder / "candidates" / name).write_text(before[name], encoding="utf-8")
    assert rt.number_candidates(sid, unsifted=True)
    assert numbers(rt, sid) == {"c": 1, "a": 2, "b": 3}


def test_source_numbers_follow_the_order_added(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    files = [sample.with_name(f"{n}.wav") for n in "가나다라"]
    for f in files:
        f.write_bytes(sample.read_bytes())
    ids = [source(rt, f) for f in files[:3]]
    assert [raw(rt, s)["source"]["number"] for s in ids] == [1, 2, 3]
    source(rt, files[0])  # 다시 넣어도 그대로다
    assert raw(rt, ids[0])["source"]["number"] == 1

    # number가 없던 때 넣은 작업 폴더
    folder = rt.workspace.root / "sources"
    (folder / "last_number").unlink()
    for i, s in enumerate(ids):
        path = folder / s / "source.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        del data["number"]
        path.write_text(json.dumps(data), encoding="utf-8")
        os.utime(folder / s, (1000 + i, 1000 + i))  # 맥은 생긴 시각도 이리로 당겨진다
    assert [raw(rt, s)["source"]["number"] for s in reversed(ids)] == [3, 2, 1]
    assert rt.list_sources() and raw(rt, source(rt, files[3]))["source"]["number"] == 4


def test_agent_tools_do_not_show_number(tmp_path: Path, sample: Path) -> None:
    """찾는 절차가 받는 것은 그대로다(ADR-0012, ADR-0026)."""
    rt, sid = make(tmp_path, sample)
    read_all(rt, sid)
    sift(rt, sid)
    assert "number" not in dataclasses.asdict(rt.read_candidate(sid, "a"))
    assert "number" not in dataclasses.asdict(rt.read_source(sid))

    async def go() -> None:
        async with Client(build_server(rt)) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
            assert "number_candidates" not in tools
            for name in ("write_candidate", "read_candidate", "sift_candidates"):
                assert '"number":' not in tools[name].model_dump_json()

    asyncio.run(go())
