"""지난 클립: 그 스트리머의 것을 읽은 적이 없을 때 받아 두고, 제목과 그 구간의 줄인 채팅을 나눠 읽는다(ADR-0011, ADR-0028).

네트워크를 타지 않는다. 채팅의 이름은 모두 가짜다.
"""

import json
import threading
import time
from pathlib import Path

import pytest
from local import LocalFetcher
from test_memory import term
from test_platforms_clips import API, CARD, CLIPS, REPLAY, rec
from test_runtime import FakeEngine, wait_done

from konuri.contract import (
    ChatMessage,
    JobState,
    LineRange,
    MemoryPlace,
    Source,
    SourceKind,
    SummaryNode,
)
from konuri.contract.plugins import Fetched, FetchedClip
from konuri.contract.workspace import CLIPS_FILE, TRANSCRIPT_FILE
from konuri.materials.url import ChzzkFetcher
from konuri.runtime import Runtime
from konuri_platforms.chzzk import Chzzk

URL = "https://chzzk.naver.com/video/123"


class Platform:
    """채널이 있는 플랫폼의 가짜 어댑터. 지난 클립 넷을 준다."""

    def __init__(self, sample: Path, fail: bool = False) -> None:
        self.sample = sample
        self.fail = fail
        self.empty = False
        self.channel = "c1"
        self.asked: list[tuple[int, int]] = []

    def can_fetch(self, location: str) -> bool:
        return location.startswith("https://chzzk.naver.com/")

    def fetch(self, source: Source, folder: Path) -> Fetched:
        return Fetched(media=self.sample, platform="chzzk", channel=self.channel, channel_name="곰")

    def past_clips(self, source: Source, popular: int, recent: int) -> list[FetchedClip]:
        self.asked.append((popular, recent))
        if self.fail:
            raise RuntimeError("막혔어요")
        if self.empty:
            return []
        laugh = [ChatMessage(float(i), f"가짜{i}", "ㅋㅋㅋㅋ") for i in range(5)]
        talk = [
            ChatMessage(7.0, "가짜A", "밥 하 또 나왔네"),
            ChatMessage(8.0, "가짜B", "밥 하 ㄷㄷ"),
        ]
        return [
            FetchedClip(f"클립 {n}", "2026-12-01", 30.0, laugh + talk if n == 1 else [])
            for n in range(1, 5)
        ]


def runtime(tmp_path: Path, platform: Platform, **kw: object) -> Runtime:
    return Runtime(tmp_path / "ws", [platform, LocalFetcher()], FakeEngine(), **kw)  # type: ignore[arg-type]


def test_first_source_of_a_streamer_gets_past_clips(tmp_path: Path, sample: Path) -> None:
    platform = Platform(sample)
    rt = runtime(tmp_path, platform, past_clips=(3, 7))
    sid = wait_done(rt, rt.add_source(URL).id).source_id
    assert platform.asked == [(3, 7)]  # 인기순과 최근순 개수는 설정을 따른다
    assert (tmp_path / "ws" / "sources" / sid / CLIPS_FILE).exists()

    page = rt.read_clips(sid, count=2)  # 통째로 붓지 않고 나눠 읽는다
    assert (page.total, [c.number for c in page.clips], page.note) == (4, [1, 2], "")
    first = page.clips[0]
    assert (first.title, first.created, first.duration) == ("클립 1", "2026-12-01", 30.0)
    assert [(r.text, r.count) for r in first.chat.repeats] == [("ㅋㅋ", 5)]  # 같은 말은 묶어 센다
    assert {m.text for m in first.chat.samples} <= {"밥 하 또 나왔네", "밥 하 ㄷㄷ"}
    assert [c.number for c in rt.read_clips(sid, first=3).clips] == [3, 4]
    assert platform.asked == [(3, 7)]  # 받아 둔 것을 읽는다


def read_all(rt: Runtime, sid: str) -> int:
    """에이전트처럼 끝까지 넘겨 읽는다. 읽은 개수를 준다."""
    got, total = 0, rt.read_clips(sid, count=3).total
    while got < total:
        got += len(rt.read_clips(sid, first=got + 1, count=3).clips)
    return got


def start_reading(rt: Runtime, sid: str) -> None:
    """준비를 마치고 첫 조각을 읽었다."""
    rt.write_node(sid, SummaryNode("a", "첫 조각", LineRange(1, 1)))


def add(rt: Runtime, n: int) -> str:
    job = wait_done(rt, rt.add_source(f"{URL}{n}").id)
    assert job.state is JobState.DONE, job.error
    return job.source_id


def has_clips(rt: Runtime, sid: str) -> bool:
    return (rt.workspace.source_dir(sid) / CLIPS_FILE).exists()


def test_knowing_something_first_does_not_skip_clips(tmp_path: Path, sample: Path) -> None:
    """위키 글이나 한 줄을 먼저 넣은 처음 보는 streamer도 지난 클립을 읽는다."""
    platform = Platform(sample)
    rt = runtime(tmp_path, platform)
    rt.edit_memory(MemoryPlace.STREAMER, "chzzk-c1", None, term(), None)
    rt.write_about("chzzk-c1", "곰은 노래를 한다.", None)
    sid = add(rt, 1)
    assert has_clips(rt, sid) and len(platform.asked) == 1
    assert read_all(rt, sid) == 4


def test_clips_are_read_once_per_streamer(tmp_path: Path, sample: Path) -> None:
    """source 둘을 잇달아 넣어도 한 번 받고 한 번 읽는다. 다른 채널은 따로다."""
    platform = Platform(sample)
    rt = runtime(tmp_path, platform)
    first, second = add(rt, 1), add(rt, 2)
    assert (has_clips(rt, first), has_clips(rt, second)) == (True, False)
    assert read_all(rt, first) == 4
    start_reading(rt, first)
    again = runtime(tmp_path, platform)  # 다른 세션이어도 같다
    third = add(again, 3)
    for sid in (first, second, third):
        got = again.read_clips(sid)
        assert (got.total, got.clips) == (0, []) and "전에 읽었어요" in got.note
    assert len(platform.asked) == 1 and not has_clips(again, third)
    platform.channel = "c2"
    assert read_all(again, add(again, 4)) == 4


def test_sources_added_together_fetch_clips_once(tmp_path: Path, sample: Path) -> None:
    platform = Platform(sample)
    rts = [runtime(tmp_path, platform) for _ in range(5)]
    ids = [rt.add_source(f"{URL}{n}").id for n, rt in enumerate(rts)]
    for rt, sid in zip(rts, ids):
        assert wait_done(rt, sid).state is JobState.DONE
    assert len(platform.asked) == 1
    assert sum(has_clips(rts[0], sid) for sid in ids) == 1


def test_the_source_read_first_takes_the_clips(tmp_path: Path, sample: Path) -> None:
    """먼저 넣은 source를 두고 나중 것부터 찾아도 읽고, 그 뒤에 먼저 넣은 것은 읽지 않는다."""
    rt = runtime(tmp_path, Platform(sample))
    first, second = add(rt, 1), add(rt, 2)
    assert read_all(rt, second) == 4
    start_reading(rt, second)
    assert rt.read_clips(first).total == 0


def test_stopped_reading_is_read_again(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, Platform(sample))
    first, second = add(rt, 1), add(rt, 2)
    assert len(rt.read_clips(first, count=3).clips) == 3  # 끝까지 못 읽고 멈췄다
    rt = runtime(tmp_path, Platform(sample))
    assert rt.read_clips(first).total == rt.read_clips(second, count=1).total == 4
    # 끝까지 넘겨 봤지만 아무것도 적지 못하고 멈췄다
    assert read_all(rt, first) == 4
    assert rt.read_clips(first).total == rt.read_clips(second, count=1).total == 4
    # 적다가 멈췄으면 그 source만 이어서 읽고, 다음 source는 읽지 않는다
    rt.write_memory(first, MemoryPlace.STREAMER, term())
    assert (rt.read_clips(second).total, rt.read_clips(first).total) == (0, 4)


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_killed_while_fetching_clips(tmp_path: Path, sample: Path) -> None:
    """받다가 꺼지면 이어서 찾을 때 받는다. 꺼진 source를 두고 다음 것을 찾아도 받는다."""

    class Killed(Platform):
        def past_clips(self, source: Source, popular: int, recent: int) -> list[FetchedClip]:
            raise SystemExit

    dead = runtime(tmp_path, Killed(sample))
    first = dead.add_source(f"{URL}1").id
    dead._threads[first].join(10)  # pyright: ignore[reportPrivateUsage]
    assert not has_clips(dead, first)
    platform = Platform(sample)
    rt = runtime(tmp_path, platform)
    second = add(rt, 2)
    assert rt.read_clips(second, count=1).total == 4
    assert wait_done(rt, first).state is JobState.DONE  # 이어서 도는 작업이 마저 받는다
    assert has_clips(rt, first) and read_all(rt, first) == 4


def test_nothing_to_read_is_tried_again_next_time(tmp_path: Path, sample: Path) -> None:
    """받지 못했거나 clip이 없으면 까닭을 알리고 넘어간다. 읽은 것으로 치지 않아 다음 source에서 다시 받아 본다."""
    platform = Platform(sample, fail=True)
    rt = runtime(tmp_path, platform)
    failed = add(rt, 1)
    assert "받지 못했어요" in rt.read_clips(failed).note
    start_reading(rt, failed)
    platform.fail, platform.empty = False, True
    none = add(rt, 2)
    assert (rt.read_clips(none).total, "지난 클립이 없어요" in rt.read_clips(none).note) == (
        0,
        True,
    )
    start_reading(rt, none)
    platform.empty = False
    assert read_all(rt, add(rt, 3)) == 4


def test_streamers_found_before_the_record(tmp_path: Path, sample: Path) -> None:
    """기록이 없던 때에 조각까지 읽은 streamer도 다음 source에서 한 번 읽고, 그다음에는 읽지 않는다."""
    platform = Platform(sample)
    rt = runtime(tmp_path, platform)
    old = add(rt, 1)
    start_reading(rt, old)
    (tmp_path / "ws" / "streamers" / "chzzk-c1" / "past_clips.json").unlink()
    platform.asked.clear()
    new = add(rt, 2)
    assert has_clips(rt, new) and read_all(rt, new) == 4
    start_reading(rt, new)
    third = add(rt, 3)
    assert rt.read_clips(third).total == rt.read_clips(old).total == 0
    assert len(platform.asked) == 1 and not has_clips(rt, third)


def test_sources_without_a_channel_skip_past_clips(tmp_path: Path, sample: Path) -> None:
    platform = Platform(sample)
    rt = runtime(tmp_path, platform)
    sid = wait_done(rt, rt.add_source(str(sample), streamer="곰").id).source_id
    got = rt.read_clips(sid)
    assert (got.total, got.clips) == (0, []) and "채널이 없는 원고" in got.note
    assert platform.asked == []


def test_failed_clips_do_not_fail_the_job(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, Platform(sample, fail=True))
    job = wait_done(rt, rt.add_source(URL).id)
    assert job.state is JobState.DONE and "지난 클립을 받지 못했어요(막혔어요)" in job.step
    assert "받지 못했어요" in rt.read_clips(job.source_id).note
    assert rt.read_piece(job.source_id, 1).number == 1  # 원고는 그대로 읽는다


def test_chzzk_past_clips_leave_out_this_source() -> None:
    cards = {
        raw["videoId"]: raw["clipUID"]
        for name in ("clips-recent.json", "clips-popular.json")
        for raw in json.loads(rec(f"chzzk/{name}"))["content"]["data"]
    }
    routes = {
        f"{API}/v3/videos/{REPLAY}": rec("chzzk/video-16581620.json"),
        f"{CLIPS}&orderType=POPULAR&size=3": rec("chzzk/clips-popular.json"),
        f"{CLIPS}&orderType=RECENT&size=14": rec("chzzk/clips-recent.json"),
    }
    chats: list[str] = []

    def fetch(url: str) -> tuple[int, str]:
        if url.startswith(CARD):
            return 200, rec(f"chzzk/clip-cards/{cards[url.removeprefix(CARD)]}.json")
        if "/chats?" in url:  # 클립이 가리키는 다시보기가 내려갔다: 제목만 남는다
            chats.append(url)
            return 404, rec("chzzk/video-missing.json")
        return 200, routes[url]

    fetcher = ChzzkFetcher(
        download=lambda url, folder: Path("/dev/null"), client=Chzzk(interval=0, fetch=fetch)
    )
    source = Source("x", SourceKind.URL, f"https://chzzk.naver.com/video/{REPLAY}")
    clips = fetcher.past_clips(source, 3, 14)
    # 최근순 14개 가운데 이 원고에서 나온 여섯과, 방송이 시작한 뒤에 만들어 나온 곳이 아직 빈 셋은 뺀다.
    assert len(clips) == 3 + 5
    assert not any(f"/videos/{REPLAY}/chats" in url for url in chats)
    assert all(c.chat == [] for c in clips)


def test_past_clips_arrive_while_transcribing(tmp_path: Path, sample: Path) -> None:
    platform = Platform(sample)
    gate = threading.Event()
    rt = Runtime(tmp_path / "ws", [platform, LocalFetcher()], FakeEngine(gate=gate))
    sid = rt.add_source(URL).id
    folder = tmp_path / "ws" / "sources" / sid
    try:
        for _ in range(500):  # 받아쓰기는 열쇠를 기다리는 중이다
            if (folder / CLIPS_FILE).exists():
                break
            time.sleep(0.01)
        assert (folder / CLIPS_FILE).exists()
        assert rt.job_status(sid).state is JobState.RUNNING
        assert not (folder / TRANSCRIPT_FILE).exists()
    finally:
        gate.set()
    job = wait_done(rt, sid)
    assert job.state is JobState.DONE and len(platform.asked) == 1


def test_progress_survives_clips_fetch(tmp_path: Path, sample: Path) -> None:
    class Slow(Platform):
        def past_clips(self, source: Source, popular: int, recent: int) -> list[FetchedClip]:
            release.wait(5)
            return super().past_clips(source, popular, recent)

    release, gate = threading.Event(), threading.Event()
    rt = Runtime(tmp_path / "ws", [Slow(sample), LocalFetcher()], FakeEngine(gate=gate))
    sid = rt.add_source(URL).id
    try:
        for _ in range(500):
            if "받아쓰기 50%" in rt.job_status(sid).step:
                break
            time.sleep(0.01)
        assert "받아쓰기 50%" in rt.job_status(sid).step  # 클립 받기가 진행률을 덮지 않는다
    finally:
        gate.set()
        release.set()
    assert wait_done(rt, sid).state is JobState.DONE


def test_clip_without_video_id_keeps_the_rest() -> None:
    # 성인 클립은 로그인 없이 목록에서 videoId가 null이다. 그 하나 때문에 나머지를 못 받으면 안 된다.
    popular = json.loads(rec("chzzk/clips-popular.json"))
    odd = popular["content"]["data"][1]  # 가운데에 섞인다. 방송보다 앞서 만든 클립이다
    odd["videoId"] = None
    routes = {
        f"{API}/v3/videos/{REPLAY}": rec("chzzk/video-16581620.json"),
        f"{CLIPS}&orderType=POPULAR&size=3": json.dumps(popular),
        f"{CLIPS}&orderType=RECENT&size=14": rec("chzzk/clips-recent.json"),
    }
    cards = {
        raw["videoId"]: raw["clipUID"]
        for name in ("clips-recent.json", "clips-popular.json")
        for raw in json.loads(rec(f"chzzk/{name}"))["content"]["data"]
        if raw["videoId"]
    }

    def fetch(url: str) -> tuple[int, str]:
        if url.startswith(CARD):
            return 200, rec(f"chzzk/clip-cards/{cards[url.removeprefix(CARD)]}.json")
        if "/chats?" in url:
            return 404, rec("chzzk/video-missing.json")
        return 200, routes[url]

    fetcher = ChzzkFetcher(
        download=lambda url, folder: Path("/dev/null"), client=Chzzk(interval=0, fetch=fetch)
    )
    source = Source("x", SourceKind.URL, f"https://chzzk.naver.com/video/{REPLAY}")
    clips = {c.title: c for c in fetcher.past_clips(source, 3, 14)}
    assert odd["clipTitle"] in clips  # 나온 곳을 모르는 클립도 목록에 남는다
    assert clips[odd["clipTitle"]].chat == []  # 채팅은 비어 있다
    assert len(clips) == 3 + 5  # 나머지는 그대로다(방송 뒤 규칙이 빼는 것도 같다)
