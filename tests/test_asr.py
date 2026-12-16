"""받아쓰기 엔진 자리: 덩어리, 줄 자르기, 표시, 화자, 힌트, 이어 돌기. 엔진의 품질은 보지 않는다."""

import wave
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from test_memory import person, term
from test_runtime import wait_done

from konuri.contract import MemoryPlace, TranscriptLine
from konuri.materials import FileFetcher
from konuri.materials.asr import RATE, Segment, SpeechEngine, default_engine
from konuri.runtime import Runtime


def audio(path: Path, speech: Sequence[tuple[float, float]], length: float) -> Path:
    """말이 있는 곳만 소리가 나는 16kHz wav. 가짜 음성 구간 검출이 소리가 나는 곳을 말로 본다."""
    pcm = np.zeros(round(length * RATE), dtype=np.int16)
    for start, end in speech:
        pcm[round(start * RATE) : round(end * RATE)] = 1000
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes(pcm.tobytes())
    return path


def loud(samples: np.ndarray) -> list[dict[str, int]]:
    """가짜 음성 구간 검출: 소리가 나는 곳."""
    edges = np.flatnonzero(np.diff(np.concatenate([[0], samples != 0, [0]]).astype(int)))
    return [{"start": int(a), "end": int(b)} for a, b in zip(edges[::2], edges[1::2], strict=True)]


class Backend:
    """넘긴 덩어리의 길이만큼 1초에 한 단어씩 내는 가짜 엔진. fail번째 덩어리에서 멈출 수 있다."""

    def __init__(
        self, prob: float = 0.9, compression: float = 1.5, fail: int | None = None
    ) -> None:
        self.prob, self.compression, self.fail = prob, compression, fail
        self.calls: list[tuple[float, str | None]] = []

    def __call__(self, samples: np.ndarray, prompt: str | None) -> list[Segment]:
        if len(self.calls) == self.fail:
            raise RuntimeError("끊김")
        seconds = len(samples) / RATE
        self.calls.append((seconds, prompt))
        words = [
            {"start": float(t), "end": float(t) + 0.8, "word": f" 말{t}", "probability": self.prob}
            for t in range(int(seconds))
        ]
        return [{"compression_ratio": self.compression, "words": words}]


def engine(backend: Backend, **kw: Any) -> SpeechEngine:
    return SpeechEngine("faster-whisper", backend=backend, vad=loud, **kw)


def test_말만_이어_붙여_30초씩_채운_덩어리마다_받아쓴다(tmp_path: Path) -> None:
    media = audio(tmp_path / "audio.wav", [(5, 25), (40, 55), (70, 90)], 100)
    backend = Backend()
    lines = engine(backend).transcribe(media, ())
    # 20초 + 15초는 30초를 넘으니 따로, 15초 + 20초도 넘으니 따로: 덩어리는 셋이다.
    assert [seconds for seconds, _ in backend.calls] == [20, 15, 20]
    assert lines[0].start == 5 and lines[0].text.startswith("말0")
    assert all(line.speaker is None and not line.uncertain for line in lines)
    assert not (tmp_path / "audio.wav.asr.jsonl").exists()


def test_쉼을_건너_걸친_단어는_말_구간_안으로_자르고_15초를_넘는_줄이_없다(
    tmp_path: Path,
) -> None:
    media = audio(tmp_path / "audio.wav", [(0, 10), (50, 60)], 60)

    def spanning(samples: np.ndarray, prompt: str | None) -> list[Segment]:
        # 넘긴 소리 기준 9.5~10.5초: 앞 말 구간(0~10초)의 끝을 넘어 뒤 말 구간(50초~)으로 걸친다.
        words = [{"start": t, "end": t + 0.5, "word": " 아", "probability": 0.9} for t in range(9)]
        words += [
            {"start": 9.5, "end": 10.5, "word": " 걸침", "probability": 0.9},
            {"start": 11.0, "end": 11.5, "word": " 뒤", "probability": 0.9},
        ]
        return [{"compression_ratio": 1.0, "words": words}]

    lines = SpeechEngine("faster-whisper", backend=spanning, vad=loud).transcribe(media, ())
    assert [(line.start, line.end, line.text) for line in lines][-2:] == [
        (0.0, 10.0, "아 아 아 아 아 아 아 아 아 걸침"),
        (51.0, 51.5, "뒤"),
    ]
    assert all(line.end - line.start <= 15 for line in lines)


def test_줄은_1초_넘는_쉼과_15초에서_끊긴다(tmp_path: Path) -> None:
    media = audio(tmp_path / "audio.wav", [(0, 20)], 20)

    def talk(samples: np.ndarray, prompt: str | None) -> list[Segment]:
        times = [0.0, 0.5, 3.0] + [3.5 + 0.5 * i for i in range(33)]
        words = [{"start": t, "end": t + 0.4, "word": " 아", "probability": 0.9} for t in times]
        return [{"compression_ratio": 1.0, "words": words}]

    lines = SpeechEngine("faster-whisper", backend=talk, vad=loud).transcribe(media, ())
    assert [line.start for line in lines] == [0.0, 3.0, 18.0]
    assert all(line.end - line.start <= 15 for line in lines)


@pytest.mark.parametrize(
    ("prob", "compression", "uncertain"),
    [(0.9, 1.5, False), (0.5, 1.5, True), (0.9, 30.0, True)],
)
def test_단어_확률이_낮거나_압축비가_높은_줄은_자신_없다고_표시한다(
    tmp_path: Path, prob: float, compression: float, uncertain: bool
) -> None:
    media = audio(tmp_path / "audio.wav", [(0, 5)], 5)
    lines = engine(Backend(prob, compression)).transcribe(media, ())
    assert {line.uncertain for line in lines} == {uncertain}


def test_화자_분리는_꺼져_있으면_돌지_않는다(tmp_path: Path) -> None:
    media = audio(tmp_path / "audio.wav", [(0, 5)], 5)

    def never(media: Path) -> list[tuple[float, float, str]]:
        raise AssertionError("돌면 안 돼요")

    lines = engine(Backend(), diarizer=never).transcribe(media, ())
    assert {line.speaker for line in lines} == {None}


def test_화자_분리를_켜면_줄에_화자가_붙고_화자가_바뀌면_끊긴다(tmp_path: Path) -> None:
    media = audio(tmp_path / "audio.wav", [(0, 6)], 6)

    def two(media: Path) -> list[tuple[float, float, str]]:
        return [(0.0, 2.9, "A"), (2.9, 6.0, "B")]

    lines = engine(Backend(), speakers=True, diarizer=two).transcribe(media, ())
    assert [(line.start, line.speaker) for line in lines] == [(0, "A"), (3, "B")]


def test_화자_모델을_못_받으면_화자_없이_끝까지_돌고_알린다(tmp_path: Path) -> None:
    media = audio(tmp_path / "audio.wav", [(0, 6)], 6)

    def no_token(media: Path) -> list[tuple[float, float, str]]:
        raise RuntimeError("토큰이 없어요")

    notes: list[str] = []
    lines = engine(Backend(), speakers=True, diarizer=no_token).transcribe(
        media, (), note=notes.append
    )
    assert lines and {line.speaker for line in lines} == {None}
    assert notes == ["화자 분리를 못 해서 화자 없이 받아썼어요: 토큰이 없어요"]


def test_힌트는_덩어리마다_엔진에_들어간다(tmp_path: Path) -> None:
    media = audio(tmp_path / "audio.wav", [(0, 5)], 5)
    backend = Backend()
    engine(backend).transcribe(media, ["토끼구름", "밥 하"])
    engine(backend).transcribe(media, ())
    assert [prompt for _, prompt in backend.calls] == ["토끼구름, 밥 하", None]


def test_끊기면_하던_덩어리부터_이어서_돈다(tmp_path: Path) -> None:
    media = audio(tmp_path / "audio.wav", [(0, 20), (30, 50), (60, 80)], 80)
    with pytest.raises(RuntimeError, match="끊김"):
        engine(Backend(fail=2)).transcribe(media, ())
    again = Backend()
    seen: list[float] = []
    lines = engine(again).transcribe(media, (), seen.append)
    assert len(again.calls) == 1  # 셋째 덩어리만 다시 받아쓴다
    assert seen[0] == pytest.approx(2 / 3) and seen[-1] == 1.0
    assert {0, 30, 60} <= {line.start for line in lines}


def test_마지막_줄이_반만_남았으면_그_덩어리부터_다시_받아쓴다(tmp_path: Path) -> None:
    media = audio(tmp_path / "audio.wav", [(0, 20), (30, 50), (60, 80)], 80)
    with pytest.raises(RuntimeError, match="끊김"):
        engine(Backend(fail=2)).transcribe(media, ())
    checkpoint = tmp_path / "audio.wav.asr.jsonl"
    with checkpoint.open("a", encoding="utf-8") as f:
        f.write('[{"start": 60.0, "end"')  # 쓰다가 죽어 반만 남은 줄
    again = Backend()
    lines = engine(again).transcribe(media, ())
    assert len(again.calls) == 1  # 앞 두 덩어리는 그대로 쓰고 셋째만 받아쓴다
    assert {0, 30, 60} <= {line.start for line in lines}
    assert not checkpoint.exists()


def test_굳은_줄을_덩어리마다_넘기고_다_이으면_돌려주는_줄과_같다(tmp_path: Path) -> None:
    media = audio(tmp_path / "audio.wav", [(0, 20), (30, 50), (60, 80)], 80)
    with pytest.raises(RuntimeError, match="끊김"):
        engine(Backend(fail=2)).transcribe(media, ())
    got: list[list[TranscriptLine]] = []
    lines = engine(Backend()).transcribe(media, (), lines=got.append)
    assert len(got) == 3  # 이어 도는 앞 두 덩어리도 먼저 넘긴다
    assert [x for g in got for x in g] == lines


def test_화자_분리를_켜면_줄을_끝에서야_굳혀_넘기지_않는다(tmp_path: Path) -> None:
    def nobody(media: Path) -> list[tuple[float, float, str]]:
        return []

    media = audio(tmp_path / "audio.wav", [(0, 20), (30, 50)], 50)
    got: list[list[TranscriptLine]] = []
    engine(Backend(), speakers=True, diarizer=nobody).transcribe(media, (), lines=got.append)
    assert got == []


def test_머리_줄이_깨졌으면_처음부터_다시_받아쓴다(tmp_path: Path) -> None:
    media = audio(tmp_path / "audio.wav", [(0, 20), (30, 50)], 50)
    (tmp_path / "audio.wav.asr.jsonl").write_text('{"engi', encoding="utf-8")
    again = Backend()
    engine(again).transcribe(media, ())
    assert len(again.calls) == 2


def test_설정이_바뀌면_처음부터_다시_받아쓴다(tmp_path: Path) -> None:
    media = audio(tmp_path / "audio.wav", [(0, 20), (30, 50)], 50)
    with pytest.raises(RuntimeError):
        engine(Backend(fail=1)).transcribe(media, ())
    again = Backend()
    engine(again).transcribe(media, ["힌트"])
    assert len(again.calls) == 2


def test_엔진은_바꿔_끼울_수_있다() -> None:
    assert default_engine() in ("mlx-whisper", "faster-whisper")
    assert SpeechEngine("faster-whisper").model == "large-v3-turbo"
    assert SpeechEngine("mlx-whisper").model == "mlx-community/whisper-large-v3-turbo"
    assert SpeechEngine("faster-whisper", "small").model == "small"
    with pytest.raises(ValueError, match="모르는 받아쓰기 엔진"):
        SpeechEngine("qwen")


class Recorder:
    """런타임이 넘긴 힌트를 적고, 알릴 것을 하나 내는 가짜 엔진."""

    def __init__(self) -> None:
        self.hints: list[list[str]] = []

    def transcribe(
        self,
        media: Path,
        hints: Sequence[str],
        progress: Callable[[float], None] | None = None,
        note: Callable[[str], None] | None = None,
        lines: Callable[[list[TranscriptLine]], None] | None = None,
    ) -> list[Any]:
        self.hints.append(list(hints))
        if note:
            note("화자 분리를 못 했어요")
        return []


@pytest.mark.parametrize(("on", "expected"), [(False, []), (True, ["토끼구름", "밥 하", "탈콥"])])
def test_런타임은_힌트를_켜면_스트리머_메모리의_고유명사를_넘긴다(
    tmp_path: Path, sample: Path, on: bool, expected: list[str]
) -> None:
    first = Runtime(tmp_path / "ws", fetchers=[FileFetcher()], extractor=Recorder())
    sid = wait_done(first, first.add_source(str(sample), "곰").id).source_id
    first.write_memory(sid, MemoryPlace.STREAMER, term())
    first.write_memory(sid, MemoryPlace.STREAMER, person("토끼구름"))
    first.write_memory(sid, MemoryPlace.STREAMER, person("토끼구름-단짝"))
    first.write_memory(sid, MemoryPlace.STREAMER, term("탈콥-샷건-퀘"))
    first.write_memory(sid, MemoryPlace.EDITOR, term("편집자만 아는 말"))
    again = tmp_path / "다른 원고.wav"
    again.write_bytes(sample.read_bytes())
    recorder = Recorder()
    rt = Runtime(tmp_path / "ws", fetchers=[FileFetcher()], extractor=recorder, hints=on)
    job = wait_done(rt, rt.add_source(str(again), "곰").id)
    assert recorder.hints == [expected]
    assert job.step == "끝: 받아쓰기 0줄, 조각 0개. 화자 분리를 못 했어요"


@pytest.mark.parametrize("streamer", [None, "메모리 없는 스트리머"])
def test_런타임은_메모리가_없으면_힌트_없이_돈다(
    tmp_path: Path, sample: Path, streamer: str | None
) -> None:
    recorder = Recorder()
    rt = Runtime(tmp_path / "ws", fetchers=[FileFetcher()], extractor=recorder, hints=True)
    wait_done(rt, rt.add_source(str(sample), streamer).id)
    assert recorder.hints == [[]]
