"""메모리: 스트리머 알아내기, 자리 셋과 종류 넷, 템플릿 검사, 목차, 연결, 올리기. 런타임의 공개 인터페이스에서 본다.

이름은 모두 가짜다(실제 시청자 아이디나 닉네임을 넣지 않는다).
"""

import asyncio
from pathlib import Path
from typing import Any

import pytest
from mcp.client import Client
from test_materials_url import CHZZK, chzzk
from test_runtime import FakeEngine, runtime, wait_done

from konuri.contract import MemoryDoc, MemoryEntry, MemoryKind, MemoryPlace
from konuri.mcp import build_server
from konuri.runtime import Runtime

STREAMER, EDITOR, SOURCE = MemoryPlace.STREAMER, MemoryPlace.EDITOR, MemoryPlace.SOURCE

TERM_BODY = """## 뜻
밥 먹으러 간다는 말
## 어디서 생겼나
첫 방송에서 [[곰]]이 한 말
## 언제 나오면 웃긴가
방송 도중에 갑자기
## 받아쓰기에서 이렇게도 적힌다
밥하"""


def term(name: str = "밥 하", body: str = TERM_BODY) -> MemoryDoc:
    return MemoryDoc(name, MemoryKind.TERM, "밥 먹으러 간다는 밈", body)


def person(name: str, body: str = "") -> MemoryDoc:
    body = body or (
        "## 누구인가\n고정 시청자\n## 스트리머와 어떤 사이인가\n오랜 친구\n"
        "## 같이 나오면 뭐가 웃긴가\n말싸움\n## 받아쓰기에서 이렇게도 적힌다\n없음"
    )
    return MemoryDoc(name, MemoryKind.PERSON, "가짜 시청자", body)


def source(rt: Runtime, sample: Path, streamer: str | None = "곰") -> str:
    return wait_done(rt, rt.add_source(str(sample), streamer=streamer).id).source_id


def test_platform_url_finds_streamer(tmp_path: Path, sample: Path) -> None:
    fetcher = chzzk()
    fetcher._download = lambda _url, _folder: sample  # pyright: ignore[reportPrivateUsage, reportUnknownLambdaType]
    rt = Runtime(tmp_path / "ws", fetchers=[fetcher], extractor=FakeEngine())
    sid = wait_done(rt, rt.add_source(CHZZK).id).source_id
    assert rt.read_source(sid).streamer == "앰비션"
    path = rt.write_memory(sid, STREAMER, term())
    assert path == tmp_path / "ws" / "streamers" / "앰비션" / "memory" / "밥 하.md"
    # 편집자가 말한 스트리머가 먼저다.
    other = Runtime(tmp_path / "ws2", fetchers=[fetcher], extractor=FakeEngine())
    sid = wait_done(other, other.add_source(CHZZK, streamer="다른 사람").id).source_id
    assert other.read_source(sid).streamer == "다른 사람"


def test_three_places_and_index(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    ws = tmp_path / "ws"
    assert rt.read_memory_index(sid) == []
    assert rt.write_memory(sid, STREAMER, term()) == ws / "streamers/곰/memory/밥 하.md"
    assert rt.write_memory(sid, EDITOR, person("가짜A")) == ws / "streamers/곰/editor/가짜A.md"
    assert rt.write_memory(sid, SOURCE, person("가짜B")) == ws / f"sources/{sid}/memory/가짜B.md"
    text = (ws / "streamers/곰/memory/밥 하.md").read_text(encoding="utf-8")
    assert text.startswith(
        "---\nname: 밥 하\nkind: term\ndescription: 밥 먹으러 간다는 밈\nsource: "
    )
    assert rt.read_memory_index(sid) == [
        MemoryEntry(STREAMER, "밥 하", MemoryKind.TERM, "밥 먹으러 간다는 밈"),
        MemoryEntry(EDITOR, "가짜A", MemoryKind.PERSON, "가짜 시청자"),
        MemoryEntry(SOURCE, "가짜B", MemoryKind.PERSON, "가짜 시청자"),
    ]
    assert [e.name for e in rt.read_memory_index(sid, EDITOR)] == ["가짜A"]
    # 고치면 목차가 따라 바뀌고, 지우면 빠진다.
    rt.write_memory(sid, STREAMER, MemoryDoc("밥 하", MemoryKind.TERM, "바뀐 설명", TERM_BODY))
    assert rt.read_memory_index(sid, STREAMER)[0].description == "바뀐 설명"
    rt.delete_memory(sid, EDITOR, "가짜A")
    assert rt.read_memory_index(sid, EDITOR) == []
    with pytest.raises(ValueError, match="없는 문서"):
        rt.read_memory(sid, EDITOR, "가짜A")
    # 같은 스트리머의 다른 원고에서도 스트리머 메모리가 보인다.
    copy = tmp_path / f"copy{sample.suffix}"
    copy.write_bytes(sample.read_bytes())
    other = source(rt, copy, "곰")
    assert other != sid
    assert [e.name for e in rt.read_memory_index(other, STREAMER)] == ["밥 하"]


def test_no_streamer_uses_source_memory_only(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample, None)
    rt.write_memory(sid, SOURCE, term())
    assert [e.place for e in rt.read_memory_index(sid)] == [SOURCE]
    for place in (STREAMER, EDITOR):
        with pytest.raises(ValueError, match="원고 메모리만"):
            rt.write_memory(sid, place, term())
    with pytest.raises(ValueError, match="원고 메모리만"):
        rt.promote_memory(sid, "밥 하")
    assert not (tmp_path / "ws" / "streamers").exists()


def test_template_fields_are_checked(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    with pytest.raises(ValueError) as e:
        rt.write_memory(sid, SOURCE, term(body="## 뜻\n밥\n## 어디서 생겼나\n\n"))
    told = str(e.value)
    assert "'## 어디서 생겼나'" in told and "'## 언제 나오면 웃긴가'" in told
    assert "'## 받아쓰기에서 이렇게도 적힌다'" in told and "'## 뜻'" not in told
    assert rt.read_memory_index(sid) == []
    with pytest.raises(ValueError, match="종류는 person, term, criteria, thread"):
        rt.write_memory(sid, SOURCE, MemoryDoc("x", "memo", "d", "b"))  # pyright: ignore[reportArgumentType]
    with pytest.raises(ValueError, match="한 줄 설명"):
        rt.write_memory(sid, SOURCE, MemoryDoc("x", MemoryKind.TERM, "", TERM_BODY))
    # 기본 템플릿이 작업 폴더에 있고, 편집자가 칸을 바꾸면 검사가 따라 바뀐다.
    templates = tmp_path / "ws" / "templates" / "memory"
    assert "## 받아쓰기에서 이렇게도 적힌다" in (templates / "person.md").read_text(
        encoding="utf-8"
    )
    (templates / "thread.md").write_text("## 줄거리\n", encoding="utf-8")
    rt.write_memory(sid, SOURCE, MemoryDoc("내기", MemoryKind.THREAD, "d", "## 줄거리\n진행 중"))
    with pytest.raises(ValueError, match="'## 줄거리'"):
        rt.write_memory(
            sid, SOURCE, MemoryDoc("내기2", MemoryKind.THREAD, "d", "## 무슨 이야기인가\nx")
        )


def test_links_and_backlinks_across_places(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    rt.write_memory(sid, STREAMER, term())  # [[곰]]은 아직 없는 문서다
    rt.write_memory(sid, SOURCE, person("가짜B", body=_person_body("[[밥 하]]를 자주 쓴다")))
    rt.write_memory(sid, STREAMER, person("곰"))
    got = rt.read_memory(sid, STREAMER, "곰")
    assert got.linked_from == [
        MemoryEntry(STREAMER, "밥 하", MemoryKind.TERM, "밥 먹으러 간다는 밈")
    ]
    got = rt.read_memory(sid, STREAMER, "밥 하")
    assert got.body == TERM_BODY
    assert got.linked_from == [MemoryEntry(SOURCE, "가짜B", MemoryKind.PERSON, "가짜 시청자")]


def _person_body(funny: str) -> str:
    return (
        "## 누구인가\n고정 시청자\n## 스트리머와 어떤 사이인가\n친구\n"
        f"## 같이 나오면 뭐가 웃긴가\n{funny}\n## 받아쓰기에서 이렇게도 적힌다\n없음"
    )


def test_editor_edits_and_deletes_are_not_overwritten(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    path = rt.write_memory(sid, STREAMER, term())
    path.write_text(path.read_text(encoding="utf-8") + "편집자가 더함\n", encoding="utf-8")
    with pytest.raises(ValueError, match="직접 고쳤어요"):
        rt.write_memory(sid, STREAMER, term())
    with pytest.raises(ValueError, match="직접 고쳤어요"):
        rt.delete_memory(sid, STREAMER, "밥 하")
    assert "편집자가 더함" in rt.read_memory(sid, STREAMER, "밥 하").body  # 다시 읽으면
    rt.write_memory(sid, STREAMER, term())  # 그 위에 쓸 수 있다
    path.unlink()
    with pytest.raises(ValueError, match="지웠어요"):
        rt.write_memory(sid, STREAMER, term())
    assert not path.exists()
    with pytest.raises(ValueError, match="없는 문서"):
        rt.read_memory(sid, STREAMER, "밥 하")  # 지운 것을 확인했으니
    rt.write_memory(sid, STREAMER, term())  # 다시 쓸 수 있다
    hand = path.with_name("손.md")
    hand.write_text(path.read_text(encoding="utf-8").replace("밥 하", "손"), encoding="utf-8")
    with pytest.raises(ValueError, match="직접 고쳤어요"):  # 읽지 않은 손글은 덮지 않는다
        rt.write_memory(sid, STREAMER, term("손"))
    assert [e.name for e in rt.read_memory_index(sid, STREAMER)] == ["밥 하", "손"]


def test_promote_keeps_link_to_source(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    rt.write_memory(sid, SOURCE, term())
    path = rt.promote_memory(sid, "밥 하")
    assert path == tmp_path / "ws" / "streamers" / "곰" / "memory" / "밥 하.md"
    assert rt.read_memory_index(sid, SOURCE) == []
    got = rt.read_memory(sid, STREAMER, "밥 하")
    assert got.source == sid and got.body == TERM_BODY
    rt.write_memory(sid, STREAMER, got)  # 고쳐 써도 원래 원고가 남는다
    assert rt.read_memory(sid, STREAMER, "밥 하").source == sid
    rt.write_memory(sid, SOURCE, term())
    with pytest.raises(ValueError, match="이미"):
        rt.promote_memory(sid, "밥 하")
    with pytest.raises(ValueError, match="원고 메모리에 없는"):
        rt.promote_memory(sid, "없음")


def test_names_become_safe_file_names(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample, "A/B")
    for name in ("../x", "a\\b", "c/d"):
        path = rt.write_memory(sid, STREAMER, term(name))
        assert path.parent == tmp_path / "ws" / "streamers" / "A∕B" / "memory"
        assert rt.read_memory(sid, STREAMER, name).name == name
    with pytest.raises(ValueError):
        rt.write_memory(sid, STREAMER, term(".."))


def test_first_source_stays_on_streamer_and_editor_docs(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    rt.write_memory(sid, STREAMER, term())
    assert rt.read_memory(sid, STREAMER, "밥 하").source == sid  # 처음 적은 원고가 남는다
    rt.write_memory(
        sid, STREAMER, term(body=TERM_BODY + " 밥 하러")
    )  # source 없이 고쳐 써도 남는다
    assert rt.read_memory(sid, STREAMER, "밥 하").source == sid
    rt.write_memory(sid, SOURCE, person("가짜A"))
    assert rt.read_memory(sid, SOURCE, "가짜A").source is None
    # 이 원고에서 새로 적은 문서: 원고 메모리의 문서와 이 원고가 처음 적은 스트리머 메모리의 문서
    assert {(e.place, e.name) for e in rt.read_progress(sid).new_memory} == {
        (STREAMER, "밥 하"),
        (SOURCE, "가짜A"),
    }


def test_memory_through_mcp(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)

    async def go() -> None:
        async with Client(build_server(rt)) as client:
            doc = {"name": "밥 하", "kind": "term", "description": "d", "body": TERM_BODY}
            args: dict[str, Any] = {"source_id": sid, "place": "source", "doc": doc}
            assert not (await client.call_tool("write_memory", args)).is_error
            bad = await client.call_tool("write_memory", {**args, "doc": {**doc, "body": ""}})
            assert bad.is_error and "칸이 빠졌거나" in str(bad.content)
            index = await client.call_tool("read_memory_index", {"source_id": sid})
            assert "밥 하" in str(index.structured_content)

    asyncio.run(go())
