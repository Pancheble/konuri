"""주소 원고 가져오기. 녹화한 응답만 쓰고 네트워크를 타지 않는다."""

import asyncio
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from mcp.client import Client

from konuri.contract import JobState, SourceKind, Source
from konuri.contract.plugins import LocatedVideo, SourceFetcher
from konuri.contract.workspace import CHAT_FILE, SOURCE_FILE
from konuri.materials.url import ChzzkFetcher, FetchFailed, SoopFetcher
from konuri.mcp import build_server
from konuri.runtime import NOT_A_REPLAY, Runtime
from konuri_platforms.chzzk import Chzzk
from konuri_platforms.errors import PlatformError
from konuri_platforms.soop import Soop
from test_runtime import FakeEngine, wait_done

REC = Path(__file__).parent / "platforms"
CHZZK = "https://chzzk.naver.com/video/16549826"
SOOP = "https://vod.sooplive.com/player/214664709"


def rec(name: str) -> str:
    return (REC / name).read_text()


def _nowhere(url: str, folder: Path) -> Path:
    return Path("/dev/null")


def chzzk(video: str = "video.json", downloaded: list[str] | None = None) -> ChzzkFetcher:
    nxt = json.loads(rec("chzzk/chats-0.json"))["content"]["nextPlayerMessageTime"]
    routes = {
        "api.chzzk.naver.com/service/v3/videos/16549826": rec(f"chzzk/{video}"),
        "api.chzzk.naver.com/service/v1/videos/16549826/chats?playerMessageTime=0": rec(
            "chzzk/chats-0.json"
        ),
        f"api.chzzk.naver.com/service/v1/videos/16549826/chats?playerMessageTime={nxt}": rec(
            "chzzk/chats-last.json"
        ),
    }

    def fetch(url: str) -> tuple[int, str]:
        key = url.removeprefix("https://")
        body = rec("chzzk/playback.json") if key.startswith("play.vod") else routes[key]
        return (404 if "missing" in video else 200), body

    def download(url: str, folder: Path) -> Path:
        if downloaded is not None:
            downloaded.append(url)
        return Path("/dev/null")

    return ChzzkFetcher(download=download, client=Chzzk(interval=0, fetch=fetch))


def replay() -> SourceFetcher:
    """웹을 시험할 때 쓰는 것. 영상 주소도 찾아 주지 않아서 브라우저가 플랫폼에 묻지 않는다."""

    def nowhere(source: Source, start: float) -> LocatedVideo:
        raise FetchFailed("테스트에는 영상이 없어요")

    fetcher = chzzk()
    fetcher.locate_video = nowhere  # pyright: ignore[reportAttributeAccessIssue]
    return fetcher


def soop(view: str = "view.json") -> SoopFetcher:
    return SoopFetcher(
        download=_nowhere,
        client=Soop(
            interval=0,
            fetch=lambda url: (
                (200, rec("soop/chat-1-0.xml")) if "&startTime=0" in url else (404, "")
            ),
            post=lambda url, form: (200, rec(f"soop/{view}")),
        ),
    )


def source(location: str) -> Source:
    return Source("x", SourceKind.URL, location)


def test_which_fetcher_takes_which_address() -> None:
    assert chzzk().can_fetch(CHZZK) and not chzzk().can_fetch(SOOP)
    assert soop().can_fetch(SOOP) and not soop().can_fetch(CHZZK)
    assert not chzzk().can_fetch("https://chzzk.naver.com/live/8a59b34b46271960c1bf172bb0fac758")
    assert not chzzk().can_fetch("16549826")  # 주소가 아니다


def test_chzzk_gets_chat_with_play_time_and_channel() -> None:
    got = chzzk().fetch(source(CHZZK), Path("."))
    assert (got.platform, got.channel, got.channel_name) == ("chzzk", got.channel, "앰비션")
    assert got.chat and got.chat[0].time == 28.756 and got.chat[0].text == "밥 하"
    assert [m.time for m in got.chat] == sorted(m.time for m in got.chat)
    assert all(m.text for m in got.chat)  # 빈 글과 가려진 채팅은 빼고
    assert [m.amount for m in got.chat if m.amount][:2] == [6000, 10000]  # 후원은 원으로


def test_soop_gets_chat_and_channel() -> None:
    got = soop().fetch(source(SOOP), Path("."))
    assert (got.platform, got.channel) == ("soop", "ioioiobb")
    assert got.chat and got.chat[0].text == "ㅂㅇㅂ" and got.chat[0].time == 33.287


def test_video_without_chat_still_gives_media() -> None:
    got = chzzk("video-no-chat.json").fetch(source(CHZZK), Path("."))
    assert got.chat is None and got.platform == "chzzk"


def test_login_required_tells_reason() -> None:
    with pytest.raises(FetchFailed, match="로그인"):
        soop("view-adult-logged-out.json").fetch(source(SOOP), Path("."))


def test_missing_video_tells_reason() -> None:
    with pytest.raises(FetchFailed, match="없는 원고"):
        chzzk("video-missing.json").fetch(source(CHZZK), Path("."))


def test_look_tells_title_length_streamer_and_platform() -> None:
    video = json.loads(rec("chzzk/video.json"))["content"]
    got = chzzk().look(CHZZK)
    assert (got.title, got.duration) == (video["videoTitle"], video["duration"])
    assert (got.streamer, got.platform) == ("앰비션", "chzzk")
    got = soop().look(SOOP)
    assert got.title and got.duration and got.streamer and got.platform == "soop"


@pytest.mark.parametrize(
    "location",
    [
        "/etc/hosts",
        "https://www.youtube.com/watch?v=1",
        "https://chzzk.naver.com/live/8a59b34b46271960c1bf172bb0fac758",
        "https://example.com/video/1",
    ],
)
def test_only_replay_links_go_in(tmp_path: Path, location: str) -> None:
    """runtime과 MCP가 같은 까닭을 알리고 아무것도 남기지 않는다(ADR-0027). 플랫폼에 묻기 전에 거절한다."""
    rt = Runtime(tmp_path / "ws", fetchers=[chzzk(), soop()], extractor=FakeEngine())
    for refused in (rt.add_source, rt.look):
        with pytest.raises(ValueError, match="치지직과 숲의 다시보기 링크만"):
            refused(location)

    async def go() -> Any:
        async with Client(build_server(rt)) as client:
            return await client.call_tool("add_source", {"location": location})

    got = asyncio.run(go())
    assert got.is_error and NOT_A_REPLAY in got.content[0].text
    assert rt.list_sources() == []


def test_asking_for_captions_runs_the_engine_and_says_so(tmp_path: Path, sample: Path) -> None:
    """add_source의 captions_as_transcript는 남아 있지만 치지직과 숲에는 자막이 없다."""
    fetcher = chzzk()
    fetcher._download = lambda _url, _folder: sample  # pyright: ignore[reportPrivateUsage, reportUnknownLambdaType]
    engine = FakeEngine()
    rt = Runtime(tmp_path / "ws", fetchers=[fetcher], extractor=engine)
    job = wait_done(rt, rt.add_source(CHZZK, captions_as_transcript=True).id)
    assert job.state is JobState.DONE and engine.calls == 1
    assert "자막이 없어 받아쓰기 엔진으로 했어요" in job.step


def test_runtime_keeps_chat_platform_channel_and_reads_chat(tmp_path: Path, sample: Path) -> None:
    fetcher = chzzk()
    fetcher._download = lambda _url, _folder: sample  # pyright: ignore[reportPrivateUsage, reportUnknownLambdaType]
    rt = Runtime(tmp_path / "ws", fetchers=[fetcher], extractor=FakeEngine())
    job = wait_done(rt, rt.add_source(CHZZK).id)
    assert job.state is JobState.DONE, job.error
    folder = tmp_path / "ws" / "sources" / job.source_id
    saved = json.loads((folder / SOURCE_FILE).read_text())
    assert (saved["platform"], saved["location"], saved["channel_name"]) == (
        "chzzk",
        CHZZK,
        "앰비션",
    )
    assert saved["channel"]
    title = json.loads(rec("chzzk/video.json"))["content"]["videoTitle"]
    assert title and saved["title"] == title  # 원고 정보에 같이 온다. 새로 묻지 않는다
    assert rt.label_source(job.source_id) == (1, title)
    raw = json.loads(rt.write_raw(job.source_id).path.read_text(encoding="utf-8"))
    assert raw["source"]["title"] == title
    rows = (folder / CHAT_FILE).read_text().splitlines()
    assert len(rows) > 10
    window = rt.read_chat(job.source_id, 28.0, 60.0)
    assert window and window[0].text == "밥 하" and all(28.0 <= m.time <= 60.0 for m in window)
    assert rt.read_chat(job.source_id, 1e9, 2e9) == []
    with pytest.raises(ValueError):
        rt.read_chat(job.source_id, 5, 1)
    assert rt.search(job.source_id, "밥하").chat  # 채팅도 찾아진다


def test_runtime_job_fails_with_reason(tmp_path: Path) -> None:
    def broken(url: str, folder: Path) -> Path:
        raise FetchFailed("yt-dlp가 받지 못했어요: 막혔어요.")

    fetcher = chzzk()
    fetcher._download = broken  # pyright: ignore[reportPrivateUsage]
    rt = Runtime(tmp_path / "ws", fetchers=[fetcher], extractor=FakeEngine())
    job = wait_done(rt, rt.add_source(CHZZK).id)
    assert job.state is JobState.FAILED
    assert job.error and "막혔어요" in job.error and "파일" not in job.error


def test_readding_keeps_platform_and_channel(tmp_path: Path, sample: Path) -> None:
    fetcher = chzzk()
    fetcher._download = lambda _url, _folder: sample  # pyright: ignore[reportPrivateUsage, reportUnknownLambdaType]
    rt = Runtime(tmp_path / "ws", fetchers=[fetcher], extractor=FakeEngine())
    job = wait_done(rt, rt.add_source(CHZZK).id)
    rt.add_source(CHZZK)
    saved = json.loads((tmp_path / "ws" / "sources" / job.source_id / SOURCE_FILE).read_text())
    assert saved["platform"] == "chzzk" and saved["channel"] and saved["title"]


def test_chzzk_hands_yt_dlp_the_audio_only_file() -> None:
    seen: list[str] = []
    chzzk(downloaded=seen).fetch(source(CHZZK), Path("."))
    assert len(seen) == 1 and seen[0].endswith(".m4a?_lsu_sa_=REDACTED")  # 128kbps, 64가 아니라


def test_chzzk_asks_for_video_info_once() -> None:
    fetcher = chzzk()
    urls: list[str] = []
    inner = fetcher._client._http._fetch  # pyright: ignore[reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]

    def spy(url: str) -> tuple[int, str]:
        urls.append(url)
        return inner(url)  # pyright: ignore[reportUnknownVariableType]

    fetcher._client._http._fetch = spy  # pyright: ignore[reportPrivateUsage]
    fetcher.fetch(source(CHZZK), Path("."))
    assert sum(u.endswith("/service/v3/videos/16549826") for u in urls) == 1


def test_failed_chat_does_not_download_audio() -> None:
    seen: list[str] = []
    fetcher = chzzk(downloaded=seen)

    def boom(location: str, video: Any) -> list[Any]:
        raise PlatformError("chat down")

    fetcher._chats = boom  # pyright: ignore[reportPrivateUsage, reportAttributeAccessIssue]
    with pytest.raises(FetchFailed, match="채팅"):
        fetcher.fetch(source(CHZZK), Path("."))
    assert seen == []


def test_chzzk_without_play_key_fails_with_reason() -> None:
    with pytest.raises(FetchFailed, match="로그인"):
        chzzk("video-adult-logged-out.json").fetch(source(CHZZK), Path("."))


def _fake_ytdlp(monkeypatch: pytest.MonkeyPatch, info_of: Callable[[Path], Any]) -> None:
    """yt_dlp를 바꿔 끼운다: info_of(folder)가 extract_info의 결과를 만든다."""
    import sys
    import types

    class YDL:
        def __init__(self, options: dict[str, Any]) -> None:
            assert options["noplaylist"] and options["format"] == "bestaudio/worst"
            assert "%(id)s" in options["outtmpl"]  # 파일마다 이름이 달라야 서로 덮어쓰지 않는다
            self.folder = Path(options["outtmpl"]).parent

        def __enter__(self) -> "YDL":
            return self

        def __exit__(self, *_: object) -> bool:
            return False

        def extract_info(self, url: str, download: bool) -> Any:
            return info_of(self.folder)

    monkeypatch.setitem(sys.modules, "yt_dlp", types.SimpleNamespace(YoutubeDL=YDL))


def test_download_single_file_unchanged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from konuri.materials.url import ytdlp_download

    _fake_ytdlp(monkeypatch, lambda f: {"requested_downloads": [{"filepath": str(f / "a.mp4")}]})
    assert ytdlp_download("x", tmp_path) == tmp_path / "a.mp4"


def test_download_multi_video_joins_in_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sample: Path
):
    import wave

    from konuri.materials import SAMPLE_RATE
    from konuri.materials.url import ytdlp_download

    _fake_ytdlp(
        monkeypatch,
        lambda f: {
            "_type": "multi_video",
            "entries": [{"requested_downloads": [{"filepath": str(sample)}]} for _ in range(3)],
        },
    )
    joined = ytdlp_download("x", tmp_path / "m")
    with wave.open(str(joined)) as w:
        assert w.getframerate() == SAMPLE_RATE
        assert w.getnframes() == pytest.approx(3 * 0.5 * SAMPLE_RATE, abs=SAMPLE_RATE * 0.05)
    assert not sample.exists()  # 이어 붙인 뒤 항목 파일은 지운다


def _loud_wav(path: Path, seconds: float) -> Path:
    import wave

    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(16000)
        f.writeframes((8000).to_bytes(2, "little", signed=True) * round(16000 * seconds))
    return path


def test_extract_audio_fits_each_file_to_its_duration(tmp_path: Path):
    import wave

    import numpy as np

    from konuri.materials import SAMPLE_RATE, extract_audio

    short = _loud_wav(tmp_path / "short.wav", 1.0)  # 2초라는데 1초만 왔다 -> 조용한 소리를 채운다
    long = _loud_wav(tmp_path / "long.wav", 3.0)  # 2초라는데 3초가 왔다 -> 자른다
    last = _loud_wav(tmp_path / "last.wav", 1.0)
    out = tmp_path / "o.wav"
    extract_audio([short, long, last], out, [2.0, 2.0, None])
    with wave.open(str(out)) as w:
        pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    assert len(pcm) == pytest.approx(5 * SAMPLE_RATE, abs=SAMPLE_RATE * 0.05)
    loud = np.abs(pcm) > 1000
    # 파일 2의 첫 소리는 앞 파일의 API 길이 합(2초)에 오고, 길이는 5초(2+2+1)다.
    assert loud[int(2.05 * SAMPLE_RATE)]
    assert loud[int(0.9 * SAMPLE_RATE)]
    assert not loud[int(1.5 * SAMPLE_RATE)]  # 채운 조용한 소리
    assert loud[int(3.9 * SAMPLE_RATE)]
    assert loud[int(4.1 * SAMPLE_RATE)]
