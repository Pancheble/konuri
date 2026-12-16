"""유튜브 자막: 지어낸 json3와 바꿔 끼운 자막 받기만 쓰고 네트워크를 타지 않는다."""

import wave
from pathlib import Path
from typing import Any

from konuri.contract import JobState, LineRange, TranscriptLine
from konuri.contract.workspace import CAPTIONS_FILE, SOURCE_FILE
from konuri.materials.captions import parse_json3
from konuri.materials.url import UrlFetcher
from konuri.runtime import Runtime
from test_runtime import FakeEngine, wait_done

YOUTUBE = "https://www.youtube.com/watch?v=abc123"


def ev(start: int, dur: int, text: str, append: bool = False) -> dict[str, Any]:
    event: dict[str, Any] = {"tStartMs": start, "dDurationMs": dur, "segs": [{"utf8": text}]}
    return {**event, "aAppend": 1} if append else event


def test_parse_json3_drops_overlaps_and_newline_events() -> None:
    data = {
        "events": [
            {"tStartMs": 0, "dDurationMs": 99999, "id": 1},  # 창 설정, segs 없음
            ev(100, 5000, "안녕 하세요"),
            ev(2000, 3000, "\n", append=True),
            ev(2100, 5000, "하세요"),  # 앞 줄에 든 말이 겹쳐 또 나옴
            ev(4000, 3000, "안녕 하세요 오늘은"),  # 앞 줄에 이어 붙임
            ev(9000, 1000, "다음 말"),
        ]
    }
    lines = parse_json3(data)
    assert [(l.start, l.end, l.text) for l in lines] == [
        (0.1, 4.0, "안녕 하세요"),
        (4.0, 7.0, "오늘은"),
        (9.0, 10.0, "다음 말"),
    ]


def fetcher(
    sample: Path, got: tuple[list[TranscriptLine], str] | None, calls: list[str] | None = None
) -> UrlFetcher:
    def captions(url: str, folder: Path) -> tuple[list[TranscriptLine], str] | None:
        if calls is not None:
            calls.append(url)
        return got

    return UrlFetcher(download=lambda url, folder: sample, captions=captions)


CAPS = [TranscriptLine(0, 0.0, 1.0, "자막 하나"), TranscriptLine(0, 1.0, 2.5, "자막 둘")]


def run(tmp_path: Path, f: UrlFetcher, engine: FakeEngine, on: bool | None) -> tuple[Runtime, Any]:
    rt = Runtime(tmp_path / "ws", fetchers=[f], extractor=engine)
    job = rt.add_source(YOUTUBE, captions_as_transcript=on)
    return rt, wait_done(rt, job.id)


def test_captions_replace_engine_when_on(tmp_path: Path, sample: Path) -> None:
    engine = FakeEngine()
    rt, job = run(tmp_path, fetcher(sample, (CAPS, "manual")), engine, on=True)
    assert job.state is JobState.DONE and engine.calls == 0
    assert "사람이 올린 자막을 받아쓰기로 썼어요" in job.step and "받아쓰기 2줄" in job.step
    assert [(l.number, l.text) for l in rt.read_lines(job.id, LineRange(1, 2)).lines] == [
        (1, "자막 하나"),
        (2, "자막 둘"),
    ]
    folder = rt.workspace.source_dir(job.id)
    assert (folder / CAPTIONS_FILE).exists() and '"captions": "manual"' in (
        folder / SOURCE_FILE
    ).read_text()


def minute_of_silence(path: Path) -> Path:
    """1분짜리 조용한 wav(8kHz 모노). 자막이 분당 몇 줄인지 재는 데 쓴다."""
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(8000)
        f.writeframes(b"\0\0" * 8000 * 60)
    return path


def test_sparse_captions_fall_back_to_engine(tmp_path: Path) -> None:
    engine = FakeEngine(count=3)
    f = fetcher(minute_of_silence(tmp_path / "긴 원고.wav"), ([CAPS[0]], "manual"))
    rt, job = run(tmp_path, f, engine, on=True)  # 1분에 1줄: 드묾
    assert job.state is JobState.DONE and engine.calls == 1
    assert "자막이 드물어" in job.step and "받아쓰기 3줄" in job.step
    assert (rt.workspace.source_dir(job.id) / CAPTIONS_FILE).exists()


def test_captions_at_two_per_minute_are_kept(tmp_path: Path) -> None:
    engine = FakeEngine()
    f = fetcher(minute_of_silence(tmp_path / "긴 원고.wav"), (CAPS, "manual"))
    _, job = run(tmp_path, f, engine, on=True)  # 1분에 2줄: 기준과 같으면 자막을 쓴다
    assert job.state is JobState.DONE and engine.calls == 0


def test_captions_kept_but_engine_runs_by_default(tmp_path: Path, sample: Path) -> None:
    engine = FakeEngine(count=3)
    rt, job = run(tmp_path, fetcher(sample, (CAPS, "auto")), engine, on=None)
    assert engine.calls == 1 and "받아쓰기 3줄" in job.step
    assert (rt.workspace.source_dir(job.id) / CAPTIONS_FILE).exists()


def test_no_captions_falls_back_to_engine_and_says_so(tmp_path: Path, sample: Path) -> None:
    engine = FakeEngine(count=3)
    _, job = run(tmp_path, fetcher(sample, None), engine, on=True)
    assert job.state is JobState.DONE and engine.calls == 1
    assert "자막이 없어 받아쓰기 엔진으로 했어요" in job.step


def test_caption_failure_does_not_fail_fetch(tmp_path: Path, sample: Path) -> None:
    def broken(url: str, folder: Path) -> tuple[list[TranscriptLine], str] | None:
        raise RuntimeError("자막 받기 실패")

    f = UrlFetcher(download=lambda url, folder: sample, captions=broken)
    _, job = run(tmp_path, f, FakeEngine(count=2), on=True)
    assert job.state is JobState.DONE and "자막이 없어" in job.step


def test_only_youtube_asks_for_captions(tmp_path: Path, sample: Path) -> None:
    calls: list[str] = []
    f = fetcher(sample, (CAPS, "auto"), calls)
    rt = Runtime(tmp_path / "ws", fetchers=[f], extractor=FakeEngine())
    wait_done(rt, rt.add_source("https://example.com/video/1", captions_as_transcript=True).id)
    assert calls == []
