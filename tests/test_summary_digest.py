"""요약 나무, 정리, 재료 검색. 모두 런타임의 공개 인터페이스에서 본다."""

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


def test_runtime_makes_digest_from_candidates(done: tuple[Runtime, str]) -> None:
    rt, sid = done
    with pytest.raises(ValueError, match="정리가 아직 없어요"):
        rt.read_digest(sid)
    rt.write_candidate(sid, cand("a", 2, 3, tags=["벌칙", "노래"], scores={"웃김/수위": 2}))
    rt.write_candidate(
        sid, cand("b", 10, 10, tags=["벌칙"], scores={"케미/합방 티키타카": 3, "웃김/수위": 1})
    )
    rt.write_candidate(sid, cand("c", 5, 5, no_match="맞는 항목 없음: 잔잔한 위로"))
    rt.write_candidate(sid, cand("d", 6, 6, why="모름. [[뭔가]]"))  # 까닭 모름
    path = rt.write_digest(sid)

    text = path.read_text(encoding="utf-8")
    assert text == rt.read_digest(sid)
    assert "후보 4개(하이라이트 2개, 까닭 모름 1개). 순서: 가장 높은 점수." in text
    assert "태그: 벌칙 2, 노래 1" in text  # 맨 위에 태그별 개수
    table, unknown = text.split("## 까닭 모름")
    rows = [x for x in table.splitlines() if x.startswith("| 0:")]
    # 가장 높은 큰 갈래 점수 순. 시각은 줄 번호에서 채우고(끝 19.5초는 올린다) 큰 갈래 옆에 항목을 적는다.
    assert rows[0].startswith("| 0:00:18~0:00:20 | 일 b | 케미 3(합방 티키타카), 웃김 1(수위) |")
    assert rows[1].startswith("| 0:00:02~0:00:06 | 일 a | 웃김 2(수위) |")
    assert rows[2].startswith("| 0:00:08~0:00:10 | 일 c | 맞는 항목 없음: 잔잔한 위로 |")
    assert len(rows) == 3
    assert "| 0:00:10~0:00:12 | 일 d | 채팅 \\| 몰림 |" in unknown  # 표 아래에 까닭 모름

    # "웃김 순으로": 그 점수 순으로 다시 줄 세운다. 그 점수가 없는 후보는 뒤에 온다.
    text = rt.write_digest(sid, item="웃김").read_text(encoding="utf-8")
    assert [x.split(" | ")[1] for x in text.splitlines() if x.startswith("| 0:")] == [
        "일 a",
        "일 b",
        "일 c",
        "일 d",
    ]
    assert "순서: 웃김 점수." in text
    with pytest.raises(ValueError, match="그 항목으로 채점한 후보가 없어요: 이야기"):
        rt.write_digest(sid, item="이야기")


def test_digest_follows_the_template_file(tmp_path: Path, done: tuple[Runtime, str]) -> None:
    rt, sid = done
    rt.write_candidate(sid, cand("a", 2, 3, tags=["벌칙"], scores={"웃김/수위": 2}, quote="말 1"))
    rt.write_candidate(sid, cand("d", 6, 6, why="모름"))
    template = tmp_path / "ws" / "templates" / "digest.md"
    assert "| 시각 | 무슨 일 | 점수 |" in template.read_text(
        encoding="utf-8"
    )  # 기본 파일을 넣어 준다
    # 편집자가 열을 바꾸고 표를 하나로 줄인다. 후보 템플릿의 칸 이름도 열이 된다.
    template.write_text(
        "# {태그} 정리\n\n| 이름 | 줄 | 왜 재미있나 | 인용 |\n|---|---|---|---|\n| 지울 줄 | | | |\n끝\n",
        encoding="utf-8",
    )
    text = rt.write_digest(sid).read_text(encoding="utf-8")
    assert text == (
        "# 벌칙 1 정리\n\n| 이름 | 줄 | 왜 재미있나 | 인용 |\n|---|---|---|---|\n"
        "| a | 2~3 | 웃김 | 말 1 |\n| d | 6~6 | 모름 |  |\n끝\n"
    )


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
    text = rt.write_digest(sid).read_text(encoding="utf-8")
    assert "[열기](https://chzzk.naver.com/video/123?currentTime=4)" in text


def test_editor_verdicts_are_marked_on_the_digest(done: tuple[Runtime, str]) -> None:
    rt, sid = done
    rt.write_candidate(sid, cand("a", 1, 1, scores={"웃김/수위": 2}))
    rt.write_candidate(sid, cand("b", 2, 2, scores={"웃김/수위": 2}))
    assert rt.mark_used(sid, used=["a"]) is None  # 정리가 아직 없으면 후보에만 남는다
    path = rt.write_digest(sid)
    with pytest.raises(ValueError, match="없는 후보예요: 없음"):
        rt.mark_used(sid, used=["없음"])
    assert rt.mark_used(sid, dropped=["b"]) == path  # 정리가 있으면 다시 만들어 표시한다
    text = path.read_text(encoding="utf-8")
    rows = {x.split(" | ")[1]: x for x in text.splitlines() if x.startswith("| 0:")}
    assert rows["일 a"].endswith("| 씀 |") and rows["일 b"].endswith("| 뺌 |")
    # 후보를 고쳐 써도 편집자의 판정은 남는다. 표시는 unmarked로 지운다.
    assert rt.write_candidate(sid, cand("a", 1, 2, scores={"웃김/수위": 3})).used is True
    rt.mark_used(sid, unmarked=["a"])
    assert rt.read_candidate(sid, "a").used is None
    assert rt.read_memory_index(sid) == []  # 까닭은 에이전트가 편집자 메모리에 적는다


def test_editor_edits_are_not_overwritten(done: tuple[Runtime, str]) -> None:
    rt, sid = done
    rt.write_candidate(sid, cand("a", 1, 1, scores={"웃김/수위": 2}))
    path = rt.write_digest(sid)
    edited = path.read_text(encoding="utf-8") + "\n편집자가 적은 메모\n"
    path.write_text(edited, encoding="utf-8")

    with pytest.raises(ValueError, match="직접 고쳤어요"):
        rt.write_digest(sid)
    with pytest.raises(ValueError, match="직접 고쳤어요"):
        rt.mark_used(sid, used=["a"])
    assert path.read_text(encoding="utf-8") == edited
    assert rt.read_digest(sid) == edited  # 고친 것을 읽고 나면 다시 만든다
    assert "편집자가 적은 메모" not in rt.write_digest(sid).read_text(encoding="utf-8")
    assert "| 씀 |" in path.read_text(encoding="utf-8")  # 판정은 후보에 남아 있었다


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
    assert (start.pieces, start.next_piece, start.top_node, start.digest) == (5, 1, None, None)
    rt.write_node(sid, SummaryNode("p1", "", LineRange(1, 2)))
    rt.write_candidate(sid, cand("읽다 끊긴 후보", 3, 4, scores={"웃김/수위": 2}))
    rt.write_candidate(sid, cand("까닭 모름", 1, 1, why="모름"))

    again = runtime(tmp_path, FakeEngine(), piece_tokens=30)  # 세션이 끊긴 뒤
    got = again.read_progress(sid)
    # 요약 마디가 없는 조각 2부터 읽는다. 그 조각에 적어 둔 후보를 알려 준다.
    assert (got.next_piece, got.next_candidates) == (2, ["읽다 끊긴 후보"])
    assert (got.candidates, got.highlights, got.unknown, got.ranked) == (2, 1, 1, 0)
    for n in range(2, 6):
        again.write_node(sid, SummaryNode(f"p{n}", "", LineRange(2 * n - 1, 2 * n)))
    assert (again.read_progress(sid).next_piece, again.read_progress(sid).top_node) == (None, None)
    again.write_node(sid, SummaryNode("root", "", LineRange(1, 10), [f"p{n}" for n in range(1, 6)]))
    again.rank_candidates(sid, ["읽다 끊긴 후보"])
    path = again.write_digest(sid)
    done = again.read_progress(sid)
    assert (done.top_node, done.digest, done.ranked) == ("root", path, 1)


def test_node_cycle_is_an_error(done: tuple[Runtime, str]) -> None:
    rt, sid = done
    rt.write_node(sid, SummaryNode("a", "", LineRange(1, 5)))
    rt.write_node(sid, SummaryNode("b", "", LineRange(1, 5), ["a"]))
    with pytest.raises(ValueError, match="서로를 가리키게"):
        rt.write_node(sid, SummaryNode("a", "", LineRange(1, 5), ["b"]))
    assert [n.id for n in rt.descend(sid)] == ["b"]
