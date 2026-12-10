import inspect
from pathlib import Path

import pytest

from konuri.contract import (
    CondensedChat,
    Digest,
    Highlight,
    LineRange,
    NotYetImplemented,
    Piece,
    RepeatedChat,
    SummaryNode,
    Topic,
    TranscriptLine,
)
from konuri.contract.workspace import Workspace, source_id
from konuri.runtime import Runtime


def test_contract_types_build_a_digest() -> None:
    line = TranscriptLine(number=1, start=0.0, end=2.5, text="안녕하세요", speaker="A")
    piece = Piece(number=1, lines=[line], chat=CondensedChat(repeats=[RepeatedChat("ㅋㅋ", 132)]))
    node = SummaryNode(id="1", summary="인사", lines=LineRange(1, 1))
    digest = Digest(
        topics=[Topic("시작", [Highlight(node.lines, "인사", "첫 장면", quote="안녕하세요")])]
    )
    assert piece.lines[0].uncertain is False
    assert digest.topics[0].highlights[0].lines == LineRange(1, 1)
    assert digest.extras == []


def test_line_range_rejects_backwards() -> None:
    with pytest.raises(ValueError):
        LineRange(5, 4)


def test_workspace_layout(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    sid = source_id("https://chzzk.naver.com/video/1")
    assert sid == source_id(" https://chzzk.naver.com/video/1 ")
    assert ws.source_dir(sid) == tmp_path / "sources" / sid
    assert ws.streamer_dir("스트리머") == tmp_path / "streamers" / "스트리머"
    for bad in ["..", ".", ""]:
        with pytest.raises(ValueError):
            ws.streamer_dir(bad)
    assert ws.streamer_dir("a/b").parent == tmp_path / "streamers"  # /는 비슷한 글자로 바꿔 쓴다
    assert ws.streamer_dir("a/b") != ws.streamer_dir("a_b")
    for bad in ["../x", "a/b", "..", ""]:  # 원고 id와 마디 id는 그대로 막는다
        with pytest.raises(ValueError):
            ws.source_dir(bad)


def test_unbuilt_actions_say_not_yet(tmp_path: Path) -> None:
    runtime = Runtime(tmp_path)
    actions = [m for n, m in inspect.getmembers(runtime, inspect.ismethod) if not n.startswith("_")]
    assert len(actions) == 26
    built = {
        "add_source",
        "job_status",
        "read_piece",
        "read_lines",
        "search",
        "read_chat",
        "query",
        "capture",
        "write_node",
        "read_node",
        "descend",
        "read_digest",
        "write_digest",
        "read_source",
        "mark_used",
        "read_memory_index",
        "read_memory",
        "write_memory",
        "delete_memory",
        "promote_memory",
        "read_rubric",
        "write_candidate",
        "read_candidate",
        "delete_candidate",
        "list_candidates",
        "read_tags",
    }
    for action in [a for a in actions if a.__name__ not in built]:
        args = [None] * (len(inspect.signature(action).parameters))
        with pytest.raises(NotYetImplemented, match="아직 없음"):
            action(*args)
