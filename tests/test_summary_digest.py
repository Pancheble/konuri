"""요약 나무, 정리, 재료 검색. 모두 런타임의 공개 인터페이스에서 본다."""

import dataclasses
import json
from pathlib import Path

import pytest
from test_runtime import FakeEngine, runtime, wait_done

from konuri.contract import ChatMessage, Digest, Highlight, LineRange, Source, SummaryNode, Topic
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


def hl(first: int, last: int, quote: str | None = None, **kw: object) -> Highlight:
    return Highlight(LineRange(first, last), f"설명 {first}", f"이유 {first}", quote, **kw)  # type: ignore[arg-type]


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


def test_digest_turns_lines_into_times(done: tuple[Runtime, str]) -> None:
    rt, sid = done
    # 에이전트가 시각을 줘도 쓰지 않는다. 줄 번호에서 다시 채운다.
    lying = hl(2, 3, quote="말1 말 2", start=999.0, end=1000.0, link="https://x")
    path = rt.write_digest(sid, Digest([Topic("시작", [lying])], [hl(10, 10)]))

    digest = rt.read_digest(sid)
    got = digest.topics[0].highlights[0]
    assert (got.start, got.end, got.link, got.quote) == (2.0, 6.0, None, "말1 말 2")  # 파일 원고
    assert digest.extras[0].lines == LineRange(10, 10)
    text = path.read_text(encoding="utf-8")
    assert "## 주제: 시작" in text and "## 번외" in text
    assert "- 0:00:02~0:00:06 설명 2" in text
    assert "- 0:00:18~0:00:20 설명 10" in text  # 끝 19.5초는 올린다


def test_wrong_line_or_quote_says_what_is_wrong(done: tuple[Runtime, str]) -> None:
    rt, sid = done
    bad = Digest([Topic("시작", [hl(9, 12), hl(2, 3, quote="말 7")])], [hl(1, 1, quote="없는 말")])
    with pytest.raises(ValueError) as e:
        rt.write_digest(sid, bad)
    message = str(e.value)
    assert "줄은 1~10번까지 있어요(줄 9~12)" in message
    assert "인용이 줄 2~3 원문에 없어요: 말 7. 그 말은 줄 8에 있어요." in message
    assert "번외 하이라이트 '설명 1': 인용이 줄 1~1 원문에 없어요: 없는 말." in message
    with pytest.raises(ValueError, match="정리가 아직 없어요"):
        rt.read_digest(sid)  # 하나라도 틀리면 아무것도 쓰지 않는다


def test_platform_source_gets_time_links(tmp_path: Path, sample: Path) -> None:
    class Chzzk:
        def can_fetch(self, location: str) -> bool:
            return location.startswith("https://chzzk.naver.com/")

        def fetch(self, source: Source, folder: Path) -> Fetched:
            return Fetched(media=sample)

    rt = Runtime(tmp_path / "ws", fetchers=[Chzzk(), FileFetcher()], extractor=FakeEngine())
    sid = wait_done(rt, rt.add_source("https://chzzk.naver.com/video/123").id).source_id
    rt.write_digest(sid, Digest([Topic("시작", [hl(3, 4)])]))
    link = rt.read_digest(sid).topics[0].highlights[0].link
    assert link == "https://chzzk.naver.com/video/123?currentTime=4"


def test_edit_digest_remove_change_move(done: tuple[Runtime, str]) -> None:
    rt, sid = done
    rt.write_digest(sid, Digest([Topic("시작", [hl(1, 1), hl(2, 2), hl(3, 3)])]))
    d = rt.read_digest(sid)
    first, second, third = d.topics[0].highlights
    changed = dataclasses.replace(first, lines=LineRange(1, 4), used=True)  # 구간 바꾸기
    # 두 번째는 빼고, 세 번째는 번외로 옮긴다.
    rt.write_digest(sid, Digest([Topic("시작", [changed])], [third]))
    d = rt.read_digest(sid)
    assert [(h.lines, h.end, h.used) for h in d.topics[0].highlights] == [
        (LineRange(1, 4), 8.0, True)  # 파일에 적힌 시각(끝은 올림)
    ]
    assert [h.description for h in d.extras] == [third.description]
    assert second.description not in [h.description for h in d.extras + d.topics[0].highlights]


def test_editor_edits_are_not_overwritten(done: tuple[Runtime, str]) -> None:
    rt, sid = done
    path = rt.write_digest(sid, Digest([Topic("시작", [hl(1, 1), hl(2, 2)])]))
    edited = path.read_text(encoding="utf-8").replace("이유 2", "편집자가 고친 이유")
    path.write_text(edited, encoding="utf-8")

    with pytest.raises(ValueError, match="직접 고쳤어요"):
        rt.write_digest(sid, Digest([Topic("시작", [hl(5, 5)])]))
    assert path.read_text(encoding="utf-8") == edited

    d = rt.read_digest(sid)  # 고친 것을 읽고 그 위에 쓴다
    assert d.topics[0].highlights[1].reason == "편집자가 고친 이유"
    rt.write_digest(sid, Digest(d.topics, [hl(5, 5)]))
    assert "편집자가 고친 이유" in path.read_text(encoding="utf-8")

    # 읽을 수 없게 고친 파일은 읽기도 쓰기도 멈추고 어느 줄인지 알려 준다.
    path.write_text(path.read_text(encoding="utf-8") + "아무 메모\n", encoding="utf-8")
    with pytest.raises(ValueError, match="번째 줄을 읽지 못했어요: 아무 메모"):
        rt.read_digest(sid)
    with pytest.raises(ValueError, match="직접 고쳤어요"):
        rt.write_digest(sid, d)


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


def test_blank_quote_is_no_quote_and_digest_reads_back(done: tuple[Runtime, str]) -> None:
    rt, sid = done
    rt.write_digest(sid, Digest([Topic("주제", [hl(1, 2, "  ")])], [hl(3, 4, "")]))
    back = rt.read_digest(sid)
    assert back.topics[0].highlights[0].quote is None
    assert back.extras[0].quote is None


def test_node_cycle_is_an_error(done: tuple[Runtime, str]) -> None:
    rt, sid = done
    rt.write_node(sid, SummaryNode("a", "", LineRange(1, 5)))
    rt.write_node(sid, SummaryNode("b", "", LineRange(1, 5), ["a"]))
    with pytest.raises(ValueError, match="서로를 가리키게"):
        rt.write_node(sid, SummaryNode("a", "", LineRange(1, 5), ["b"]))
    assert [n.id for n in rt.descend(sid)] == ["b"]
