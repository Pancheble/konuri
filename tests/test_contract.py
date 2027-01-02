import inspect
from pathlib import Path

import pytest

from konuri.contract import (
    Candidate,
    CondensedChat,
    LineRange,
    NotYetImplemented,
    Piece,
    RepeatedChat,
    SummaryNode,
    TranscriptLine,
)
from konuri.contract.workspace import Workspace, source_id
from konuri.runtime import Runtime


def test_contract_types_build_a_candidate() -> None:
    line = TranscriptLine(number=1, start=0.0, end=2.5, text="안녕하세요", speaker="A")
    piece = Piece(number=1, lines=[line], chat=CondensedChat(repeats=[RepeatedChat("ㅋㅋ", 132)]))
    node = SummaryNode(id="1", summary="인사", lines=LineRange(1, 1))
    candidate = Candidate("인사", node.lines, "## 무슨 일\n인사", quote="안녕하세요")
    assert piece.lines[0].uncertain is False
    assert candidate.lines == LineRange(1, 1)
    assert (candidate.group, candidate.unsure, candidate.used) == (None, False, None)


def test_line_range_rejects_backwards() -> None:
    with pytest.raises(ValueError):
        LineRange(5, 4)


def test_workspace_layout(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    sid = source_id("https://chzzk.naver.com/video/1")
    assert sid == source_id(" https://chzzk.naver.com/video/1 ")
    assert ws.source_dir(sid) == tmp_path / "sources" / sid
    assert ws.streamer_dir("chzzk", "0a1b") == tmp_path / "streamers" / "chzzk-0a1b"
    assert ws.streamer_dir("chzzk", "same") != ws.streamer_dir("soop", "same")
    assert ws.editor_memory_dir() == tmp_path / "editor"
    for odd in ["..", ".", "../../x", "/etc", "a\\..\\b"]:  # 채널 id도 밖에서 온 글이다
        assert ws.streamer_dir("soop", odd).resolve().parent == (tmp_path / "streamers").resolve()
    for platform, channel in [("chzzk", ""), ("", "0a1b"), ("chzzk", "a\0b")]:
        with pytest.raises(ValueError):
            ws.streamer_dir(platform, channel)
    for bad in ["../x", "a/b", "..", ""]:  # 원고 id와 마디 id는 그대로 막는다
        with pytest.raises(ValueError):
            ws.source_dir(bad)


def test_unbuilt_actions_say_not_yet(tmp_path: Path) -> None:
    runtime = Runtime(tmp_path)
    actions = [m for n, m in inspect.getmembers(runtime, inspect.ismethod) if not n.startswith("_")]
    assert len(actions) == 75
    built = {
        "swap_candidates",
        "accepts",
        "look",
        "see_memory",
        "memory_changes",
        "edit_memory",
        "remove_memory",
        "undo_memory",
        "see_about",
        "about_changes",
        "write_about",
        "remove_about",
        "undo_about",
        "label_source",
        "title_source",
        "export_page",
        "page_templates",
        "pages_with",
        "read_side",
        "save_side_folders",
        "arrange_side",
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
        "write_raw",
        "read_source",
        "read_progress",
        "mark_used",
        "read_comments",
        "add_comment",
        "edit_comment",
        "delete_comment",
        "list_pages",
        "read_page",
        "write_page",
        "add_page",
        "rename_page",
        "delete_page",
        "restore_page",
        "read_memory_index",
        "read_memory",
        "write_memory",
        "delete_memory",
        "promote_memory",
        "write_candidate",
        "read_candidate",
        "delete_candidate",
        "list_candidates",
        "read_clips",
        "claim_piece",
        "add_memory",
        "merge_memory",
        "accept_candidates",
        "sift_candidates",
        "title_candidates",
        "group_candidates",
        "number_candidates",
        "write_filter",
        "read_filter",
        "list_filters",
        "run_filter",
        "filter_candidates",
        "preview_filter",
        "rename_filter",
        "locate_video",
        "list_sources",
        "time_link",
    }
    for action in [a for a in actions if a.__name__ not in built]:
        args = [None] * (len(inspect.signature(action).parameters))
        with pytest.raises(NotYetImplemented, match="아직 없음"):
            action(*args)
