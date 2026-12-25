"""지난 클립: 스트리머 메모리가 비어 있을 때 받아 두고, 제목과 그 구간의 줄인 채팅을 나눠 읽는다(ADR-0011).

네트워크를 타지 않는다. 채팅의 이름은 모두 가짜다.
"""

import json
import threading
import time
from pathlib import Path

from test_memory import term
from test_platforms_clips import API, CARD, CHANNEL, CLIPS, REPLAY, rec
from test_runtime import FakeEngine, wait_done

from konuri.contract import ChatMessage, JobState, MemoryPlace, Source, SourceKind
from konuri.contract.plugins import Fetched, FetchedClip
from konuri.contract.workspace import CLIPS_FILE, TRANSCRIPT_FILE
from konuri.materials import FileFetcher
from konuri.materials.url import ChzzkFetcher
from konuri.runtime import Runtime
from konuri_platforms.chzzk import Chzzk

URL = "https://chzzk.naver.com/video/123"


class Platform:
    """채널이 있는 플랫폼의 가짜 어댑터. 지난 클립 넷을 준다."""

    def __init__(self, sample: Path, fail: bool = False) -> None:
        self.sample = sample
        self.fail = fail
        self.asked: list[tuple[int, int]] = []

    def can_fetch(self, location: str) -> bool:
        return location.startswith("https://chzzk.naver.com/")

    def fetch(self, source: Source, folder: Path) -> Fetched:
        return Fetched(media=self.sample, platform="chzzk", channel="c1", channel_name="곰")

    def past_clips(self, source: Source, popular: int, recent: int) -> list[FetchedClip]:
        self.asked.append((popular, recent))
        if self.fail:
            raise RuntimeError("막혔어요")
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
    return Runtime(tmp_path / "ws", [platform, FileFetcher()], FakeEngine(), **kw)  # type: ignore[arg-type]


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


def test_streamer_with_memory_does_not_fetch_clips_again(tmp_path: Path, sample: Path) -> None:
    platform = Platform(sample)
    rt = runtime(tmp_path, platform)
    first = wait_done(rt, rt.add_source(URL).id).source_id
    rt.write_memory(first, MemoryPlace.STREAMER, term())
    second = wait_done(rt, rt.add_source(URL + "4").id).source_id
    assert len(platform.asked) == 1  # 스트리머 메모리가 있으면 작업이 클립을 받지 않는다
    assert not (tmp_path / "ws" / "sources" / second / CLIPS_FILE).exists()
    assert rt.read_clips(second).total == 4  # 에이전트가 물으면 그때 받는다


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
    rt = Runtime(tmp_path / "ws", [platform, FileFetcher()], FakeEngine(gate=gate))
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
    rt = Runtime(tmp_path / "ws", [Slow(sample), FileFetcher()], FakeEngine(gate=gate))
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


def test_clip_without_video_id_has_unknown_origin() -> None:
    # 방금 만든 클립은 다시보기 번호(videoId)가 아직 없다. 카드를 못 받으니 나온 곳을 모른다고 둔다.
    raw = json.loads(rec("chzzk/clips-recent.json"))["content"]["data"][0]
    raw["videoId"] = None
    routes = {
        f"{CLIPS}&orderType=RECENT&size=1": json.dumps(
            {"content": {"data": [raw], "page": {"next": None}}}
        )
    }
    calls: list[str] = []

    def fetch(url: str) -> tuple[int, str]:
        calls.append(url)
        return 200, routes[url]

    clip = Chzzk(interval=0, fetch=fetch).clips(CHANNEL, "recent", 1)[0]
    assert (clip.title, clip.clipped_from, clip.clipped_at) == (raw["clipTitle"], None, None)
    assert not any(url.startswith(CARD) for url in calls)


def test_read_clips_while_downloading_says_why_and_saves_nothing(
    tmp_path: Path, sample: Path
) -> None:
    class Slow(Platform):
        def fetch(self, source: Source, folder: Path) -> Fetched:
            go.wait(5)  # 소리를 받는 동안(원고 정보가 다 차지 않은 때)
            return super().fetch(source, folder)

    go = threading.Event()
    rt = runtime(tmp_path, Slow(sample))
    sid = rt.add_source(URL).id
    try:
        early = rt.read_clips(sid)
        assert (early.total, early.clips) == (0, []) and "다 받은 뒤에 다시" in early.note
        assert not (
            tmp_path / "ws" / "sources" / sid / CLIPS_FILE
        ).exists()  # 빈 결과를 저장하지 않는다
    finally:
        go.set()
    assert wait_done(rt, sid).state is JobState.DONE
    late = rt.read_clips(sid)  # 다 받은 뒤에 다시 부르면 지난 클립이 나온다
    assert (late.total, late.note) == (4, "")
