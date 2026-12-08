"""스트리머 메모: 스트리머 알아내기, 읽기·쓰기, 쓴 하이라이트 기록. 런타임의 공개 인터페이스에서 본다."""

from pathlib import Path

import pytest
from test_materials_url import CHZZK, chzzk
from test_runtime import FakeEngine, runtime, wait_done

from konuri.contract import Digest, Highlight, LineRange, StreamerMemo, Topic
from konuri.runtime import Runtime


def digest() -> Digest:
    h = Highlight(LineRange(2, 3), "웃긴 장면", "채팅이 터짐")
    return Digest([Topic("시작", [h])], [Highlight(LineRange(5, 5), "번외", "조용함")])


def test_platform_url_finds_streamer_and_links_memo(tmp_path: Path, sample: Path) -> None:
    fetcher = chzzk()
    fetcher._download = lambda _url, _folder: sample  # pyright: ignore[reportPrivateUsage, reportUnknownLambdaType]
    rt = Runtime(tmp_path / "ws", fetchers=[fetcher], extractor=FakeEngine())
    sid = wait_done(rt, rt.add_source(CHZZK).id).source_id
    assert rt.read_source(sid).streamer == "앰비션"
    rt.write_memo(StreamerMemo("앰비션", "밈: 밥 하"))
    assert rt.read_memo(rt.read_source(sid).streamer or "").text == "밈: 밥 하"
    # 편집자가 말한 스트리머가 먼저다.
    other = Runtime(tmp_path / "ws2", fetchers=[fetcher], extractor=FakeEngine())
    sid = wait_done(other, other.add_source(CHZZK, streamer="다른 사람").id).source_id
    assert other.read_source(sid).streamer == "다른 사람"


def test_file_source_streamer_and_no_streamer(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = wait_done(rt, rt.add_source(str(sample), streamer="곰").id).source_id
    assert rt.read_source(sid).streamer == "곰"
    bare = runtime(tmp_path / "b", FakeEngine())
    sid = wait_done(bare, bare.add_source(str(sample)).id).source_id
    assert bare.read_source(sid).streamer is None
    bare.write_digest(sid, digest())
    bare.mark_used(sid, [LineRange(2, 3)])  # 스트리머가 없으면 메모 없이 표시만 한다
    assert bare.read_digest(sid).topics[0].highlights[0].used
    assert not (tmp_path / "b" / "ws" / "streamers").exists()


def test_memo_read_write_and_empty(tmp_path: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    assert rt.read_memo("곰") == StreamerMemo("곰", "")
    path = rt.write_memo(StreamerMemo("곰", "# 곰\n밈: 야옹"))
    assert path == tmp_path / "ws" / "streamers" / "곰.md"
    assert runtime(tmp_path, FakeEngine()).read_memo("곰").text == "# 곰\n밈: 야옹"
    rt.write_memo(StreamerMemo("곰", "# 곰\n밈: 야옹\n말버릇: 음"))  # 읽은 뒤 이어 쓰기
    with pytest.raises(ValueError, match="파일 이름"):
        rt.write_memo(StreamerMemo("..", "a"))


def test_streamer_name_with_slash_gets_memo_inside_streamers(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    for name in ("A/B", "../x", "a\\b"):
        path = rt.write_memo(StreamerMemo(name, "메모"))
        assert path.parent == tmp_path / "ws" / "streamers" and path.exists()
        assert rt.read_memo(name).text == "메모"
    sid = wait_done(rt, rt.add_source(str(sample), streamer="A/B").id).source_id
    rt.write_digest(sid, digest())
    rt.mark_used(sid, [LineRange(2, 3)])
    assert "[원고 " in rt.read_memo("A/B").text


def test_editor_edits_and_deletes_are_not_overwritten(tmp_path: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    path = rt.write_memo(StreamerMemo("곰", "원래"))
    path.write_text("편집자가 고침", encoding="utf-8")
    with pytest.raises(ValueError, match="직접 고쳤어요"):
        rt.write_memo(StreamerMemo("곰", "에이전트 글"))
    assert path.read_text(encoding="utf-8") == "편집자가 고침"
    assert rt.read_memo("곰").text == "편집자가 고침"  # 다시 읽으면
    rt.write_memo(StreamerMemo("곰", "편집자가 고침\n더함"))  # 그 위에 쓸 수 있다
    path.unlink()
    with pytest.raises(ValueError, match="지웠어요"):
        rt.write_memo(StreamerMemo("곰", "되살림"))
    assert not path.exists()
    assert rt.read_memo("곰").text == ""
    rt.write_memo(StreamerMemo("곰", "새로"))
    (tmp_path / "ws" / "streamers" / "새.md").write_text("손으로 만듦", encoding="utf-8")
    with pytest.raises(ValueError, match="직접 고쳤어요"):  # 읽지 않은 손글은 덮지 않는다
        rt.write_memo(StreamerMemo("새", "x"))


def test_used_highlights_marked_and_noted(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = wait_done(rt, rt.add_source(str(sample), streamer="곰").id).source_id
    rt.write_digest(sid, digest())
    rt.write_memo(StreamerMemo("곰", "밈: 야옹"))
    with pytest.raises(ValueError, match="정리에 없는 하이라이트.*줄 1~1"):
        rt.mark_used(sid, [LineRange(1, 1)])

    rt.mark_used(sid, [LineRange(2, 3)])
    rt.mark_used(sid, [LineRange(2, 3)])  # 두 번 알려도 한 번만 적는다
    got = rt.read_digest(sid)
    assert got.topics[0].highlights[0].used and not got.extras[0].used
    memo = rt.read_memo("곰").text.splitlines()
    assert memo[0] == "밈: 야옹" and "## 쓴 장면" in memo
    assert [m for m in memo if "웃긴 장면" in m] == [
        f"- 0:00:02 웃긴 장면 (채팅이 터짐) [원고 {sid}]"
    ]
    rt.write_memo(
        StreamerMemo("곰", "\n".join(memo) + "\n말버릇: 음")
    )  # 에이전트가 읽은 글이라 쓸 수 있다


def test_marking_keeps_editors_memo_edits(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = wait_done(rt, rt.add_source(str(sample), streamer="곰").id).source_id
    rt.write_digest(sid, digest())
    path = rt.write_memo(StreamerMemo("곰", "원래"))
    path.write_text("편집자가 고침", encoding="utf-8")
    rt.mark_used(sid, [LineRange(5, 5)])
    assert path.read_text(encoding="utf-8").startswith("편집자가 고침\n")  # 이어 붙이기만 한다
    with pytest.raises(ValueError, match="직접 고쳤어요"):  # 고친 글은 아직 안 읽었다
        rt.write_memo(StreamerMemo("곰", "덮음"))
