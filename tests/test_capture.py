from pathlib import Path
from typing import Any

import av
import numpy as np
import pytest
from mcp.client import Client
from mcp.types import ImageContent, TextContent

from konuri.contract import LineRange
from konuri.contract.plugins import Fetched, LocatedVideo
from konuri.materials import FileFetcher
from konuri.materials.capture import scene_changes
from konuri.mcp import build_server
from konuri.runtime import Runtime
from test_runtime import FakeEngine, wait_done

RED, GREEN, BLUE = (255, 0, 0), (0, 255, 0), (0, 0, 255)


def make_video(path: Path, colors: list[tuple[int, int, int]], seconds_each: int = 4) -> Path:
    """색 하나가 seconds_each초씩 이어지는 5fps 영상."""
    out: Any
    with av.open(str(path), "w", format="matroska") as out:
        sound = out.add_stream("pcm_s16le", rate=16000)  # 받아쓰기 작업이 소리를 뽑을 수 있게
        sound.layout = "mono"
        stream = out.add_stream("mpeg4", rate=5)
        stream.width, stream.height, stream.pix_fmt = 160, 90, "yuv420p"
        for color in colors:
            image = np.full((90, 160, 3), color, dtype=np.uint8)
            for _ in range(5 * seconds_each):
                frame = av.VideoFrame.from_ndarray(image, format="rgb24")
                for packet in stream.encode(frame):
                    out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)
        silence = av.AudioFrame.from_ndarray(
            np.zeros((1, 16000 * seconds_each * len(colors)), dtype=np.int16),
            format="s16",
            layout="mono",
        )
        silence.sample_rate = 16000
        for packet in sound.encode(silence):
            out.mux(packet)
        for packet in sound.encode():
            out.mux(packet)
    return path


def test_scene_changes_pick_where_the_screen_changes(tmp_path: Path) -> None:
    video = make_video(tmp_path / "v.mkv", [RED, GREEN, BLUE])  # 0~4 빨강, 4~8 초록, 8~12 파랑
    shots = scene_changes(video, 0, 12, limit=10)
    assert [round(t) for t, _ in shots] == [0, 4, 8]
    assert [tuple(img[0, 0] // 100) for _, img in shots] == [(2, 0, 0), (0, 2, 0), (0, 0, 2)]


def test_still_screen_keeps_one_and_limit_caps(tmp_path: Path) -> None:
    still = make_video(tmp_path / "s.mkv", [RED], seconds_each=10)
    assert len(scene_changes(still, 0, 10, limit=10)) == 1
    many = make_video(tmp_path / "m.mkv", [RED, GREEN, BLUE, RED, GREEN])
    assert len(scene_changes(many, 0, 20, limit=3)) == 3


def test_audio_only_has_no_capture(sample: Path) -> None:
    with pytest.raises(ValueError, match="소리만"):
        scene_changes(sample, 0, 1, limit=3)


def test_runtime_capture_returns_one_sheet_with_times(tmp_path: Path) -> None:
    video = make_video(tmp_path / "v.mkv", [RED, GREEN, BLUE])
    # FakeEngine 줄: i번째 줄은 i*2 ~ i*2+1.5초. 줄 4~6은 6~11.5초.
    rt = Runtime(
        tmp_path / "ws", fetchers=[FileFetcher()], extractor=FakeEngine(8), capture_limit=2
    )
    sid = wait_done(rt, rt.add_source(str(video)).id).source_id
    got = rt.capture(sid, LineRange(4, 6))
    assert got.image.exists() and got.image.suffix == ".png"
    assert [round(t) for t in got.times] == [6, 8]  # 장수 상한 2: 6초(초록)와 8초(파랑)
    assert rt.capture(sid, LineRange(4, 6)) == got  # 다시 뽑지 않고 같은 것을 돌려준다
    with pytest.raises(ValueError, match="줄은"):
        rt.capture(sid, LineRange(99, 99))


class LocateUrl:
    """주소 원고 가짜: 받아쓰기용 소리는 파일로 주고, 영상은 원고의 offset초에서 시작하는 것으로 알려 준다."""

    def __init__(self, audio: Path, video: Path, offset: float) -> None:
        self.audio, self.video, self.offset = audio, video, offset
        self.asked: list[float] = []

    def can_fetch(self, location: str) -> bool:
        return location.startswith("https://")

    def fetch(self, source: Any, folder: Path) -> Fetched:
        return Fetched(media=self.audio)

    def locate_video(self, source: Any, start: float) -> LocatedVideo:
        self.asked.append(start)
        return LocatedVideo(str(self.video), self.offset)


def test_url_source_reads_only_its_part_of_the_stream(tmp_path: Path, sample: Path) -> None:
    # 영상의 0초가 원고의 4초: 영상 0~4초(초록)는 원고 4~8초, 4~8초(파랑)는 원고 8~12초.
    stream = make_video(tmp_path / "stream.mkv", [GREEN, BLUE])
    fetcher = LocateUrl(sample, stream, offset=4.0)
    rt = Runtime(tmp_path / "ws", fetchers=[fetcher], extractor=FakeEngine(8))
    sid = wait_done(rt, rt.add_source("https://example.com/v").id).source_id
    got = rt.capture(sid, LineRange(4, 6))  # 원고 6~11.5초
    assert fetcher.asked == [6.0]
    assert [round(t) for t in got.times] == [6, 8]


def test_url_without_video_support_says_why(tmp_path: Path, sample: Path) -> None:
    class Plain:
        def can_fetch(self, location: str) -> bool:
            return True

        def fetch(self, source: Any, folder: Path) -> Fetched:
            return Fetched(media=sample)

    rt = Runtime(tmp_path / "ws", fetchers=[Plain()], extractor=FakeEngine())
    sid = wait_done(rt, rt.add_source("https://example.com/v").id).source_id
    with pytest.raises(ValueError, match="파일로 넘기면"):
        rt.capture(sid, LineRange(1, 2))


def test_mcp_capture_returns_image_and_times(tmp_path: Path) -> None:
    video = make_video(tmp_path / "v.mkv", [RED, GREEN, BLUE])
    rt = Runtime(tmp_path / "ws", fetchers=[FileFetcher()], extractor=FakeEngine(8))
    sid = wait_done(rt, rt.add_source(str(video)).id).source_id

    async def go() -> None:
        async with Client(build_server(rt)) as client:
            got = await client.call_tool(
                "capture", {"source_id": sid, "lines": {"first": 1, "last": 8}}
            )
            assert any(isinstance(c, ImageContent) for c in got.content)
            text = next(c for c in got.content if isinstance(c, TextContent))
            assert "3장" in text.text

    import asyncio

    asyncio.run(go())


def test_chzzk_locates_the_video_file_from_the_playback_list() -> None:
    from konuri.contract import Source, SourceKind
    from test_materials_url import chzzk

    located = chzzk().locate_video(
        Source("x", SourceKind.URL, "https://chzzk.naver.com/video/16549826"), 0
    )
    assert located.offset == 0
    assert "/pd/" in located.media and located.media.endswith("_lsu_sa_=REDACTED")
