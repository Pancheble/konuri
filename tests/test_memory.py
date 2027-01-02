"""메모리: 스트리머 알아내기, 자리 셋과 종류 넷, 템플릿 검사, 목차, 연결, 올리기. 런타임의 공개 인터페이스에서 본다.

이름은 모두 가짜다(실제 시청자 아이디나 닉네임을 넣지 않는다).
"""

import asyncio
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from local import LocalFetcher
from mcp.client import Client
from test_materials_url import CHZZK, chzzk
from test_runtime import WAIT, FakeEngine, runtime, wait_done

from konuri.contract import JobState, Source, MemoryDoc, MemoryEntry, MemoryKind, MemoryPlace
from konuri.contract.plugins import Fetched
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
    channel = rt.read_source(sid).channel
    path = rt.write_memory(sid, STREAMER, term())
    assert path == tmp_path / f"ws/streamers/chzzk-{channel}/memory/밥 하.md"
    # 보여 주는 이름은 편집자가 말한 것이 먼저지만, 어느 memory를 쓸지는 채널로 정한다.
    other = Runtime(tmp_path / "ws2", fetchers=[fetcher], extractor=FakeEngine())
    sid = wait_done(other, other.add_source(CHZZK, streamer="다른 사람").id).source_id
    assert other.read_source(sid).streamer == "다른 사람"
    path = other.write_memory(sid, STREAMER, term())
    assert path == tmp_path / f"ws2/streamers/chzzk-{channel}/memory/밥 하.md"


def test_three_places_and_index(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    ws = tmp_path / "ws"
    assert rt.read_memory_index(sid) == []
    assert rt.write_memory(sid, STREAMER, term()) == ws / "streamers/chzzk-c1/memory/밥 하.md"
    assert rt.write_memory(sid, EDITOR, person("가짜A")) == ws / "editor/가짜A.md"
    assert rt.write_memory(sid, SOURCE, person("가짜B")) == ws / f"sources/{sid}/memory/가짜B.md"
    text = (ws / "streamers/chzzk-c1/memory/밥 하.md").read_text(encoding="utf-8")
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


class Channels:
    """링크마다 정해 둔 (플랫폼, 채널 id, 채널 이름)에서 온 방송. gate를 주면 열릴 때까지 받는 중이다."""

    def __init__(self, media: Path, gate: threading.Event | None = None) -> None:
        self.media, self.gate = media, gate
        self.at: dict[str, tuple[str, str, str]] = {}

    def can_fetch(self, location: str) -> bool:
        return location in self.at

    def fetch(self, source: Source, folder: Path) -> Fetched:
        if self.gate:
            self.gate.wait(WAIT)
        platform, channel, name = self.at[source.location]
        return Fetched(self.media, platform=platform, channel=channel, channel_name=name)


def add(rt: Runtime, link: str, streamer: str | None = None) -> str:
    job = wait_done(rt, rt.add_source(link, streamer).id)
    assert job.state is JobState.DONE, job.error
    return job.source_id


def names(rt: Runtime, sid: str, place: MemoryPlace) -> list[str]:
    return [e.name for e in rt.read_memory_index(sid, place)]


def test_streamer_memory_follows_the_channel(tmp_path: Path, sample: Path) -> None:
    """이름이 바뀌어도, editor가 다른 이름을 말해도 채널이 같으면 이어진다. 이름이나 id만 같으면 섞이지 않는다."""
    fetcher = Channels(sample)
    fetcher.at = {
        "처음": ("chzzk", "c1", "곰"),
        "이름이 바뀜": ("chzzk", "c1", "큰곰"),
        "이름만 같음": ("chzzk", "c2", "곰"),
        "id만 같음": ("soop", "c1", "곰"),
    }
    rt = Runtime(tmp_path / "ws", fetchers=[fetcher], extractor=FakeEngine())
    first = add(rt, "처음")
    rt.write_memory(first, STREAMER, term())
    rt.write_memory(first, EDITOR, person("내 취향"))
    renamed = add(rt, "이름이 바뀜")
    assert names(rt, renamed, STREAMER) == ["밥 하"]
    assert rt.read_source(renamed).streamer == "큰곰"  # 보여 주는 이름은 새 이름이다
    for link in ("이름만 같음", "id만 같음"):
        sid = add(rt, link, streamer="큰곰")
        assert names(rt, sid, STREAMER) == [], link
        rt.write_memory(sid, STREAMER, term(link))
        assert names(rt, sid, STREAMER) == [link]
        assert names(rt, sid, EDITOR) == ["내 취향"]  # editor memory는 하나다
    assert names(rt, first, STREAMER) == ["밥 하"]
    sid = add(rt, "처음", streamer="딴 이름")  # 다시 넣으며 이름을 바꿔 말해도 그대로다
    assert rt.read_source(sid).streamer == "딴 이름" and names(rt, sid, STREAMER) == ["밥 하"]


def test_before_the_channel_is_known(tmp_path: Path, sample: Path) -> None:
    """받는 중에는 streamer memory만 까닭을 알리며 막는다. 이름으로 만든 폴더에 쓰지 않고, 알게 되면 이어진다."""
    gate = threading.Event()
    fetcher = Channels(sample, gate)
    fetcher.at = {"방송": ("chzzk", "c1", "곰")}
    rt = Runtime(tmp_path / "ws", fetchers=[fetcher], extractor=FakeEngine())
    sid = rt.add_source("방송", streamer="곰").id
    rt.write_memory(sid, SOURCE, term())
    rt.write_memory(sid, EDITOR, person("내 취향"))
    assert [e.place for e in rt.read_memory_index(sid)] == [EDITOR, SOURCE]
    for blocked in (
        lambda: rt.write_memory(sid, STREAMER, term()),
        lambda: rt.read_memory_index(sid, STREAMER),
        lambda: rt.promote_memory(sid, "밥 하"),
    ):
        with pytest.raises(ValueError, match="아직 채널을 모르는"):
            blocked()
    assert not (tmp_path / "ws" / "streamers").exists()
    gate.set()
    wait_done(rt, sid)
    assert rt.promote_memory(sid, "밥 하").parent == tmp_path / "ws/streamers/chzzk-c1/memory"


def test_adding_again_while_fetching_keeps_the_channel(
    tmp_path: Path, sample: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """add_source가 옛 source.json을 읽은 뒤 채널이 적혀도, 덮어써서 잃지 않는다."""
    gate = threading.Event()
    fetcher = Channels(sample, gate)
    fetcher.at = {"방송": ("chzzk", "c1", "곰")}
    rt = Runtime(tmp_path / "ws", fetchers=[fetcher], extractor=FakeEngine())
    sid = rt.add_source("방송").id
    write = rt._write_source  # pyright: ignore[reportPrivateUsage]

    def late(source_id: str, data: dict[str, Any]) -> None:
        monkeypatch.undo()
        gate.set()
        wait_done(rt, sid)
        write(source_id, data)

    monkeypatch.setattr(rt, "_write_source", late)
    rt.add_source("방송")
    got = rt.read_source(sid)
    assert (got.platform, got.channel, got.streamer) == ("chzzk", "c1", "곰")


def test_old_memory_folders_are_left_alone(tmp_path: Path, sample: Path) -> None:
    """streamer의 이름으로 만들던 때의 폴더는 읽지도 옮기지도 지우지도 않는다."""
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    text = rt.write_memory(sid, SOURCE, term("옛 것")).read_text(encoding="utf-8")
    rt.delete_memory(sid, SOURCE, "옛 것")
    old = tmp_path / "ws" / "streamers" / "곰"
    for folder in ("memory", "editor"):
        (old / folder).mkdir(parents=True)
        (old / folder / "옛 것.md").write_text(text, encoding="utf-8")
    before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in old.rglob("*.md")}
    assert rt.read_memory_index(sid) == []
    for place in (STREAMER, EDITOR):
        rt.write_memory(sid, place, term("옛 것"))
        rt.delete_memory(sid, place, "옛 것")
    assert {
        p: (p.read_bytes(), p.stat().st_mtime_ns) for p in old.rglob("*") if p.is_file()
    } == before


def test_sources_without_a_channel_have_no_streamer_memory(tmp_path: Path, sample: Path) -> None:
    """전에 넣은 파일과 유튜브: streamer 이름만 있고 채널이 없다."""
    rt = Runtime(tmp_path / "ws", fetchers=[LocalFetcher(None)], extractor=FakeEngine())
    sid = source(rt, sample)
    rt.write_memory(sid, SOURCE, term())
    rt.write_memory(sid, EDITOR, person("내 취향"))
    assert [e.place for e in rt.read_memory_index(sid)] == [EDITOR, SOURCE]
    assert {d["name"] for d in json.loads(rt.write_raw(sid).path.read_text())["memory"]} == {
        "밥 하",
        "내 취향",
    }
    with pytest.raises(ValueError, match="채널을 모르는"):
        rt.write_memory(sid, STREAMER, term())


def test_agents_on_different_streamers_share_editor_memory(tmp_path: Path, sample: Path) -> None:
    """두 streamer의 source를 따로 띄운 runtime 여럿이 같이 적어도 editor memory의 문서가 다 남는다."""
    fetcher = Channels(sample)
    fetcher.at = {"하나": ("chzzk", "c1", "곰"), "둘": ("soop", "c2", "토끼")}
    rts = [Runtime(tmp_path / "ws", fetchers=[fetcher], extractor=FakeEngine()) for _ in range(6)]
    sids = [add(rts[0], link) for link in fetcher.at]

    def write(n: int) -> None:
        rt, sid = rts[n % len(rts)], sids[n % 2]
        rt.write_memory(sid, EDITOR, person(f"취향 {n:02}"))
        rt.write_memory(sid, STREAMER, term(f"말 {n:02}"))

    with ThreadPoolExecutor(6) as pool:
        list(pool.map(write, range(24)))
    everyone = [f"취향 {n:02}" for n in range(24)]
    for i, sid in enumerate(sids):
        assert names(rts[0], sid, EDITOR) == everyone
        assert names(rts[0], sid, STREAMER) == [f"말 {n:02}" for n in range(i, 24, 2)]
        new = {e.name for e in rts[0].read_progress(sid).new_memory if e.place is EDITOR}
        assert new == set(everyone[i::2])  # 새로 적은 것은 그 source의 것만 알린다
    path = tmp_path / "ws" / "editor" / "취향 00.md"
    path.write_text(path.read_text(encoding="utf-8") + "손으로 더함\n", encoding="utf-8")
    with pytest.raises(ValueError, match="직접 고쳤어요"):  # 다른 streamer의 source에서도 지킨다
        rts[1].write_memory(sids[1], EDITOR, person("취향 00"))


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
    with pytest.raises(ValueError, match="빼거나 바꿀 수 없어서"):  # 편집자의 글은 뺄 수 없다(#232)
        rt.write_memory(sid, STREAMER, term())
    rt.write_memory(sid, STREAMER, rt.read_memory(sid, STREAMER, "밥 하"))
    path.unlink()
    with pytest.raises(ValueError, match="지웠어요"):
        rt.write_memory(sid, STREAMER, term())
    assert not path.exists()
    with pytest.raises(ValueError, match="없는 문서"):
        rt.read_memory(sid, STREAMER, "밥 하")
    with pytest.raises(ValueError, match="지웠어요"):  # 지운 것을 확인해도 다시 쓰지 못한다(#232)
        rt.write_memory(sid, STREAMER, term())
    hand = path.with_name("손.md")
    other = rt.write_memory(sid, STREAMER, term("국 하"))
    hand.write_text(other.read_text(encoding="utf-8").replace("국 하", "손"), encoding="utf-8")
    with pytest.raises(ValueError, match="직접 고쳤어요"):  # 읽지 않은 손글은 덮지 않는다
        rt.write_memory(sid, STREAMER, term("손"))
    assert [e.name for e in rt.read_memory_index(sid, STREAMER)] == ["국 하", "손"]


def test_promote_keeps_link_to_source(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    rt.write_memory(sid, SOURCE, term())
    path = rt.promote_memory(sid, "밥 하")
    assert path == tmp_path / "ws" / "streamers" / "chzzk-c1" / "memory" / "밥 하.md"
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
        assert path.parent == tmp_path / "ws" / "streamers" / "chzzk-c1" / "memory"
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
