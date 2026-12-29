"""요약 나무, 편집자의 판정, 재료 검색. 모두 런타임의 공개 인터페이스에서 본다."""

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest
from test_runtime import FakeEngine, runtime, wait_done

from konuri.contract import Candidate, ChatMessage, LineRange, Source, SummaryNode
from konuri.contract.plugins import Fetched
from konuri.contract.workspace import CHAT_FILE
from konuri.materials import FileFetcher
from konuri.runtime import Runtime

# 가짜 엔진의 받아쓰기: 줄 n은 "말 {n-1}", 시각 2(n-1)초 ~ 2(n-1)+1.5초.


@pytest.fixture
def done(tmp_path: Path, sample: Path) -> tuple[Runtime, str]:
    rt = runtime(tmp_path, FakeEngine(count=10))
    job = wait_done(rt, rt.add_source(str(sample)).id)
    return rt, job.source_id


def cand(name: str, first: int, last: int, why: str = "웃김", **kw: Any) -> Candidate:
    body = f"## 무슨 일\n일 {name}\n## 왜 재미있나\n{why}\n## 근거\n채팅 | 몰림\n## 앞뒤\n없음"
    return Candidate(name, LineRange(first, last), body, **kw)


def test_summary_tree_any_depth_down_to_lines(tmp_path: Path, done: tuple[Runtime, str]) -> None:
    rt, sid = done
    rt.write_node(sid, SummaryNode("a", "앞", LineRange(1, 3)))
    rt.write_node(sid, SummaryNode("b", "가운데", LineRange(4, 6)))
    rt.write_node(sid, SummaryNode("c", "뒤", LineRange(7, 10)))
    rt.write_node(sid, SummaryNode("ab", "앞 묶음", LineRange(1, 6), ["a", "b"]))
    rt.write_node(sid, SummaryNode("root", "전체", LineRange(1, 10), ["ab", "c"]))

    again = runtime(tmp_path, FakeEngine())  # 다음 세션
    assert [n.id for n in again.descend(sid)] == ["root"]
    assert [n.id for n in again.descend(sid, "root")] == ["ab", "c"]
    assert [n.id for n in again.descend(sid, "ab")] == ["a", "b"]
    leaf = again.read_node(sid, "b")
    assert (leaf.summary, again.descend(sid, "b")) == ("가운데", [])
    assert [x.text for x in again.read_lines(sid, leaf.lines).lines] == ["말 3", "말 4", "말 5"]

    rt.write_node(sid, SummaryNode("b", "가운데 고침", LineRange(4, 6)))  # 같은 id면 덮어쓴다
    assert rt.read_node(sid, "b").summary == "가운데 고침"


def test_summary_tree_errors(done: tuple[Runtime, str]) -> None:
    rt, sid = done
    with pytest.raises(ValueError, match="1~10번.*줄 9~11"):
        rt.write_node(sid, SummaryNode("x", "넘침", LineRange(9, 11)))
    with pytest.raises(ValueError, match="없는 마디예요: 없음"):
        rt.write_node(sid, SummaryNode("x", "", LineRange(1, 2), ["없음"]))
    rt.write_node(sid, SummaryNode("a", "", LineRange(1, 5)))
    with pytest.raises(ValueError, match="자식 마디 a\\(줄 1~5\\)가 마디 x\\(줄 1~3\\) 밖"):
        rt.write_node(sid, SummaryNode("x", "", LineRange(1, 3), ["a"]))
    with pytest.raises(ValueError, match="파일 이름"):
        rt.write_node(sid, SummaryNode("../x", "", LineRange(1, 3)))
    with pytest.raises(ValueError, match="없는 마디"):
        rt.read_node(sid, "x")


def test_platform_source_gets_time_links(tmp_path: Path, sample: Path) -> None:
    class Chzzk:
        def can_fetch(self, location: str) -> bool:
            return location.startswith("https://chzzk.naver.com/")

        def fetch(self, source: Source, folder: Path) -> Fetched:
            return Fetched(media=sample)

    rt = Runtime(tmp_path / "ws", fetchers=[Chzzk(), FileFetcher()], extractor=FakeEngine())
    sid = wait_done(rt, rt.add_source("https://chzzk.naver.com/video/123").id).source_id
    got = rt.write_candidate(sid, cand("a", 3, 4, scores={"웃김/수위": 2}))
    assert got.link == "https://chzzk.naver.com/video/123?currentTime=4"
    raw = json.loads(rt.write_raw(sid).path.read_text(encoding="utf-8"))
    assert raw["candidates"][0]["link"] == "https://chzzk.naver.com/video/123?currentTime=4"


def test_editor_verdicts_stay_on_candidates(done: tuple[Runtime, str]) -> None:
    rt, sid = done
    rt.write_candidate(sid, cand("a", 1, 1, scores={"웃김/수위": 2}))
    rt.write_candidate(sid, cand("b", 2, 2, scores={"웃김/수위": 2}))
    rt.mark_used(sid, used=["a"], dropped=["b"])
    with pytest.raises(ValueError, match="없는 후보예요: 없음"):
        rt.mark_used(sid, used=["없음"])
    assert (rt.read_candidate(sid, "a").used, rt.read_candidate(sid, "b").used) == (True, False)
    # 후보를 고쳐 써도 편집자의 판정은 남는다. 표시는 unmarked로 지운다.
    assert rt.write_candidate(sid, cand("a", 1, 2, scores={"웃김/수위": 3})).used is True
    rt.mark_used(sid, unmarked=["a"])
    assert rt.read_candidate(sid, "a").used is None
    assert rt.read_memory_index(sid) == []  # 까닭은 에이전트가 편집자 메모리에 적는다


def test_search_transcript_and_chat(done: tuple[Runtime, str]) -> None:
    rt, sid = done
    found = rt.search(sid, "말3")  # 띄어쓰기는 가리지 않는다
    assert [(x.number, x.text) for x in found.lines] == [(4, "말 3")]
    assert found.chat == []  # 채팅이 없는 원고

    chat = [ChatMessage(1.0, "시청자", "ㅋㅋ 말 3 뭐임"), ChatMessage(9.0, "시청자", "ㄷㄷ")]
    rows = "".join(json.dumps(dataclasses.asdict(m), ensure_ascii=False) + "\n" for m in chat)
    (rt.workspace.source_dir(sid) / CHAT_FILE).write_text(rows, encoding="utf-8")
    assert rt.search(sid, "말 3").chat == chat[:1]
    with pytest.raises(ValueError, match="낱말"):
        rt.search(sid, " ")


def test_progress_tells_where_to_resume(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine(count=10), piece_tokens=30)  # 조각 5개, 조각마다 두 줄
    sid = wait_done(rt, rt.add_source(str(sample)).id).source_id
    start = rt.read_progress(sid)
    assert (start.pieces, start.next_piece, start.top_node) == (5, 1, None)
    rt.write_node(sid, SummaryNode("p1", "", LineRange(1, 2)))
    rt.write_candidate(sid, cand("읽다 끊긴 후보", 3, 4, scores={"웃김/수위": 2}))
    rt.write_candidate(sid, cand("까닭 모름", 1, 1, why="모름"))

    again = runtime(tmp_path, FakeEngine(), piece_tokens=30)  # 세션이 끊긴 뒤
    got = again.read_progress(sid)
    # 요약 마디가 없는 조각 2부터 읽는다. 그 조각에 적어 둔 후보를 알려 준다.
    assert (got.next_piece, got.next_candidates) == (2, ["읽다 끊긴 후보"])
    assert (got.candidates, got.unknown, got.grouped, got.titled) == (2, 1, 0, 0)
    for n in range(2, 6):
        again.write_node(sid, SummaryNode(f"p{n}", "", LineRange(2 * n - 1, 2 * n)))
    assert (again.read_progress(sid).next_piece, again.read_progress(sid).top_node) == (None, None)
    again.write_node(sid, SummaryNode("root", "", LineRange(1, 10), [f"p{n}" for n in range(1, 6)]))
    again.group_candidates(sid, {"끊긴 것": ["읽다 끊긴 후보"]})
    done = again.read_progress(sid)
    assert (done.top_node, done.grouped) == ("root", 1)


def test_node_cycle_is_an_error(done: tuple[Runtime, str]) -> None:
    rt, sid = done
    rt.write_node(sid, SummaryNode("a", "", LineRange(1, 5)))
    rt.write_node(sid, SummaryNode("b", "", LineRange(1, 5), ["a"]))
    with pytest.raises(ValueError, match="서로를 가리키게"):
        rt.write_node(sid, SummaryNode("a", "", LineRange(1, 5), ["b"]))
    assert [n.id for n in rt.descend(sid)] == ["b"]


def test_old_digest_files_are_left_alone(tmp_path: Path, done: tuple[Runtime, str]) -> None:
    """정리를 없앤 뒤(#114): 있던 작업 폴더의 정리 파일과 템플릿을 런타임이 지우지도 읽지도 않는다."""
    rt, sid = done
    folder = tmp_path / "ws" / "sources" / sid
    old = {
        folder / "digest.md": "# 옛 정리\n",
        folder / "digest.seen": "깨진 값",
        tmp_path / "ws" / "templates" / "digest.md": "옛 템플릿 {없는 칸\n",
    }
    for path, text in old.items():
        path.write_text(text, encoding="utf-8")
    rt.write_candidate(sid, cand("a", 1, 1, scores={"웃김/수위": 2}))
    rt.mark_used(sid, used=["a"])
    rt.read_progress(sid)
    rt.write_raw(sid)
    runtime(tmp_path, FakeEngine())  # 새로 열어도 템플릿을 넣거나 고치지 않는다
    assert {p: p.read_text(encoding="utf-8") for p in old} == old
